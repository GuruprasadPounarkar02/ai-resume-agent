# Apply queue and the browser assistant

CareerPilot can get many applications ready while you're away, then fill in each employer's form for you to check.
**It never submits an application.** You press Submit on the employer's site yourself, then tell CareerPilot you did.

Code: `backend/app/services/prep_service.py` (preparing), `apply_service.py`, `form_filler.py` and
`browser_assistant.py` (filling), `frontend/src/pages/ApplyQueuePage.tsx`, `components/ApplyPanel.tsx`.

## Preparing applications

On **Apply queue**, choose:

| Setting | Meaning |
| --- | --- |
| Minimum match score | Only jobs scoring at least this much (default 70) |
| Most jobs to prepare | Up to 25 per run (default 10) |
| Levels | Internship, graduate, entry-level, junior or mid-level; none ticked means any |
| Resume to send | **A tailored resume for each job** (made for you to review) or **my original resume** (your uploaded file, unchanged) |
| Write a cover letter | Make a cover letter for each job |
| Use my local AI | Off: no model is used; resumes are only reordered and letters start from the template, with [placeholders] to fill in |

The page shows which jobs would be prepared before you start. Jobs you dismissed, closed listings, copies of the same
listing, and jobs already in your tracker are left out. The best matches go first.

Press **Prepare**. For each job, in the background, CareerPilot:

1. adds it to your tracker as Shortlisted;
2. makes a tailored resume (unless you chose your original resume), with the usual claim checks;
3. writes a cover letter (if ticked), with the usual sentence checks;
4. moves it to **Resume generated** and links the documents.

Nothing is approved for you. You can leave the page; progress is shown when you come back, and the dashboard shows a
summary. With a 7B model, expect about three minutes per job for a tailored resume and a letter. Your computer,
the backend and Ollama need to stay running.

Before starting, CareerPilot checks that you have a saved profile, an uploaded resume (for "original resume") and,
when using the local AI, that Ollama and your model are ready. Only one run works at a time, and **Settings → Your
data** can't delete anything while a run is working (stop it first).

### Stop and continue

- **Stop** takes effect before the next call to your local model, or between jobs, so it reacts within one model
  call (usually seconds, at most the length of one call).
- The job being prepared when you stop is **undone completely**: its tracker entry, tailored resume, cover letter and
  files are removed, so nothing half-made is left.
- **Continue** prepares the jobs the run didn't reach, starting with the one that was undone.
- If the local AI stops responding, the run pauses with a message and can be continued once Ollama is back.
- If CareerPilot is restarted mid-run, the run is marked stopped and the job it was working on is undone, as with
  Stop; Continue prepares it again.
- Jobs you add to the tracker yourself while a run is going are skipped.

## The queue

| Column | What's in it | What to do |
| --- | --- | --- |
| Needs your review | Applications with a tailored resume or cover letter waiting for approval, or no resume chosen | Use the **review and approve** links, or **Send my original resume instead** |
| Ready to apply | Everything you chose to send is approved | **Open and fill**, check the form, submit it on the site, then **I submitted it** |
| Applied | The ten most recent applications you've sent | — |

Applications you track by hand appear here too.

## Choosing the resume to send

Every application has a resume choice, shown on its page under **Apply**:

- **My original resume**: the file you uploaded, exactly as it is. Ready straight away.
- **A tailored resume for this job**: the linked tailored resume. It must be approved before it can be sent.

The choice set when preparing can be changed per application at any time. A cover letter is optional; if one is
linked, it must be approved too.

## Open and fill

**Open and fill** opens the job's application page in a separate browser window on your computer and:

- types your name, email, phone, location, LinkedIn, GitHub and website, your most recent employer and title, and
  your school, degree and field of study, all from your saved profile, into the fields it recognises;
- attaches your chosen resume and approved cover letter (or pastes the letter into a cover-letter box);
- outlines in orange the fields left for you, and lists them in CareerPilot;
- stops, with the window left open for you.

**It never:**

- clicks any button, presses Enter, or submits the form;
- ticks boxes or chooses from drop-downs (consents and choices are yours);
- answers questions about right to work, visas, salary, notice period, start date, relocation, security clearance,
  how you heard about the job, or any equal-opportunities question, even if it might know an answer;
- overwrites anything already in a field;
- gets past sign-in pages or CAPTCHAs. If the page needs you to sign in or press an Apply button first, it says so
  and leaves the page open for you.

Fields are matched by their labels with plain rules; no AI reads the employer's page, so text on it can't steer the
assistant. It works best on Greenhouse and Lever application pages (including Greenhouse forms embedded in a
company's site). On other sites it fills what it recognises; many employer systems (Workday, Taleo and others) need
an account first.

The assistant fills one form at a time. If you choose **Open and fill** on another application while it's still
working, CareerPilot asks you to wait rather than queueing it.

After you submit on the site, press **I submitted it**, tick the confirmation and check the date. Only then is the
application marked Applied.

### Setting up the assistant (one time)

It needs Playwright and its Chromium browser, about 150 MB. From `backend` with the virtual environment active:

```bash
pip install -r requirements-apply.txt
python -m playwright install chromium
```

Restart the backend. Everything else in CareerPilot works without it; until it's installed, **Open and fill** explains
what to run.

The assistant's browser uses its own profile in `backend/data/browser-profile`, separate from your everyday browser, so
it can't see your logins, history or saved passwords. If you sign in to a job site in that window, the sign-in is kept
there for next time. Delete that folder to clear it. `BROWSER_HEADLESS=true` in `backend/.env` hides the window (only
useful for testing; you need to see the form to check and submit it).

## What is sent where

Preparing uses only your local model. **Open and fill** sends your details and documents to the employer's page you
chose to open, which is the point of applying; nothing is sent until you press that site's Submit button. CareerPilot
copies your files to a temporary folder for the upload and deletes them straight afterwards. The application's history
records that the form was opened and how many fields were filled, not what was typed.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/prep-runs/preview` | Which jobs a run with these settings would prepare |
| POST | `/api/prep-runs` | Start a run |
| GET | `/api/prep-runs/current` | The latest run, with its items and progress |
| GET | `/api/prep-runs`, `/api/prep-runs/{id}` | Recent runs, one run |
| POST | `/api/prep-runs/{id}/stop` | Stop before the next step |
| POST | `/api/prep-runs/{id}/continue` | Prepare what a stopped run didn't reach |
| GET | `/api/applications/{id}/apply-pack` | What the assistant would use, and whether it can fill yet |
| POST | `/api/applications/{id}/fill` | Open and fill (never submits) |

Applications now include `resume_choice` (`original` or `tailored`), `readiness` (`needs_review`, `ready`, `applied`,
`closed`, with a to-do list) and `prep_run_id`.

## Limitations

- Field matching relies on labels. Unusual wording can be missed (it's then listed for you) and, rarely, a field can
  be matched wrongly. Always check the form before submitting.
- Forms that load in steps, need an account, or sit behind an Apply button can't be filled until you get to the form.
- Preparing many jobs with a small model takes a while, and the quality of tailored resumes and letters depends on the
  model. Every document still goes through the claim checks and waits for your approval.
