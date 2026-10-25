# CareerPilot AI: project audit

| | |
| --- | --- |
| Version audited | 0.9.0 (the code delivered as Phase 9, the same code as on GitHub per the owner). Fixes released as 0.9.1 |
| Date | 25 October 2026 |
| Scope | All of `backend/` (FastAPI, SQLAlchemy, Alembic, services, job sources, browser assistant), `frontend/` (React, TypeScript, Vite), `scripts/`, `docs/`, configuration and dependency files |
| Method | Read the source. Ran every automated check, a dependency audit, a secret scan, timings with 1,500 jobs, and an accessibility scan (axe-core) of every page in light and dark mode. Wrote a failing test for each suspected defect before calling it confirmed |

This file is the initial report (sections A to F). The section **Fixes applied** at the end records what was changed
afterwards, file by file, with the checks that were run again.

## A. Executive summary

**Overall health: good, with a cluster of concurrency defects.** The core features (resume reading, job search,
matching, tailoring with claim checks, cover letters, tracker, dashboard, privacy controls) work as described. Each one
is backed by tests that exercise real behaviour rather than mocks of the code under test. The project starts from the
README in an empty folder. It runs fully offline with a local model and keeps the user in control: nothing is approved,
applied for or submitted without them.

**Strengths**

- Clear layering: routers → services → repositories/models. The rules that need to be fair (scoring, claim checks) are
  deterministic code, kept separate from model output.
- Errors share one shape everywhere (`{"error": {code, message, hint, details}}`), with plain-language hints.
- Privacy and security suit a local single-user app:
  - binds to 127.0.0.1;
  - Host and Origin checks guard against DNS rebinding and cross-site requests;
  - strict headers on API responses;
  - paths are resolved inside the data folder;
  - only http(s) links reach the browser;
  - logs are tested to carry no personal data.
- 351 backend tests and 107 frontend tests pass, with Ruff, the type check and the build all clean. Migrations upgrade
  and downgrade.

**Weaknesses**

- **Concurrency.** Version 0.9 added background work (the preparation runner and the browser assistant), but the code
  around it assumes one request at a time. Six confirmed defects come from requests overlapping each other or the
  background run:
  - two **Open and fill** clicks can remove each other's files before they are attached;
  - a preparation run can be left "running" forever, blocking new runs until a restart;
  - a restart mid-run leaves a half-prepared application that **Continue** then skips;
  - **Delete data** can run underneath an active run;
  - two requests computing match scores at once fail with a database error.
- One vulnerable transitive dependency: `certifi`, the CA bundle used for HTTPS to job sites.
- Two minor accessibility failures.
- No CI pipeline. No static type check on the backend. Python dependencies are ranges with no lock file.

**Ready for its intended use?** It is ready for a single person running it on their own computer, once the High and
Medium items below are fixed. None of the defects exposes data to other people or submits anything. The worst outcome
is a form opened with no resume attached, or a run stuck until the backend restarts.

**Most important risks**

1. **A-01.** Overlapping **Open and fill** requests share one temporary folder, so one can delete the other's files. If
   two applications produce files with the same name, the wrong document can be attached.
2. **A-02 / A-03.** The preparation runner's state can disagree with the database, leaving a run stuck or a
   half-prepared application.
3. **A-05.** `certifi` 2026.7.22 trusts a root CA whose intermediates have compromised keys, which matters for HTTPS
   to job sources.

## B. Issues

Severity:

- **High**: wrong or lost user output, reachable through normal use.
- **Medium**: broken state or an error the user sees, reachable through normal use.
- **Low**: minor.

"Confirmed" means the issue was reproduced. The evidence column says how.

### Confirmed defects

| ID | Severity | Category | Location | Description | Evidence | Impact | Recommended fix | Verification |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A-01 | High | Bug: concurrency, file handling | `backend/app/services/apply_service.py` `_prepare_files` (line 196) and `fill` (line 237); `browser_assistant.py` `BrowserAssistant.fill` (lines 132–145) | Every fill copies files into the same folder, `data/apply-tmp`. It empties the folder when it starts and removes it when the request ends. The browser works through fills one at a time, so a second request waiting its turn has its files deleted by the first request's clean-up before they're attached. When the browser takes over 120 s, the request returns 504 but the browser keeps going, and the files are removed under it. Files with the same name (the same job title at the same company, or the original resume) overwrite each other in that folder | Reproduction: `scratchpad/audit/test_repro_a01.py` printed `[('apply-tmp/cv.pdf', True), ('apply-tmp/cv.pdf', False)]`, so the second form's resume was gone when it was due to be attached. Each queue card has its own **Open and fill** button, so this is reachable from the UI | A form opened with the resume or letter missing, or, with matching file names, another application's document attached. The user checks before submitting, which limits the harm | Give each fill its own temporary folder, with resume and letter in separate sub-folders. Refuse a second fill while one is in progress (409 `assistant_busy`) rather than queueing it. Delete the folder only when the browser has finished, even after a timeout. Clear leftovers at startup | `tests/test_apply_fill_files.py` (3 tests) |
| A-02 | Medium | Bug: concurrency, state | `backend/app/services/prep_service.py` `start` (lines 224–261), `stop` (264–271), `resume` (274–287) | A run can stay active in the database with no worker, in three ways. (a) **Stop** arrives as the run finishes: the request writes `stopping` over `completed`. (b) Two **Prepare** requests at once both pass the "is anything running?" check; the second saves its run, then fails to start a worker, and the run stays `running`. (c) Any other path where the worker ends without updating the run. Once that happens every new run is refused with `prep_run_active`, and **Stop** only writes `stopping` again | Failing tests: `test_a_run_nobody_is_working_on_doesnt_block_new_runs` (409 instead of 201), `test_stopping_a_run_nobody_is_working_on_stops_it` (stays `stopping`), `test_stop_arriving_after_the_run_finished_doesnt_undo_the_finish` (`completed` became `stopping`) | The apply queue is unusable until the backend restarts | Serialise start, continue and stop with a lock. Write `stopping` with a conditional update (`WHERE status = 'running'`). When the database says a run is active but no worker is alive, treat it as stopped | The tests named in Evidence, plus `test_two_starts_at_once_leave_one_run` |
| A-03 | Medium | Bug: data integrity | `prep_service.py` `recover` (lines 290–302) | After a restart mid-job, `recover` sets the job back to pending but leaves its partly made tracker entry, tailored resume or letter. **Continue** then finds the tracker entry and skips the job ("Already in your tracker"), so it stays half-prepared. The docs say a stopped job is undone completely | Failing test `test_restart_mid_job_undoes_the_half_prepared_job` (1 application left, expected 0) | A half-prepared application sits in the tracker without its documents, and the run reports it as skipped | In `recover`, undo the job that was in progress: remove its tracker entry and any resume or letter linked to it, including the files | Same test |
| A-04 | Medium | Bug: data integrity | `backend/app/services/data_service.py` `delete_data` (line 248); `api/data.py` | **Delete** (any scope) runs while a preparation run is working. The runner keeps writing for jobs and profiles that no longer exist. With "everything", the run row it is updating is deleted under it | Failing test `test_data_cant_be_deleted_while_applications_are_being_prepared` (200 instead of 409) | Database errors in the runner; data recreated straight after the user deleted it | Refuse deletion with 409 `prep_run_active` while a run is in progress | Same test |
| A-05 | Medium | Security: dependency | Installed environment; `backend/requirements.txt` has no lower bound for `certifi` (a dependency of `httpx`) | `certifi` 2026.7.22 has PYSEC-2026-4320. Its CA bundle includes the emSign ECC Root CA - G3, whose intermediates have compromised keys (fixed in 2026.10.19) | `pip-audit -r freeze.txt`: "certifi 2026.7.22 PYSEC-2026-4320, fix 2026.10.19" | An on-path attacker holding one of those keys could intercept HTTPS to job sources (Adzuna and Reed API keys travel in those requests) | Add `certifi>=2026.10.19` to `requirements.txt` and upgrade the environment | `pip-audit` reports no known vulnerabilities |
| A-06 | Medium | Bug: concurrency | `backend/app/services/match_service.py` `ensure_scores` (lines 158–196), `match_for` (137–155) | Two requests that compute missing scores at the same time both insert a `job_matches` row for the same job. One fails with `UNIQUE constraint failed: job_matches.job_id`, which the user sees as an unexpected error. This happens after a search or a profile change, when the jobs list, the queue preview and the runner overlap | Without any artificial delay, 1,500 jobs and two simultaneous `GET /api/jobs` gave `['IntegrityError', 200]` (`scratchpad/audit/race_scores.txt`). Failing test `test_scores_computed_by_two_requests_at_once` | "Something unexpected went wrong" on the Jobs page or the queue, fixed by retrying | Compute scores under a process-wide lock. CareerPilot runs as one process, so that is enough | Same test |
| A-07 | Low | Accessibility | `frontend/src/styles.css` `.skill--unverified .skill__state` (line 1134) | The "unverified" skill label has a contrast ratio of 4.31:1 in the light theme. WCAG AA requires 4.5:1 | axe-core `color-contrast` (serious) on `/profile`, light | Hard to read for users with low vision | Darken the colour | Rerun axe |
| A-08 | Low | Accessibility | `frontend/src/layouts/AppLayout.tsx` (line 76) | The sidebar is an unnamed `<aside>`. Pages with their own `<aside>` (job details, cover letter) then have two unnamed complementary landmarks | axe-core `landmark-unique` (moderate) on `/jobs/1`, light and dark | Screen reader users can't tell the landmarks apart | Name the sidebar landmark | Rerun axe |
| A-09 | Low | Configuration | `backend/pyproject.toml` line 3 | The package version is `0.1.0`; the app reports `0.9.0` (`app/__init__.py`, `package.json`) | Read the file | Confusing; any tool that reads the package version gets it wrong | Set it to the release version | Read the file |

### Potential risks and recommendations (not defects)

| ID | Severity | Area | Observation | Recommendation |
| --- | --- | --- | --- | --- |
| R-01 | Low | Frontend | `useApi` loads once per mount and ignores changes to the function it's given (`hooks/useApi.ts`). Pages that take an id from the URL (`/jobs/:id`, `/tailored/:id`, …) would show stale data if the app linked from one id straight to another on the same route. No such link exists today | Re-run on route changes (for example, key the routed page by its path) if same-route links are added |
| R-02 | Low | Database | SQLite runs in its default rollback-journal mode with Python's default 5-second lock wait. The background runner and requests both write. Writes are short and no lock is held during model calls (checked), so this hasn't been seen to fail | Consider WAL mode and an explicit `busy_timeout` if "database is locked" ever appears. Not changed now: it alters the files in the data folder |
| R-03 | Low | Security | The Origin check compares host names only, not ports (`middleware.py`), so another web app served from `localhost` on any port could send changes. CORS still stops it reading responses | Optionally compare the full origin against the frontend URL and the API's own address |
| R-04 | Low | Privacy | **Delete everything** doesn't clear `data/browser-profile`, where the assistant's browser keeps any job-site sign-ins and cookies. The privacy doc tells users to delete that folder by hand | Decide whether "everything" should include it (it would sign you out of job sites in that window). Left unchanged pending your decision |
| R-05 | Low | Robustness | Uploaded DOCX files are capped at 5 MB, but how far they unzip isn't limited (python-docx parses the whole document). Only your own uploads are parsed | Optionally reject DOCX files whose `word/document.xml` would unzip beyond a limit |
| R-06 | Medium | Process | No CI. No backend type check (mypy or pyright). Python dependencies are open ranges with no lock file, so a fresh install can differ from the tested one. Playwright is pinned and npm has a lock file | Add a GitHub Actions workflow running `scripts/check.sh`. Add a pinned constraints file for releases. Consider pyright in `check.sh` |
| R-07 | Low | Performance | One JS bundle of 428 kB (123 kB gzipped), served locally | Split code by route only if start-up feels slow. Not needed now |
| R-08 | Info | Performance | Measured with 1,500 jobs and 100 applications, so there's nothing to fix (`scratchpad/audit/bench.txt`): searching and storing took 1.0 s; the first jobs list after adding a profile, which scores all 1,500 jobs, took 307 ms; later lists took 52–59 ms; the applications list 29 ms; the dashboard 40 ms; the queue preview 148 ms | — |
| R-09 | Info | Behaviour | **Stop** can't interrupt a model call already in progress; it takes effect before the next one. This is documented | — |
| R-10 | Info | Secrets | No secrets were found in the source. `.env.example` has empty keys and `.gitignore` covers `.env`, `backend/data`, databases and exports. Git history couldn't be checked from this copy | Run `git log --all --oneline -- backend/.env backend/data '*.db'`. No output means nothing private was ever committed |

## C. Missing features and gaps

- **No login.** This is by design: one user, bound to 127.0.0.1, with Host and Origin checks. Exposing it on a network
  would need authentication first; the README says to keep it local.
- **Export without import.** You can download your data as JSON but can't restore from that file. For a backup, copy
  `backend/data`.
- **Reminders appear only in the app.** No email or desktop notifications (documented).
- **Automated tests stop at the API and components.** No end-to-end browser test runs in the suite. Full browser
  flows were checked by hand with Playwright for each release; the browser assistant has integration tests against
  local copies of Greenhouse and Lever forms.
- **Job coverage depends on the sources you configure.** Greenhouse and Lever need company board names in Settings;
  LinkedIn is deliberately not supported (its terms forbid scraping).
- **Unverified here:** live job-site searches (no internet in the build environment) and a real Ollama model. Both
  have optional tests (`RUN_JOB_SOURCE_TESTS=1`, `RUN_OLLAMA_TESTS=1`) and the **Pre-flight check** page.

## D. Test results (before fixes)

Run in the audit copy at version 0.9.0, Python 3.13, Node 22.

| Check | Command | Result |
| --- | --- | --- |
| Backend tests | `cd backend && ../.venv/bin/python -m pytest -rs` | 351 passed, 5 skipped. Skipped: 4 live job-site tests (`RUN_JOB_SOURCE_TESTS`) and 1 real-Ollama test (`RUN_OLLAMA_TESTS`), because this environment has no internet or model |
| Lint | `ruff check .` | Passed |
| Format | `ruff format --check .` | Passed (112 files) |
| Frontend tests | `cd frontend && npx vitest run` | 18 files, 107 tests passed |
| Type check | `npm run typecheck` | Passed |
| Build | `npm run build` | Passed: 427.88 kB JS (123.23 kB gzip), 47.78 kB CSS |
| npm audit | `npm audit` | 0 vulnerabilities |
| Python dependency audit | `pip-audit -r <pip freeze of the venv>` | **1 vulnerability:** certifi 2026.7.22, PYSEC-2026-4320 (A-05) |
| Secret scan | grep for key, token, password and secret patterns; checked `.env*` files | Only test placeholders (`tests/test_jobs_api.py`). No `.env` in the tree |
| Accessibility | axe-core 4.10.3 on 11 routes × light and dark, demo data | 2 rules failed (A-07, A-08); everything else passed |
| Performance | `scratchpad/audit/bench.py` with 1,500 jobs | See R-08 |
| New regression tests (written to reproduce the defects) | `pytest tests/test_prep_runs_api.py tests/test_match_api.py tests/test_apply_fill_files.py` | **10 failed** before the fixes: 6 in prep runs, 1 in matching, 3 in apply files |
| Live job sources, real Ollama | `RUN_JOB_SOURCE_TESTS=1` / `RUN_OLLAMA_TESTS=1` | Not run: no internet or model here |

## E. Prioritised action plan

1. **Critical:** none.
2. **High-priority bugs and security problems:**
   - A-01: separate temporary folders, refuse overlapping fills, clean up once the browser has finished.
   - A-05: raise the certifi lower bound and upgrade.
   - A-02: make preparation-run control race-free and self-healing.
3. **Functional gaps and reliability:**
   - A-03: undo the half-made job on restart.
   - A-04: block deletion during a run.
   - A-06: serialise score computation.
4. **Performance and maintainability:**
   - A-07 and A-08: accessibility fixes.
   - A-09: package version.
   - R-06: add CI and a lock or constraints file.
5. **Optional:** R-01 to R-05 and R-07, after a decision on R-04.

## F. Overall assessment

The feature set matches the brief and is backed by real tests. The safety rules hold under review and in tests:

- nothing is submitted;
- sensitive questions are never answered;
- claims are checked;
- the original resume is never changed.

The weak point is concurrency in the background features added in 0.9.0. Every defect found is in that area and
needs two things to happen at once. Every one also has a deterministic reproduction. With A-01 to A-06 fixed, the
project is fit for daily single-user use.

Remaining items, beyond those fixes:

- a decision on R-04;
- CI (R-06);
- the live checks only you can run on your computer: real job sites and your Ollama model.

---

## Fixes applied (version 0.9.1)

Each confirmed defect was fixed in a small, separate change. Every change has a regression test that failed before
the fix and passes after it. The confirmed concurrency tests were run three times in a row to check they're stable.
No test, lint rule or check was disabled.

| ID | What changed | Test |
| --- | --- | --- |
| A-01 | Each fill copies files into its own new folder under `data/apply-tmp`, with the resume and the letter in separate sub-folders, so files can't overwrite each other. The assistant fills one form at a time; a second request while it's busy gets 409 `assistant_busy` ("The assistant is still filling another form"). Files are removed after the browser has finished with them, including after a 504 timeout. Leftovers are cleared at startup | `tests/test_apply_fill_files.py`: 3 new tests. The existing Playwright tests in `test_browser_assistant.py` still pass |
| A-02 | Start, Continue, Stop and data deletion run one at a time under a lock. Stop sets `stopping` only on a run that is still `running`, so a run that finished meanwhile keeps its result. A run that the database calls active but that has no live worker is marked stopped, with its unfinished job undone, so it can be continued. A run whose worker can't start is marked `failed` rather than left `running` | 4 new tests in `test_prep_runs_api.py` |
| A-03 | `recover()` (at startup) undoes the job that was in progress, like Stop does: it removes that job's tracker entry and its linked tailored resume and cover letter, files included | `test_restart_mid_job_undoes_the_half_prepared_job` |
| A-04 | `POST /api/data/delete` returns 409 `prep_run_active` while a run is in progress, and no run can start during a deletion | `test_data_cant_be_deleted_while_applications_are_being_prepared` |
| A-05 | `certifi>=2026.10.19` added to `requirements.txt`. The audit environment was upgraded to 2026.10.23 | `pip-audit`: "No known vulnerabilities found" |
| A-06 | Score computation (`ensure_scores`, `match_for`) runs under a process-wide lock | `test_scores_computed_by_two_requests_at_once`. The 1,500-job reproduction now gives `[200, 200]` |
| A-07 | The "unverified" skill label colour was darkened (mixed towards the text colour, which lightens it in dark mode) | axe-core: 0 violations |
| A-08 | The sidebar landmark is named "CareerPilot" | axe-core: 0 violations; `AppLayout.test.tsx` checks the name |
| A-09 | Package version set to the release version; backend, frontend and `pyproject.toml` all say 0.9.1 | — |

### Files changed

| File | Why |
| --- | --- |
| `backend/app/services/browser_assistant.py` | A-01: busy lock, `fill_timeout`, clean-up callback run once the browser has finished, `wait_idle()` |
| `backend/app/services/apply_service.py` | A-01: a temporary folder per fill with sub-folders, removed by the assistant when it has finished; `clear_temp()` |
| `backend/app/main.py` | A-01: clear leftover copies at startup. A-03: pass settings to `recover()` so files can be removed |
| `backend/app/services/prep_service.py` | A-02, A-03: control lock; `_undo_working`, `_heal`, `_launch`; conditional stop; `no_run_in_progress()`; `recover(db, settings)` |
| `backend/app/api/data.py` | A-04: deletion runs inside `no_run_in_progress()` |
| `backend/app/services/match_service.py` | A-06: scoring lock |
| `backend/requirements.txt` | A-05: certifi lower bound |
| `backend/pyproject.toml`, `backend/app/__init__.py`, `frontend/package.json`, `frontend/package-lock.json` | A-09 and the release version, 0.9.1 |
| `frontend/src/styles.css` | A-07 |
| `frontend/src/layouts/AppLayout.tsx`, `AppLayout.test.tsx` | A-08 and its test |
| `backend/tests/test_apply_fill_files.py` (new), `test_prep_runs_api.py`, `test_match_api.py` | Regression tests for A-01 to A-04 and A-06 |
| `docs/apply_assistant.md`, `docs/privacy.md` | One fill at a time; restart undoes the job in progress; no deletion during a run; temporary copies |
| `docs/audit.md` (new) | This report |

### Test results after the fixes

| Check | Result |
| --- | --- |
| Backend tests (`pytest -rs`) | **361 passed**, 5 skipped (the same live-only skips as before; 10 new tests) |
| Ruff check and format | Passed (113 files) |
| Frontend tests (`npx vitest run`) | 18 files, **107 passed** |
| Type check, build | Passed (427.91 kB JS, 123.24 kB gzip) |
| `pip-audit`, `npm audit` | No known vulnerabilities |
| axe-core (11 routes, light and dark) | 0 violations |
| Clean install from the release package | See the delivery notes |

### Still open

- **R-04:** whether **Delete everything** should also clear the assistant's browser profile (your decision).
- **R-06:** CI, a constraints/lock file for Python, and a backend type checker. These are recommended; they weren't
  added because they change how you work with the repository.
- **R-01, R-02, R-03, R-05, R-07:** optional hardening, no current failure.
- Live checks only possible on your computer: `RUN_JOB_SOURCE_TESTS=1` and `RUN_OLLAMA_TESTS=1`, and the git history
  check in R-10.
