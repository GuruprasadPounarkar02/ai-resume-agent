import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { applicationDetail } from "../test/applicationFixtures";
import { json, mockFetch } from "../test/fetchMock";
import type { ApplicationDetail } from "../types/api";
import { ApplicationPage, localToday } from "./ApplicationPage";

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/applications/3"]}>
      <Routes>
        <Route path="/applications/:id" element={<ApplicationPage />} />
        <Route path="/applications" element={<p>Tracker</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

/** A PATCH handler that merges what was sent into the fixture, like the backend. */
function patchWith(base: ApplicationDetail) {
  return (init?: RequestInit) => {
    const sent = JSON.parse(String(init?.body));
    delete sent.confirm_applied;
    const status = sent.status ?? base.status;
    return json({ ...base, ...sent, status, status_label: status[0].toUpperCase() + status.slice(1) });
  };
}

describe("Application page", () => {
  it("shows the application, documents and history", async () => {
    mockFetch({
      "GET /api/applications/3": () =>
        json(
          applicationDetail({
            resume_versions: [{ id: 7, version: 2, status: "approved" }],
            resume_version: { id: 7, version: 2, status: "approved" },
            suggestion: { status: "resume_generated", reason: "You have a tailored resume linked to this application." },
          }),
        ),
    });
    renderPage();
    expect(await screen.findByRole("heading", { name: "Graduate Python Developer" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Shortlisted" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText("Application deadline")).toHaveValue("2026-11-30");
    expect(screen.getByLabelText("Tailored resume")).toHaveValue("7");
    expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/tailored/7");
    expect(screen.getByRole("link", { name: "View job" })).toHaveAttribute("href", "/jobs/1");
    expect(screen.getByText("Started tracking as Shortlisted")).toBeInTheDocument();
    expect(screen.getByText("You have a tailored resume linked to this application.")).toBeInTheDocument();
    // Applied date only appears once you've applied.
    expect(screen.queryByLabelText("Date applied")).not.toBeInTheDocument();
  });

  it("moves to an earlier stage straight away", async () => {
    const user = userEvent.setup();
    const base = applicationDetail();
    const { calls } = mockFetch({ "GET /api/applications/3": () => json(base), "PATCH /api/applications/3": patchWith(base) });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Ready to review" }));
    expect(await screen.findByText("Moved to Ready to review.")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "PATCH /api/applications/3")!.body).toEqual({ status: "ready_to_review" });
  });

  it("asks you to confirm before marking as applied", async () => {
    const user = userEvent.setup();
    const base = applicationDetail();
    const { calls } = mockFetch({ "GET /api/applications/3": () => json(base), "PATCH /api/applications/3": patchWith(base) });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Applied" }));
    const dialog = screen.getByRole("alertdialog", { name: "Mark as Applied?" });
    expect(calls.some((c) => c.key === "PATCH /api/applications/3")).toBe(false);
    const confirm = within(dialog).getByRole("button", { name: "Confirm" });
    expect(confirm).toBeDisabled();
    expect(within(dialog).getByLabelText("Date applied")).toHaveValue(localToday());
    await user.click(within(dialog).getByRole("checkbox", { name: "I have submitted this application" }));
    await user.clear(within(dialog).getByLabelText("Date applied"));
    await user.type(within(dialog).getByLabelText("Date applied"), "2026-10-02");
    await user.click(confirm);
    expect(await screen.findByText("Moved to Applied.")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "PATCH /api/applications/3")!.body).toEqual({
      status: "applied",
      confirm_applied: true,
      applied_on: "2026-10-02",
    });
  });

  it("cancelling the confirmation changes nothing", async () => {
    const user = userEvent.setup();
    mockFetch({ "GET /api/applications/3": () => json(applicationDetail()) });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Interview" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Shortlisted" })).toHaveAttribute("aria-pressed", "true");
  });

  it("saves only the dates and notes you changed", async () => {
    const user = userEvent.setup();
    const base = applicationDetail();
    const { calls } = mockFetch({ "GET /api/applications/3": () => json(base), "PATCH /api/applications/3": patchWith(base) });
    renderPage();
    const save = await screen.findByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    await user.type(screen.getByLabelText("Follow up on"), "2026-11-05");
    await user.type(screen.getByLabelText("Notes"), "Recruiter: Sam");
    await user.click(screen.getByRole("button", { name: "Clear application deadline" }));
    await user.click(save);
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "PATCH /api/applications/3")!.body).toEqual({
      deadline: null,
      follow_up_on: "2026-11-05",
      notes: "Recruiter: Sam",
    });
  });

  it("shows the server's error", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/applications/3": () => json(applicationDetail()),
      "PATCH /api/applications/3": () =>
        json({ error: { code: "validation_error", message: "Some of the submitted values are invalid." } }, 422),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Withdrawn" }));
    expect(await screen.findByText("Some of the submitted values are invalid.")).toBeInTheDocument();
  });

  it("stops tracking", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/applications/3": () => json(applicationDetail()),
      "DELETE /api/applications/3": () => new Response(null, { status: 204 }),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Stop tracking" }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("Tracker")).toBeInTheDocument();
  });

  it("explains that hand-added jobs can't link documents", async () => {
    mockFetch({ "GET /api/applications/3": () => json(applicationDetail({ job_id: null })) });
    renderPage();
    expect(await screen.findByText(/can't be linked to a job\s+added by hand/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "View job" })).not.toBeInTheDocument();
  });
});
