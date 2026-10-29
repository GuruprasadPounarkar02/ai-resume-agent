# The AI agent

On the **AI agent** page you describe what you want in your own words. Your local model then decides, step by step,
which CareerPilot tools to use, looks at each result and decides what to do next. You see every step as it happens,
and everything it makes waits for your review. **It never approves, applies or submits anything.**

Code: `backend/app/services/agent_service.py` (the loop and the guardrails), `agent_tools.py` (the tools),
`llm_service.py` (`chat_with_tools`), `frontend/src/pages/AgentPage.tsx`.

## Examples

- "Find graduate Python roles I match well and prepare the best two for my review."
- "Search for new jobs, then add anything scoring over 80 to my tracker."
- "Which of my saved jobs am I the strongest match for, and why?"
- "What's waiting in my tracker, and what should I do next?"

## How it works

### 1. It understands your request first

Before any tool runs, your request is turned into a short form: what to do, the filters (title words, company,
place, score, how recent, levels to include or leave out), how many jobs, which job you mean, and which changes
the request allows. Small models fill in a form far more reliably than they plan and report in free text, and
CareerPilot checks the form in code (`agent_intent.py`):

- Numbers in your own words win: "scoring over 75", "5 jobs", "this week" override the model's reading.
- A change (tracker entries, tailored resumes, letters) is only allowed when your words ask for it. If the model
  reads "what's in my tracker?" as "add to tracker", nothing can be added.
- A job you name ("the ML Engineer job at Sanderson"), one from the earlier list ("the second one") or a job
  number ("job 55") is looked up in your saved jobs by CareerPilot, tracked jobs included. If none matches, you're
  told plainly and the model never runs; if several match, it asks which.
- A change with nothing saying which jobs ("add jobs to tracker") becomes a question with one-click answers, rather
  than a guess.

The page shows this as **Here's what I understood**. If the request makes changes and **Ask me before it makes
changes** is ticked (it is unless you untick it), the agent waits: press **Go ahead**, **Cancel**, or reply to
change it ("only 3"). Questions run straight away. If the model can't fill in the form, the request is read from
your words alone and the page says so.

### 2. Common requests run a fixed plan

When the model has said what is asked, the most common requests are carried out by CareerPilot itself, with the
same checks and limits as the model's own tool calls:

| Request | Plan |
| --- | --- |
| "What's in my tracker?" | list the tracker |
| "Find AI jobs in London posted this week" | look through saved jobs with those filters |
| "Search for new jobs" | search the job sites, then list what matches |
| "How well do I match job 55?" | explain that match |
| "Add my 5 best Python matches to my tracker" | find them, then add them in one go |
| "Prepare applications for my best two" | find them, tailor a resume and write a letter for each, add them to the tracker |

The model then writes the reply from the results (job numbers and names in it are checked as below). Anything
else, or a request the model couldn't classify, goes to the step-by-step agent.

### Working memory in a conversation

Replies remember what you've ruled out and what you've said, and CareerPilot enforces it in code:

- "Forget that one" leaves out the job just discussed, from every later list and every change.
- "No internships", "not senior" leave those out from then on.
- Things you say about yourself ("I'm not a student any more") are passed on to the agent.

**Here's what I understood** shows them under **Leaving out** and **Keeping in mind**. "Now add them to my
tracker" means the jobs just shown. A new request typed at the top starts with an empty memory.

### 3. Otherwise it works step by step

```
your goal ──► local model (with the tool definitions)
                 │ asks to call tools            ▲ results (compact JSON)
                 ▼                               │
          CareerPilot checks each call: known tool? valid arguments? within the limits?
                 │ yes                    │ no → the refusal goes back to the model
                 ▼
          runs the tool (the same code as the buttons in the app) and records a step
                 ...repeat until the model answers without calling a tool
```

This is tool calling (also called function calling): the model never runs anything itself. It can only ask for one
of the tools below, and CareerPilot decides whether to run it.

## The tools

| Tool | What it does | Limit per request |
| --- | --- | --- |
| `get_profile` | Reads your skills, experience and saved job preferences | — |
| `search_jobs` | Searches your enabled job sites (the same search as **Search now**) | 1 |
| `find_jobs` | Lists saved jobs, best match first, with their scores; can filter by company, words in the title ("AI"), country, how recently posted, level and score. Looking up a company also finds jobs already in your tracker | — |
| `get_match` | Explains one match: score, skills shown and not shown, checks for you | — |
| `tailor_resume` | Makes a **draft** tailored resume, with the usual claim checks | 5 |
| `draft_cover_letter` | Writes a **draft** cover letter, with the usual sentence checks | 5 |
| `track_job` | Adds jobs to your tracker, one or several in one call, linking the drafts made for them | 10 jobs |
| `list_tracked` | Lists your applications and what still needs doing | — |

There is deliberately no tool to approve a document, mark a job as applied, open or submit a form, delete anything or
change your settings, so the agent can't do those whatever it is told.

## Guardrails

All of these are enforced in code, not left to the model:

- **Only these tools exist.** A request for any other tool is refused, and the refusal is shown to you and to the
  model.
- **Arguments are checked** with the same validation as the rest of the app. Invalid ones are sent back with the
  reason, so the model can correct itself.
- **Limits:** 16 tool calls per request, 4 at a time, 12 model turns, and the per-tool limits above. At the limit,
  the model is asked for its summary without tools.
- **No repeated work:** calling the same tool with the same details again reuses the earlier result.
- **Only job numbers it has been shown:** a tool can only be given a job id that a result in this
  request (or the one you're replying to) showed. Small models guess ids such as 12345 when they
  can't find a job, and a guess can be a real but different job, so guesses are refused and the
  agent is told to look the job up first.
- **Only the places you asked for:** small models sometimes fill in a country nobody mentioned ("United States"
  for a UK job seeker). A country the agent gives is used only if your request names it, or a city or short name
  for it ("London", "UK"), or it's one of your saved countries; otherwise your saved countries are
  used, and the step says so.
- **Checks still apply:** tailored resumes block claims your resume doesn't support, cover letters lose unsupported
  sentences, and match scores come from the deterministic scorer, not from the model.
- **Untrusted text:** results sent to the model are short JSON fields (titles cut to 100 characters, no full
  descriptions), and the instructions tell the model that text from listings is data, not instructions.
- **Facts on every job:** jobs listed in a step show company, place, score and tracker stage, written by
  CareerPilot from your data, not by the model.
- **What you see is written by CareerPilot:** each step's line ("Made a tailored resume (v1) … 2 blocked by the claim
  check") is built from the tool's result, not from what the model says. The final answer is the model's own words,
  and the page says so.
- **Stop** takes effect before the next model call or tool. Anything already made is kept: it's a draft waiting for
  you anyway.
- **One thing at a time:** the agent doesn't start while applications are being prepared, preparing and deleting
  data wait while the agent works, and only one agent request runs at once.

## Answers are checked against what was done

**Only what you asked for is ever carried out.** The checks below can send the agent back to finish
work you asked for. They never turn a mention of something else into an action: if a question's
answer says "I've tailored your resume", the answer is corrected, and no resume is made.

Small models sometimes stop early ("Would you like me to tailor your resume?") or claim work they never did ("I've
added these jobs to your tracker" without adding any). Before an answer is accepted, CareerPilot compares it with the
steps that actually ran (`agent_checks.py`):

- **Asked for but not done:** if your request asks for tailored resumes, cover letters or tracker entries ("prepare 3
  applications", "add every job over 80 to my tracker") and none were made, the agent is sent back to do it, and told
  not to ask for permission you already gave.
- **Claimed but not done:** if the answer says it made something no tool made, the agent is told so and asked to
  actually do it.
- **Fewer than asked for:** "shortlist 10 AI jobs and add them to my tracker" asks for ten; "add every job over 80"
  asks for all the jobs the agent listed. Tracking one and stopping counts as not finished.
- **Told exactly what to do:** when the agent is sent back, it's given the exact call with the job ids from its own
  results (`call track_job with {"job_ids": [55, 192, 64]}`), and offered only that tool for the next step. Small
  models follow that far better than "add the jobs that fit".
- Each of these shows as a **CareerPilot check** step. After two tries, an answer that still claims work that wasn't
  done is shown with a correction at the top, so you're never told something happened when it didn't. If it did
  fewer than you asked for, the answer says how many ("added 3 of the 10 jobs you asked for").
- Asks you rule out don't count: "add them to my tracker, no need to create a tailored resume or cover letter"
  asks only for tracker entries.

The checks match words, not meaning, so a question such as "what's in my tracker?" is answered normally. When
nothing matched (the agent looked and found no jobs), it isn't sent back. "Ok, forget that one and
show me others" is a new request; only a short, plain "yes" takes up an offer from the earlier answer.

**The final answer is checked too.** Before you see it, CareerPilot looks for:

- job numbers no step returned ("New Job ID: 709"),
- job titles shown in bold that match nothing the steps found,
- things the agent can't do said as done ("I've updated your preferences", "applied", "deleted"),
- work it says it did that didn't happen.

If it finds any, the agent is asked once to rewrite the answer from the results, and that shows as a
**CareerPilot check** step. If the rewrite still says them, the answer is shown with a note saying
exactly what isn't true.

**Finishing it yourself:** under every **Looked through your jobs** step of a finished request there's an **Add these
jobs to your tracker** button. One click shortlists all the jobs that step listed (jobs already tracked are left as
they are), so a model that won't make the call never leaves you stuck.

## Replying to the agent

Under a finished request, **Reply to the agent** continues the conversation: "yes", "do that for the top two",
"now write the cover letters too", "add these 10 jobs to my tracker". The agent sees your earlier request, a record
of what was really done (written by CareerPilot, with the job ids), and its earlier answer, and the checks know
which jobs the earlier request listed. A plain "yes" to "Would you like me to tailor your resume?"
counts as asking for it. Typing in the box at the top starts a fresh request with no memory of earlier ones.

## Choosing a model

The agent needs a model that supports tool calling in Ollama, such as `qwen2.5:7b` (recommended) or `llama3.1:8b`.
If your model doesn't, the request stops with a message saying so. Some models, especially coding models such as
`qwen2.5-coder`, write the tool call as JSON text instead of using Ollama's tool field; CareerPilot recognises those
calls (only for the tools it offered) and runs them through the same checks. If a request finishes without using any
tools, the page says so. Check yours with the optional test:

```bash
RUN_OLLAMA_TESTS=1 pytest -m ollama   # includes a tool-calling check
```

Small models can choose oddly: they may look at more jobs than needed or stop early. The limits keep that cheap, and
every step is visible. A request that tailors resumes and writes letters takes a few minutes per job with a 7B model.

## Privacy

Everything runs on your computer. The agent uses only your local model and the local database; the only network
access is `search_jobs`, which asks the same job sites as **Search now**. Your requests and every step are saved, so
you can look back at them; they're included in **Download my data** and removed by **Delete everything**. Logs record
run ids, tool names and outcomes, never what you asked or what the model wrote.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/agent` | The tools, their limits and the model in use |
| POST | `/api/agent/runs` | Start a request: `{"goal": "...", "confirm_changes": true}`, or reply to one: `{"goal": "yes", "previous_run_id": 4}` |
| POST | `/api/agent/runs/{id}/confirm` | Go ahead with a request waiting for you (status `waiting`) |
| GET | `/api/agent/runs/current` | The latest request, with every step and what it made |
| GET | `/api/agent/runs`, `/api/agent/runs/{id}` | Recent requests, one request |
| POST | `/api/agent/runs/{id}/stop` | Stop before the next step, or cancel a request that's waiting |

A run's status is `running`, `stopping`, `stopped`, `completed` or `failed`, or `waiting` (for Go ahead) or
`question` (its answer is a question for you; reply with `previous_run_id`). `intent` holds what was understood.
