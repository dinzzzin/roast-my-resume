"""FastAPI entry point. Routes only — logic lives in analyzers/, llm/, mercy/."""
import json

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from openai import APIError

from app.analyzers.code_metrics import analyze_code
from app.analyzers.resume_parser import analyze_resume
from app.llm.personas import PERSONAS
from app.llm.provider import is_demo_mode, model_name, provider_name
from app.llm.roast import generate_roast
from app.mercy.rewrite import generate_mercy
from app.schemas import (AnalysisResult, AnalyzeCodeRequest, MercyRequest, MercyResponse,
                         Persona, PersonaId, RoastRequest, RoastResponse, TryCodeRequest,
                         TryResponse)

app = FastAPI(
    title="Roast-My-Code & Resume API",
    description="Grounded AI roasts of Python code and resumes, plus validated 'mercy' fixes.\n\n"
                "**Quickest way to try it:** open `POST /try/resume`, click *Try it out*, choose a PDF "
                "and a persona, then *Execute*. `POST /try/code` does the same for Python code.\n\n"
                "The step-by-step endpoints (/analyze → /roast → /mercy) expose each stage separately.",
    version="1.0.0",
    openapi_tags=[
        {"name": "Start here", "description": "Upload or paste once and get the findings, roast and fixes."},
        {"name": "Step by step", "description": "Each stage on its own: analyze, then roast or mercy."},
        {"name": "Info", "description": "Server status and available personas."}],
)


@app.exception_handler(APIError)
async def llm_provider_error(request: Request, exc: APIError):
    """Turn LLM provider failures (bad key, retired model, rate limit) into readable 502s."""
    return JSONResponse(status_code=502, content={
        "detail": f"LLM provider error ({type(exc).__name__}): {exc.message}",
        "hint": "Check /health and the API key / LLM_MODEL in .env, or set DEMO_MODE=true."})


@app.exception_handler(json.JSONDecodeError)
async def llm_bad_json(request: Request, exc: json.JSONDecodeError):
    return JSONResponse(status_code=502, content={
        "detail": "The LLM returned malformed JSON. Try the request again."})


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["Info"])
def health():
    demo = is_demo_mode()
    return {"status": "ok", "mode": "demo" if demo else "live",
            "provider": None if demo else provider_name(),
            "model": None if demo else model_name()}


@app.get("/personas", response_model=list[Persona], tags=["Info"])
def personas():
    return [Persona(id=k, name=v["name"], description=v["description"])
            for k, v in PERSONAS.items()]


@app.post("/analyze/code", response_model=AnalysisResult, tags=["Step by step"])
def analyze_code_endpoint(req: AnalyzeCodeRequest):
    return _analyze_code(req.code, req.repo_url, req.max_findings)


def _analyze_code(code, repo_url, max_findings=8):
    try:
        return analyze_code(code=code, repo_url=repo_url, max_findings=max_findings)
    except SyntaxError as e:
        raise HTTPException(422, f"Could not parse Python: {e.msg} (line {e.lineno})")
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # network / GitHub errors
        raise HTTPException(502, f"Could not fetch repository: {e}")


@app.post("/analyze/resume", response_model=AnalysisResult, tags=["Step by step"])
async def analyze_resume_endpoint(file: UploadFile = File(..., description="Resume PDF"),
                                  max_findings: int = Query(8, ge=1, le=25)):
    return await _analyze_resume(file, max_findings)


async def _analyze_resume(file: UploadFile, max_findings=8):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(415, "Please upload a PDF.")
    try:
        return analyze_resume(await file.read(), max_findings=max_findings)
    except Exception as e:
        raise HTTPException(422, f"Could not read PDF: {e}")


@app.post("/roast", response_model=RoastResponse, tags=["Step by step"])
def roast(req: RoastRequest):
    if req.persona not in PERSONAS:
        raise HTTPException(404, f"Unknown persona. Options: {list(PERSONAS)}")
    if not req.analysis.findings:
        raise HTTPException(422, "Nothing to roast — the analyzer found no problems. Impressive.")
    return generate_roast(req.analysis, req.persona)


@app.post("/mercy", response_model=MercyResponse, tags=["Step by step"])
def mercy(req: MercyRequest):
    return generate_mercy(req.analysis, req.finding_ids)


def _one_step(analysis: AnalysisResult, persona: str, include_mercy: bool) -> TryResponse:
    if not analysis.findings:
        return TryResponse(analysis=analysis, note="No problems found, so there is nothing to roast. Impressive.")
    return TryResponse(analysis=analysis, roast=generate_roast(analysis, persona),
                       mercy=generate_mercy(analysis) if include_mercy else None)


@app.post("/try/resume", response_model=TryResponse, tags=["Start here"],
          summary="Roast a resume PDF in one step")
async def try_resume(file: UploadFile = File(..., description="Resume PDF"),
                     persona: PersonaId = Form("faang_recruiter"),
                     include_mercy: bool = Form(False, description="Also return rewrites (slower)")):
    """Upload a PDF and pick a persona: returns the findings, the roast and, optionally, the fixes."""
    return _one_step(await _analyze_resume(file), persona, include_mercy)


@app.post("/try/code", response_model=TryResponse, tags=["Start here"],
          summary="Roast Python code in one step")
def try_code(req: TryCodeRequest):
    """Paste Python code (or a public GitHub repo URL) and pick a persona."""
    return _one_step(_analyze_code(req.code, req.repo_url), req.persona, req.include_mercy)
