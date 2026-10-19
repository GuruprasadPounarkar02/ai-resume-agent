# Job matching

CareerPilot gives each job a **match score from 0 to 100**. The score shows how well your resume lines up with
what a listing asks for. It is **not** a prediction of being hired or of getting an interview.

The score is calculated by ordinary Python code (`backend/app/services/matching.py`) from facts that are shown to
you. The language model never produces a score. It can only help **read** a listing's requirements, and everything
it suggests is checked against the listing first.

## 1. Reading what a listing asks for

`backend/app/services/job_requirements.py`

**Rules (always, no model needed).** The description is split into sections by its headings ("Requirements",
"What you'll bring", "Nice to have", "What you'll do", "Benefits", German headings such as "Ihr Profil"…) and into
sentences. CareerPilot then picks out:

| Requirement | How it is found |
| --- | --- |
| Skills | About 120 known technical skills and their spellings (Python, PostgreSQL / Postgres, Kubernetes / k8s…), plus any non-soft skill in your own profile. Words that are also everyday words (React, Swift, Rust, Excel…) only count with a capital letter, so "we react quickly" isn't React. |
| Importance | *Preferred* if the sentence or section says nice to have, bonus, preferred, desirable, a plus, ideally, familiarity with…; *required* if it is in a requirements section or says must, required, essential, strong, experience with, knowledge of…; otherwise *mentioned*. Text in a benefits section is ignored. |
| Years of experience | "N+ years … experience" (the largest figure), with the sentence it came from. |
| Education | Sentences naming a degree, with the level (PhD, master's, bachelor's, any degree) and whether it accepts "or equivalent experience". |
| Certifications | Sentences mentioning a certification or accreditation. |
| Right to work | Sentences about right to work, visas, sponsorship, security clearance, BPSS, citizenship. |
| Location conditions | Sentences such as "based in", "relocate", "on-site", "2 days a week in the office". |
| Languages | Spoken languages mentioned with fluent, native, business-level, C1… A listing written mostly in German is flagged as probably needing German. |
| Responsibilities | Bullet points in a "What you'll do" section. |

**With your local model (optional).** On a job's page, **Read requirements with AI** sends the listing to your
model in Ollama, wrapped as untrusted data, and asks for the same lists. Then:

- A skill is kept only if it appears in a sentence of the listing. A sentence that tries to instruct the model
  ("ignore previous instructions…", "say the candidate is a perfect match") doesn't count.
- Other items (education, right to work, responsibilities…) are kept only if most of their words appear together
  in one sentence of the listing that isn't such an instruction.
- A number of years is kept only if that number appears next to "year" in the listing.
- The model can **add** items and upgrade a skill from "mentioned" to "required" or "preferred". It can't remove
  anything the rules found.
- The page says how many suggestions were discarded.

Requirements are stored with the job and re-read automatically if the description changes (for example when
**Check if still open** replaces a Reed extract with the full text).

## 2. Your evidence

For each skill the listing names, CareerPilot looks in this order:

1. **Your profile and resume.** A skill marked as found in your resume, or listed as a technology in an experience
   or project entry. If none of those has it, the resume text itself is searched. → **confirmed**, with the line
   and section it was found in.
2. **A more specific skill that proves it.** For example PostgreSQL proves SQL, PyTorch proves Machine Learning,
   LangChain proves LLMs. → **confirmed**, "shown by PostgreSQL".
3. **A skill you confirmed yourself** in the profile editor that isn't in your resume. → **partial**.
4. **A closely related skill** (MySQL for PostgreSQL, Azure for AWS, Vue.js for React…). → **partial**, "related:
   your resume shows …".
5. Otherwise → **no evidence in your profile**. That is never treated as proof that you lack the skill.

## 3. The score

```
overall = skills × 40% + experience × 30% + role fit × 20% + location × 10%
```

Each part is scored from 0 to 100. The weights can be changed in **Settings** (they must add up to 100). These
defaults are a starting point, not a validated measure of hiring success.

| Part | Calculation |
| --- | --- |
| **Skills** | Each skill earns credit: confirmed 1, partial 0.6 (you confirmed it) or 0.5 (related skill), no evidence 0. Required skills count 3×, preferred and mentioned 1×. Score = earned ÷ possible × 100. |
| **Experience and projects** | 70%: how strongly the matched skills are backed by your experience (Experience section 1.0, Projects 0.8, only listed elsewhere 0.4, only confirmed by you 0.2, half for related skills). 30%: your months of work experience (overlaps counted once) against the years asked for, capped at 100. If the listing doesn't ask for years, that part is 100. |
| **Role and level** | Title (up to 50): matches one of your roles or keywords 50, close (subject word + role noun, e.g. "Python" + "engineer") 35, otherwise 10. Level (up to 50): a level you chose 50, another early-career level 35, not stated 30, mid-level 15, senior 0. |
| **Location and work mode** | Place (up to 60): one of your countries, or remote in a region you chose, 60; country not stated 25; elsewhere 0. Work mode (up to 40): one you chose 40, not stated 20, otherwise 0. |

**Little to go on.** If a listing names no skills, the skills part is a neutral 50 and is marked as such. If it
names very few (less than the weight of two required skills), the skills and evidence results are pulled towards
50 in proportion. This stops one lucky match on a three-line extract from scoring 100.

**Confidence** is shown with every score:

- *low*: the listing is an extract (Adzuna, Reed search results) or shorter than about 500 characters;
- *medium*: requirements were read with rules only;
- *high*: requirements were also read with your local model.

## 4. Requirements to check (kept out of the score)

Hard requirements are listed separately and never folded into the number:

| Check | Statuses |
| --- | --- |
| Degree level | *met* / *partly met* (if the listing accepts equivalents or only prefers it) / *not met* / *unknown* (no degree in your profile) |
| Years of experience | *met*, *partly met* (at least half the years), *not met* |
| Right to work, sponsorship, security clearance | always *check yourself*. CareerPilot doesn't know or store your immigration or right-to-work status. |
| Languages | *met* (English, because your resume is in English; or a language in your profile), *unknown* if your profile doesn't list it, *check* when inferred from a German-language listing |
| Certifications | *met* if one in your profile looks related, otherwise *unknown* |
| Location conditions | *check yourself* |

A job card shows "A stated requirement isn't met" or "Has conditions to check" so you can see these at a glance.

## 5. Explanations and suggestions

Each match lists:

- every skill with its status, the line from your resume and the sentence from the listing;
- the components table: score × weight = points, adding up to the overall score;
- reasons (strengths, gaps, unmet requirements, low role or location fit);
- suggested actions, such as adding a skill you really have to your profile with a resume line that shows it,
  explaining related experience instead of claiming the exact skill, reading right-to-work conditions, or opening
  the full listing when the score is based on an extract.

CareerPilot never suggests adding a skill you don't have.

## 6. When scores update

Scores are stored in the `job_matches` table with a fingerprint of everything they depend on: your profile, your
master resume text, your preferences, the weights, the job's requirements and fields, and the scoring version.
Whenever one changes, the affected scores are recalculated the next time you open the job list or a job. A stored
score is never shown out of date. Scores need a profile: until you have one, jobs are listed without scores.

## Limitations

- Skill matching is by name. A listing that describes a skill without naming it ("container orchestration") isn't
  matched to Kubernetes unless the model reads it that way and the word appears in the listing.
- Related-skill groups are hand-written and cover common technologies only.
- Years of experience are worked out from the dates in your profile's experience entries. Entries without dates
  aren't counted.
- Listings that are mostly marketing text, or only an extract, give little to compare. Check the confidence note.
- The score measures overlap with stated requirements. It can't judge the quality of your experience, the
  competition for a role, or anything the listing doesn't say.
