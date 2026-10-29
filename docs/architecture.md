# Architecture

CareerPilot is a single-user application that runs entirely on your computer: a React frontend, a FastAPI backend with
a SQLite database, and a language model served by Ollama.

## Request flow

```
Browser ──/api──► Vite dev server ──proxy──► FastAPI (127.0.0.1:8000) ──► SQLite (backend/data)
                                                     │
                                                     ├──► Ollama (localhost:11434)
                                                     └──► job source APIs (HTTPS, on demand)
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

`middleware.py` runs before every route: it refuses requests for non-local host names and changes sent from other
websites, and adds no-cache / no-embed headers to API responses (see [privacy.md](privacy.md)).

`main.create_app(settings, llm_service, job_transport)` builds the app. Tests call it with a temporary data directory,
a fake Ollama transport and a fake job-site transport, so every test gets an isolated database and no network access.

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
| `resumes` | One row per upload: display name, random stored file name, type, size, SHA-256 (duplicate check), extracted text, parse status, the extraction result and which resume is the master |
| `candidate_profiles` | The single reviewed profile (`draft` or `confirmed`), stored as a validated JSON document, linked to the resume it came from |
| `jobs` | One row per listing per source (`source` + `source_job_id` unique): normalised fields, plain-text description, quoted visa mentions, links, posted / first seen / last seen / last checked dates, status, `dedup_key`, `duplicate_of_id`, and the user's state (new, shortlisted, dismissed) |
| `job_search_runs` | One row per source per search: status, message, queries, counts |
| `job_source_requests` | Every request made to a source, used for rate limits (minimum interval per query, daily cap per source) |
| `job_matches` | The latest match result per job (score, components, skill evidence, checks, reasons) and a fingerprint of its inputs, so stale scores are recomputed automatically |
| `resume_versions` | One row per tailored resume: target job, version number, profile snapshot, proposed changes with accept/reject decisions and checker results, omissions, status (draft / approved), generated DOCX reference |
| `applications` | One row per job you're pursuing: the job (unique, may be empty for jobs found elsewhere), copied title / company / location / link, a key that stops manual duplicates, status (checked against the ten stages), applied / deadline / follow-up dates, interview time, notes, linked tailored resume and cover letter |
| `application_events` | The history of each application: created, status moves (from → to), and date / note / link changes |
| `prep_runs`, `prep_items` | Background preparation runs: the settings used and each job's progress (Phase 9) |
| `agent_runs`, `agent_steps` | AI agent requests: the goal, status, answer, the request it replies to, what was understood (`intent`) and whether to ask before changes, and every step (notes, tool calls with arguments, results and links, CareerPilot checks) (Phase 10) |
| `cover_letters` | One row per cover letter: target job, optional tailored resume it was based on, version number, greeting / body / closing / signature, the generated body (to show whether you edited it), sentences taken out and why, the evidence it is checked against (resume text, listing text, skills, allowed names, education level), status (draft / approved), generated DOCX reference |

`jobs.requirements` holds what the listing asks for (read with rules, optionally with the local model), with a
hash of the description it was read from.

## Resume pipeline (Phase 2)

```
upload ──► size limit ──► content sniffing (%PDF / DOCX zip with word/document.xml; .doc rejected;
                          extension must match contents) ──► SHA-256 duplicate check
       ──► text extraction (PyMuPDF / python-docx incl. header, tables, text boxes)
       ──► "no selectable text" check (scanned PDFs are rejected with an OCR message)
       ──► file written once to data/uploads/<random>.pdf|docx (0600), row in `resumes`

read   ──► split_sections  headings → Header / Summary / Education / Experience / Projects / Skills / …
       ──► basic_extract   rules only (resume_sections.py): contact details, name and location from the header,
                           summary paragraph (unwrapped, de-hyphenated), "Label: a, b, c" skills, technologies
                           lines, certifications, curated skill keywords
       ──► per section     the model reads Education, Experience and Projects one at a time (section text only,
                           wrapped bullets rejoined, wrapped as untrusted data, small JSON schema, Pydantic
                           validation, one retry). Stops early if Ollama is unreachable or times out.
                           Resumes without recognisable headings fall back to one whole-resume call.
       ──► reconcile       model entries are kept and completed from layout rules (entries starting with a
                           date-range line): missed entries added, empty fields filled, bullets taken verbatim
                           from the resume. Spoken languages and achievements not present in the text are dropped.
       ──► merge           model's name/location kept only if they appear in the text
       ──► annotate        every skill / employer / institution / project / certification looked up in the text;
                           records verified, evidence line, section (Experience > Projects > Skills > …) and
                           warnings; highlights with numbers absent from the resume are flagged
       ──► stored on the resume; becomes the profile draft if this is the master resume and the profile
           isn't confirmed yet
```

If the model step fails (Ollama off, timeout, malformed output), the rule-based part is still saved and the resume
is marked `partial` with the reason.

When the user saves the profile, `annotate` runs again against the source resume, so evidence shown in the UI is
always computed by the server. Skills the user adds or explicitly keeps are marked `user_confirmed` and are never
presented as coming from the resume.

## Job discovery (Phase 3)

```
Search now ──► plan        per source, from your preferences: roles × countries (Adzuna), roles (Reed, UK only),
                           your company boards (Greenhouse, Lever), newest listings (Remotive, Arbeitnow)
           ──► rate limit  skip a query asked within the source's interval (results are already stored);
                           never exceed the daily cap; failed requests don't count as fresh
           ──► fetch       all queries in parallel (6 workers), each with its own HTTP client; errors are
                           caught per query and reported, never raised
           ──► normalise   job_normalizer.py: HTML → text, title clean-up, level + reason, country,
                           work mode, remote region, salary text, quoted visa sentences, dedup key
           ──► filter      title must match your roles/keywords; senior roles left out if asked
           ──► store       upsert by (source, source_job_id); a new job whose dedup key matches another
                           source's job becomes its duplicate; full descriptions are never replaced by
                           search-result extracts
           ──► group       listings from one source with the same company, title and description (one
                           advert posted for several towns) are grouped under the first; copies you've
                           acted on stay separate
           ──► close       jobs missing from a complete company-board listing are marked closed
           ──► summary     one job_search_runs row per source
```

Adapters (`services/job_sources/*.py`) contain only HTTP and field mapping and never touch the database. See
[job_sources.md](job_sources.md) for each source's API, terms and limits.

## Matching (Phase 4)

```
job description ──► job_requirements.extract_rules   sections + sentences → skills (required / preferred /
                                                      mentioned, with the quoted sentence), years, degree level,
                                                      certifications, right to work, location, languages
               ──► (optional) extract_with_ai + merge_ai   model suggestions kept only if found in a sentence of
                                                      the listing that isn't an instruction; adds, never removes
profile + resume ─► matching.Candidate               skill evidence (section, line), implied and related skills,
                                                      months of experience, highest degree
both ───────────► matching.compute_match             component scores 0-100 × configurable weights, eligibility
                                                      checks kept separate, reasons, actions, confidence
               ──► match_service                      cached in job_matches by input fingerprint; refreshed on
                                                      list/detail requests and after each search
```

No model output is ever used as a score. See [matching.md](matching.md).

## Tailored resumes (Phase 5)

```
profile snapshot + job match ──► tailoring.plan_changes
    relevance (job skills × weights)  → skills / projects / bullets / sections order changes (no model)
    local model, entry by entry       → bullet rewrites, summary draft (job text never sent)
    claim_validator                   → block new numbers, skills, names, leadership claims, degrees
                                 ──► resume_versions row (snapshot + changes + omissions)
review: accept/reject ──► tailoring.assemble(snapshot, accepted changes) ──► ResumeDocument
                       ──► resume_docx.render_docx ──► read back with resume_parser ──► ats_checker
approve ──► DOCX written to data/generated (0600) ──► download
```

The master resume, its file and the profile are never written by this flow. See [tailoring.md](tailoring.md).

## Cover letters (Phase 6)

```
profile (or approved tailored resume) + job match ──► gather_evidence
    relevant bullets, first point of each role, resume lines proving required skills, facts, studies
listing ──► role, employer, "About us" sentences, responsibilities, skills (wrapped as untrusted data)
local model ──► greeting + paragraphs (LLMCoverLetter schema)
letter_checker.check_sentence ──► failing sentences taken out (stored with reasons)
                              ──► cover_letters row (text + the evidence used for checking)
edit (PATCH) ──► check_letter re-run on every read ──► issues: placeholder / unsupported / style
approve ──► blocked by placeholders; unsupported needs confirmation ──► render_letter_docx ──► data/generated (0600)
```

The template path (`use_ai: false`) builds the same letter structure from evidence with no model involved. See
[cover_letters.md](cover_letters.md).

## Application tracker and dashboard (Phase 7)

```
POST /api/applications ──► duplicate check (job group / company+title+location)
                       ──► submitted stage? requires confirm_applied
                       ──► applications row + "created" event
PATCH ──► only the sent fields change ──► status / details events
GET /api/applications ──► filter, search, sort in the service; flags (follow-up due, deadline soon / passed)
GET /api/dashboard    ──► counts from jobs, applications and their events; upcoming dates; merged activity
                          (application events, search runs, tailored resumes, cover letters)
```

Jobs carry an `application` reference (id and stage) in list and detail responses; the job's own `user_state` is
never changed by the tracker. No AI is involved in this part. See [applications.md](applications.md).

## Your data (Phase 8)

`data_service.py` counts what's stored, builds the JSON export, and deletes by scope (`generated_files`,
`untracked_jobs`, `applications`, `documents`, `everything`) in an order that respects foreign keys, then runs
`VACUUM` on SQLite. Routes: `GET /api/data/summary`, `GET /api/data/export`, `POST /api/data/delete`.

## Apply queue and browser assistant (Phase 9)

```
POST /api/prep-runs ──► select_jobs (score ≥ min, level, not dismissed / closed / duplicate / tracked)
                    ──► prep_runs + prep_items rows ──► PrepRunner thread (one at a time)
   per item: application_service.create → resume_version_service.create_version (tailored)
             → cover_letter_service.create_letter → status Resume generated
   StoppableLLM raises PrepStopped before the next model call after Stop → the item is undone, left pending
   startup: running runs → stopped (continuable)
POST /api/applications/{id}/fill ──► apply_service: readiness check, profile facts, approved files to a temp folder
   ──► BrowserAssistant (one Playwright worker thread, own Chromium profile)
       goto page → collect fields in every frame (read-only JS) → form_filler.plan_fill (plain rules)
       → fill text / attach files only → outline what's left → report; never clicks or submits
```

`applications` gained `resume_choice` (`original` / `tailored`) and `prep_run_id`; `readiness` is computed from the
choice and the approval of the linked documents. See [apply_assistant.md](apply_assistant.md).

## AI agent (Phase 10)

```
POST /api/agent/runs {goal} ──► agent_runs row ──► AgentRunner thread (one at a time)
   understand: agent_intent (one structured call + checks in code) ──► intent saved and shown
      a question / a named job not saved ──► run ends with that; changes + confirm ──► waiting for Go ahead
   loop (≤ 12 turns): llm_service.chat_with_tools(messages, agent_tools.specs())
      tool calls ──► check: known tool · valid arguments (Pydantic) · limits · repeat
                 ──► run the tool (existing services) ──► agent_steps row ──► result back to the model
      no tool calls ──► the answer; run completed
   Stop ──► AgentStopped before the next model or tool call; what was made is kept
```

The tools wrap existing services (`match_service`, `resume_version_service`, `cover_letter_service`,
`application_service`, `job_search_service`), so the claim checks and limits are the same as in the app. See
[agent.md](agent.md).

## Frontend

React + TypeScript with React Router. `services/api.ts` is a typed client that turns the backend error shape (and
network failures) into an `ApiError` with a message and hint. `hooks/useApi.ts` provides loading, error and reload
state; every page shows `<Loading />`, an `ErrorNotice` with a retry, and an empty state. `layouts/AppLayout.tsx`
holds the menu (collapsible on phones), a banner when the backend can't be reached (checked every 20 seconds and when
the tab regains focus), and moves focus to the new page after navigation. `useDocumentTitle` names each tab, and
`useUnsavedChanges` warns before leaving an editor with unsaved edits. Pages never use mock data; tests mock `fetch`
instead.
