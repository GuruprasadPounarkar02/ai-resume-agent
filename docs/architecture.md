# Architecture

CareerPilot is a single-user application that runs entirely on your computer: a React frontend, a FastAPI backend with
a SQLite database, and a language model served by Ollama.

## Request flow

```
Browser ──/api──► Vite dev server ──proxy──► FastAPI (127.0.0.1:8000) ──► SQLite (backend/data)
                                                     │
                                                     └──► Ollama (localhost:11434)
```

In development Vite proxies `/api/*`, so the browser only ever talks to one origin. CORS is still configured for
`FRONTEND_URL` in case the frontend is served separately.

## Backend layers

| Layer | Responsibility | Rule of thumb |
| --- | --- | --- |
| `api/` | HTTP routes, request/response models, dependency wiring | Thin: validate, call a service or repository, return a schema |
| `services/` | Business logic and integrations | No FastAPI imports except for errors |
| `repositories/` | Database reads and writes | The only layer that builds queries |
| `models/` | SQLAlchemy tables | One file per entity; registered in `models/__init__.py` for Alembic |
| `schemas/` | Pydantic models | Shared by API and services; validate AI output too |

`main.create_app(settings, llm_service)` builds the app. Tests call it with a temporary data directory and a fake Ollama
transport, so every test gets an isolated database and no network access.

## The LLM service

`services/llm_service.py` is the only code that talks to the model. It:

- checks Ollama (`/api/version`) and installed models (`/api/tags`), matching `name` to `name:latest`;
- sends non-streaming `/api/chat` requests with `temperature=0` for repeatable output;
- for structured tasks, passes the Pydantic model's JSON schema as Ollama's `format`, parses the reply (tolerating a
  code fence), validates it, and asks the model once to correct invalid output before failing cleanly;
- maps every failure to a specific error (`ollama_unavailable`, `model_not_configured`, `model_not_found`,
  `llm_timeout`, `llm_bad_response`) with a hint the UI shows as-is;
- prepends a rule that text inside tags such as `<job_description>` is data, and provides `untrusted_block()` to wrap
  such text so a closing tag inside it cannot break out;
- logs model name, timing and error codes only, never prompt or reply text.

Scores and eligibility decisions (Phase 4 onward) are computed by deterministic Python, not by the model. The model is
used for extraction and wording, and its output is always validated.

## Errors

All errors returned by the API look like:

```json
{"error": {"code": "ollama_unavailable", "message": "Could not connect to Ollama at …", "hint": "Start Ollama …"}}
```

Validation errors add `details` with field names and messages, but not the submitted values. Unexpected exceptions are
logged server-side and returned as a generic `internal_error`.

## Database

SQLAlchemy 2 with Alembic migrations (`backend/alembic/versions`). Migrations run on startup when `AUTO_MIGRATE=true`.
SQLite foreign keys are enabled per connection. Switching to PostgreSQL means setting `DATABASE_URL` and installing a
driver; migrations use batch mode on SQLite so they remain portable.

Current tables:

| Table | Purpose |
| --- | --- |
| `app_settings` | Key/value store for user-editable settings (job preferences) |

The fuller schema (candidate profile, resumes, jobs, matches, resume versions, cover letters, applications) is added
phase by phase alongside the features that use it.

## Frontend

React + TypeScript with React Router. `services/api.ts` is a typed client that turns the backend error shape (and
network failures) into an `ApiError` with a message and hint. `hooks/useApi.ts` provides loading, error and reload
state. Pages never use mock data; tests mock `fetch` instead.
