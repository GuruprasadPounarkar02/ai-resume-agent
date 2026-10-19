# CareerPilot AI

A local-first job search and resume optimisation agent. You upload your master resume once; CareerPilot finds relevant
graduate and junior roles, explains how well you match each one, and drafts truthful tailored resumes and cover letters
for you to review. All AI runs on your own computer through [Ollama](https://ollama.com) — no OpenAI, Anthropic or other
paid AI API is used.

> **Status: Phases 1–7 are complete.** The foundation (backend, database, local-AI checks, settings, web interface),
> resume management (upload, text extraction, AI profile extraction with evidence checks, review and correction),
> job discovery (six real job sources, normalisation, de-duplication, filters, freshness checks), explainable job
> matching, truthful tailored resumes (claim-checked rewording, versioning, comparison, ATS check, DOCX) and
> claim-checked cover letters (drafting, editing, approval, DOCX), the application tracker and the dashboard run and
> are tested. Polish and optional extras come next — see [Roadmap](#roadmap).

## The problem

Applying for jobs across several countries means searching many sites, reading every description, comparing it with
your experience, rewriting your resume, writing cover letters and keeping track of it all by hand. CareerPilot automates
the repetitive parts while keeping you in control: it never invents experience, and it never submits anything for you.

## What works today

- **Dashboard** — the home page: jobs found, new this week and shortlisted; applications tracked, applied,
  interviews and offers; applications by stage; deadlines, follow-ups and interviews coming up in the next two
  weeks; and recent activity. Every number is counted from your local database. Details:
  [docs/applications.md](docs/applications.md).
- **Pre-flight check** — checks, in order, that the backend, database, Ollama and your chosen model are working,
  and lets you send a test prompt to the model. Each failure says exactly how to fix it.
- **Resume profile** — upload a PDF or Word (.docx) resume. CareerPilot checks the file's real contents (not just its
  name), extracts the text on your computer, then:
  - reads everything it can with plain rules, so it works even when Ollama is off or the model misses things:
    contact details, name and location, the summary paragraph, skills written as `Label: a, b, c`,
    "Technologies:" lines, degree names, certifications, and whole experience/project/education entries from
    common layouts (a line with a date range, then a title, then bullet points);
  - asks your local model to read the Education, Experience and Projects sections **one at a time** (small models
    are far more reliable with one short section than with a whole resume), then combines its answer with the
    rules: entries the model missed are added, empty fields are filled, and bullet points are always copied
    word for word from your resume;
  - **checks every item against your resume text.** Each skill, employer, institution, project and certification shows
    the line and section it was found in. Anything not found — and any highlight containing numbers that aren't in
    your resume — is flagged so you can keep or remove it;
  - shows the result as an editable draft. Nothing is used until you save it, and a saved profile is never overwritten
    automatically.

  Every upload is kept as a separate version; the original file is stored once and never modified. Scanned PDFs,
  password-protected files, damaged files, legacy `.doc` files and duplicates are rejected with a clear reason.
- **Jobs** — one **Search now** button asks six real job sources for listings that fit your preferences:
  Adzuna and Reed (free API keys), company careers pages on Greenhouse and Lever (you pick the companies),
  Remotive and Arbeitnow (no key). Each source is separate, so one failing never stops the others, and the search
  summary shows what each source returned or why it was skipped. CareerPilot respects every source's usage limits
  and reuses recent results instead of asking again too soon. Listings are cleaned up with plain rules — no AI:
  - titles that don't match your target roles are dropped, and senior/lead/manager roles can be left out;
  - each job gets a level (internship, graduate, junior, …) with the reason shown, a country and a work mode only
    when the listing states them, and any sentences about visas or sponsorship **quoted** rather than guessed;
  - the same job found on two sites is shown once, with “also on …”;
  - each job shows when it was posted, first found and last seen, and Greenhouse, Lever and Reed jobs can be
    checked to see whether they are still open. Jobs that disappear from a company's careers page are marked closed.

  Filter by your countries, level, work mode, source and posting date; shortlist or dismiss jobs (with undo); open a
  job to read the full description; and **Apply** on the original site. CareerPilot never applies for you. Details:
  [docs/job_sources.md](docs/job_sources.md).
- **Job matching** — every job gets a **match score from 0 to 100**, calculated by plain code (no AI) from facts it
  shows you: which of the listing's skills your resume shows (with the resume line and the listing sentence),
  which are only partly shown (a related skill, or one you confirmed yourself), and which have no evidence in your
  profile. That last group is never treated as proof you lack them. The score is skills 40% + experience and projects 30% +
  role and level 20% + location and work mode 10%; you can change the weights in Settings, and every job shows how
  its points add up. Degree level, years of experience, right to work, clearance and language requirements are
  listed separately as checks (met / partly met / not met / unknown / check yourself) and are never folded into
  the number. Each match ends with reasons and suggested next steps. Requirements are read with rules; **Read
  requirements with AI** lets your local model find more, and anything it suggests that isn't in the listing (or
  comes from text trying to instruct the model) is discarded. Sort jobs by best match and hide scores below your
  minimum. The score measures overlap with the listing, not your chance of being hired. Details:
  [docs/matching.md](docs/matching.md).
- **Tailored resumes** — on any job, **Create tailored resume** builds a version of your resume for that job:
  skills the job asks for move to the front, the most relevant projects and bullet points move up, sections are
  reordered for the role, and your local model rewords relevant bullets and drafts a short summary. Every
  suggestion is checked against your resume: anything that adds a number, a skill the entry doesn't show, a
  leadership claim, a new name or a higher degree is **blocked** and your original wording is kept. Unconfirmed
  skills are left out. Each change shows the original and proposed wording, why, the job requirement and your
  evidence, and you switch changes on or off one by one. Preview the tailored and master resumes side by side,
  read the ATS check (keyword coverage, headings, contact details, dates, bullets, repetition, and whether the DOCX
  reads back cleanly), then **Approve** and download a plain, single-column DOCX. Every version is kept; your master
  resume is never changed. Details: [docs/tailoring.md](docs/tailoring.md).
- **Cover letters** — on any job, **Draft cover letter** has your local model write a letter from your resume
  evidence (or your approved tailored resume) and what the listing says about the role. Every sentence is checked:
  any that claims a skill, number, leadership role, name or degree your resume doesn't show is taken out and listed,
  so you can add it back in your own words if it's true. Without the model, **Start from a template** builds a plain
  letter from the same facts with `[placeholders]` for you to fill in. Edit the letter in the app; the checks re-run
  when you save, and the page shows which required skills the letter mentions. **Approve** (blocked while
  placeholders remain, and needing your confirmation for any unmatched sentence) creates a plain DOCX; **Copy text**
  is there for application forms. CareerPilot never sends anything. Details:
  [docs/cover_letters.md](docs/cover_letters.md).
- **Application tracker** — **Track this job** on any job, or add one you found elsewhere. Move it through
  Discovered, Shortlisted, Resume generated, Ready to review, Applied, Assessment, Interview, Offer, Rejected or
  Withdrawn. Marking it as applied (or later) needs your explicit confirmation and the date you applied: CareerPilot
  never assumes you've applied. Record the deadline, follow-up date, interview time and notes; link the tailored
  resume and cover letter you sent; and see every change in its history. One application per job (copies of the
  same listing count as one). Filter by stage, search, sort, or show only what needs attention. Details:
  [docs/applications.md](docs/applications.md).
- **Settings** — choose target countries, role levels (graduate, fresher, junior, entry-level, internship), job titles,
  work modes, keywords, a minimum match score and the match score weights; turn job sources on or off, see whether their keys are set and how
  many requests were used today, and add the companies whose Greenhouse or Lever careers pages to search. Saved in
  the local database (API keys stay in `backend/.env`).
- **Local LLM service** — one module (`backend/app/services/llm_service.py`) handles all model calls: availability
  checks, timeouts, JSON-schema structured output, Pydantic validation, one automatic retry on malformed output, and
  safe wrapping of untrusted text (resumes, job descriptions) to resist prompt injection. It never logs prompt
  contents.
- **Consistent, safe errors** — every API error has the same shape with a user-friendly message and hint; stack traces
  and submitted values are never sent to the browser.
- **Tests** — 224 backend tests and 55 frontend tests, none of which need a real model or internet access. Job
  sources are tested against recorded-shape fixture responses.

## Architecture

```
 Browser (React + TypeScript, Vite dev server :5173)
        │  /api/*  (proxied by Vite in development)
        ▼
 FastAPI backend (:8000, bound to 127.0.0.1)
   ├── api/            HTTP routes (health, settings, resumes, profile, jobs)
   ├── services/       business logic (llm_service is the only code that talks to the model;
   │                   resume_parser reads PDF/DOCX; profile_extractor builds and checks the profile;
   │                   job_sources/ talks to job sites; job_normalizer cleans listings;
   │                   job_search_service plans, rate-limits, stores and de-duplicates)
   ├── repositories/   database access
   ├── models/         SQLAlchemy tables      ──►  SQLite file in backend/data/  (migrated by Alembic)
   │                                         ──►  original uploads in backend/data/uploads/
   └── errors.py       user-safe error responses
        │
        ├──► Ollama (:11434, local only) running a model you chose, e.g. llama3.2:3b
        └──► Job source APIs over HTTPS (Adzuna, Reed, Greenhouse, Lever, Remotive, Arbeitnow)
             only when you click "Search now" or "Check if still open"
```

More detail: [docs/architecture.md](docs/architecture.md). Privacy model: [docs/privacy.md](docs/privacy.md).

## Technology

| Area | Choice |
| --- | --- |
| Backend | Python 3.11+ (tested on 3.13), FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, httpx |
| Documents | PyMuPDF (PDF text), python-docx (Word text, including tables, headers and text boxes) |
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
    api/                 health.py, settings.py, resumes.py, profiles.py, jobs.py, resume_versions.py,
                         cover_letters.py, applications.py (+ dashboard), deps.py
    models/              app_setting.py, resume.py, candidate.py, job.py, match.py, resume_version.py,
                         cover_letter.py, application.py
    repositories/        settings, resume, candidate and job data access
    schemas/             settings.py, resume.py, candidate.py, job.py, match.py, tailoring.py, cover_letter.py,
                         application.py (Pydantic models)
    services/            llm_service.py, resume_parser.py, resume_sections.py (rule-based reading),
                         profile_extractor.py, resume_service.py,
                         job_sources/ (one adapter per site), job_normalizer.py, job_search_service.py,
                         job_requirements.py, matching.py (scoring), match_service.py, preferences.py,
                         tailoring.py, claim_validator.py, resume_docx.py, ats_checker.py,
                         resume_version_service.py, letter_checker.py, cover_letter_service.py,
                         application_service.py, dashboard_service.py
    utils/               security.py (upload checks, safe storage), text_processing.py, timeutil.py
  alembic/               migrations
  tests/                 pytest suite (Ollama is faked)
  requirements.txt       runtime dependencies
  requirements-dev.txt   + pytest, ruff
  .env.example
frontend/
  src/
    pages/               DashboardPage, PreflightPage, ResumeProfilePage, JobsPage, JobDetailPage,
                         ResumeVersionPage, TailoredResumesPage, CoverLetterPage, CoverLettersPage,
                         ApplicationsPage, ApplicationPage, SettingsPage (+ tests)
    components/          FileDrop, ProfileEditor, SkillsEditor, JobCard, MatchPanel, ScoreBadge, TailorPanel,
                         ChangeCard, ResumePreview, AtsReportView, CoverLetterPanel, ApplicationPanel,
                         StatusBadge, JobSourcesPanel, …
    services/api.ts      typed API client
    hooks/useApi.ts      loading / error / reload state
    layouts/AppLayout.tsx
    types/api.ts
docs/                    architecture.md, privacy.md, setup.md, job_sources.md, matching.md, tailoring.md,
                         cover_letters.md, applications.md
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

Open <http://127.0.0.1:5173> and choose **Pre-flight check** in the menu. It should show five green ticks once Ollama is running and you
have clicked **Run test prompt**. Then open **Resume profile** and upload your resume. Reading it with a 7B model
on a laptop usually takes one to three minutes.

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

`llama3.2:3b` is the default suggestion because it runs on most laptops. Resume extraction produces a large
structured answer, so small models are faster but miss more details. CareerPilot reads each section separately and
fills gaps with layout rules, so even a small model gives a complete draft for most resumes; a larger model mainly
helps with unusual layouts. Coding models (for example `qwen2.5-coder`) produce clean JSON but are weaker at
reading prose than general models of the same size. Every extracted item is checked against your resume either
way. Check <https://ollama.com/library> for current models and sizes. CareerPilot never downloads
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
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Timeout for short model calls (e.g. the test prompt) |
| `OLLAMA_EXTRACTION_TIMEOUT_SECONDS` | `600` | Timeout for reading a resume, which generates much more output |
| `OLLAMA_NUM_CTX` | `8192` | Context window requested from Ollama; must fit the resume and the answer |
| `MAX_UPLOAD_SIZE_MB` | `10` | Resume upload limit |
| `MAX_RESUME_CHARS_FOR_LLM` | `16000` | Longest resume text sent to the model (the full text is still stored) |
| `FRONTEND_URL` | `http://localhost:5173` | Allowed browser origin (CORS) |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | *(empty)* | Free Adzuna API key; Adzuna is skipped without it |
| `REED_API_KEY` | *(empty)* | Free Reed API key (UK jobs); Reed is skipped without it |
| `JOB_HTTP_TIMEOUT_SECONDS` | `20` | How long to wait for a job source to answer |

## Running tests and checks

```bash
# backend (with the virtual environment active)
cd backend
pytest                 # 224 tests; the real-Ollama test is skipped
ruff check .
ruff format --check .

# optional: run against your real local Ollama and model
RUN_OLLAMA_TESTS=1 pytest -m ollama          # PowerShell: $env:RUN_OLLAMA_TESTS=1; pytest -m ollama

# frontend
cd frontend
npm test               # 55 tests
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
- Uploaded resumes are stored under random file names with owner-only permissions, are never served as static files
  (only through `GET /api/resumes/{id}/file`), and are deleted from disk when you delete them in the app.
- Resume text and job descriptions are treated as untrusted data: they are wrapped so instructions inside them are
  not followed, and model output is validated before use.
- This is a **single-user local application with no login**. Do not expose it to the internet. Multi-user use would
  need authentication and per-user data isolation first.

- Job-source API keys live only in `backend/.env`: never in the database, the browser or the logs.

Which parts contact the internet: only job discovery, and only when you click **Search now** or **Check if still
open**. It sends your target roles (and, for Adzuna, countries) to the sources you have turned on — never your
resume or profile. Everything else at runtime stays on `localhost`. Installing dependencies uses PyPI and npm. See
[docs/privacy.md](docs/privacy.md) and [docs/job_sources.md](docs/job_sources.md).

## Known limitations

- Tracker reminders (deadlines, follow-ups, interviews) show only inside the app; there are no notifications.
- Cover letters are checked word by word, not for meaning, and employer details come only from the listing. Read
  every letter before approving it. See [docs/cover_letters.md](docs/cover_letters.md).
- Tailored resumes are checked word by word, not for meaning: always read the changes you accept. Proposed wording
  can't be edited inside the app yet; edit the downloaded DOCX instead.
- Match scores compare skills by name and depend on what a listing states; extracts and short listings give little
  to compare (each score shows its confidence). See the limitations in [docs/matching.md](docs/matching.md).
- Job coverage depends on the sources: without Adzuna and Reed keys, UK and India coverage comes mainly from the
  company boards you add. LinkedIn, Indeed and Glassdoor are not used because they don't allow it.
- Adzuna and Reed search results include only a description extract; open the listing (or, for Reed, use
  **Check if still open**) for the full text.
- Level, country and work mode come from what each listing states. Many listings don't state them, and the rules
  can misread unusual titles; the reason for each level is shown so you can judge.
- Scanned (image-only) PDFs need OCR first; CareerPilot doesn't do OCR.
- Extraction quality depends on the model you run. Always review the draft: the evidence checks catch invented
  skills, employers and numbers, but not every wording mistake.
- Reading a resume is done in one request; if you close the tab while it runs, start it again.
- Ollama settings come from `.env`; changing the model needs a backend restart.
- The first request after Ollama starts can be slow while the model loads into memory.
- Match scores show resume-to-job relevance, not the probability of being hired.
- No tool can guarantee passing every applicant tracking system (ATS); generated resumes must always be reviewed.

## Roadmap

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Foundation: FastAPI, SQLite + Alembic, Ollama checks, settings, React app, tests, docs | **Done** |
| 2 | Resume upload (PDF/DOCX), text extraction, structured profile with evidence checks, review and correction | **Done** |
| 3 | Job discovery from six real, permitted sources; normalisation; de-duplication; search, filters, freshness | **Done** |
| 4 | Job requirement analysis and deterministic, explainable match scoring | **Done** |
| 5 | Tailored resume generation with claim validation, versioning, comparison, DOCX download | **Done** |
| 6 | Cover-letter drafts with claim checks, editing, approval and DOCX download | **Done** |
| 7 | Application tracker and dashboard statistics | **Done** |
| 8 | Polish, accessibility, expanded tests, clean-install verification | Next |
| 9 | Optional: scheduled discovery, notifications, local embeddings, Docker | Later |
