# Cover letters

On a job's page, **Draft cover letter** writes a cover letter for that job with your local model. You edit it,
approve it and download it as a DOCX. CareerPilot never sends a cover letter or an application anywhere: you do.

The rule is the same as for tailored resumes: **a letter can only claim what your resume (or your confirmed profile)
shows.** It may say what you'd like to learn, and it may talk about the job, but it can't give you experience you
don't have.

## Drafting

Code: `backend/app/services/cover_letter_service.py`, `letter_checker.py`, `resume_docx.py`.

1. **Gathers your evidence.** From your profile: name, headline, education, roles, project names and your skills
   that are in your resume or that you confirmed. From your resume: up to six bullet points that show the job's
   skills (most relevant first), the first point of each role, and the resume lines that prove the job's required
   skills (from the match result). If you have an **approved tailored resume** for the job, its bullets (with the
   rewording you accepted) are used instead.
2. **Gathers what the listing says.** The role, employer, up to three sentences from the listing's "About us" part,
   the main responsibilities, and the skills it asks for. The listing text is passed to the model as untrusted data,
   so instructions inside it are ignored.
3. **Tells the model what not to claim.** Skills the listing names that your resume doesn't show are listed as
   "never claim these".
4. **Asks for 3 or 4 short paragraphs (250–350 words)**, in the first person, using only that evidence, without
   placeholders, addresses or common filler phrases.
5. **Checks every sentence** (below). A sentence that fails is **taken out** of the draft and listed under
   **Taken out of the draft**, with the reason. If one of them is true, you can add it back in your own words.

Greeting and sign-off default to "Dear Hiring Manager," and "Kind regards,". Your name and contact line come from your
profile.

### Without the local model

**Start from a template** builds a plain letter from the same evidence, without any AI: the role and employer, the
required skills your resume shows, your most relevant role and project points, and your studies. Two parts are left
in `[square brackets]` for you to write, because only you can: why you want this role, and what you'd bring.

If Ollama isn't running or the model times out, **Draft cover letter** shows the error and the template is offered
instead. A draft is never saved half-done.

The model must return at least two paragraphs. Small models sometimes left them out, which used to give an empty
letter. Now the model is asked again, and if it still can't write one, or everything it wrote fails the checks,
you get the template draft with a note saying so, never an empty letter.

## The checks

Sentences about **you** (they contain "I", "my" or "me") are claims, and are checked against the resume text and
profile the letter was made from:

| Check | Example that fails |
| --- | --- |
| Skills must be in your resume or confirmed in your profile | "I have deployed services on Kubernetes." |
| No leadership or ownership words your resume doesn't use | "I led the platform work." |
| No degree higher than your profile shows | "I hold a PhD in machine learning." |
| No amount words your resume doesn't use | "I wrote dozens of services." |

Every sentence is also checked for:

| Check | Example that fails |
| --- | --- |
| Numbers must appear in your resume or the listing | "I improved report speed by 70%." |
| Names (companies, products, places) must appear in your resume or the listing | "I also built tools for Contoso." |
| Text in `[square brackets]` is a placeholder still to fill in | "[Add why you want this role.]" |

Sentences about learning are fine: "I'm keen to learn Kubernetes" or "I haven't used Terraform yet" don't claim the
skill. Hopes are not learning: "I'm looking forward to applying my Kubernetes experience" still claims it.

**Style notes** (suggestions only): common filler ("team player", "passionate about", "results-driven", "I am writing
to express my interest"…), and letters under 150 or over 450 words.

## Editing and approving

Edit the greeting, body, sign-off and your name. Leave a blank line between paragraphs. **Save changes** re-runs the
checks on your text, against the same evidence. The page also shows which of the job's required skills you have and
whether the letter mentions them.

**Approve** creates the DOCX:

- it's blocked while any `[placeholder]` is left;
- if a sentence couldn't be matched to your resume, you have to tick "I've checked … and they are true" first.
  Only do that if it's true;
- editing an approved letter puts it back to draft until you approve again.

**Download DOCX** is available once the letter is approved. **Copy text** copies the whole letter for pasting into an
application form. Every letter is kept, numbered per job, until you delete it; they're listed under **Cover letters**.

## The DOCX

A plain A4 business letter in Calibri 11: your name, your contact line, the date, "Hiring Manager" and the employer,
the greeting, your paragraphs, the sign-off and your name. No tables, text boxes, images or headers. The file name is
"Your name - Cover letter - Job title - Employer.docx". Files are saved in `backend/data/generated/` under random
names, readable only by your user account, and deleted when you delete the letter.

## About the employer

Employer details come only from the job listing. CareerPilot doesn't browse company websites, so a draft can only say
what the listing says. Check the company's own site before you send the letter, and add anything you know first-hand.

## Limitations

- The checks work on words, not meaning. A sentence that stretches a true fact ("I worked with PostgreSQL" becoming
  "I'm an expert in PostgreSQL") can pass. Read the letter through before approving.
- Skills are recognised by name, from a built-in list plus the skills in your profile and the listing. A technology
  that's in none of these could slip through; the "names" check catches most capitalised product names.
- A small model may write a thin draft, or most of its draft may be taken out. The page says so; edit the letter,
  draft another, or start from the template.
- The letter is checked against your resume as it was when the letter was drafted. Draft a new one after changing
  your profile.
