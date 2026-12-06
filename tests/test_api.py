"""Smoke tests — run with `pytest`. They force demo mode so no API key is needed."""
import io
import os
from pathlib import Path

os.environ["DEMO_MODE"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from app.analyzers.resume_parser import analyze_bullets  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
SAMPLES = Path(__file__).parent.parent / "data" / "samples"
BAD_CODE = (SAMPLES / "bad_code.py").read_text()


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["mode"] == "demo"


def test_personas():
    ids = {p["id"] for p in client.get("/personas").json()}
    assert {"gordon_ramsay", "faang_recruiter", "tired_senior_dev"} <= ids


def test_analyze_code_finds_problems():
    r = client.post("/analyze/code", json={"code": BAD_CODE})
    assert r.status_code == 200
    metrics = {f["metric"] for f in r.json()["findings"]}
    assert "nesting_depth" in metrics and "naming" in metrics
    assert all("ok_function" not in f["location"] for f in r.json()["findings"])


def test_analyze_code_rejects_bad_syntax():
    assert client.post("/analyze/code", json={"code": "def broken(:"}).status_code == 422


def test_analyze_code_requires_input():
    assert client.post("/analyze/code", json={}).status_code == 422


def test_bullet_rules():
    bullets = (SAMPLES / "bullets.txt").read_text().splitlines()
    result = analyze_bullets(bullets)
    flagged = {f.snippet for f in result.findings}
    assert bullets[0] in flagged and bullets[1] in flagged
    assert bullets[2] not in flagged  # the strong bullet passes


def test_analyze_resume_pdf():
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, line in enumerate(["EXPERIENCE", "• Helped the team with things",
                              "• Led migration to AWS, cutting cost 32% for 1.2M users"]):
        c.drawString(72, 750 - 20 * i, line)
    c.save()
    r = client.post("/analyze/resume", files={"file": ("cv.pdf", buf.getvalue(), "application/pdf")})
    assert r.status_code == 200
    assert r.json()["summary"]["bullets_found"] == 2
    assert len(r.json()["findings"]) == 1


def test_full_flow_roast_and_mercy():
    analysis = client.post("/analyze/code", json={"code": BAD_CODE}).json()
    roast = client.post("/roast", json={"analysis": analysis, "persona": "tired_senior_dev"})
    assert roast.status_code == 200
    assert len(roast.json()["roast"]) == len(analysis["findings"])
    mercy = client.post("/mercy", json={"analysis": analysis})
    assert mercy.status_code == 200 and all(i["valid"] for i in mercy.json()["items"])


def test_unknown_persona():
    analysis = client.post("/analyze/code", json={"code": BAD_CODE}).json()
    assert client.post("/roast", json={"analysis": analysis, "persona": "nobody"}).status_code == 404


def test_elif_does_not_inflate_nesting():
    from app.analyzers.code_metrics import analyze_source
    src = "def f(a):\n    if a: pass\n    elif a > 1: pass\n    elif a > 2:\n        if a > 3: pass\n"
    assert analyze_source(src)[0].nesting == 2


def test_lambda_and_comprehension_names_are_not_flagged():
    from app.analyzers.code_metrics import analyze_source
    src = ("def f(rows, d):\n    out = sorted(rows, key=lambda p: p[1])\n"
           "    return [v for v in out if v]\n")
    stats = analyze_source(src)[0]
    assert stats.bad_names == ["d"]  # the real parameter is still caught


def test_indented_method_snippet_is_analyzed():
    method = "    def run(self, xs):\n        for x in xs:\n            if x:\n                if x > 1:\n                    if x > 2:\n                        print(x)\n"
    r = client.post("/analyze/code", json={"code": method})
    assert r.status_code == 200 and r.json()["summary"]["functions"][0]["nesting"] == 4


def test_docs_examples_work_for_roast_and_mercy():
    """The /docs 'Try it out' example bodies must produce sensible demo output."""
    from app.schemas import MercyRequest, RoastRequest
    roast_body = RoastRequest.model_json_schema()["examples"][0]
    mercy_body = MercyRequest.model_json_schema()["examples"][0]
    r = client.post("/roast", json=roast_body)
    assert r.status_code == 200
    assert all(" . " not in line["text"] for line in r.json()["roast"])
    assert client.post("/mercy", json=mercy_body).status_code == 200


def test_demo_roast_with_empty_detail_uses_metric():
    analysis = {"source_type": "code", "summary": {}, "findings": [
        {"id": "f1", "location": "a.py:1-2", "metric": "nesting_depth", "value": 5, "severity": 0.9}]}
    text = client.post("/roast", json={"analysis": analysis, "persona": "gordon_ramsay"}).json()["roast"][0]["text"]
    assert "nesting depth" in text and "This is ." not in text


def _pdf(lines):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, line in enumerate(lines):
        c.drawString(72, 750 - 20 * i, line)
    c.save()
    return buf.getvalue()


def test_try_resume_one_step():
    pdf = _pdf(["EXPERIENCE", "• Helped the team with things", "• Responsible for various tasks"])
    r = client.post("/try/resume", files={"file": ("cv.pdf", pdf, "application/pdf")},
                    data={"persona": "tired_senior_dev", "include_mercy": "true"})
    assert r.status_code == 200
    body = r.json()
    assert body["analysis"]["findings"] and body["roast"]["persona"] == "tired_senior_dev"
    assert len(body["mercy"]["items"]) >= 1


def test_try_resume_rejects_bad_persona_and_non_pdf():
    pdf = _pdf(["EXPERIENCE", "• Helped the team with things"])
    assert client.post("/try/resume", files={"file": ("cv.pdf", pdf, "application/pdf")},
                       data={"persona": "nobody"}).status_code == 422
    assert client.post("/try/resume", files={"file": ("cv.txt", b"hi", "text/plain")}).status_code == 415


def test_try_code_one_step_and_clean_code():
    from app.schemas import TryCodeRequest
    example = TryCodeRequest.model_json_schema()["examples"][0]
    r = client.post("/try/code", json=example)
    assert r.status_code == 200 and r.json()["roast"]["roast"] and r.json()["mercy"]["items"]
    clean = client.post("/try/code", json={"code": "def add_numbers(first, second):\n    return first + second\n"}).json()
    assert clean["roast"] is None and "nothing to roast" in clean["note"]
