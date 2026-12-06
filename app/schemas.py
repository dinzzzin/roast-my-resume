"""The JSON contract. Every module reads/writes these models.

Change this file only with both teammates agreeing — it is the interface
between the analyzers (deterministic), the LLM layer, and the API.
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourceType = Literal["code", "resume"]


class Finding(BaseModel):
    """One measurable problem found by an analyzer (no LLM involved)."""
    id: str = Field(..., examples=["f1"])
    location: str = Field(..., examples=["utils.py:42-88", "bullet 3"])
    metric: str = Field(..., examples=["nesting_depth", "weak_verb"])
    value: float | int | str
    threshold: Optional[float | int | str] = None
    severity: float = Field(..., ge=0, le=1, description="0 = cosmetic, 1 = crime scene")
    snippet: str = Field("", description="Original code/text the finding refers to")
    detail: str = ""


class AnalysisResult(BaseModel):
    source_type: SourceType
    findings: list[Finding]
    summary: dict = Field(default_factory=dict)


class AnalyzeCodeRequest(BaseModel):
    code: Optional[str] = Field(None, description="Pasted Python source")
    repo_url: Optional[str] = Field(None, examples=["https://github.com/owner/repo"])
    max_findings: int = Field(8, ge=1, le=25)

    @model_validator(mode="after")
    def one_source(self):
        if not (self.code or self.repo_url):
            raise ValueError("Provide either 'code' or 'repo_url'.")
        return self


# A realistic analysis, so "Try it out" on /docs works for /roast and /mercy without editing.
EXAMPLE_ANALYSIS = {
    "source_type": "code",
    "findings": [
        {"id": "f1", "location": "snippet.py:1-9 (process)", "metric": "nesting_depth", "value": 5,
         "threshold": 3, "severity": 0.97, "detail": "nested 5 levels deep",
         "snippet": ("def process(d, flag):\n    r = []\n    for x in d:\n        if x is not None:\n"
                     "            if flag:\n                for k in x['items']:\n                    if k > 0:\n"
                     "                        r.append(k)\n    return r")},
        {"id": "f2", "location": "snippet.py:1-9 (process)", "metric": "naming", "value": "d, r",
         "severity": 0.4, "detail": "unhelpful names: d, r", "snippet": ""},
    ],
    "summary": {},
}


class RoastRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{"analysis": EXAMPLE_ANALYSIS, "persona": "gordon_ramsay"}]})
    analysis: AnalysisResult
    persona: str = Field("gordon_ramsay", examples=["gordon_ramsay"])


class RoastLine(BaseModel):
    finding_id: str
    text: str


class RoastResponse(BaseModel):
    persona: str
    opener: str = ""
    roast: list[RoastLine]
    mode: Literal["live", "demo"]


class MercyRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"analysis": EXAMPLE_ANALYSIS}]})
    analysis: AnalysisResult
    finding_ids: Optional[list[str]] = Field(None, description="Subset to fix; default all")


class MercyItem(BaseModel):
    finding_id: str
    original: str
    revised: str
    explanation: str = ""
    valid: bool = Field(..., description="Code: passes ast.parse. Resume: passes bullet rules.")
    attempts: int = 1
    # Behavior-equivalence check (code only). None = not run or not testable.
    equivalent: Optional[bool] = Field(None, description="Same outputs/exceptions as the original")
    cases_checked: int = 0
    mismatches: list[dict] = Field(default_factory=list,
                                   description="Inputs where original and rewrite differ")
    equivalence_note: str = ""


class MercyResponse(BaseModel):
    items: list[MercyItem]
    mode: Literal["live", "demo"]


class Persona(BaseModel):
    id: str
    name: str
    description: str


PersonaId = Literal["gordon_ramsay", "faang_recruiter", "tired_senior_dev"]


class TryCodeRequest(BaseModel):
    """One-step request: analyze, roast and (optionally) fix in a single call."""
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "code": ("def process(d, flag):\n    r = []\n    for x in d:\n        if x is not None:\n"
                 "            if flag:\n                for k in x['items']:\n                    if k > 0:\n"
                 "                        r.append(k)\n    return r"),
        "persona": "gordon_ramsay", "include_mercy": True}]})
    code: Optional[str] = Field(None, description="Pasted Python source")
    repo_url: Optional[str] = Field(None, description="Or a public GitHub repo URL")
    persona: PersonaId = "gordon_ramsay"
    include_mercy: bool = Field(False, description="Also return validated rewrites (slower)")

    @model_validator(mode="after")
    def one_source(self):
        if not (self.code or self.repo_url):
            raise ValueError("Provide either 'code' or 'repo_url'.")
        return self


class TryResponse(BaseModel):
    analysis: AnalysisResult
    roast: Optional[RoastResponse] = None
    mercy: Optional[MercyResponse] = None
    note: str = ""

