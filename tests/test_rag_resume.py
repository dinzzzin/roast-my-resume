"""Resume knowledge-base tests, mirroring tests/test_rag.py (same hashing embedder,
so no model download). Each analyzer metric should pull its own guideline."""
import json
from pathlib import Path

import pytest

faiss = pytest.importorskip("faiss")

from app.analyzers.resume_parser import check_bullet  # noqa: E402
from app.rag import retriever  # noqa: E402
from app.rag.build_index import build_all, load_chunks  # noqa: E402
from tests.test_rag import hash_embed  # noqa: E402

KB = Path(__file__).parent.parent / "data" / "kb"
RESUME_METRICS = {"weak_verb", "no_metrics", "vague_language", "too_long", "too_short",
                  "crammed", "mechanics", "repeated_opener"}


@pytest.fixture(scope="module")
def resume_index(tmp_path_factory):
    out = tmp_path_factory.mktemp("index")
    counts = build_all(KB, out, embed=hash_embed)
    loaded = (faiss.read_index(str(out / "resume.faiss")),
              json.loads((out / "resume.json").read_text()))
    return counts, loaded


def test_resume_kb_is_indexed(resume_index):
    counts, (index, chunks) = resume_index
    assert counts["resume"] == len(load_chunks(KB / "resume")) >= 10
    assert index.ntotal == len(chunks)


def test_every_resume_metric_has_a_guideline():
    covered = set()
    for chunk in load_chunks(KB / "resume"):
        covered |= {m.strip() for m in chunk["applies_to"].split(",")}
    assert RESUME_METRICS <= covered


def test_files_stay_short():
    for path in (KB / "resume").glob("*.md"):
        assert len(path.read_text().split()) <= 250, path.name


@pytest.mark.parametrize("bullet,expected", [
    ("Responsible for managing the weekly sales reports for the team", "weak-openers.md"),
    ("Analyzed retention for 3 cohorts of users; presented results to the leadership team",
     "one-achievement-per-bullet.md"),
])
def test_search_finds_guideline_for_real_findings(resume_index, monkeypatch, bullet, expected):
    """Query exactly the way roast.py does: 'metric: detail' for the analyzer's finding."""
    monkeypatch.setattr(retriever, "MIN_SCORE", 0.05)
    _, loaded = resume_index
    issues = check_bullet(bullet, lines=2)
    metric = "+".join(i[0] for i in issues)
    detail = "; ".join(i[3] for i in issues)
    results = retriever.search([f"{metric}: {detail}"], "resume", top_k=3,
                               embed=hash_embed, loaded=loaded)
    assert expected in [r["source"] for r in results]
