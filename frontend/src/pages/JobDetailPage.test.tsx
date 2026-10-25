import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import { jobDetail, match } from "../test/jobFixtures";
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
            also_listed_on: [
              { id: 5, source: "reed", source_name: "Reed", source_url: "https://www.reed.co.uk/jobs/5", location: "London" },
              {
                id: 6,
                source: "greenhouse",
                source_name: "Greenhouse boards",
                source_url: "https://job-boards.greenhouse.io/brightwave/jobs/12",
                location: "Ilford, United Kingdom",
              },
            ],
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
    // The same advert posted for another town on the same site is listed by its location.
    expect(screen.getByText("Same advert, other locations")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ilford, United Kingdom" })).toHaveAttribute(
      "href",
      "https://job-boards.greenhouse.io/brightwave/jobs/12",
    );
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

  it("explains the match score, evidence and requirements to check", async () => {
    mockFetch({
      "GET /api/jobs/1": () => json(jobDetail()),
      "GET /api/jobs/1/match": () => json(match()),
    });
    renderPage();
    expect(await screen.findByRole("img", { name: "Match score 74 out of 100, medium match" })).toBeInTheDocument();
    expect(screen.getByText(/not a prediction of being hired/)).toBeInTheDocument();
    expect(screen.getByText("2 of 4 skills shown in your resume · 2 of 3 required")).toBeInTheDocument();

    const table = screen.getByRole("table", { name: "Score components" });
    expect(within(table).getByText("You have 3 of the 4 skills.")).toBeInTheDocument();
    expect(within(table).getByText("74")).toBeInTheDocument();

    expect(screen.getByText("Shown in your resume (2)")).toBeInTheDocument();
    expect(screen.getByText("Partly shown (1)")).toBeInTheDocument();
    expect(screen.getByText("No evidence in your profile (1)")).toBeInTheDocument();
    expect(screen.getByText("Stored data in PostgreSQL")).toBeInTheDocument();
    expect(screen.getByText(/That doesn't mean you don't have it/)).toBeInTheDocument();

    expect(screen.getByText("Not met")).toBeInTheDocument();
    expect(screen.getByText("Check yourself")).toBeInTheDocument();
    expect(screen.getByText(/doesn't know or store your right-to-work status/)).toBeInTheDocument();
    expect(screen.getByText("Gap: Kubernetes is required and not in your profile.")).toBeInTheDocument();
  });

  it("reads requirements with AI on request", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/jobs/1": () => json(jobDetail()),
      "GET /api/jobs/1/match": () => json(match()),
      "POST /api/jobs/1/match": () =>
        json(
          match({
            overall_score: 79,
            requirements: { ...match().requirements, method: "rules+ai", model: "qwen2.5:7b", ai_discarded: 2 },
          }),
        ),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Read requirements with AI" }));
    expect(await screen.findByRole("img", { name: /Match score 79/ })).toBeInTheDocument();
    expect(screen.getByText(/read with rules and qwen2.5:7b/)).toBeInTheDocument();
    expect(screen.getByText(/2 suggestions were left out because they aren't in the listing/)).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /api/jobs/1/match")!.body).toEqual({ use_ai: true });
    expect(screen.getByRole("button", { name: "Read again with AI" })).toBeInTheDocument();
  });

  it("explains that scores need a profile", async () => {
    mockFetch({
      "GET /api/jobs/1": () => json(jobDetail()),
      "GET /api/jobs/1/match": () =>
        json(
          {
            error: {
              code: "no_profile",
              message: "There's no profile to match jobs against yet.",
              hint: "Upload your resume on the Resume profile page.",
            },
          },
          409,
        ),
    });
    renderPage();
    expect(await screen.findByText("There's no profile to match jobs against yet.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Resume profile" })).toHaveAttribute("href", "/profile");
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
