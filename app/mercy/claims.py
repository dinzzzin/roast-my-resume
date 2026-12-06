"""Claim check for resume rewrites (standard library only, shared by the Mercy
validator and eval/run_resume_eval.py).

A rewrite may sharpen wording, but it may not claim more than the original did.
Three kinds of new claim are detected, in text outside [placeholders]:
- leadership: "Led", "Managed", "Owned"... when the original claimed no leadership
- scope: "nationwide", "global", "company-wide", "cross-functional"...
- outcome: a result the original never mentions, either named ("revenue", "engagement")
  or implied by a result verb aimed at a placeholder ("boosting open rates by [X%]");
  a neutral placeholder like [result] is fine, since the person fills in the real result

This is a lexicon check, so it catches the common cases (the ones seen in the eval),
not every possible overstatement.
"""
import re

PLACEHOLDER_RE = re.compile(r"\[[^\]]*\]")

LEADERSHIP = {
    "led", "lead", "leading", "directed", "directing", "managed", "managing", "owned",
    "owning", "spearheaded", "headed", "supervised", "supervising", "oversaw", "overseeing",
    "oversee", "mentored", "championed", "orchestrated", "drove", "chaired", "presided",
}
# "led to a 10% drop" / "leading to" are cause-and-effect, not leadership.
NOT_LEADERSHIP_RE = re.compile(r"\b(?:led|leading|lead|leads) to\b")
# A result verb whose object is a placeholder: "boosting engagement by [X%]".
RESULT_RE = re.compile(
    r"\b(?:boost|improv|increas|reduc|cut|cutting|rais|lift|grow|grew|driv|drove|sav|"
    r"accelerat|decreas|lower|doubl|tripl|expand|maximiz|minimiz|enhanc|shorten|speed)"
    r"[a-z]*\b[^.;\[]{0,60}\[[^\]]*\]", re.IGNORECASE)
RESULT_VERB_RE = re.compile(
    r"\b(?:boost|improv|increas|reduc|cut|rais|lift|grow|grew|driv|drove|sav|accelerat|"
    r"decreas|lower|doubl|tripl|expand|maximiz|minimiz|enhanc|shorten|speed)[a-z]*\b",
    re.IGNORECASE)
# Words in the original that already establish a leadership claim.
LEADERSHIP_EVIDENCE = LEADERSHIP | {
    "manager", "management", "leader", "leadership", "head", "director", "supervisor",
    "president", "captain", "founder", "co-founder", "owner", "mentor", "coordinated",
    "team lead", "managed", "chair",
}
SCOPE = {
    "nationwide", "national", "global", "globally", "worldwide", "international",
    "company-wide", "companywide", "organization-wide", "org-wide", "enterprise",
    "enterprise-wide", "cross-functional", "multinational", "end-to-end", "firm-wide",
    "department-wide", "region-wide", "multi-million", "large-scale",
}
OUTCOMES = {
    "revenue", "profit", "profits", "profitability", "sales", "roi", "growth", "margin",
    "margins", "savings", "retention", "engagement", "conversion", "conversions",
    "churn", "acquisition", "satisfaction", "nps", "efficiency", "productivity",
    "adoption", "market share", "cost", "costs", "spend", "spending", "budget", "accuracy",
    "open rate", "open rates", "wait time", "wait times",
}


def _words(text: str) -> str:
    """Lowercased text outside placeholders, as space-joined words (hyphens kept)."""
    clean = NOT_LEADERSHIP_RE.sub(" ", PLACEHOLDER_RE.sub(" ", text).lower())
    return " " + " ".join(re.findall(r"[a-z0-9][a-z0-9\-]*", clean)) + " "


def _present(terms: set[str], text: str) -> set[str]:
    return {t for t in terms if f" {t} " in text}


def new_claims(original: str, revised: str) -> dict[str, list[str]]:
    """Claims in the rewrite that the original did not make, by kind."""
    o, r = _words(original), _words(revised)
    found = {}
    if not _present(LEADERSHIP_EVIDENCE, o):
        leadership = sorted(_present(LEADERSHIP, r))
        if leadership:
            found["leadership"] = leadership
    scope = sorted(_present(SCOPE, r) - _present(SCOPE, o))
    if scope:
        found["scope"] = scope
    # Outcome words: new only if the original has no word with the same stem
    # ("adoption" is fine when the original says "adopted").
    stems = {w[:5] for w in o.split()}
    outcomes = sorted(w for w in _present(OUTCOMES, r) if w.split()[0][:5] not in stems)
    # Results aimed at a placeholder, when the original states no result of its own.
    if not RESULT_VERB_RE.search(original):
        outcomes += [m.group(0) for m in RESULT_RE.finditer(revised)]
    if outcomes:
        found["outcome"] = outcomes
    return found


def describe(claims: dict[str, list[str]]) -> str:
    parts = [f"{kind} ({', '.join(words)})" for kind, words in claims.items()]
    return ("added claims the original does not make: " + "; ".join(parts)
            + ". Keep only what the original says; put any result the person should "
            "fill in inside a placeholder like [result]")
