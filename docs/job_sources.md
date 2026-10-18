# Job sources

CareerPilot only shows jobs that a real source returned. It never invents listings, never scrapes sites that forbid
it, and never applies for you. Every job keeps a link to the original listing, the name of the source, and the dates
it was posted (when the source says), first found, last seen and last checked.

## Sources

| Source | Key needed | Coverage | What CareerPilot asks for | Limits CareerPilot keeps to |
| --- | --- | --- | --- | --- |
| **Adzuna** | Free `ADZUNA_APP_ID` + `ADZUNA_APP_KEY` | UK, India, Germany, Netherlands, France, Spain, Poland, Italy, Austria, Belgium, Switzerland, US, Canada, Australia, Singapore | Each of your first 4 roles in each covered country (at most 8 requests per search), last 30 days, newest first | Same query at most once an hour; 200 requests a day |
| **Reed** | Free `REED_API_KEY` | United Kingdom | Each of your first 4 roles | Same query at most once an hour; 200 requests a day |
| **Greenhouse boards** | No | Companies you add | The full list of open jobs on each company board | Each board at most once an hour; 300 requests a day |
| **Lever boards** | No | Companies you add | The full list of open jobs on each company site | Each site at most once an hour; 300 requests a day |
| **Remotive** | No | Remote jobs | The newest 500 remote jobs | One request every 6 hours; 4 a day |
| **Arbeitnow** | No | Europe, mostly Germany | The newest 3 pages (Arbeitnow has no keyword search) | Each page at most once an hour; 48 a day |

When a query is repeated sooner than its interval, CareerPilot doesn't send it again. The search summary says the
results were fetched earlier and when. A failed request doesn't count, so it can be retried straight away.

### API details

- **Adzuna** — `GET https://api.adzuna.com/v1/api/jobs/{country}/search/1?app_id=…&app_key=…&what=…`
  ([docs](https://developer.adzuna.com/)). Results contain a description *extract* and a `redirect_url` to the
  listing. Salaries Adzuna estimated itself (`salary_is_predicted`) are labelled "(estimate)". Adzuna asks for the
  attribution “Jobs by Adzuna”, which is shown on every Adzuna job. When "Leave out senior roles" is on,
  CareerPilot also sends `what_exclude=senior lead principal staff manager head director`.
- **Reed** — `GET https://www.reed.co.uk/api/1.0/search?keywords=…` and `GET …/api/1.0/jobs/{id}`, using HTTP basic
  auth with your key as the user name and an empty password ([docs](https://www.reed.co.uk/developers/jobseeker)).
  Search results contain an extract; **Check if still open** fetches the full description.
- **Greenhouse** — `GET https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` and
  `GET …/jobs/{id}` ([docs](https://developers.greenhouse.io/job-board.html)). Public job board API, no key.
- **Lever** — `GET https://api.lever.co/v0/postings/{site}?mode=json` and `GET …/{site}/{id}?mode=json`
  ([docs](https://github.com/lever/postings-api)). Public postings API, no key. Lever doesn't return the company
  name, so the site name is shown (for example `tidewater` → “Tidewater”). Companies on Lever's EU instance
  (`jobs.eu.lever.co`) aren't supported yet.
- **Remotive** — `GET https://remotive.com/api/remote-jobs?limit=500`
  ([terms](https://github.com/remotive-com/remote-jobs-api)). Remotive asks API users to link back to the listing,
  name Remotive as the source, and not fetch more than about four times a day. Listings appear 24 hours after
  they are posted.
- **Arbeitnow** — `GET https://www.arbeitnow.com/api/job-board-api?page=N`
  ([about](https://www.arbeitnow.com/blog/job-board-api)). Many listings are in German.

Every request identifies itself with the user agent `CareerPilot/<version> (local personal job search; single
user)`. Requests go straight from your computer to the source; nothing passes through a CareerPilot server (there
isn't one).

## Getting free API keys

1. **Adzuna**: register at <https://developer.adzuna.com/>. Copy the *Application ID* and *Application Key* into
   `backend/.env` as `ADZUNA_APP_ID=` and `ADZUNA_APP_KEY=`.
2. **Reed**: register at <https://www.reed.co.uk/developers/jobseeker>. Copy the key into `backend/.env` as
   `REED_API_KEY=`.
3. Restart the backend. **Settings → Job sources** shows “Key found in backend/.env”.

Keys are read from `backend/.env` only. They are never stored in the database, never sent to the browser, and never
written to the logs (CareerPilot turns off httpx's request-URL logging because Adzuna's key is part of the URL).
`backend/.env` is excluded from git.

## Adding companies (Greenhouse and Lever)

Many companies publish their jobs through Greenhouse or Lever. Open a company's careers page and look at the job
links:

- `https://boards.greenhouse.io/acme/jobs/123` or `https://job-boards.greenhouse.io/acme` → Greenhouse board `acme`
- `https://jobs.lever.co/acme/…` → Lever site `acme`

In **Settings → Job sources** add the name, or paste the link and CareerPilot keeps just the name. If a name is
wrong, the search summary says the board doesn't exist.

Because a board response is the complete list of a company's open jobs, a job that disappears from it is marked
**closed** with the date it was noticed. It reopens automatically if it comes back.

## What happens to each listing

All of this is deterministic code in `backend/app/services/job_normalizer.py`. No language model is involved.

| Step | Rule |
| --- | --- |
| Text | HTML is converted to plain text with paragraphs and bullets; scripts and styles are dropped. |
| Title | Gender markers such as “(m/w/d)” are removed. |
| Relevance | A title is kept when it contains one of your roles (“Python Developer”) or keywords, or a role's subject word (“Python”, “Software”, “ML”…) together with a role noun (engineer, developer, intern, graduate…). |
| Level | From the title first: intern/placement/working student → *Internship*; graduate/new grad/early careers → *Graduate*; junior/jr → *Junior*; entry level/trainee/apprentice → *Entry-level*; senior/lead/principal/staff/manager/head of → *Senior*; “II” → *Mid-level*; “III” → *Senior*. Only if the title says nothing, “N+ years of experience” in the description is used. Otherwise *Level not stated*. The reason is shown on every job. |
| Senior roles | Left out at search time when “Leave out senior, lead and manager roles” is ticked. |
| Country | From the location text (country and major city names), else the source's own country. Empty if neither says. |
| Work mode | From the source's own field (Lever `workplaceType`, Arbeitnow `remote`, Remotive), then “remote”/“hybrid” in the title or location, then clear phrases such as “fully remote” or “hybrid” in the description. Empty if not stated. |
| Visa | Sentences mentioning visas, sponsorship, work permits or right to work are **quoted** as written. CareerPilot never concludes on its own that a job offers or refuses sponsorship. |
| Salary | Only what the source gives. Estimates are labelled. |
| Duplicates | `company | title | place` is normalised (legal suffixes like Ltd/GmbH, punctuation and case ignored; only the first part of the location). The same job from a second source is linked to the first and shown once, with “also on …”. Shortlisting or dismissing one updates both. |

## Freshness and closed jobs

- **Posted**: the source's posting date (Greenhouse `first_published`, Lever `createdAt`, Adzuna `created`, Reed
  `date`, Remotive `publication_date`, Arbeitnow `created_at`). Shown as “Posting date not given” when missing.
- **Found / last seen**: when CareerPilot first and most recently received the job in a search.
- **Last checked**: when **Check if still open** asked the source about this one job. Greenhouse, Lever and Reed can
  do this (a 404 means closed). Adzuna, Remotive and Arbeitnow have no single-job lookup, so the page says to open
  the listing.
- A job is treated as closed when the source says so, when it disappears from a company board, or when its closing
  date has passed. Closed jobs are hidden unless you tick “Include closed jobs”.

## Adding another source

1. Create `backend/app/services/job_sources/<name>.py` with a `JobSource` subclass: set `id`, `name`,
   `description`, `homepage`, `terms_url`, `attribution`, `coverage`, `min_interval`, `daily_cap`, and implement
   `plan()` (which requests to make) and `fetch()` (turn one response into `SourceJob` objects). Implement
   `fetch_one()` if the site can look up a single job.
2. Add the class to `SOURCE_CLASSES` in `job_sources/__init__.py`.
3. Add fixture payloads and tests in `backend/tests/` (no network access in tests).
4. Only add sources whose terms allow this use. Don't scrape sites that forbid it, and don't bypass logins,
   CAPTCHAs or rate limits.

Sites such as LinkedIn, Indeed and Glassdoor don't offer a public job search API for personal tools and forbid
scraping, so CareerPilot doesn't use them.
