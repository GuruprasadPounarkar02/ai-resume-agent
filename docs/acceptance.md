# Acceptance criteria

How each MVP criterion from the project brief is met, and how it was checked. "Automated" means it is covered by
the test suite (`bash scripts/check.sh`), which uses a fake Ollama and recorded job-site responses, so it runs
without a model or the internet. "On your computer" means it needs your real Ollama model or real job sites, and
the optional tests (`RUN_OLLAMA_TESTS=1`, `RUN_JOB_SOURCE_TESTS=1`) or the **Pre-flight check** page confirm it there.

| # | Criterion | Status | How it was checked |
| --- | --- | --- | --- |
| 1 | Starts locally with documented commands | Met | The README's commands were followed in an empty folder for each release: new virtual environment, `pip install`, `npm install`, tests, build, and the app started and used in a browser |
| 2 | Frontend connects to the FastAPI backend | Met | Vite proxies `/api`; the whole app was driven in a browser against the backend; the frontend shows a banner if the backend stops (`AppLayout.test.tsx`) |
| 3 | Backend detects whether Ollama is available | Met | Automated: running, not running, model missing, model not configured (`test_llm_service.py`, `test_api.py`); shown on the Pre-flight check |
| 4 | A local model processes a test prompt | Met, on your computer | **Run test prompt** on the Pre-flight check; `RUN_OLLAMA_TESTS=1 pytest -m ollama` sends a structured prompt to your model. Automated tests use a fake model |
| 5 | Upload a valid PDF or DOCX resume | Met | Automated: PDF, DOCX, wrong type, too large, scanned, encrypted, damaged, duplicate (`test_resume_files.py`, `test_resume_api.py`) |
| 6 | Resume content extracted and reviewable | Met | Automated: text extraction, rule-based reading, model reading section by section, evidence checks; the profile editor (`ResumeProfilePage.test.tsx`) |
| 7 | A permitted job source returns real vacancies | Met, on your computer | Six adapters tested against recorded responses (`test_job_sources.py`); real searches returned live listings on your computer after Phase 3; `RUN_JOB_SOURCE_TESTS=1 pytest -m job_sources` asks each site once. This build environment can't reach the job sites, so the real-site test was not run here |
| 8 | Job records stored in the database | Met | Automated: searches store, update and mark jobs closed (`test_jobs_api.py`) |
| 9 | Duplicate vacancies handled | Met | Automated: the same job from two sources is shown once with "also on", and one advert posted for several towns on one site is shown once (`test_job_normalizer.py`, `test_jobs_api.py`, `test_repeated_adverts.py`); duplicate applications are refused (`test_applications_api.py`) |
| 10 | Job descriptions analysed | Met | Automated: rule-based requirement reading and optional model reading, with listing-only validation and prompt-injection filtering (`test_matching.py`, `test_match_api.py`) |
| 11 | Match scores by deterministic code | Met | Automated: same inputs give the same score; weights; thin listings pulled towards neutral; no model output used as a score (`test_matching.py`) |
| 12 | Match explanations cite evidence | Met | Automated: each skill carries the resume line and listing sentence; checks and reasons (`test_matching.py`, `test_match_api.py`, `JobDetailPage.test.tsx`) |
| 13 | Tailored resume generated for a job | Met | Automated: reorder and reword plan, versions, approval (`test_tailoring.py`, `test_resume_versions_api.py`) |
| 14 | Original resume unchanged | Met | Automated: the stored resume text and profile are compared before and after tailoring, and versions keep their own profile snapshot (`test_resume_versions_api.py`) |
| 15 | Generated claims validated against evidence | Met | Automated: new numbers, skills, names, leadership claims and degrees are blocked in resumes and removed from cover letters (`test_tailoring.py`, `test_letter_checker.py`, `test_cover_letters_api.py`) |
| 16 | DOCX resume downloadable | Met | Automated: approval creates the DOCX, which is read back with the same extractor (`test_resume_versions_api.py`); also downloaded through the browser and opened during release checks |
| 17 | Cover letter drafted and edited | Met | Automated: AI and template drafts, editing with re-checks, approval, DOCX (`test_cover_letters_api.py`, `CoverLetterPage.test.tsx`) |
| 18 | Application statuses persist | Met | Automated: statuses, dates, notes and history survive an app restart (`test_applications_api.py::test_persists_across_restarts`) |
| 19 | Errors displayed clearly | Met | Automated: errors share one shape with a message and hint, including unknown routes, validation and Ollama failures (`test_api.py`); every page shows errors with a retry (frontend tests) |
| 20 | Automated tests pass in the documented environment | Met | `bash scripts/check.sh` in a clean install: backend tests, Ruff, frontend tests, type check and build all pass |
| 21 | README has working setup instructions | Met | Followed literally in an empty folder (criterion 1) |
| 22 | No paid AI API required | Met | The only AI client is `llm_service.py`, which talks to Ollama; nothing else calls an AI service |
| 23 | No real credentials or private documents committed | Met | `.gitignore` excludes `.env`, `backend/data`, databases, exports and logs; every release package is scanned for personal data, `.env` files, databases and documents before it is made |
| 24 | Nothing submitted without approval | Met | CareerPilot has no code that submits applications. Background preparation approves nothing (`test_prep_runs_api.py`); the browser assistant only types and attaches files, and tests on local copies of Greenhouse and Lever forms check that nothing is ever submitted and that right-to-work, visa, salary and consent fields stay untouched (`test_browser_assistant.py`); resumes and letters must be approved before they're sent; marking a job as applied needs explicit confirmation (`test_applications_api.py::test_applied_needs_confirmation`); the AI agent has no tool that approves, applies, submits or deletes, and its drafts stay drafts (`test_agent.py`) |

## Known gaps

None of the criteria is missing. The limits that matter in practice are listed in the README under "Known
limitations": checks work on words rather than meaning, match scores depend on what each listing states, job
coverage depends on which sources you enable, and reminders appear only inside the app.
