# CareerPilot AI

A local-first job search and resume optimisation agent. You upload your master resume once; CareerPilot finds relevant
graduate and junior roles, explains how well you match each one, and drafts truthful tailored resumes and cover letters
for you to review. All AI runs on your own computer through [Ollama](https://ollama.com) — no OpenAI, Anthropic or other
paid AI API is used.

> **Status: all ten phases are complete.** Resume reading with evidence checks, job discovery from six real
> sources, explainable match scores, claim-checked tailored resumes and cover letters, the application tracker,
> the dashboard, data export and deletion, the apply queue with its browser assistant, and an AI agent that plans
> its own steps with local tool calling all run and are tested.
> How each acceptance criterion was checked is in [docs/acceptance.md](docs/acceptance.md).

## The problem

Applying for jobs across several countries means searching many sites, reading every description, comparing it with
your experience, rewriting your resume, writing cover letters and keeping track of it all by hand. CareerPilot automates
the repetitive parts while keeping you in control: it never invents experience, and it never submits anything for you.

## Objectives

- Keep personal documents on your own computer: AI runs locally through Ollama, with no paid or cloud AI service.
- Use real vacancies from sources that allow it, never invented listings.
- Explain every match score with evidence from your resume and the listing, calculated by plain code.
- Tailor resumes and cover letters truthfully: reword and reorder, never add experience you don't have.
- Leave every decision to you: nothing is approved, sent or marked as applied without your say-so.
- Stay simple enough for someone learning Python and AI engineering to understand and change.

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
  - the same job found on two sites is shown once, with “also on …”, and one advert posted separately for many
    towns on the same site (common with recruiters) is shown once, with “same advert in N other locations”;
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
- **Apply queue** — press **Prepare applications** and leave it: CareerPilot picks your best-matching jobs (by score,
  level and limit you choose) and, in the background, adds each to your tracker and makes a tailored resume (or uses
  your **original resume**, if you prefer) and a cover letter, all waiting for your review. **Stop** at any time
  (the job in progress is undone) and **Continue** later. The queue then shows what needs review, what's ready to
  apply, and what you've sent. Details: [docs/apply_assistant.md](docs/apply_assistant.md).
- **Open and fill** (optional browser assistant) — opens the employer's application page in a separate browser window,
  fills in your details from your saved profile, attaches your approved resume and cover letter, outlines what's left
  for you, and stops. It never submits, never ticks boxes, and never answers right-to-work, visa, salary or
  equal-opportunities questions. You check the form, press Submit on the site, then confirm in CareerPilot. Works best
  on Greenhouse and Lever forms.
- **AI agent** — describe what you want ("find graduate Python roles I match well and prepare the best two"). It
  first shows **what it understood** (tasks, filters, how many, which job, which changes) and, before changing
  anything, waits for **Go ahead**; when it isn't clear which jobs you mean, it asks. Common requests run a fixed plan
  in code; anything else is planned step by step by your local model using eight CareerPilot tools. Only changes your
  request asks for can be made, named jobs are looked up rather than guessed, replies remember what you ruled out,
  and every answer is checked against what the steps returned. There is no tool to approve, apply, submit or delete.
  Needs a model with tool calling, such as `qwen2.5:7b`. Details: [docs/agent.md](docs/agent.md); measure it with
  the evaluation set in [docs/evals.md](docs/evals.md).
- **Settings** — choose target countries, role levels (graduate, fresher, junior, entry-level, internship), job titles,
  work modes, keywords, a minimum match score and the match score weights; turn job sources on or off, see whether
  their keys are set and how many requests were used today, and add the companies whose Greenhouse or Lever careers
  pages to search. Saved in the local database (API keys stay in `backend/.env`).
- **Your data** (in Settings) — see what's stored and how much space it takes, **download everything as JSON**
  (profile, settings, resume text, applications with notes and history, tailored resumes, cover letters, and the jobs
  you've acted on), and delete generated files, untouched job listings, applications, documents, or everything.
  Each deletion needs you to type DELETE, and the database is compacted afterwards so deleted text doesn't linger.
  Details: [docs/privacy.md](docs/privacy.md).
- **Local LLM service** — one module (`backend/app/services/llm_service.py`) handles all model calls: availability
  checks, timeouts, JSON-schema structured output, Pydantic validation, one automatic retry on malformed output, and
  safe wrapping of untrusted text (resumes, job descriptions) to resist prompt injection. It never logs prompt
  contents.
- **Consistent, safe errors** — every API error has the same shape with a user-friendly message and hint; stack traces
  and submitted values are never sent to the browser.
- **Local-only protections** — the API answers only to local addresses (blocking DNS-rebinding attacks), refuses
  changes sent from other websites, marks every response as not cacheable or embeddable, and only ever shows `http(s)`
  links from job sites.
- **Clear states everywhere** — every page has a loading state, an error with a retry, and an empty state; a banner
  appears if the backend stops; editors warn before you leave with unsaved changes; each page has its own tab title;
  and the menu collapses on phones.
- **Tests** — about 380 backend and 110 frontend tests, none of which need a real model or internet access, plus
  optional checks against your real Ollama and the real job sites. `bash scripts/check.sh` runs everything.

## Architecture

```
 Browser ── React + TypeScript (Vite dev server, 127.0.0.1:5173)
   pages: Dashboard · Resume profile · Jobs · Applications · Apply queue · AI agent · Tailored resumes ·
          Cover letters · Settings
        │  /api/*  (proxied by Vite in development)
        ▼
 FastAPI backend (127.0.0.1:8000)
   middleware.py   local-host and same-site checks, no-cache / no-embed headers
   api/            health · settings · resumes · profile · jobs · match · resume-versions
                   cover-letters · applications · dashboard · data
   services/
     reading       resume_parser (PDF/DOCX text) → resume_sections (rules) → profile_extractor (+ model)
     jobs          job_sources/* → job_normalizer → job_search_service (rate limits, de-duplication)
     matching      job_requirements (rules, optional model) → matching (deterministic score)
     writing       tailoring + claim_validator → resume_docx + ats_checker
                   cover_letter_service + letter_checker → resume_docx
     tracking      application_service · dashboard_service · data_service (export, delete)
     applying      prep_service (background runs) · apply_service + form_filler + browser_assistant
     agent         agent_service (tool-calling loop, limits, stop) · agent_tools (8 checked tools)
     llm_service   the only code that talks to the model: timeouts, JSON schema, validation
   models/ + alembic/  ──►  SQLite database          backend/data/careerpilot.db
                       ──►  uploaded resumes        backend/data/uploads/   (random names, owner-only)
                       ──►  generated DOCX files    backend/data/generated/
        │
        ├──► Ollama (localhost:11434) running the model you chose — no cloud AI
        ├──► Optional: the assistant's own Chromium window (Playwright), opened by "Open and fill"
        └──► Job sites over HTTPS (Adzuna, Reed, Greenhouse, Lever, Remotive, Arbeitnow),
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
    middleware.py        local-host / same-site checks and response headers
    api/                 health.py, settings.py, resumes.py, profiles.py, jobs.py, resume_versions.py,
                         cover_letters.py, applications.py (+ dashboard, apply), data.py, prep_runs.py, deps.py
    models/              app_setting.py, resume.py, candidate.py, job.py, match.py, resume_version.py,
                         cover_letter.py, application.py, prep_run.py
    repositories/        settings, resume, candidate and job data access
    schemas/             settings.py, resume.py, candidate.py, job.py, match.py, tailoring.py, cover_letter.py,
                         application.py, data.py, prep.py, apply.py (Pydantic models)
    services/            llm_service.py, resume_parser.py, resume_sections.py (rule-based reading),
                         profile_extractor.py, resume_service.py,
                         job_sources/ (one adapter per site), job_normalizer.py, job_search_service.py,
                         job_requirements.py, matching.py (scoring), match_service.py, preferences.py,
                         tailoring.py, claim_validator.py, resume_docx.py, ats_checker.py,
                         resume_version_service.py, letter_checker.py, cover_letter_service.py,
                         application_service.py, dashboard_service.py, data_service.py, prep_service.py,
                         apply_service.py, form_filler.py, browser_assistant.py
    utils/               security.py (upload checks, safe storage, safe links), text_processing.py, timeutil.py
  alembic/               migrations
  tests/                 pytest suite (Ollama is faked)
  requirements.txt       runtime dependencies
  requirements-dev.txt   + pytest, ruff
  requirements-apply.txt optional: Playwright for the browser assistant
  .env.example
frontend/
  src/
    pages/               DashboardPage, PreflightPage, ResumeProfilePage, JobsPage, JobDetailPage,
                         ResumeVersionPage, TailoredResumesPage, CoverLetterPage, CoverLettersPage,
                         ApplicationsPage, ApplicationPage, ApplyQueuePage, SettingsPage (+ tests)
    components/          FileDrop, ProfileEditor, SkillsEditor, JobCard, MatchPanel, ScoreBadge, TailorPanel,
                         ChangeCard, ResumePreview, AtsReportView, CoverLetterPanel, ApplicationPanel,
                         StatusBadge, DataPanel, Loading, ApplyPanel, FillReportView, SubmittedConfirm,
                         JobSourcesPanel, …
    services/api.ts      typed API client
    hooks/               useApi (loading / error / reload), useDocumentTitle, useUnsavedChanges, useElapsed
    layouts/AppLayout.tsx  menu, backend-offline banner, focus on page change
    types/api.ts
scripts/check.sh         runs every automated check
backend/evals/           agent evaluation: cases.yaml, a fictional fixture, the runner (python -m evals.run_evals)
docs/                    setup.md, architecture.md, privacy.md, job_sources.md, matching.md, tailoring.md,
                         cover_letters.md, applications.md, apply_assistant.md, agent.md, evals.md, acceptance.md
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

### 4. Optional: the browser assistant

For **Open and fill**, install Playwright and its browser once (about 150 MB), from `backend` with the virtual
environment active, then restart the backend:

```bash
pip install -r requirements-apply.txt
python -m playwright install chromium
```

Everything else works without it.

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

The **AI agent** also needs tool calling. `qwen2.5:7b` (recommended) and `llama3.1:8b` support it; `llama3.2:3b`
does too but plans less reliably. Everything else in CareerPilot works with any of the models above.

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
| `ALLOWED_HOSTS` | `["127.0.0.1","localhost","::1","testserver"]` | Host names the backend answers to; keep these local |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | *(empty)* | Free Adzuna API key; Adzuna is skipped without it |
| `REED_API_KEY` | *(empty)* | Free Reed API key (UK jobs); Reed is skipped without it |
| `JOB_HTTP_TIMEOUT_SECONDS` | `20` | How long to wait for a job source to answer |
| `BROWSER_HEADLESS` | `false` | Hide the browser assistant's window (testing only; you need to see the form to submit it) |

## Job sources

| Source | Key needed | Coverage |
| --- | --- | --- |
| Remotive | No | Remote jobs worldwide |
| Arbeitnow | No | Europe, mainly Germany, including remote |
| Greenhouse boards | No | Careers pages of companies you add in Settings |
| Lever boards | No | Careers pages of companies you add in Settings |
| Adzuna | Free (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`) | UK, India, Germany, France and more |
| Reed | Free (`REED_API_KEY`) | UK |

1. For Adzuna, register at <https://developer.adzuna.com/>; for Reed, at <https://www.reed.co.uk/developers/jobseeker>.
2. Paste the keys into `backend/.env` (never `.env.example`) and restart the backend.
3. In **Settings → Job sources**, turn sources on or off and add Greenhouse or Lever companies by name or careers-page
   link (for example `https://boards.greenhouse.io/acme` or just `acme`).

The app works without any keys: the four free sources need none. Rate limits, terms and what each source returns
are in [docs/job_sources.md](docs/job_sources.md).

## Running tests and checks

Everything at once, from the project folder (needs `backend/.venv` and `frontend/node_modules`):

```bash
bash scripts/check.sh
```

Or step by step:

```bash
# backend (with the virtual environment active)
cd backend
pytest                 # the real-Ollama and real-job-site checks are skipped; the browser-assistant
                       # tests run only when Playwright and its Chromium are installed
ruff check .
ruff format --check .

# frontend
cd frontend
npm test
npm run typecheck
npm run build
```

Optional checks against real services (from `backend`, with the virtual environment active):

```bash
RUN_OLLAMA_TESTS=1 pytest -m ollama            # your local Ollama and OLLAMA_MODEL
python -m evals.run_evals                      # the agent evaluation set against your model (docs/evals.md)
RUN_JOB_SOURCE_TESTS=1 pytest -m job_sources   # one small request to each job site (Adzuna/Reed if keys are set)
# PowerShell: $env:RUN_OLLAMA_TESTS=1; pytest -m ollama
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
- The API only answers requests addressed to `127.0.0.1` or `localhost`, so a website can't reach it through DNS
  rebinding, and it refuses changes (uploads, edits, deletes) sent from any other website.
- API responses are marked `no-store`, can't be framed or embedded by other sites, and links from job sites are shown
  only if they are plain `http(s)` links.
- **Settings → Your data** exports everything as JSON and deletes data by category or entirely; the SQLite file is
  compacted after deleting.
- Job-source API keys live only in `backend/.env`: never in the database, the browser, exports or the logs.
- Automated tests check that resume text, contact details and application notes never appear in the logs.
- The browser assistant uses its own browser profile (`backend/data/browser-profile`), so it can't see your everyday
  browser's logins or history. It sends your details only to the employer page you chose to open, and nothing is
  submitted until you press that site's Submit button.

Which parts contact the internet: only job discovery, and only when you click **Search now** or **Check if still
open**. It sends your target roles (and, for Adzuna, countries) to the sources you have turned on — never your
resume or profile. Everything else at runtime stays on `localhost`. Installing dependencies uses PyPI and npm. See
[docs/privacy.md](docs/privacy.md) and [docs/job_sources.md](docs/job_sources.md).

## Known limitations

- Tracker reminders (deadlines, follow-ups, interviews) show only inside the app; there are no notifications.
- The browser assistant matches form fields by their labels and works best on Greenhouse and Lever forms. Pages that
  need you to sign in or press an Apply button first can't be filled until you get to the form. Always check the form
  before submitting.
- Preparing applications runs on your computer with your local model: with a 7B model it takes a few minutes per
  job, and the computer, backend and Ollama need to stay on.
- The AI agent needs a model with tool calling. Small models can plan oddly (looking at more jobs than needed, or
  stopping early); the limits keep that cheap and every step is shown.
- Files in `backend/data` aren't encrypted by CareerPilot. Use your operating system's disk encryption (FileVault,
  BitLocker) to protect them at rest.
- The export doesn't include the uploaded resume files or generated DOCX files (they're in the data folder), and there
  is no import yet.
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
| 8 | Consistency, loading and error states, privacy protections, data export and deletion, more tests, docs, clean-install check | **Done** |
| 9 | Apply queue: background preparation with stop and continue, original or tailored resume, Open-and-fill browser assistant | **Done** |
| 10 | AI agent: the local model plans its own steps with tool calling, with checked tools, limits, stop and a visible step log | **Done** |

## Future improvements

- Scheduled job searches and preparation runs (for example every morning), with notifications for new matches and
  due follow-ups.
- Local embeddings (through Ollama) for meaning-based skill matching alongside the current name-based matching.
- Importing an export file, to move CareerPilot to another computer.
- Editing a tailored resume's wording inside the app.
- Docker Compose setup for the backend, frontend and Ollama.
- OCR for scanned PDFs, using a local OCR engine.
