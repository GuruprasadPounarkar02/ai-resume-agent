# Tailored resumes

On a job's page, **Create tailored resume** makes a version of your resume aimed at that job. You review every
change, approve the version and download it as a DOCX. Your master resume and your profile are never changed, and
every version is kept until you delete it.

The rule throughout: **a tailored resume can only say what your resume (or your confirmed profile) already
says.** It may reorder, emphasise and reword; it may never add.

## What it does

Code: `backend/app/services/tailoring.py`, `claim_validator.py`, `resume_docx.py`, `ats_checker.py`.

1. **Starts from your profile.** It uses your saved profile (which mirrors your master resume) and the job's
   requirements and match result from Phase 4. A snapshot of the profile is stored with the version, so the
   version doesn't change if you edit your profile later. The page tells you when your profile has changed since.
2. **Works out what's relevant.** Each skill the job names gets a weight (required 3, preferred or mentioned 1).
   Skills you have that prove a job skill count too (PostgreSQL for SQL). Every experience entry, project and bullet
   is scored by which of those skills it actually shows.
3. **Proposes emphasis changes** (no model involved):
   - **Skills order:** within each group, the skills the job asks for come first; groups that matter more move up.
   - **Project order:** projects that show more of the job's skills move up.
   - **Bullet order:** the most relevant point of each role or project moves first.
   - **Section order:** summary and skills first. Projects go before experience when they show clearly more of the
     job's skills, and education moves up for early-career roles (internship, graduate, entry-level, junior).

   Experience stays in date order. Job titles, employers, dates, qualifications and contact details are copied
   unchanged.
4. **Rewords with your local model**, if Ollama is running:
   - Only bullets in entries that show something relevant are sent, entry by entry, at most 24 bullets in all.
     The model is told the target role title and which of the job's skills *that entry already shows*. It never
     sees the job description, so text in a listing can't steer it.
   - A short summary is drafted from your profile facts: degree, roles, project names, and your confirmed skills
     that the job asks for.
5. **Checks every suggestion** (`claim_validator.py`). A suggestion is **blocked**, and your original wording kept,
   if it:
   - adds a number, percentage or amount word ("dozens", "doubled") that isn't in the original bullet. A number
     from another bullet of the same role is blocked too, so results can't be moved between claims;
   - mentions a skill or technology that isn't in that entry (its bullets or its listed technologies). For the
     summary, the skill must be one you have and have confirmed;
   - adds a leadership or ownership claim (led, managed, spearheaded, owned, mentored…) that the original doesn't
     make;
   - adds a name (company, product, place) that isn't in your resume;
   - claims a higher degree than your profile shows.

   It **warns** (but allows) when a rewrite keeps less than half of your original words, gets much longer, or uses
   "I".
6. **Leaves out what isn't supported.** A skill in your profile that wasn't found in your resume, and that you
   haven't confirmed in the profile editor, is not put on any tailored resume. The page lists these with the
   reason.

If Ollama isn't available, or you choose not to use it, the version still gets the emphasis changes, and the
page says the wording wasn't changed.

## Reviewing

Every change shows:

- the **original** and **proposed** text or order, with added and removed words highlighted;
- **why** it was suggested;
- the **job requirement** it serves, with the sentence from the listing;
- **your evidence**: the resume line, or the technologies listed for that entry;
- for a blocked change, **why it's blocked**. Blocked changes can't be switched on.

Switch any change on or off; the preview and the ATS check update straight away. **Preview** shows the tailored
resume and, with **Master**, your master resume in the same template, so you can compare them.

When you're happy, **Approve** creates the DOCX and **Download DOCX** saves it. Changing a decision after approving
puts the version back to draft until you approve again. **Create a new version** on the job page makes another one
and keeps the old ones. Versions are listed under **Tailored resumes**.

## The DOCX

A plain, single-column A4 document in Calibri:

- your name, headline and contact line in the body (not in a header, which some ATS software skips);
- standard section headings (Summary, Skills, Education, Experience, Projects, Certifications, Achievements,
  Languages);
- role, employer and dates on one line, with the dates right-aligned by a tab stop;
- real Word bullet lists.

There are no tables, text boxes, columns or images. Files are saved in `backend/data/generated/` under random names,
readable only by your user account. Deleting a version deletes its file.

## ATS check

For the version as it stands:

| Check | What it looks at |
| --- | --- |
| Keyword coverage | Which of the listing's skills appear in the tailored text. Skills shown through a more specific one are listed as "SQL (as PostgreSQL)". Missing required and other skills are listed separately. |
| Standard section headings | Experience, Education and Skills present |
| Contact details | Email, phone and location present, in the body |
| Date format | All dates in one format (e.g. "Jun 2024") |
| Bullet points | Very long (over about two lines) or very short bullets |
| Repetition | The same opening word on three or more bullets, duplicate bullets |
| Layout | Single column, no tables, text boxes, images or headers |
| Text can be read back | The generated DOCX is read back with the same extractor used for uploads; your name, email and every heading must come out |
| Consistent with your profile | Employers, titles, dates and qualifications unchanged |

ATS products differ, and no tool can guarantee that a resume gets through every one. These checks catch common
problems; they don't predict interviews. CareerPilot never adds a missing skill for you. Add one to your profile
only if you really have it, with a resume line that shows where.

## Limitations

- The checks work on words, not meaning. A rewrite that keeps the same facts but changes their sense (for example
  "helped build" becoming "built") can pass. Read every accepted change, and reject any you aren't comfortable with.
- Skills are recognised by name. A technology the checker doesn't know as a skill could slip through a rewrite.
  The "names" check catches most new product names.
- Small models sometimes return the bullet unchanged or skip some; those simply produce no change.
- You can't edit the proposed wording inside CareerPilot. Edit the downloaded DOCX if you want different wording.
