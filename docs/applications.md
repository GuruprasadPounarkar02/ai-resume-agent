# Application tracker and dashboard

**Applications** keeps one record for each job you are pursuing: its stage, dates, notes, and the tailored resume
and cover letter you sent. The **Dashboard** counts it all up. You set every stage yourself; CareerPilot never
applies for you and never assumes you have applied.

Code: `backend/app/services/application_service.py`, `dashboard_service.py`, `backend/app/api/applications.py`.

## Tracking a job

- **From your job list:** open a job and choose **Track this job**. Its title, company, location, link and closing
  date (as the deadline) are copied in. If you already have an approved tailored resume or cover letter for the job,
  the latest one of each is linked.
- **Found somewhere else** (LinkedIn, a company site, a friend): on **Applications**, choose **Add a job found
  elsewhere** and give at least the title and company.

New applications start as **Shortlisted**.

### No duplicates

- One application per job. A job that is a copy of another listing (the same role from a different source) counts
  as the same job, so it can't be tracked twice either.
- Jobs added by hand are matched on company, title and location, ignoring capitals and spacing. "ML Intern at
  Fabrikam, Remote" and "ml intern at FABRIKAM, remote" are the same; the same title in another city is not.

Trying to add one twice shows which application already exists.

## Stages

| Group | Stage | Meaning |
| --- | --- | --- |
| Preparing | Discovered | Found it, haven't decided |
| | Shortlisted | Worth applying for |
| | Resume generated | A tailored resume is ready |
| | Ready to review | Resume and cover letter ready; final check before sending |
| In progress | Applied | You've sent the application |
| | Assessment | Online test, take-home task or similar |
| | Interview | Interviewing |
| Outcome | Offer | You have an offer |
| | Rejected | Not successful |
| | Withdrawn | You stopped |

You can move to any stage at any time, in any order.

**Applied, Assessment, Interview and Offer need your confirmation the first time.** You tick "I have submitted this
application" and give the date you applied (today by default). The API refuses these stages without
`confirm_applied: true`, and a date on its own doesn't count as confirmation. After that, moving between later stages
doesn't ask again.

**Suggestions.** When a tailored resume is linked, the page suggests **Resume generated**. When both the linked
resume and cover letter are approved, it suggests **Ready to review**. A suggestion is only a button; nothing changes
until you click it.

Tracking a job never changes the job's own **Shortlist / Not interested** state in the job list, and searching for
jobs never changes an application. The job list shows a "Tracker · *stage*" badge on tracked jobs.

## Dates and notes

| Field | Used for |
| --- | --- |
| Application deadline | Flagged **soon** within 7 days, and **passed** after it, while you're still preparing |
| Follow up on | Flagged **due** on or after the date, until the application is rejected or withdrawn |
| Interview | A local date and time, as you enter it |
| Date applied | Set when you confirm you've applied; you can correct it |
| Notes | Up to 10,000 characters: contacts, what was discussed, what to prepare |

Every change is recorded in the application's **History**: when you started tracking it, each stage move, dates set
or cleared, notes edited, and documents linked or unlinked.

## Documents sent

For jobs in your list, pick which tailored resume and cover letter you sent from the versions made for that job. Ones
made for a different job can't be linked. Jobs added by hand can't link documents, because those are made from a job
in your list.

## Finding things

- **Stage chips:** show only the stages you pick. The counts on the chips always cover everything you track.
- **Search:** title, company, location and notes.
- **Needs attention:** follow-ups due, deadlines soon or passed, and interviews in the next 7 days.
- **Sort:** recently updated (default), deadline, follow-up date, interview date, date applied, stage, or company.
  Applications without the date you sort by go last.

The filters are kept in the page address, so links such as `/applications?status=interview` work, and the
dashboard uses them.

**Stop tracking** removes the application and its history. The job, tailored resumes and cover letters are kept.

## Dashboard

The home page. Every number is counted from the local database:

| Number | Counts |
| --- | --- |
| Jobs found | Distinct listings (copies of the same listing count once) |
| New this week | Found in the last 7 days and not yet shortlisted or dismissed |
| Shortlisted | Jobs you shortlisted in the job list |
| Tracked | Applications, with how many are still open (not offer, rejected or withdrawn) |
| Applied | Applications you've confirmed as sent |
| Interviews | Applications that reached Interview (or Offer), or have an interview date, even if later rejected |
| Offers | Applications that reached Offer |

It also shows:

- **Applications by stage:** a bar and counts per stage; each stage links to the filtered tracker.
- **Coming up:** deadlines (from 3 days ago to 14 days ahead) while you're preparing, follow-ups up to 14 days ahead
  (overdue ones stay listed and are marked), and interviews in the next 14 days.
- **Recent activity:** application changes, job searches, tailored resumes and cover letters, newest first.
- A **Getting started** list when there's no profile yet, and a warning when your local AI isn't ready (job search
  and the tracker work without it).

The system checks that used to be the home page are now under **Pre-flight check**.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/applications?status=&q=&attention=&sort=&order=` | List, with filters and per-stage counts |
| POST | `/api/applications` | Track a job (`job_id`) or a job found elsewhere (`job_title`, `company`) |
| GET | `/api/applications/{id}` | One application with history, suggestion and linkable documents |
| PATCH | `/api/applications/{id}` | Change only the fields you send; `null` clears a date or link |
| DELETE | `/api/applications/{id}` | Stop tracking |
| GET | `/api/dashboard` | Dashboard numbers and lists |

Errors: `application_exists` (409, with the existing id in `details`), `confirm_applied_required` (409),
`wrong_resume_version` / `wrong_cover_letter` (422), `application_not_found` (404).

## Limitations

- Reminders appear in the app only. CareerPilot doesn't send notifications or emails (an optional extra for Phase 9).
- "Today" is your computer's date. Interview times are stored as entered, without a time zone.
- Statuses don't change by themselves: an application with a passed deadline stays where it is until you move it.
