# Privacy and data handling

CareerPilot processes personal documents, so it is designed to keep them on your computer.

## What runs where

| Operation | Where it runs | Network use |
| --- | --- | --- |
| AI inference (resume reading, job requirement reading, resume rewording, cover letter drafts) | Ollama on your computer | `localhost` only |
| Tailored resume and cover letter DOCX files | `backend/data/generated/` | None |
| Match scores | Backend on your computer (plain code, no AI) | None |
| Resume parsing, scoring, document generation | Backend on your computer | None |
| Storage (database, uploads, generated files) | `backend/data/` on your disk | None |
| Fonts and frontend assets | Bundled with the app | None (no Google Fonts or CDNs) |
| Job discovery | Backend | HTTPS requests to the job sources you enable, only when you search or check a job |
| Installing dependencies | Your terminal | PyPI and npm |

The application never calls OpenAI, Anthropic or any other cloud AI API, and it never switches to one if Ollama is
unavailable — it shows an error instead.

## Storage

- Everything private lives in `backend/data/` (configurable with `DATA_DIR`). This folder is outside the frontend and
  is never served as static files; documents are only available through explicit API endpoints.
- Uploaded resumes are saved under random file names (the name you uploaded is only shown in the app), with
  permissions that let only your user account read them. They are never modified. Deleting a resume in the app
  deletes the file from disk.
- The text extracted from your resume and the structured profile are stored in the local SQLite database.
- `backend/data/`, `.env` files, databases, logs and build output are listed in `.gitignore`, so they are not
  committed by accident.
- To remove all local data, stop the backend and delete `backend/data/`.

## Job sources

When you click **Search now**, the backend sends requests straight from your computer to the job sources you have
turned on (see [job_sources.md](job_sources.md)). Those requests contain your target job titles and, for Adzuna,
the country codes you chose, plus a user agent naming CareerPilot. They never contain your resume, profile, name or
contact details. **Check if still open** sends the job's ID to the source it came from. Nothing else contacts the
internet.

Adzuna and Reed keys are read from `backend/.env`. They are not stored in the database, not included in any API
response, and not logged: CareerPilot silences httpx's request logging because Adzuna's key is part of the request
address. Job listings you retrieve are stored in your local database together with when they were found.

## Matching

Match scores are calculated on your computer from your saved profile and the stored job listings; nothing about
them is sent anywhere. Right-to-work, sponsorship and clearance requirements are only quoted from listings and
marked "check yourself": CareerPilot never asks for or stores your immigration or right-to-work status.

## Tailored resumes

Tailored resumes are built on your computer. The local model receives only the bullet points of the relevant
resume entry, the job title and the names of the skills that entry already shows (never the job description). For
the summary it receives your profile facts. Generated DOCX files are stored under random names with owner-only
permissions in `backend/data/generated/` and are deleted when you delete the version. Logs record counts and
timings, not resume text.

## Cover letters

Cover letters are drafted on your computer. The local model receives your profile facts (name, headline, education,
role and project names, confirmed skills), up to about ten lines from your resume, and a short summary of the job
listing (role, employer, a few "About us" sentences, responsibilities and skill names). Your contact details are not
sent to the model; they're added to the DOCX by the app. Each letter stores a copy of the resume and listing text it
is checked against, in the local database. CareerPilot doesn't look up employers online and never sends a letter
anywhere. DOCX files follow the same rules as tailored resumes, and are deleted when you delete the letter. Logs
record counts and timings, not letter text.

## Application tracker

Applications, their dates, notes and history are stored only in the local database. Notes can hold personal details
(recruiter names, interview feedback), so treat `backend/data/` as private. Nothing in the tracker is sent anywhere or
given to the local model. Logs record an application's id and stage, never its notes. The tracker never asks for your
right-to-work or immigration status.

## Logging

Logs contain operational metadata only: model name, request timing, status codes, error codes, and for job searches
the source name and number of results. They do not contain
resume text, prompts, model replies or submitted form values. Validation errors returned to the browser list field
names, not the values entered.

## Network exposure

The backend (`127.0.0.1:8000`) and the dev server (`127.0.0.1:5173`) listen on the loopback address only. Ollama
listens on `localhost:11434` by default. Do not change these to `0.0.0.0` or expose them through port forwarding:
CareerPilot is a **single-user application with no authentication**. Adding multi-user access would require
authentication and per-user data isolation first.

## Untrusted input

Job descriptions and uploaded documents are treated as data, not instructions. Text sent to the model is wrapped in
tagged blocks with a rule telling the model not to follow instructions inside them, and model output is validated
against strict schemas before use. This reduces, but cannot completely eliminate, prompt-injection risk, which is why
generated content is always shown to you for review and nothing is ever submitted automatically.
