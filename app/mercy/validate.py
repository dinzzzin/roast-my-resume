"""Validators for Mercy rewrites. Their pass rate is a reported eval metric."""
import ast
import re

from app.analyzers.resume_parser import check_bullet
from app.mercy.claims import describe, new_claims

NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
PLACEHOLDER_RE = re.compile(r"\[[^\]]*\]")


def validate_code(source: str) -> tuple[bool, str]:
    try:
        ast.parse(source)
        return True, ""
    except SyntaxError as e:
        return False, f"SyntaxError line {e.lineno}: {e.msg}"


def _numbers(text: str) -> set[str]:
    """Numbers outside [X%]-style placeholders, commas dropped."""
    return {n.replace(",", "").rstrip(".") for n in NUMBER_RE.findall(PLACEHOLDER_RE.sub(" ", text))}


def validate_bullet(text: str, original: str = "") -> tuple[bool, str]:
    """Bullet rules, plus (when the original is given) the truthfulness rules: a rewrite
    may not add a figure the original never had, drop one it did have, or add a
    leadership, scope, or outcome claim the original does not make."""
    problems = [i[3] for i in check_bullet(text)
                if i[0] in {"weak_verb", "too_long", "too_short"}]
    if original:
        invented = sorted(_numbers(text) - _numbers(original))
        dropped = sorted(_numbers(original) - _numbers(text))
        if invented:
            problems.append(f"invented numbers {', '.join(invented)} that are not in the "
                            "original; use a placeholder like [X%] instead")
        if dropped:
            problems.append(f"dropped the original numbers {', '.join(dropped)}; keep them")
        claims = new_claims(original, text)
        if claims:
            problems.append(describe(claims))
    return (not problems), "; ".join(problems)
