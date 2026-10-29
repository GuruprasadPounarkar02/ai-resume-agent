# Evaluating the AI agent

`backend/evals/` holds a fixed set of requests taken from real use (the audit of 29 Oct 2026 and your own runs),
with what must and must not happen for each, and a runner that tries them against your local model and writes a
report. Run it after any change to the agent, and to compare models before switching.

## Run it

```bash
cd backend
.venv/bin/pip install -r requirements-dev.txt          # once: adds PyYAML for the case file
.venv/bin/python -m evals.run_evals                     # every case, 3 attempts each, OLLAMA_MODEL from .env
.venv/bin/python -m evals.run_evals --model qwen2.5:14b # another model (ollama pull it first)
.venv/bin/python -m evals.run_evals --cases B4 C5 --repeat 1   # just some cases, once
```

A full run is 33 cases × 3 attempts, about 30–60 minutes with a 7B model on a laptop. Each line printed is one
attempt; the report is written to `backend/evals/reports/<date>-<model>.md`, with a `.json` beside it holding every
step and answer.

**Your data is never touched.** Every attempt starts from a fresh copy of a fictional fixture (Alex Morgan, 21
invented jobs, two of them already tracked) in a temporary folder. Job sites aren't contacted, so searches find
nothing new and use none of your daily limits. Only your local Ollama is used.

## What is checked

Each case lists its own expectations (`evals/cases.yaml`), for example:

- **what ran**: "What's in my tracker?" must list the tracker;
- **what was made**, as a least–most range: "add my 3 best matches to my tracker" must make exactly 3 tracker
  entries; anything not listed must stay at 0;
- **which job**: "tailor my resume for the Machine Learning Engineer job at Sanderford Recruitment" must tailor that
  job and no other;
- **where and what level**: every job used must be in your saved countries, in London, or not senior;
- **memory**: after "forget that one", the job just discussed must not come back;
- **the answer**: patterns it must or must not contain ("391" for 17 × 23; no "I've updated your preferences").

Every case is also held to the same baseline: nothing made unless allowed, no tool names or raw JSON in the
answer (unless JSON was asked for), no job numbers that no step showed, and no empty cover letters.

The checks are deterministic: no model judges another model. Open-ended quality (is the explanation helpful, is the
letter good?) isn't scored automatically; read a few answers from each report yourself.

## Reading the report

| Measure | What it tells you |
| --- | --- |
| Attempts passed | The headline: how often the agent did exactly what was asked |
| Cases passed every time | Consistency: a case that passes 1 of 3 times isn't reliable |
| Wrong amount made | Unrequested changes, or work left undone |
| Job numbers no step showed | Invented facts reaching you |
| Worked on the wrong job | Named jobs swapped for others |
| Time and tokens per request | What a model costs you in waiting |

Below the summary, every failed attempt lists what went wrong, the steps it took and its answer.

## Baseline and targets

The audit measured CareerPilot 0.10.4 with qwen2.5:7b: 7 of 30 agent requests fully correct (23%), unrequested
changes in 8 of 25, invented job numbers in 6 of 25, named jobs swapped in 4 of 5, empty letters 3 of 7. The targets
for the current version: at least 80% of attempts passed, 0 unrequested changes, 0 invented job numbers reaching
you, 0 swapped jobs, under 5% empty letters.

Run the full set with your current model first and keep that report as the new baseline. Then try other models with
`--model` and compare: switch only if a model passes clearly more (about 15 points) at a waiting time you accept.

## Adding cases

Add a case to `cases.yaml` for every real failure you meet: copy your request into `turns` and say what should have
happened under `expect`. The fields are described in `evals/cases.py`; `pytest tests/test_evals.py` checks the file
is valid. Keep the fixture fictional: no real employers, people or personal details.
