"""Deterministic resume analysis with pdfplumber.

Pipeline: PDF -> text lines (two-column pages read column by column) -> sections
(Experience, Projects, Education, ...) -> bullets -> rule checks -> Findings.

Only bullets in "impact" sections (experience, projects, leadership, ...) are
checked; Education and Skills lines are never roasted. If a resume has no
recognizable headings, every bullet is checked.
"""
import io
import re
from collections import Counter
from dataclasses import dataclass, field

import pdfplumber

from app.schemas import AnalysisResult, Finding

# --- Bullet and section detection -------------------------------------------------

# "(cid:N)" is what pdfplumber emits when a glyph has no unicode mapping. For a bullet
# it is followed by a space; an unmapped curly quote ("(cid:147)Excel") is not, so the
# ASCII-ish symbols and cid tokens need whitespace after them to count as bullets.
BULLET_RE = re.compile(r"^\s*(?:[•●▪◦■►▸‣⁃○∙·]\s*|(?:[\-\*–]|\(cid:\d+\))\s+)(.*)")
CID_RE = re.compile(r"\(cid:\d+\)")
# A wrapped line can start with a quote or bracket; a new bullet or header never does.
OPENING_PUNCT = ('"', "“", "”", "'", "‘", "’", "(", "[", "{", "(cid:")
# Words a sentence can't end on: if the bullet so far ends with one, the next line continues it.
DANGLING = {"and", "or", "with", "using", "of", "the", "a", "an", "to", "in", "for", "by",
            "on", "at", "from", "into", "via", "across", "including", "earning", "as"}
LOCATION_RE = re.compile(r"(?:\b[A-Z][A-Za-z.]+(?: [A-Z][A-Za-z.]+)*, ?[A-Z][A-Za-z.]+|\bRemote)\s*$")

SECTION_ALIASES = {
    "experience": ["experience", "work experience", "professional experience",
                   "employment", "employment history", "work history", "relevant experience",
                   "internships", "internship experience"],
    "projects": ["projects", "project experience", "selected projects", "academic projects",
                 "personal projects"],
    "leadership": ["leadership", "leadership experience", "activities", "extracurricular activities",
                   "leadership & activities", "leadership and activities", "volunteer",
                   "volunteer experience", "volunteering", "campus involvement"],
    "research": ["research", "research experience"],
    "education": ["education", "academic background"],
    "skills": ["skills", "technical skills", "skills & interests", "skills and interests",
               "core competencies", "tools", "languages"],
    "summary": ["summary", "professional summary", "profile", "objective", "about"],
    "other": ["certifications", "certificates", "awards", "honors", "honors & awards",
              "publications", "interests", "additional information", "courses", "coursework"],
}
HEADING_LOOKUP = {alias: name for name, aliases in SECTION_ALIASES.items() for alias in aliases}
CHECKED_SECTIONS = {"experience", "projects", "leadership", "research"}

# Lines like "Acme Corp — Analyst  New York, NY | 10/2025 – Present" open a new entry.
MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_RE = re.compile(rf"\b(?:{MONTHS}\s+)?(?:19|20)\d{{2}}\b|\b\d{{1,2}}/(?:19|20)?\d{{2}}\b|\bpresent\b",
                     re.IGNORECASE)

# --- Rule lists --------------------------------------------------------------------

WEAK_OPENERS = [
    "responsible for", "helped", "helping", "worked on", "worked with", "assisted", "assisting",
    "participated in", "involved in", "duties included", "tasked with", "handled", "was part of",
    "contributed to", "supported", "was responsible", "in charge of", "took part in",
    "exposure to", "familiar with", "gained experience", "learned", "attended", "did",
    "got", "tried", "utilized", "used",
]
VAGUE_WORDS = [
    "various", "several", "many", "etc", "stuff", "things", "successfully", "numerous",
    "multiple", "a lot", "lots of", "some", "different", "certain", "very", "really",
    "hard-working", "hardworking", "detail-oriented", "team player", "go-getter", "synergy",
    "dynamic", "results-driven", "self-starter", "passionate", "fast-paced",
]
NUMBER_RE = re.compile(r"\d|%|\$")
MIN_WORDS = 6
MAX_LINES = 2          # bullets wrapping past two printed lines are too long
MAX_WORDS_NO_LAYOUT = 40  # fallback when we only have text (no printed line count)
MAX_PER_METRIC = 3     # keep the top findings varied instead of 8x the same problem


@dataclass
class Bullet:
    text: str
    section: str = "unknown"
    lines: int = 0          # printed lines; 0 = unknown (plain-text input)
    issues: list = field(default_factory=list)


# --- PDF -> lines ------------------------------------------------------------------

def _column_split(page) -> float | None:
    """Return the x of a vertical gutter if the page is laid out in two columns."""
    words = page.extract_words()
    if len(words) < 40:
        return None
    width = page.width
    best_run, best_mid, run_start = 0.0, None, None
    lo, hi = width * 0.25, width * 0.75
    x = lo
    # A full-width name/contact header may cross the gutter; allow a few crossings.
    tolerance = max(2, int(len(words) * 0.02))
    while x <= hi:
        crossing = sum(1 for w in words if w["x0"] < x < w["x1"])
        if crossing <= tolerance:
            run_start = x if run_start is None else run_start
            if x - run_start > best_run:
                best_run, best_mid = x - run_start, (run_start + x) / 2
        else:
            run_start = None
        x += 2
    if best_mid is None or best_run < 10:
        return None
    left = sum(1 for w in words if w["x1"] <= best_mid)
    right = sum(1 for w in words if w["x0"] >= best_mid)
    if min(left, right) < len(words) * 0.15:
        return None
    return best_mid


def extract_lines(pdf_bytes: bytes) -> list[dict]:
    """Text lines in reading order, each {'text', 'x0'}; two-column pages read left then right."""
    out: list[dict] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            split = _column_split(page)
            regions = ([page.crop((0, 0, split, page.height)),
                        page.crop((split, 0, page.width, page.height))] if split else [page])
            for region in regions:
                for line in region.extract_text_lines():
                    text = line["text"].strip()
                    if text:
                        out.append({"text": text, "x0": line["x0"]})
    return out


# --- lines -> sections and bullets -------------------------------------------------

def heading_section(text: str) -> str | None:
    """Section name if this line is a section heading, else None."""
    clean = re.sub(r"[:\s]+$", "", text.strip()).lower()
    clean = re.sub(r"\s+", " ", clean)
    if len(clean.split()) > 4:
        return None
    return HEADING_LOOKUP.get(clean)


def _looks_like_entry_header(text: str) -> bool:
    """A date near the end of a line that is not a sentence: "Acme - Analyst  2023 - 2024"."""
    if BULLET_RE.match(text) or text.rstrip().endswith("."):
        return False
    dates = list(DATE_RE.finditer(text))
    return bool(dates) and dates[-1].end() >= len(text.rstrip()) * 0.6


def _looks_like_role_header(text: str) -> bool:
    """A title/company/location line with no date: "Product Manager    Seoul, Korea"."""
    words = text.split()
    if not words or not text[:1].isupper() or text.rstrip().endswith((".", ",", ";")):
        return False
    if len(words) > 10:
        return False
    if LOCATION_RE.search(text):
        return True
    capitalized = sum(w[:1].isupper() or not w[:1].isalpha() for w in words)
    return len(words) >= 2 and capitalized / len(words) >= 0.75


def _ends_mid_sentence(text: str) -> bool:
    last = text.rstrip().split()[-1].lower() if text.strip() else ""
    return text.rstrip().endswith((",", ";", ":", "-", "–", "&")) or last in DANGLING


def lines_to_bullets(lines: list[dict]) -> tuple[list[Bullet], set[str]]:
    """Group lines into bullets, tagging each with its section.

    Works for resumes with bullet symbols (continuation lines are indented past
    the symbol or don't follow finished sentences) and without them (in a checked
    section, a sentence-like line under an entry header starts a bullet).
    """
    bullets: list[Bullet] = []
    sections_seen: set[str] = set()
    section = "unknown"
    current: Bullet | None = None
    current_x0 = 0.0
    has_symbols = any(BULLET_RE.match(ln["text"]) for ln in lines)

    for ln in lines:
        text, x0 = ln["text"], ln["x0"]
        sec = heading_section(text)
        if sec:
            section, current = sec, None
            sections_seen.add(sec)
            continue
        m = BULLET_RE.match(text)
        if current is not None and not m and text.startswith(OPENING_PUNCT):
            current.text += " " + text
            current.lines += 1
            continue
        if m and len(m.group(1).split()) >= 2:
            current = Bullet(text=m.group(1).strip(), section=section, lines=1)
            current_x0 = x0
            bullets.append(current)
            continue
        indented = has_symbols and current is not None and x0 > current_x0 + 2
        if _looks_like_entry_header(text) and not indented:
            current = None
            continue
        # Title/location line with no date, at the margin, after a bullet that could
        # have ended: a new entry, not a wrapped line.
        if (current is not None and not indented and _looks_like_role_header(text)
                and not _ends_mid_sentence(current.text)):
            current = None
            continue
        if current is not None and _is_continuation(current, text, x0, current_x0, has_symbols):
            current.text += " " + text
            current.lines += 1
            continue
        # No bullet symbols at all: sentence-like lines inside an impact section are bullets.
        if not has_symbols and section in CHECKED_SECTIONS and len(text.split()) >= MIN_WORDS:
            current = Bullet(text=text, section=section, lines=1)
            current_x0 = x0
            bullets.append(current)
            continue
        current = None
    for b in bullets:  # unmapped glyphs (curly quotes etc.) would clutter the snippet
        b.text = re.sub(r"\s{2,}", " ", CID_RE.sub("", b.text)).strip()
    return bullets, sections_seen


def _is_continuation(current: Bullet, text: str, x0: float, bullet_x0: float,
                     has_symbols: bool) -> bool:
    if text[:1].islower():
        return True
    finished = current.text.rstrip().endswith((".", "!", "?"))
    if has_symbols:
        # Wrapped lines sit indented past the bullet symbol.
        return x0 > bullet_x0 + 2 or not finished
    return not finished


# --- rules -------------------------------------------------------------------------

def check_bullet(text: str, lines: int = 0) -> list[tuple[str, object, float, str]]:
    """Return (metric, value, severity, detail) tuples for one bullet."""
    issues = []
    lower = text.lower().strip()
    words = text.split()
    opener = next((w for w in WEAK_OPENERS if re.match(rf"{re.escape(w)}\b", lower)), None)
    if opener:
        issues.append(("weak_verb", opener, 0.7, f"opens with '{opener}'"))
    if not NUMBER_RE.search(text):
        issues.append(("no_metrics", "none", 0.35, "no number, %, or $ to show impact"))
    vague = [w for w in VAGUE_WORDS if re.search(rf"\b{re.escape(w)}\b", lower)]
    if vague:
        issues.append(("vague_language", ", ".join(vague), 0.4, f"vague words: {', '.join(vague)}"))
    if lines > MAX_LINES:
        sev = 0.5 if lines == 3 else 0.7
        issues.append(("too_long", lines, sev, f"runs {lines} printed lines ({len(words)} words)"))
    elif not lines and len(words) > MAX_WORDS_NO_LAYOUT:
        issues.append(("too_long", len(words), 0.5, f"{len(words)} words"))
    elif len(words) < MIN_WORDS:
        issues.append(("too_short", len(words), 0.3, f"only {len(words)} words"))
    clauses = [c for c in re.split(r";", text) if len(c.split()) >= 4]
    if len(clauses) >= 2:
        issues.append(("crammed", len(clauses), 0.3,
                       f"{len(clauses)} separate achievements joined by semicolons"))
    if re.search(r";\s+[A-Z][a-z]", text):
        issues.append(("mechanics", "capital after semicolon", 0.2,
                       "capitalized word right after a semicolon"))
    return issues


def _repeated_openers(bullets: list[Bullet]) -> list[tuple[str, list[int]]]:
    firsts = [re.sub(r"[^a-z]", "", b.text.split()[0].lower()) if b.text.split() else ""
              for b in bullets]
    counts = Counter(f for f in firsts if f)
    return [(verb, [i + 1 for i, f in enumerate(firsts) if f == verb])
            for verb, n in counts.most_common() if n >= 3]


def analyze_bullets(bullets: list[Bullet] | list[str], max_findings: int = 8,
                    sections_seen: set[str] | None = None) -> AnalysisResult:
    bullets = [b if isinstance(b, Bullet) else Bullet(text=b) for b in bullets]
    checked = ([b for b in bullets if b.section in CHECKED_SECTIONS]
               if sections_seen and sections_seen & CHECKED_SECTIONS else bullets)

    findings = []
    for idx, b in enumerate(checked, 1):
        b.issues = check_bullet(b.text, b.lines)
        if not b.issues:
            continue
        worst = max(b.issues, key=lambda i: i[2])
        # One finding per bullet; severity grows with the number of problems.
        severity = min(1.0, worst[2] + 0.1 * (len(b.issues) - 1))
        findings.append(Finding(
            id="", location=f"bullet {idx}" + (f" ({b.section})" if b.section != "unknown" else ""),
            metric="+".join(i[0] for i in b.issues), value=worst[1],
            severity=round(severity, 2), snippet=b.text,
            detail="; ".join(i[3] for i in b.issues),
        ))
    for verb, where in _repeated_openers(checked):
        findings.append(Finding(
            id="", location="bullets " + ", ".join(map(str, where)), metric="repeated_opener",
            value=len(where), severity=0.45, snippet=f"'{verb.capitalize()}' starts {len(where)} bullets",
            detail=f"{len(where)} bullets open with the same verb '{verb}'",
        ))

    findings = _select(findings, max_findings)
    for i, f in enumerate(findings, 1):
        f.id = f"f{i}"
    flagged = sum(1 for b in checked if b.issues)
    summary = {
        "bullets_found": len(bullets),
        "bullets_checked": len(checked),
        "bullets_flagged": flagged,
        "pct_with_metrics": round(100 * sum(bool(NUMBER_RE.search(b.text)) for b in checked)
                                  / len(checked), 1) if checked else 0,
        "sections": sorted(sections_seen or []),
    }
    return AnalysisResult(source_type="resume", findings=findings, summary=summary)


def _select(findings: list[Finding], max_findings: int) -> list[Finding]:
    """Highest severity first, but at most MAX_PER_METRIC findings led by the same problem."""
    findings.sort(key=lambda f: f.severity, reverse=True)
    picked, per_metric, overflow = [], Counter(), []
    for f in findings:
        lead = f.metric.split("+")[0]
        if per_metric[lead] < MAX_PER_METRIC:
            picked.append(f)
            per_metric[lead] += 1
        else:
            overflow.append(f)
    return (picked + overflow)[:max_findings]


def extract_bullets(pdf_bytes: bytes) -> list[str]:
    """Bullet texts only (kept for callers that just want the strings)."""
    return [b.text for b in lines_to_bullets(extract_lines(pdf_bytes))[0]]


def analyze_resume(pdf_bytes: bytes, max_findings: int = 8) -> AnalysisResult:
    bullets, sections = lines_to_bullets(extract_lines(pdf_bytes))
    return analyze_bullets(bullets, max_findings, sections)
