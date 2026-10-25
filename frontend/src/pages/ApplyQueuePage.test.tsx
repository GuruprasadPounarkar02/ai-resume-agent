import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { application, applicationList, fillReport, prepRun, preview } from "../test/applicationFixtures";
import { json, mockFetch } from "../test/fetchMock";
import { ApplyQueuePage, estimate } from "./ApplyQueuePage";

const renderPage = () =>
  render(
    <MemoryRouter>
      <ApplyQueuePage />
    </MemoryRouter>,
  );

const review = application({
  id: 3,
  status: "resume_generated",
  status_label: "Resume generated",
  resume_choice: "tailored",
  resume_version: { id: 7, version: 1, status: "draft" },
  cover_letter: { id: 9, version: 1, status: "draft" },
  readiness: { state: "needs_review", resume: "draft", letter: "draft", todo: ["a", "b"] },
});
const ready = application({ id: 4, job_title: "AI Intern", company: "Adatum" });
const applied = application({
  id: 5,
  job_title: "Data Analyst",
  status: "applied",
  status_label: "Applied",
  applied_on: "2026-10-20",
  readiness: { state: "applied", resume: "ready", letter: "none", todo: [] },
});

describe("Apply queue", () => {
  it("previews the jobs and starts a run with the chosen settings", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/prep-runs/current": () => json(null),
      "GET /api/applications": () => json(applicationList([])),
      "POST /api/prep-runs/preview": () => json(preview),
      "POST /api/prep-runs": () => json(prepRun(), 201),
    });
    renderPage();
    expect(await screen.findByText(/leaving out 1 already in your tracker/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Junior Backend Engineer" })).toHaveAttribute("href", "/jobs/2");

    await user.click(screen.getByRole("radio", { name: /My original resume/ }));
    await user.click(screen.getByRole("checkbox", { name: "Graduate" }));
    await user.click(screen.getByRole("checkbox", { name: /Write a cover letter/ }));
    await waitFor(() => {
      const last = calls.filter((c) => c.key === "POST /api/prep-runs/preview").at(-1)!;
      expect(last.body).toMatchObject({ resume_mode: "original", levels: ["graduate"], cover_letter: false });
    });
    await user.click(screen.getByRole("button", { name: "Prepare 2 applications" }));
    expect(calls.find((c) => c.key === "POST /api/prep-runs")!.body).toMatchObject({
      min_score: 70,
      limit: 10,
      resume_mode: "original",
      levels: ["graduate"],
      cover_letter: false,
      use_ai: true,
    });
    expect(await screen.findByRole("heading", { name: "Preparing applications" })).toBeInTheDocument();
  });

  it("shows progress and stops a run", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/prep-runs/current": () => json(prepRun()),
      "GET /api/applications": () => json(applicationList([review])),
      "POST /api/prep-runs/preview": () => json(preview),
      "POST /api/prep-runs/1/stop": () => json(prepRun({ status: "stopping", message: "Stopping before the next step…" })),
    });
    renderPage();
    const panel = await screen.findByRole("region", { name: "Preparing applications" });
    expect(within(panel).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "1");
    expect(within(panel).getByText(/1 of 3 done/)).toBeInTheDocument();
    expect(within(panel).getByText(/now:/)).toHaveTextContent("now: Junior Backend Engineer — Tailoring your resume");
    // Can't start another while one runs.
    expect(await screen.findByRole("button", { name: /Prepare 2 applications/ })).toBeDisabled();
    await user.click(within(panel).getByRole("button", { name: "Stop" }));
    expect(calls.some((c) => c.key === "POST /api/prep-runs/1/stop")).toBe(true);
    expect(await within(panel).findByRole("button", { name: "Stopping…" })).toBeDisabled();
  });

  it("continues a stopped run", async () => {
    const user = userEvent.setup();
    const stopped = prepRun({ status: "stopped", can_continue: true, current: null, counts: { pending: 2, working: 0, done: 1, skipped: 0, failed: 0 } });
    const { calls } = mockFetch({
      "GET /api/prep-runs/current": () => json(stopped),
      "GET /api/applications": () => json(applicationList([])),
      "POST /api/prep-runs/preview": () => json(preview),
      "POST /api/prep-runs/1/continue": () => json(prepRun()),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Continue (2 left)" }));
    expect(calls.some((c) => c.key === "POST /api/prep-runs/1/continue")).toBe(true);
    expect(await screen.findByRole("heading", { name: "Preparing applications" })).toBeInTheDocument();
  });

  it("sorts applications into review, ready and applied", async () => {
    mockFetch({
      "GET /api/prep-runs/current": () => json(null),
      "GET /api/applications": () => json(applicationList([review, ready, applied])),
      "POST /api/prep-runs/preview": () => json(preview),
    });
    renderPage();
    const reviewCol = await screen.findByRole("region", { name: "Needs your review" });
    expect(within(reviewCol).getByRole("link", { name: "Graduate Python Developer" })).toBeInTheDocument();
    const links = within(reviewCol).getAllByRole("link", { name: "review and approve" });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/tailored/7", "/letters/9"]);
    expect(within(reviewCol).getByRole("button", { name: "Send my original resume instead" })).toBeInTheDocument();
    const readyCol = screen.getByRole("region", { name: "Ready to apply" });
    expect(within(readyCol).getByRole("button", { name: "Open and fill" })).toBeInTheDocument();
    const appliedCol = screen.getByRole("region", { name: "Applied" });
    expect(within(appliedCol).getByText(/applied/)).toBeInTheDocument();
    expect(within(appliedCol).queryByRole("button")).not.toBeInTheDocument();
  });

  it("opens and fills, then records the submission", async () => {
    const user = userEvent.setup();
    let list = [ready];
    const { calls } = mockFetch({
      "GET /api/prep-runs/current": () => json(null),
      "GET /api/applications": () => json(applicationList(list)),
      "POST /api/prep-runs/preview": () => json(preview),
      "POST /api/applications/4/fill": () => json(fillReport),
      "PATCH /api/applications/4": () => {
        list = [{ ...ready, status: "applied", readiness: { ...ready.readiness, state: "applied" } }];
        return json({ ...ready, status: "applied" });
      },
    });
    renderPage();
    const readyCol = await screen.findByRole("region", { name: "Ready to apply" });
    await user.click(within(readyCol).getByRole("button", { name: "Open and fill" }));
    expect(await within(readyCol).findByText(fillReport.message)).toBeInTheDocument();
    expect(within(readyCol).getByText("Will you require visa sponsorship?")).toBeInTheDocument();
    expect(within(readyCol).getByText(/Nothing has been sent/)).toBeInTheDocument();

    await user.click(within(readyCol).getByRole("button", { name: "I submitted it" }));
    const mark = within(readyCol).getByRole("button", { name: "Mark as applied" });
    expect(mark).toBeDisabled();
    await user.click(within(readyCol).getByRole("checkbox", { name: /I have submitted this application/ }));
    await user.click(mark);
    await waitFor(() =>
      expect(calls.find((c) => c.key === "PATCH /api/applications/4")!.body).toMatchObject({
        status: "applied",
        confirm_applied: true,
      }),
    );
    expect(await screen.findByRole("region", { name: "Applied" })).toHaveTextContent("AI Intern");
  });

  it("explains why a run can't start", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/prep-runs/current": () => json(null),
      "GET /api/applications": () => json(applicationList([])),
      "POST /api/prep-runs/preview": () => json(preview),
      "POST /api/prep-runs": () =>
        json({ error: { code: "ollama_not_ready", message: "Your local AI isn't ready: Could not connect to Ollama.", hint: "Start Ollama." } }, 409),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Prepare 2 applications" }));
    expect(await screen.findByText("Your local AI isn't ready: Could not connect to Ollama.")).toBeInTheDocument();
  });

  it("estimates how long a run takes", () => {
    const base = { min_score: 70, limit: 10, levels: [], resume_mode: "tailored" as const, cover_letter: true, use_ai: true };
    expect(estimate(4, base)).toContain("14 minutes");
    expect(estimate(4, { ...base, resume_mode: "original", cover_letter: false })).toContain("no model");
    expect(estimate(4, { ...base, use_ai: false })).toContain("few seconds");
  });
});
