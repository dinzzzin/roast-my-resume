# Roast-My-Code & Resume Assistant

Code and resume reviews are useful but boring, so most people skip them. This app makes
them fun: submit a Python file, a GitHub repo, or a PDF resume, pick a reviewer persona
(Gordon Ramsay, a Cynical FAANG Recruiter, or a Tired Senior Dev), and get roasted.
Then click **Have Mercy** to get clean, validated fixes.

The roast is not generic. **Before any LLM call, a deterministic analyzer measures the
submission**: nesting depth, cyclomatic complexity and naming for code; weak verbs,
missing metrics and vague language for resume bullets. The persona may only joke about
problems that were actually measured, and quotes the real code or text when it does.

## What we added on top of an off-the-shelf LLM

| Technique | What it does |
|---|---|
| Deterministic grounding | Python `ast` and `pdfplumber` measure problems first; the LLM only roasts and fixes those findings |
| RAG | 26 short guideline files (PEP 8, refactoring patterns, resume best practices) embedded with `all-MiniLM-L6-v2` into FAISS; each finding retrieves its own guidelines |
| Structured output | Every LLM call returns JSON validated against Pydantic schemas (`app/schemas.py`) |
| Validate-and-retry loop | Code rewrites must parse (`ast.parse`) **and behave the same** as the original; resume rewrites must not invent or drop numbers. Failures are fed back to the model with the exact problem |
| LLM-generated tests | The model writes test inputs for each function; original and rewrite run side by side in a time- and memory-limited subprocess |
| Personas | Three system prompts with example lines and safety rules (roast the work, never the person) |

```mermaid
flowchart LR
    A["Python code, GitHub repo,<br/>or PDF resume"] --> B["Analyzer<br/>(no LLM)"]
    B --> C["Findings<br/>(JSON)"]
    C --> D["RAG: retrieve<br/>guidelines per finding"]
    D --> E["/roast<br/>persona LLM"]
    D --> F["/mercy<br/>rewrite LLM"]
    F --> G{"Validate"}
    G -- "fails: feed back<br/>the exact problem" --> F
    G -- passes --> H["Before / after<br/>rewrites"]
```

## Quick start (Docker)

Requires [Docker Desktop](https://www.docker.com/products/docker-desktop/). From the repo folder:

```bash
docker build -t roast-api .
docker run --rm -p 8000:8000 roast-api
```

Open **http://localhost:8000/docs** to try every endpoint in the browser (click an
endpoint, then **Try it out**). http://localhost:8000 redirects there too.

The first build takes a few minutes: it installs CPU-only PyTorch, downloads the
embedding model and builds the FAISS index into the image. The running container never
needs the network for retrieval.

### Live mode (recommended): add a free Groq API key

Without a key the server runs in **demo mode**: the analyzers run for real, but
`/roast` and `/mercy` return canned text. For real roasts:

1. Create a free account at [console.groq.com](https://console.groq.com), open
   **API Keys**, and create a key.
2. Copy the example settings file and paste the key after `GROQ_API_KEY=`:
   ```bash
   cp .env.example .env
   ```
3. Start the container with the settings file:
   ```bash
   docker run --rm -p 8000:8000 --env-file .env roast-api
   ```

`GET /health` shows which mode is active:
`{"status":"ok","mode":"live","provider":"groq","model":"openai/gpt-oss-120b"}`.

Never commit `.env`; it is listed in `.gitignore`. Gemini, OpenRouter and OpenAI keys
also work: set `LLM_PROVIDER` in `.env`.

## Try it

**Easiest way, in the browser:** open http://localhost:8000/docs, expand
**`POST /try/resume`** under *Start here*, click **Try it out**, choose a PDF resume (or
`eval/resume_samples/01_weak_verbs.pdf` from this repo), pick a persona from the dropdown,
and click **Execute**. One response returns the findings, the roast and, if you set
`include_mercy` to true, the validated rewrites. **`POST /try/code`** does the same for
pasted Python code; its example body works as is.

**Step by step:** the flow is **analyze → roast → mercy**, and the analysis output is the
input to the other two.

**In the browser:** in `/docs`, run `POST /analyze/code` with
`{"code": "<paste a Python function>"}`, copy the response, then paste it into
`POST /roast` as `{"analysis": <response>, "persona": "gordon_ramsay"}` and into
`POST /mercy` as `{"analysis": <response>}`.

**From a terminal** (run from the repo folder; uses the bundled samples):

```bash
# Code: analyze, then roast as Gordon Ramsay
python3 -c "import json;print(json.dumps({'code':open('data/samples/bad_code.py').read()}))" \
  | curl -s -X POST localhost:8000/analyze/code -H "Content-Type: application/json" -d @- \
  > analysis.json

python3 -c "import json;print(json.dumps({'analysis':json.load(open('analysis.json')),'persona':'gordon_ramsay'}))" \
  | curl -s -X POST localhost:8000/roast -H "Content-Type: application/json" -d @- \
  | python3 -m json.tool

# Have Mercy: validated rewrites
python3 -c "import json;print(json.dumps({'analysis':json.load(open('analysis.json'))}))" \
  | curl -s -X POST localhost:8000/mercy -H "Content-Type: application/json" -d @- \
  | python3 -m json.tool

# Resume: analyze a sample PDF, then roast as the FAANG recruiter
curl -s -X POST localhost:8000/analyze/resume \
  -F "file=@eval/resume_samples/01_weak_verbs.pdf" > resume_analysis.json

python3 -c "import json;print(json.dumps({'analysis':json.load(open('resume_analysis.json')),'persona':'faang_recruiter'}))" \
  | curl -s -X POST localhost:8000/roast -H "Content-Type: application/json" -d @- \
  | python3 -m json.tool
```

Example roast of `data/samples/bad_code.py` (live mode):

> **Gordon Ramsay:** "SEVEN levels of nesting in `process`! This code stacks like a
> seven-tier cake, starting with `if k > 0 and k < 100 or k == -1`, a nightmare to chew!"

## Endpoints

| Method | Path | Purpose | LLM? |
|---|---|---|---|
| GET | `/health` | Status, mode (live/demo), provider and model | No |
| GET | `/personas` | The three reviewer personas | No |
| POST | `/try/resume` | **One step:** upload a PDF and pick a persona; returns findings, roast and optional rewrites | Yes |
| POST | `/try/code` | **One step:** paste Python (or a repo URL) and pick a persona; same response | Yes |
| POST | `/analyze/code` | Metrics and findings for pasted Python (`code`) or a public GitHub repo (`repo_url`) | No |
| POST | `/analyze/resume` | Upload a PDF; bullet-level findings by resume section | No |
| POST | `/roast` | An analysis plus a persona; one grounded roast line per finding | Yes |
| POST | `/mercy` | An analysis (optionally `finding_ids`); validated before/after rewrites | Yes |

Provider failures (bad key, retired model, rate limit) return a readable `502` with a
hint instead of a bare `500`.

## Results

All results below use `openai/gpt-oss-120b` on Groq. Raw outputs (Markdown, CSV and JSON)
are in [`eval/results/`](eval/results/).

### Code track: 15-sample benchmark ([`eval/code_samples/`](eval/code_samples/))

13 deliberately bad functions, each labeled with its problem, plus 2 clean controls.
Final run: [`code_eval_20261127_1610.md`](eval/results/code_eval_20261127_1610.md).

| Metric | Result |
|---|---|
| Analyzer caught the labeled problem | 13/13 |
| False alarms on clean code | 0/2 |
| Rewrites that parse | 13/13 |
| Rewrites that behave the same as the original (of testable) | 11/11 |
| Rewrites rescued by the retry loop | 4 |
| Targeted problems resolved after rewrite | 14/15 (93%) |
| Average nesting / complexity / length, worst function | 3.7 → 1.9 / 9.2 → 5.8 / 17.8 → 15.0 |
| Median mercy latency | 8.4 s |

Three samples are deliberate traps for the equivalence check: a mutable default argument
(a correct fix *should* change behavior, and is flagged as a shared-state change), a
function that depends on a module import, and a class method (both correctly reported as
not testable). Earlier runs in `eval/results/` document blind spots in the check that
these traps exposed and that were then fixed.

### Resume track: 10-sample benchmark ([`eval/resume_samples/`](eval/resume_samples/))

8 synthetic resumes with labeled problems (weak verbs, missing metrics, vague language,
two-column layout, no bullet symbols, and more) plus 2 clean controls. No real resumes are
committed.

| Metric | Result |
|---|---|
| Analyzer precision / recall vs. human labels | 26/27 (96%) / 26/26 (100%) |
| False alarms on clean resumes | 0/2 |
| Roast lines that quote the real bullet | 100% |
| Roast lines flagged as personal attacks | 0 |
| Mercy never invents numbers: before → after the numbers fix | 15/17 (88%) → 17/17 (100%) |
| Mercy keeps all original numbers: before → after the numbers fix | 5/8 (62%) → 8/8 (100%) |
| Mercy adds no new claims (roles, scope, outcomes): before → after the claims check | 3/17 (18%) → 17/17 (100%) |
| Median roast latency (last two full runs) | 3.5 s and 10.4 s |

Before/after runs: [`resume_eval_20261129_1416.md`](eval/results/resume_eval_20261129_1416.md)
and [`resume_eval_20261129_1441.md`](eval/results/resume_eval_20261129_1441.md); the claims
baseline comes from rescoring those runs with the new check (`*_rescored.md`). Latest full
run: [`resume_eval_20261205_2016.md`](eval/results/resume_eval_20261205_2016.md).

### Rerun the evaluations

Start the server in live mode, then in a second terminal:

```bash
python3 eval/run_code_eval.py --delay 10      # about 10-15 min
python3 eval/run_resume_eval.py --delay 10    # about 5-10 min
python3 eval/run_code_eval.py --only 01,07    # a subset
```

The scripts use only the Python standard library and write new files to `eval/results/`.
`--delay` spaces out samples to stay under Groq's free-tier rate limit.

## Tests

The test suite runs in demo mode, with no API key and no network:

```bash
docker run --rm -v "$PWD":/work -w /work roast-api \
  sh -c "pip install -q pytest reportlab && python -m pytest -q"
```

Or locally with Python 3.12: `pip install -r requirements-dev.txt && pytest`.

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `groq` | `groq`, `gemini`, `openrouter` or `openai` |
| `GROQ_API_KEY` (or the provider's key) | none | No key means demo mode |
| `LLM_MODEL` | provider default | Overrides the model, e.g. `openai/gpt-oss-20b` |
| `DEMO_MODE` | `false` | `true` forces canned responses |
| `EQUIVALENCE_CHECK` | `true` | Run original and rewritten code on test inputs. Executes submitted code in a limited subprocess |

## Project structure

```
app/
  main.py               FastAPI routes and error handling
  schemas.py            Pydantic models: the JSON contract between all modules
  analyzers/            code_metrics.py (ast), resume_parser.py (pdfplumber)
  llm/                  provider.py (multi-provider, demo mode, JSON recovery),
                        personas.py, roast.py
  rag/                  build_index.py (runs during docker build), retriever.py
  mercy/                rewrite.py (validate-and-retry loop), validate.py,
                        equivalence.py + _runner.py (behavior check)
data/
  kb/code/, kb/resume/  RAG knowledge bases (one guideline per file)
  samples/              quick-start inputs
eval/
  code_samples/         15-file code benchmark
  resume_samples/       10 synthetic resume PDFs + labels.json
  run_code_eval.py, run_resume_eval.py
  results/              every evaluation run (md, csv, json)
tests/                  pytest suite (demo mode, no key needed)
```

## Limitations

- **Real resumes are messier than the benchmark.** Testing on a real resume found two
  parser bugs the synthetic set missed (a dateless job header merged into a bullet, and a
  wrapped line starting with a quote splitting a bullet). Both are fixed and covered by
  tests, but other layouts may still break the parser.
- **The claims check is rule-based.** It catches added leadership verbs, scope words and
  outcomes, but not every overstatement. Review rewrites before using them.
- **The equivalence check executes submitted code** in a time- and memory-limited
  subprocess. That prevents accidents, not a determined attacker. Disable it with
  `EQUIVALENCE_CHECK=false`.
- **Results vary between runs** because LLM output is nondeterministic; numbers above are
  single runs.
- **Code analysis is Python-only**, and duplicated code is not measured directly.
- **Humor is not scored automatically.** The evals measure grounding and safety, not
  whether a roast is funny; that needs human ratings.

## Course context

Group project for a Generative AI course at Columbia SPS (Applied Analytics), Fall 2026.
