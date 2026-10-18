# CareerPilot AI

A local-first job search and resume optimisation agent. You upload your master resume once; CareerPilot finds relevant
graduate and junior roles, explains how well you match each one, and drafts truthful tailored resumes and cover letters
for you to review. All AI runs on your own computer through [Ollama](https://ollama.com) — no OpenAI, Anthropic or other
paid AI API is used.

> **Status: Phase 1 (foundation) is complete.** The backend, database, local-AI connection checks, settings and the
> web interface run and are tested. Resume upload, job discovery, matching, tailoring, cover letters and application
> tracking are not built yet — see [Roadmap](#roadmap).

## The problem

Applying for jobs across several countries means searching many sites, reading every description, comparing it with
your experience, rewriting your resume, writing cover letters and keeping track of it all by hand. CareerPilot automates
the repetitive parts while keeping you in control: it never invents experience, and it never submits anything for you.

## What works today

- **Pre-flight check** — a dashboard that checks, in order, that the backend, database, Ollama and your chosen model
  are working, and lets you send a test prompt to the model. Each failure says exactly how to fix it.
- **Settings** — choose target countries, role levels (graduate, fresher, junior, entry-level, internship), job titles,
  work modes, keywords and a minimum match score. Saved in the local database.
- **Local LLM service** — one module (`backend/app/services/llm_service.py`) handles all model calls: availability
  checks, timeouts, JSON-schema structured output, Pydantic validation, one automatic retry on malformed output, and
  safe wrapping of untrusted text (job descriptions) to resist prompt injection. It never logs prompt contents.
- **Consistent, safe errors** — every API error has the same shape with a user-friendly message and hint; stack traces
  and submitted values are never sent to the browser.
- **Tests** — 41 backend tests and 15 frontend tests, none of which need a real model or internet access.

## Architecture

```
 Browser (React + TypeScript, Vite dev server :5173)
        │  /api/*  (proxied by Vite in development)
        ▼
 FastAPI backend (:8000, bound to 127.0.0.1)
   ├── api/            HTTP routes (health, settings)
   ├── services/       business logic (llm_service: the only code that talks to the model)
   ├── repositories/   database access
   ├── models/         SQLAlchemy tables      ──►  SQLite file in backend/data/  (migrated by Alembic)
   └── errors.py       user-safe error responses
        │
        ▼  HTTP, local only
 Ollama (:11434) running a model you chose, e.g. llama3.2:3b
```

More detail: [docs/architecture.md](docs/architecture.md). Privacy model: [docs/privacy.md](docs/privacy.md).

## Technology

| Area | Choice |
| --- | --- |
| Backend | Python 3.11+ (tested on 3.13), FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, httpx |
| Database | SQLite (PostgreSQL-ready through SQLAlchemy) |
| Local AI | Ollama HTTP API with JSON-schema structured output |
| Frontend | React 19, TypeScript, Vite, React Router, self-hosted Instrument Sans font |
| Quality | pytest, Ruff, Vitest, Testing Library, `tsc` type checking |

## Project structure

```
backend/
  app/
    main.py              FastAPI app factory and startup (runs migrations)
    config.py            settings from environment / backend/.env
    database.py          engine, sessions, migrations, DB health
    errors.py            error shape and handlers
    api/                 health.py, settings.py, deps.py
    models/              app_setting.py
    repositories/        settings_repository.py
    schemas/             settings.py (Pydantic request/response models)
    services/            llm_service.py
  alembic/               migrations
  tests/                 pytest suite (Ollama is faked)
  requirements.txt       runtime dependencies
  requirements-dev.txt   + pytest, ruff
  .env.example
frontend/
  src/
    pages/               DashboardPage, SettingsPage (+ tests)
    components/          StatusMark, TagInput, ChipToggleGroup, ErrorNotice
    services/api.ts      typed API client
    hooks/useApi.ts      loading / error / reload state
    layouts/AppLayout.tsx
    types/api.ts
docs/                    architecture.md, privacy.md, setup.md
```

## Prerequisites

- **Python 3.11 or newer** (3.12 recommended) — `python --version`
- **Node.js 20 or newer** — `node --version`
- **Ollama** — <https://ollama.com/download>
- Git and VS Code (optional but assumed below)

## Quick start

Full instructions, including Windows specifics and troubleshooting, are in [docs/setup.md](docs/setup.md).

### 1. Install Ollama and a model

Install Ollama from <https://ollama.com/download>, then in a terminal:

```bash
ollama pull llama3.2:3b        # ~2 GB; see "Choosing a model" below
ollama run llama3.2:3b "Say hello"   # confirms it works; Ctrl+D to exit if it opens a chat
```

### 2. Backend

macOS / Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env           # then set OLLAMA_MODEL=llama3.2:3b in .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Windows (PowerShell):

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env    # then set OLLAMA_MODEL=llama3.2:3b in .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The database is created and migrated automatically on first start (in `backend/data/`). API docs:
<http://127.0.0.1:8000/docs>.

### 3. Frontend (second terminal)

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. The pre-flight check should show five green ticks once Ollama is running and you
have clicked **Run test prompt**.

### Verify the Ollama connection from the command line

```bash
curl http://127.0.0.1:8000/api/health/ollama              # is Ollama up, is the model installed?
curl -X POST http://127.0.0.1:8000/api/health/ollama/test # sends a tiny prompt to the model
```

## Choosing a model

CareerPilot works with any chat model in Ollama. It needs reliable JSON output and reasonable instruction following.
Bigger models are more accurate but slower and need more memory.

| Your computer | Suggested model | Download size (approx.) |
| --- | --- | --- |
| 8 GB RAM, no GPU | `llama3.2:3b` | 2 GB |
| 16 GB RAM, or a GPU with 6–8 GB | `qwen2.5:7b` | 4.7 GB |
| 32 GB RAM, or a GPU with 12 GB+ | a 14B-class model such as `qwen2.5:14b` | 9 GB |

`llama3.2:3b` is the default suggestion because it runs on most laptops. If extraction quality is poor in later
phases, move up a size. Check <https://ollama.com/library> for current models and sizes. CareerPilot never downloads
a model by itself.

## Environment variables

Set in `backend/.env` (copy from `backend/.env.example`). All are optional except `OLLAMA_MODEL`, which AI features
need.

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` | Shown in health output |
| `DATA_DIR` | `./data` | Uploads, generated files and the SQLite database (git-ignored) |
| `DATABASE_URL` | *(empty → SQLite in `DATA_DIR`)* | SQLAlchemy URL, for PostgreSQL later |
| `AUTO_MIGRATE` | `true` | Run Alembic migrations on startup |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama listens |
| `OLLAMA_MODEL` | *(empty)* | Model name as shown by `ollama list` |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Per-request timeout for model calls |
| `MAX_UPLOAD_SIZE_MB` | `10` | Resume upload limit (used from Phase 2) |
| `FRONTEND_URL` | `http://localhost:5173` | Allowed browser origin (CORS) |

## Running tests and checks

```bash
# backend (with the virtual environment active)
cd backend
pytest                 # 41 tests; the real-Ollama test is skipped
ruff check .
ruff format --check .

# optional: run against your real local Ollama and model
RUN_OLLAMA_TESTS=1 pytest -m ollama          # PowerShell: $env:RUN_OLLAMA_TESTS=1; pytest -m ollama

# frontend
cd frontend
npm test               # 15 tests
npm run typecheck
npm run build
```

## Database

SQLite by default, at `backend/data/careerpilot.db`. Migrations are in `backend/alembic/versions` and run on startup.
To run them by hand: `cd backend && alembic upgrade head`. To add one after changing a model:
`alembic revision --autogenerate -m "describe change"`.

## Privacy and security

- AI inference runs only on your machine through Ollama. The app never calls a cloud AI API.
- The backend and the dev server bind to `127.0.0.1`, so they are not reachable from other computers by default.
- Private files (resumes, generated documents, the database) live in `backend/data/`, outside the frontend, and are
  excluded from git.
- Logs record operational metadata (model name, timings, error codes), never prompt or resume contents.
- Job descriptions will be treated as untrusted data: they are wrapped so instructions inside them are not followed.
- This is a **single-user local application with no login**. Do not expose it to the internet. Multi-user use would
  need authentication and per-user data isolation first.

Which parts contact the internet: today, nothing at runtime except `localhost` (Ollama). Installing dependencies uses
PyPI and npm. From Phase 3, job discovery will make requests to configured, permitted job sources only. See
[docs/privacy.md](docs/privacy.md).

## Known limitations

- Only the foundation exists; there is no resume upload or job search yet.
- Ollama settings come from `.env`; changing the model needs a backend restart.
- The first request after Ollama starts can be slow while the model loads into memory.
- Match scores (Phase 4) will show resume-to-job relevance, not the probability of being hired.
- No tool can guarantee passing every applicant tracking system (ATS); generated resumes must always be reviewed.

## Roadmap

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Foundation: FastAPI, SQLite + Alembic, Ollama checks, settings, React app, tests, docs | **Done** |
| 2 | Resume upload (PDF/DOCX), text extraction, structured profile, review and correction | Next |
| 3 | Job discovery from at least one real, permitted source; normalisation; de-duplication; search and filters | Planned |
| 4 | Job requirement analysis and deterministic, explainable match scoring | Planned |
| 5 | Tailored resume generation with claim validation, versioning, comparison, DOCX download | Planned |
| 6 | Cover-letter drafts with editing and DOCX download | Planned |
| 7 | Application tracker and dashboard statistics | Planned |
| 8 | Polish, accessibility, expanded tests, clean-install verification | Planned |
| 9 | Optional: scheduled discovery, notifications, local embeddings, Docker | Later |
