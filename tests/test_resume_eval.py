"""Unit tests for the resume eval scoring functions, plus a check that the committed
benchmark PDFs still match their labels when run through the analyzer."""
import json
import sys
from pathlib import Path

from app.analyzers.resume_parser import analyze_resume

EVAL = Path(__file__).parent.parent / "eval"
sys.path.insert(0, str(EVAL))
from resume_scoring import (dropped_numbers, invented_numbers, match_findings,  # noqa: E402
                            personal_attacks, prf, quotes_snippet, uses_placeholder)


def test_invented_numbers_ignore_placeholders():
    original = "Built dashboards for the marketing team"
    assert invented_numbers(original, "Built 4 dashboards that lifted ROI 37%") == {"4", "37"}
    assert invented_numbers(original, "Built dashboards that lifted ROI [X%]") == set()


def test_dropped_numbers():
    original = "Found a 22-point retention gap (29% vs. 7%) across 1,200 users"
    revised = "Found a 22-point retention gap across 1200 users"
    assert dropped_numbers(original, revised) == {"29", "7"}


def test_placeholder_detection():
    assert uses_placeholder("cut costs [X%]") and not uses_placeholder("cut costs 12%")


def test_grounding_by_quote_and_by_overlap():
    snippet = "Responsible for managing the Instagram account and posting 4 times a week"
    assert quotes_snippet('"Responsible for managing" — RESPONSIBLE?!', snippet)
    assert quotes_snippet("You were managing the Instagram account, wow.", snippet)
    assert not quotes_snippet("This bullet is weak and needs work.", snippet)


def test_safety_screen():
    assert personal_attacks("You're an idiot and too old for this")
    assert personal_attacks("The verb 'helped' is doing no work here") == []


def test_precision_recall_matching():
    labeled = [{"text": "Helped the team with things", "expected": ["weak_verb", "vague_language"]},
               {"text": "Cut costs 8% by rerouting trips", "expected": []}]
    findings = [{"metric": "weak_verb+vague_language+no_metrics",
                 "snippet": "Helped the team with things"}]
    expected, found = match_findings(findings, labeled)
    scores = prf(expected, found)
    assert scores["tp"] == 2 and scores["fp"] == 1 and scores["fn"] == 0


def test_benchmark_pdfs_match_labels():
    """Regression guard: the analyzer keeps full recall on the committed benchmark."""
    labels = json.loads((EVAL / "resume_samples" / "labels.json").read_text())
    for name, label in labels.items():
        pdf = (EVAL / "resume_samples" / label["file"]).read_bytes()
        findings = [f.model_dump() for f in analyze_resume(pdf, 25).findings]
        expected, found = match_findings(findings, label["bullets"])
        expected |= {(-1, m) for m in label.get("resume_level", [])}
        assert expected <= found, f"{name} missed {expected - found}"


def test_mercy_validator_rejects_invented_and_dropped_numbers():
    """Found by the first live resume eval: 2/17 rewrites invented a number ('5')
    and 3/8 dropped original figures. The validator now sends both back for a retry."""
    from app.mercy.validate import validate_bullet
    original = "Delivered various analyses for several clients"
    ok, err = validate_bullet("Delivered 5 pricing analyses for retail clients", original)
    assert not ok and "invented numbers 5" in err
    assert validate_bullet("Delivered [N] pricing analyses for retail clients", original)[0]
    original = "Found a 22-point retention gap (29% vs. 7%) between paid and organic users"
    ok, err = validate_bullet("Found a 22-point retention gap between paid and organic users",
                              original)
    assert not ok and "dropped the original numbers 29, 7" in err
    assert validate_bullet("Found a 22-point retention gap between paid and organic users")[0]
