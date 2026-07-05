# Factual Hygiene

A local web app that checks a piece of writing for careless factual mistakes before you publish it. Paste a draft; the app:

1. **Extracts claims** and separates checkable facts from opinions and vague statements.
2. **Rewrites** each checkable claim as a clear, atomic factual claim.
3. **Searches the web** for evidence (OpenRouter's web search plugin).
4. **Assigns a verdict** per claim — `supported / contradicted / disputed / unclear / not_checkable` — with confidence, reasoning, evidence quotes, and source links.
5. **Highlights** the exact span of your original text that triggered each check, color-coded by verdict; click a span for the full detail.

Uncertainty is made visible — `disputed` and `unclear` are first-class outcomes, never forced into true/false.

## Setup

Requires Python 3.11+ and an OpenRouter API key.

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
export OPENROUTER_API_KEY=sk-or-v1-...
```

The default model is `anthropic/claude-sonnet-5`. To use another model available
through OpenRouter, set its model ID before starting the app:

```sh
export OPENROUTER_MODEL=anthropic/claude-sonnet-latest
```

## Run

```sh
.venv/bin/uvicorn app.main:app --port 8741
```

Open http://localhost:8741, paste text, click **Check facts**.

**Cost note:** one run makes 1 extraction call plus up to 12 verification calls.
Each verification asks OpenRouter's web plugin for up to 5 results. OpenRouter
bills the selected model and web-search usage; verified claims are cached on disk
(`.cache/verdicts/`, 7-day TTL), so re-checking an edited draft only sends claims
that changed.

## Tests

```sh
.venv/bin/python -m pytest tests/ -q
```

The suite runs without an API key (OpenRouter calls are mocked). Two live smoke tests, once your key is set:

```sh
# Stage A: extraction + span anchoring against the sample text
.venv/bin/python -m app.extraction

# Stage B: verify a single known-false claim (Eiffel Tower "1899")
.venv/bin/python -m app.verification
```

Expected: extraction finds ~4 factual claims (Eiffel Tower date, Berlin Wall, Einstein's Nobel, the Twain quote), classifies the skyscraper line as opinion and the "many experts" line as vague, and anchors spans mostly `exact`. Verification returns `contradicted` for the 1899 claim with a suggested correction (1889) and real source URLs.

## How it works

```
Browser (EventSource)
  │ POST /api/analyze {text}          → {job_id}
  │ GET  /api/analyze/{id}/events     → SSE: claims → verdict* → done
  ▼
FastAPI (app/main.py)
  ├─ Stage A  app/extraction.py   one JSON-output call → claims
  ├─ Anchor   app/anchoring.py    exact → normalized → fuzzy span matching
  └─ Stage B  app/verification.py one call per claim, OpenRouter web plugin,
              4 concurrent, disk-cached (app/cache.py)
```

- `app/models.py` — all Pydantic schemas (LLM-facing structured outputs + API wire format)
- `app/prompts.py` — the two system prompts and claim caps
- `app/pipeline.py` — job orchestration, SSE event replay for reconnects
- `static/` — single-page vanilla-JS frontend, no build step

## Limits & knobs

| Knob | Where | Default |
|---|---|---|
| Max claims extracted | `app/prompts.py` `MAX_CLAIMS_EXTRACT` | 20 |
| Max claims verified per run | `app/prompts.py` `MAX_CLAIMS_VERIFY` | 12 |
| Web results per claim | `app/verification.py` `WEB_SEARCH_MAX_RESULTS` | 5 |
| Concurrent verifications | `app/pipeline.py` `VERIFY_CONCURRENCY` | 4 |
| Cache TTL | `app/cache.py` `TTL_SECONDS` | 7 days |
| Input size | `app/models.py` `AnalyzeRequest` | 50,000 chars |

This is a factual *hygiene* tool — it catches careless mistakes (wrong dates, confused names, misattributions, unsupported statements). It does not replace expert review or deep research.
