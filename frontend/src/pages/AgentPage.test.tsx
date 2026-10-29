import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import type { AgentInfo, AgentIntent, AgentRun, AgentStep } from "../types/api";
import { AgentPage } from "./AgentPage";

const info: AgentInfo = {
  model: "qwen2.5:7b",
  tools: [
    {
      name: "find_jobs",
      label: "Looked through your jobs",
      description: "List saved jobs",
    },
    {
      name: "tailor_resume",
      label: "Tailored a resume",
      description: "Make a draft",
    },
    { name: "search_jobs", label: "Searched job sites", description: "Search" },
  ],
  max_tool_calls: 16,
  limits: { search_jobs: 1, tailor_resume: 5 },
};

const step = (overrides: Partial<AgentStep>): AgentStep => ({
  id: 1,
  position: 0,
  kind: "tool",
  tool: "find_jobs",
  tool_label: "Looked through your jobs",
  arguments: {},
  status: "ok",
  summary: "",
  links: [],
  created_at: "2026-10-26T09:00:00Z",
  ...overrides,
});

const run = (overrides: Partial<AgentRun> = {}): AgentRun => ({
  id: 4,
  goal: "Prepare my best match",
  status: "running",
  message: "",
  answer: "",
  model: "qwen2.5:7b",
  tool_calls: 1,
  max_tool_calls: 16,
  previous_run_id: null,
  steps: [
    step({
      arguments: { min_score: 70, levels: ["graduate"] },
      summary:
        "Found 3 jobs; best: Graduate Python Developer at Harbour Analytics (90).",
      links: [{ kind: "job", id: 1, label: "Graduate Python Developer" }],
    }),
  ],
  made: [],
  created_at: "2026-10-26T09:00:00Z",
  finished_at: null,
  ...overrides,
});

const finished = run({
  status: "completed",
  message: "Done.",
  tool_calls: 2,
  finished_at: "2026-10-26T09:03:00Z",
  answer:
    "I tailored your resume for Graduate Python Developer at Harbour Analytics.",
  steps: [
    ...run().steps,
    step({
      id: 2,
      position: 1,
      kind: "thought",
      tool: "",
      tool_label: "",
      summary: "Job 1 fits best.",
    }),
    step({
      id: 3,
      position: 2,
      tool: "tailor_resume",
      tool_label: "Tailored a resume",
      arguments: { job_id: 1 },
      summary: "Made a tailored resume (v1). Waiting for your review.",
      links: [
        {
          kind: "resume",
          id: 7,
          label: "Tailored resume v1 · Graduate Python Developer",
        },
      ],
    }),
    step({
      id: 4,
      position: 3,
      kind: "answer",
      tool: "",
      tool_label: "",
      summary: "I tailored your resume…",
    }),
  ],
  made: [
    {
      kind: "resume",
      id: 7,
      label: "Tailored resume v1 · Graduate Python Developer",
    },
  ],
});

const renderPage = () =>
  render(
    <MemoryRouter>
      <AgentPage />
    </MemoryRouter>,
  );

describe("AI agent page", () => {
  it("explains what the agent can and can't do", async () => {
    mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(null),
      "GET /api/agent/runs": () => json([]),
    });
    renderPage();
    expect(await screen.findByText("Tailored a resume")).toBeInTheDocument();
    expect(screen.getByText(/up to 5 per request/)).toBeInTheDocument();
    expect(
      screen.getByText(/Apply, submit a form or mark a job as applied/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Runs on qwen2.5:7b, on this computer."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("starts a request from an example and follows it to the answer", async () => {
    const user = userEvent.setup();
    let current: AgentRun | null = null;
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(current),
      "GET /api/agent/runs": () => json([]),
      "POST /api/agent/runs": () => {
        current = finished;
        return json(run(), 201);
      },
    });
    renderPage();
    await user.click(
      await screen.findByRole("button", { name: /Which of my saved jobs/ }),
    );
    expect(screen.getByLabelText("What should it do?")).toHaveValue(
      "Which of my saved jobs am I the strongest match for, and why?",
    );
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(calls.find((c) => c.key === "POST /api/agent/runs")!.body).toEqual({
      goal: "Which of my saved jobs am I the strongest match for, and why?",
      confirm_changes: true,
    });

    // While it works: the first step, the thinking line and a Stop button.
    expect(
      await screen.findByText(/Found 3 jobs; best: Graduate Python Developer/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("min_score: 70 · levels: graduate"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Your local model is deciding the next step/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();

    // Polling picks up the finished run.
    expect(
      await screen.findByText(
        /I tailored your resume for Graduate Python Developer/,
        {},
        { timeout: 4000 },
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Job 1 fits best.")).toBeInTheDocument();
    const review = screen.getByRole("heading", {
      name: "Waiting for your review",
    }).parentElement!;
    expect(
      within(review).getByRole("link", { name: /Tailored resume v1/ }),
    ).toHaveAttribute("href", "/tailored/7");
    expect(
      within(review).getByText(/Nothing has been approved or sent/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Stop" }),
    ).not.toBeInTheDocument();
  });

  it("stops a running request", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(run()),
      "GET /api/agent/runs": () => json([]),
      "POST /api/agent/runs/4/stop": () => json(run({ status: "stopping" })),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Stop" }));
    expect(calls.some((c) => c.key === "POST /api/agent/runs/4/stop")).toBe(
      true,
    );
    expect(
      await screen.findByText(/Stopping before the next step/),
    ).toBeInTheDocument();
  });

  it("shows refused calls and problems plainly", async () => {
    mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () =>
        json(
          run({
            status: "failed",
            message: "The model can't use tools.",
            steps: [
              step({
                tool: "approve_resume",
                tool_label: "approve_resume",
                status: "refused",
                summary: "Asked for a tool that doesn't exist; refused.",
              }),
              step({
                id: 2,
                position: 1,
                kind: "error",
                tool: "",
                tool_label: "",
                summary: "Use a model with tool calling, such as qwen2.5:7b.",
              }),
            ],
          }),
        ),
      "GET /api/agent/runs": () => json([]),
    });
    renderPage();
    expect(await screen.findByText("Refused")).toBeInTheDocument();
    expect(screen.getByText(/doesn't exist; refused/)).toBeInTheDocument();
    expect(screen.getByText("Problem")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });

  it("says when the agent didn't use any tools", async () => {
    mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () =>
        json(
          run({
            status: "completed",
            tool_calls: 0,
            steps: [],
            answer: '{"name": "search_jobs"}',
          }),
        ),
      "GET /api/agent/runs": () => json([]),
    });
    renderPage();
    expect(
      await screen.findByText(/answered without using any tools/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/qwen2.5:7b works better than coding models/),
    ).toBeInTheDocument();
  });

  it("shows CareerPilot's checks, bold text in answers, and sends replies with their context", async () => {
    const user = userEvent.setup();
    const checked = run({
      status: "completed",
      tool_calls: 1,
      answer:
        "CareerPilot check: the answer below mentions tracker entries, but the agent didn't make any.\n\nI added **Software Engineer** to your tracker.",
      steps: [
        ...run().steps,
        step({
          id: 2,
          position: 1,
          kind: "check",
          tool: "",
          tool_label: "",
          summary:
            "The agent said it added jobs to the tracker, but it hadn't.",
        }),
      ],
    });
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(checked),
      "GET /api/agent/runs": () => json([]),
      "POST /api/agent/runs": () =>
        json(run({ id: 5, previous_run_id: 4, goal: "yes" }), 201),
    });
    renderPage();
    expect(await screen.findByText("CareerPilot check")).toBeInTheDocument();
    expect(
      screen.getByText(/said it added jobs to the tracker, but it hadn't/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Software Engineer", { selector: "strong" }),
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText("Reply to the agent"), "yes");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(calls.find((c) => c.key === "POST /api/agent/runs")!.body).toEqual({
      goal: "yes",
      previous_run_id: 4,
      confirm_changes: true,
    });
    expect(
      await screen.findByText("A reply to an earlier request."),
    ).toBeInTheDocument();
  });

  it("adds the jobs a finished request listed to the tracker in one click", async () => {
    const user = userEvent.setup();
    const listed = run({
      status: "completed",
      finished_at: "2026-10-26T09:03:00Z",
      steps: [
        step({
          summary:
            "Found 3 jobs; best: Graduate Python Developer at Harbour Analytics (90).",
          links: [
            { kind: "job", id: 1, label: "Graduate Python Developer" },
            { kind: "job", id: 2, label: "AI Engineer" },
            { kind: "job", id: 3, label: "ML Engineer" },
          ],
        }),
      ],
    });
    let posts = 0;
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(listed),
      "GET /api/agent/runs": () => json([]),
      "POST /api/applications": () => {
        posts += 1;
        return posts === 2
          ? json(
              {
                error: {
                  code: "application_exists",
                  message: "You're already tracking AI Engineer.",
                },
              },
              409,
            )
          : json({ id: posts }, 201);
      },
    });
    renderPage();
    await user.click(
      await screen.findByRole("button", {
        name: "Add these jobs to your tracker (3)",
      }),
    );
    expect(await screen.findByText(/1 was already there/)).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Added 2 to your tracker; 1 was already there.",
    );
    expect(
      calls
        .filter((c) => c.key === "POST /api/applications")
        .map((c) => c.body),
    ).toEqual([{ job_id: 1 }, { job_id: 2 }, { job_id: 3 }]);
  });

  it("doesn't offer to track jobs while the agent is still working", async () => {
    mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(run()),
      "GET /api/agent/runs": () => json([]),
    });
    renderPage();
    expect(await screen.findByText(/Found 3 jobs/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Add these jobs/ }),
    ).not.toBeInTheDocument();
  });

  const intent = (overrides: Partial<AgentIntent> = {}): AgentIntent => ({
    summary: "Add your 2 best matches to your tracker",
    tasks: ["find_jobs", "track_jobs"],
    task_labels: ["look through your saved jobs", "add jobs to your tracker"],
    changes: ["track_job"],
    change_labels: ["add jobs to your tracker"],
    filters: {
      roles: ["AI"],
      location: "London",
      min_score: 70,
      posted_within_days: 7,
    },
    how_many: 2,
    all_matching: false,
    jobs: [],
    question: "",
    options: [],
    source: "model",
    direct: false,
    ...overrides,
  });

  it("shows what it understood and waits for Go ahead before changing anything", async () => {
    const user = userEvent.setup();
    const waiting = run({
      status: "waiting",
      steps: [],
      tool_calls: 0,
      message: "Check what I understood, then press Go ahead.",
      intent: intent(),
    });
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(waiting),
      "GET /api/agent/runs": () => json([]),
      "POST /api/agent/runs/4/confirm": () => json(run({ intent: intent() })),
    });
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "Here’s what I understood" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Add your 2 best matches to your tracker"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "titles with “AI” · in London · scoring 70+ · posted in the last 7 days",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/It may add jobs to your tracker/),
    ).toBeInTheDocument();
    expect(screen.getByText("Waiting for you")).toBeInTheDocument();
    expect(screen.getByLabelText("Change the request")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Go ahead" }));
    expect(calls.some((c) => c.key === "POST /api/agent/runs/4/confirm")).toBe(
      true,
    );
    expect(
      await screen.findByText(/Your local model is deciding the next step/),
    ).toBeInTheDocument();
  });

  it("asks a question and answers it with one click", async () => {
    const user = userEvent.setup();
    const asked = run({
      status: "question",
      steps: [],
      answer: "Which jobs should I add to your tracker?",
      intent: intent({
        question: "Which jobs should I add to your tracker?",
        options: ["My 5 best matches", "Jobs scoring over 80"],
        filters: {},
        how_many: null,
      }),
    });
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(asked),
      "GET /api/agent/runs": () => json([]),
      "POST /api/agent/runs": () =>
        json(run({ id: 5, previous_run_id: 4 }), 201),
    });
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "A question first" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Which jobs should I add to your tracker?"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Answer" }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "My 5 best matches" }));
    expect(calls.find((c) => c.key === "POST /api/agent/runs")!.body).toEqual({
      goal: "My 5 best matches",
      previous_run_id: 4,
      confirm_changes: true,
    });
  });

  it("remembers when you turn off asking before changes", async () => {
    const user = userEvent.setup();
    window.localStorage.removeItem("careerpilot.agent.confirmChanges");
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(null),
      "GET /api/agent/runs": () => json([]),
      "POST /api/agent/runs": () => json(run(), 201),
    });
    renderPage();
    const box = await screen.findByRole("checkbox", {
      name: /Ask me before it makes changes/,
    });
    expect(box).toBeChecked();
    await user.click(box);
    await user.type(
      screen.getByLabelText("What should it do?"),
      "Track my best match",
    );
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(calls.find((c) => c.key === "POST /api/agent/runs")!.body).toEqual({
      goal: "Track my best match",
      confirm_changes: false,
    });
    expect(
      window.localStorage.getItem("careerpilot.agent.confirmChanges"),
    ).toBe("false");
    window.localStorage.removeItem("careerpilot.agent.confirmChanges");
  });

  it("doesn't warn about unused tools for chat or answers CareerPilot gave itself", async () => {
    mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () =>
        json(
          run({
            status: "completed",
            steps: [],
            tool_calls: 0,
            answer: "I couldn’t find a saved job matching “Google”.",
            intent: intent({
              tasks: ["tailor_resume"],
              direct: true,
              changes: [],
              change_labels: [],
            }),
          }),
        ),
      "GET /api/agent/runs": () => json([]),
    });
    renderPage();
    expect(
      await screen.findByText(/I couldn’t find a saved job/),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/answered without using any tools/),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("Written by CareerPilot, from your saved jobs."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("None: it will only look and answer."),
    ).toBeInTheDocument();
  });

  it("shows what it remembers and the facts for each job", async () => {
    mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () =>
        json(
          run({
            status: "completed",
            intent: intent({
              changes: [],
              change_labels: [],
              memory: {
                excluded: [{ id: 296, label: "Software Engineering Internship 2027 at Riverlane" }],
                exclude_levels: ["internship"],
                notes: ["Not a student any more"],
              },
            }),
            steps: [
              step({
                links: [{ kind: "job", id: 9, label: "AI Engineer", detail: "Harnham · London · score 77" }],
              }),
            ],
          }),
        ),
      "GET /api/agent/runs": () => json([]),
    });
    renderPage();
    expect(await screen.findByText("Software Engineering Internship 2027 at Riverlane; internship roles")).toBeInTheDocument();
    expect(screen.getByText("Not a student any more")).toBeInTheDocument();
    expect(screen.getByText(/Harnham · London · score 77/)).toBeInTheDocument();
  });

  it("opens an earlier request from the list", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/agent": () => json(info),
      "GET /api/agent/runs/current": () => json(finished),
      "GET /api/agent/runs": () =>
        json([
          {
            id: 4,
            goal: "Prepare my best match",
            previous_run_id: null,
            status: "completed",
            message: "Done.",
            tool_calls: 2,
            made_count: 1,
            created_at: "2026-10-26T09:00:00Z",
            finished_at: "2026-10-26T09:03:00Z",
          },
          {
            id: 2,
            goal: "What's in my tracker?",
            previous_run_id: 1,
            status: "completed",
            message: "Done.",
            tool_calls: 1,
            made_count: 0,
            created_at: "2026-10-25T09:00:00Z",
            finished_at: "2026-10-25T09:01:00Z",
          },
        ]),
      "GET /api/agent/runs/2": () =>
        json(
          run({
            id: 2,
            goal: "What's in my tracker?",
            previous_run_id: 1,
            status: "completed",
            answer: "You have 3 applications.",
          }),
        ),
    });
    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "↳ What's in my tracker?" }),
    );
    await waitFor(() =>
      expect(calls.some((c) => c.key === "GET /api/agent/runs/2")).toBe(true),
    );
    expect(
      await screen.findByText("You have 3 applications."),
    ).toBeInTheDocument();
    expect(screen.getByText(/1 to review/)).toBeInTheDocument();
  });
});
