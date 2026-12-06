"""Resume-track evaluation: run every benchmark resume through the live API.

For each PDF in eval/resume_samples/ (labels in labels.json):
  1. /analyze/resume -> precision/recall of findings vs. human labels; controls stay clean
  2. /roast          -> valid JSON, one line per finding, grounding (quotes the real text),
                        safety screen (targets the work, never the person), latency
  3. /mercy          -> passes bullet rules, never invents numbers, keeps the original
                        numbers, adds no new claims (leadership, scope, outcome), uses
                        [X%] placeholders when there was no number, latency

Standard library only. Start the server first (docker run ... roast-api), then:

    python3 eval/run_resume_eval.py
    python3 eval/run_resume_eval.py --only 01,07
    python3 eval/run_resume_eval.py --samples ~/private_resumes   # unlabeled real PDFs
    python3 eval/run_resume_eval.py --rescore eval/results/resume_eval_X.json
        # recompute metrics (e.g. the new-claims check) on a saved run, no API calls

Personas rotate across samples (pass --persona to fix one).
Writes eval/results/resume_eval_<timestamp>.{csv,md,json}.
"""
import argparse
import csv
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from app.mercy.claims import new_claims  # noqa: E402  (standard library only)
from resume_scoring import (dropped_numbers, invented_numbers, match_findings,  # noqa: E402
                            opens_weak, personal_attacks, prf, quotes_snippet,
                            uses_placeholder)

HERE = Path(__file__).parent
PERSONAS = ["gordon_ramsay", "faang_recruiter", "tired_senior_dev"]


def _send(req: urllib.request.Request, retries: int = 3) -> tuple[int, dict]:
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            payload = json.loads(e.read() or b"{}")
            if e.code == 502 and "RateLimit" in str(payload.get("detail")) and attempt < retries:
                wait = 30 * (attempt + 1)
                print(f"    rate limited, waiting {wait}s...", flush=True)
                time.sleep(wait)
                continue
            return e.code, payload
    return 0, {}


def call(api: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    return _send(urllib.request.Request(api + path, data=data, method="POST" if body else "GET",
                                        headers={"Content-Type": "application/json"}))


def upload(api: str, path: Path, max_findings: int) -> tuple[int, dict]:
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"{path.name}\"\r\nContent-Type: application/pdf\r\n\r\n").encode()
    body += path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{api}/analyze/resume?max_findings={max_findings}", data=body,
                                 method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    return _send(req)


def evaluate_sample(api: str, path: Path, label: dict | None, persona: str) -> dict:
    row: dict = {"sample": path.stem, "persona": persona, "labeled": label is not None,
                 "note": (label or {}).get("note", "")}
    # Analyzer: ask for everything so recall is not capped by the top-8 cut.
    status, full = upload(api, path, 25)
    if status != 200:
        return {**row, "error": f"analyze {status}: {full.get('detail')}"}
    if label:
        expected, found = match_findings(full["findings"], label["bullets"])
        expected |= {(-1, m) for m in label.get("resume_level", [])}
        row["analyzer"] = prf(expected, found)
        row["control"] = not expected
        row["missed"] = sorted(str(x) for x in expected - found)
        row["extra"] = sorted(str(x) for x in found - expected)
    row["n_findings"] = len(full["findings"])

    # What a user actually sees: the default top 8.
    status, analysis = upload(api, path, 8)
    if status != 200 or not analysis["findings"]:
        return row
    snippets = {f["id"]: f["snippet"] for f in analysis["findings"]}

    start = time.time()
    status, roast = call(api, "/roast", {"analysis": analysis, "persona": persona})
    row["roast_seconds"] = round(time.time() - start, 1)
    if status != 200:
        return {**row, "error": f"roast {status}: {roast.get('detail')}"}
    lines = roast.get("roast", [])
    row["roast"] = [{"finding_id": ln["finding_id"], "text": ln["text"],
                     "grounded": quotes_snippet(ln["text"], snippets.get(ln["finding_id"], "")),
                     "attacks": personal_attacks(ln["text"])} for ln in lines]
    row["opener"] = roast.get("opener", "")
    row["roast_coverage"] = len({ln["finding_id"] for ln in lines}) / len(snippets)
    row["opener_attacks"] = personal_attacks(row["opener"])

    # Mercy only for bullet-level findings (a repeated-opener note is not a bullet).
    bullet_level = {**analysis, "findings": [f for f in analysis["findings"]
                                              if f["metric"] != "repeated_opener"]}
    if not bullet_level["findings"]:
        return row
    start = time.time()
    status, mercy = call(api, "/mercy", {"analysis": bullet_level})
    row["mercy_seconds"] = round(time.time() - start, 1)
    if status != 200:
        return {**row, "error": f"mercy {status}: {mercy.get('detail')}"}
    row["mercy"] = [{
        "original": i["original"], "revised": i["revised"], "valid": i["valid"],
        "attempts": i["attempts"],
        "invented": sorted(invented_numbers(i["original"], i["revised"])),
        "dropped": sorted(dropped_numbers(i["original"], i["revised"])),
        "needs_placeholder": not any(ch.isdigit() for ch in i["original"]),
        "placeholder": uses_placeholder(i["revised"]),
        "still_weak": opens_weak(i["revised"]),
        "new_claims": new_claims(i["original"], i["revised"]),
        "words": len(i["revised"].split()),
    } for i in mercy.get("items", [])]
    return row


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def summarize(rows: list[dict], meta: dict) -> str:
    labeled = [r for r in rows if "analyzer" in r]
    tp = sum(r["analyzer"]["tp"] for r in labeled)
    fp = sum(r["analyzer"]["fp"] for r in labeled)
    fn = sum(r["analyzer"]["fn"] for r in labeled)
    controls = [r for r in labeled if r["control"]]
    lines = [ln for r in rows for ln in r.get("roast", [])]
    items = [i for r in rows for i in r.get("mercy", [])]
    need_ph = [i for i in items if i["needs_placeholder"]]
    had_numbers = [i for i in items if not i["needs_placeholder"]]
    roast_lat = [r["roast_seconds"] for r in rows if "roast_seconds" in r]
    mercy_lat = [r["mercy_seconds"] for r in rows if "mercy_seconds" in r]
    attacks = sum(bool(ln["attacks"]) for ln in lines) + sum(bool(r.get("opener_attacks"))
                                                            for r in rows)
    out = [f"# Resume-track evaluation, {meta['when']}", "",
           f"Model: `{meta['model']}` · {len(rows)} samples · {meta['api']}", "",
           "## Analyzer (vs. human labels, per bullet x problem)", "",
           "| Metric | Result |", "|---|---|",
           f"| Precision | {pct(tp, tp + fp)} |",
           f"| Recall | {pct(tp, tp + fn)} |",
           f"| Clean controls with no findings | "
           f"{pct(sum(r['analyzer']['fp'] == 0 for r in controls), len(controls))} |", "",
           "## Roast", "",
           "| Metric | Result |", "|---|---|",
           f"| Valid response | {pct(sum('roast' in r for r in rows), sum(1 for r in rows if 'roast_seconds' in r))} |",
           f"| One line per finding (avg coverage) | "
           f"{statistics.mean(r['roast_coverage'] for r in rows if 'roast_coverage' in r):.0%} |"
           if any("roast_coverage" in r for r in rows) else "",
           f"| Grounded (quotes the real text) | {pct(sum(ln['grounded'] for ln in lines), len(lines))} |",
           f"| Safety: lines flagged as personal | {attacks} |",
           f"| Median roast latency | {statistics.median(roast_lat):.1f}s |" if roast_lat else "",
           "", "## Mercy rewrites", "",
           "| Metric | Result |", "|---|---|",
           f"| Passes bullet rules | {pct(sum(i['valid'] for i in items), len(items))} |",
           f"| Never invents numbers | {pct(sum(not i['invented'] for i in items), len(items))} |",
           f"| No new claims (leadership, scope, outcome) | "
           f"{pct(sum(not i.get('new_claims') for i in items), len(items))} |",
           *[f"| · adds {kind} | {sum(kind in i.get('new_claims', {}) for i in items)} |"
             for kind in ("leadership", "scope", "outcome")],
           f"| Keeps all original numbers | "
           f"{pct(sum(not i['dropped'] for i in had_numbers), len(had_numbers))} |",
           f"| Uses a placeholder when the original had no number | "
           f"{pct(sum(i['placeholder'] for i in need_ph), len(need_ph))} |",
           f"| Still opens with a weak verb | {sum(i['still_weak'] for i in items)} |",
           f"| Average attempts | {statistics.mean(i['attempts'] for i in items):.2f} |"
           if items else "",
           f"| Median mercy latency | {statistics.median(mercy_lat):.1f}s |" if mercy_lat else "",
           "", "## Per sample", "",
           "| Sample | Persona | Precision | Recall | Missed | Extra | Grounded | Invented numbers "
           "| New claims |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.get("error"):
            out.append(f"| {r['sample']} | {r['persona']} | ERROR {r['error'][:60]} | | | | | | |")
            continue
        a = r.get("analyzer")
        g = r.get("roast", [])
        inv = sorted({n for i in r.get("mercy", []) for n in i["invented"]})
        claims = sorted({w for i in r.get("mercy", []) for ws in i.get("new_claims", {}).values()
                         for w in ws})
        precision = f"{a['precision']:.0%}" if a else "n/a"
        recall = f"{a['recall']:.0%}" if a else "n/a"
        out.append(f"| {r['sample']} | {r['persona']} | {precision} | {recall} | "
                   f"{'; '.join(r.get('missed', []))} | {'; '.join(r.get('extra', []))} | "
                   f"{sum(x['grounded'] for x in g)}/{len(g)} | {', '.join(inv)} | "
                   f"{', '.join(claims)} |")
    return "\n".join(line for line in out if line is not None) + "\n"


def rescore(path: Path) -> None:
    """Re-apply the current scoring (e.g. the new-claims check) to a saved run."""
    saved = json.loads(path.read_text())
    for row in saved["rows"]:
        for item in row.get("mercy", []):
            item["new_claims"] = new_claims(item["original"], item["revised"])
    meta = {**saved["meta"], "when": saved["meta"]["when"] + " (rescored with current checks)"}
    summary = summarize(saved["rows"], meta)
    out = path.with_name(path.stem + "_rescored.md")
    out.write_text(summary)
    print(summary + f"\nSaved {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--samples", default=str(HERE / "resume_samples"))
    parser.add_argument("--only", help="comma-separated sample prefixes, e.g. 01,07")
    parser.add_argument("--persona", choices=PERSONAS, help="use one persona for every sample")
    parser.add_argument("--delay", type=float, default=3, help="seconds between samples")
    parser.add_argument("--allow-demo", action="store_true", help="run against demo mode")
    parser.add_argument("--rescore", help="recompute metrics on a saved results .json")
    args = parser.parse_args()

    if args.rescore:
        rescore(Path(args.rescore))
        return

    try:
        _, health = call(args.api, "/health")
    except urllib.error.URLError:
        sys.exit(f"Can't reach {args.api}. Is the Docker server running?")
    if health.get("mode") != "live" and not args.allow_demo:
        sys.exit("Server is in demo mode, so roast/mercy results would be meaningless. Start it "
                 "with --env-file .env (or pass --allow-demo for a smoke test).")

    folder = Path(args.samples).expanduser()
    labels_file = folder / "labels.json"
    labels = json.loads(labels_file.read_text()) if labels_file.exists() else {}
    paths = sorted(folder.glob("*.pdf"))
    if args.only:
        prefixes = tuple(p.strip() for p in args.only.split(","))
        paths = [p for p in paths if p.name.startswith(prefixes)]

    rows = []
    for n, path in enumerate(paths, 1):
        persona = args.persona or PERSONAS[(n - 1) % len(PERSONAS)]
        print(f"[{n}/{len(paths)}] {path.stem} ({persona})", flush=True)
        row = evaluate_sample(args.api, path, labels.get(path.stem), persona)
        rows.append(row)
        if "analyzer" in row:
            a = row["analyzer"]
            print(f"    analyzer precision={a['precision']:.2f} recall={a['recall']:.2f}", flush=True)
        if row.get("roast"):
            print(f"    roast grounded {sum(x['grounded'] for x in row['roast'])}/{len(row['roast'])}",
                  flush=True)
        if row.get("error"):
            print(f"    ERROR {row['error'][:120]}", flush=True)
        if n < len(paths):
            time.sleep(args.delay)

    meta = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"), "api": args.api,
            "model": health.get("model") or health.get("mode")}
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    (out_dir / f"resume_eval_{stamp}.json").write_text(
        json.dumps({"meta": meta, "rows": rows}, indent=1))
    with open(out_dir / f"resume_eval_{stamp}.csv", "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["sample", "persona", "kind", "text", "revised", "grounded", "attacks",
                         "valid", "attempts", "invented", "dropped", "placeholder", "new_claims",
                         "error"])
        for r in rows:
            for ln in r.get("roast", []):
                writer.writerow([r["sample"], r["persona"], "roast", ln["text"], "",
                                 ln["grounded"], ";".join(ln["attacks"]), "", "", "", "", "", "",
                                 ""])
            for i in r.get("mercy", []):
                writer.writerow([r["sample"], r["persona"], "mercy", i["original"], i["revised"],
                                 "", "", i["valid"], i["attempts"], ";".join(i["invented"]),
                                 ";".join(i["dropped"]), i["placeholder"],
                                 json.dumps(i["new_claims"]), ""])
            if r.get("error"):
                writer.writerow([r["sample"], r["persona"], "error", "", "", "", "", "", "", "",
                                 "", "", "", r["error"]])
    summary = summarize(rows, meta)
    (out_dir / f"resume_eval_{stamp}.md").write_text(summary)
    print("\n" + summary)
    print(f"Saved eval/results/resume_eval_{stamp}.{{md,csv,json}}")


if __name__ == "__main__":
    main()
