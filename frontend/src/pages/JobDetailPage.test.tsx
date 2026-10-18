import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import { jobDetail } from "../test/jobFixtures";
import { JobDetailPage } from "./JobDetailPage";

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/jobs/1"]}>
      <Routes>
        <Route path="/jobs/:id" element={<JobDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );

describe("JobDetailPage", () => {
  it("shows the full listing, where it came from and how fresh it is", async () => {
    mockFetch({
      "GET /api/jobs/1": () =>
        json(
          jobDetail({
            visa_mentions: ["We can sponsor visas for this role."],
            also_listed_on: [{ id: 5, source: "reed", source_name: "Reed", source_url: "https://www.reed.co.uk/jobs/5" }],
          }),
        ),
    });
    renderPage();
    expect(await screen.findByRole("heading", { name: "Graduate Software Engineer" })).toBeInTheDocument();
    expect(screen.getByText(/Join our platform team/)).toBeInTheDocument();
    expect(screen.getByText("We can sponsor visas for this role.")).toBeInTheDocument();
    expect(screen.getByText(/doesn't guess whether a job offers sponsorship/)).toBeInTheDocument();
    expect(screen.getByText("Graduate")).toBeInTheDocument();
    expect(screen.getByText("(title says “graduate”)")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Reed" })).toHaveAttribute("href", "https://www.reed.co.uk/jobs/5");
    expect(screen.getByText("Not checked yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Apply on Greenhouse/ })).toHaveAttribute(
      "href",
      "https://job-boards.greenhouse.io/brightwave/jobs/11",
    );
    expect(screen.getByText(/never submits applications/)).toBeInTheDocument();
  });

  it("checks whether the job is still open", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/jobs/1": () => json(jobDetail()),
      "POST /api/jobs/1/check": () =>
        json({
          result: "closed",
          message: "Greenhouse boards no longer lists this job (checked 18 Oct 2026).",
          job: jobDetail({
            status: "closed",
            status_note: "Greenhouse boards no longer lists this job (checked 18 Oct 2026).",
            last_checked_at: "2026-10-18T12:00:00Z",
          }),
        }),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Check if still open" }));
    expect(await screen.findByText("This job looks closed.")).toBeInTheDocument();
    expect(screen.getByText(/no longer lists this job/)).toBeInTheDocument();
    expect(screen.queryByText("Not checked yet")).not.toBeInTheDocument();
  });

  it("explains extracts and sources that can't confirm a single job", async () => {
    mockFetch({
      "GET /api/jobs/1": () =>
        json(
          jobDetail({
            source: "adzuna",
            source_name: "Adzuna",
            attribution: "Jobs by Adzuna",
            description_is_snippet: true,
            can_check: false,
            posted_at: null,
          }),
        ),
    });
    renderPage();
    expect(await screen.findByText(/Adzuna only shares a short extract/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "read the full listing" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Check if still open" })).not.toBeInTheDocument();
    expect(screen.getByText(/Adzuna can't confirm single jobs/)).toBeInTheDocument();
    expect(screen.getByText("Not given by the source")).toBeInTheDocument();
  });

  it("shows a clear message for a job that doesn't exist", async () => {
    mockFetch({
      "GET /api/jobs/1": () =>
        json({ error: { code: "job_not_found", message: "That job isn't in your list." } }, 404),
    });
    renderPage();
    expect(await screen.findByText("That job isn't in your list.")).toBeInTheDocument();
  });
});
