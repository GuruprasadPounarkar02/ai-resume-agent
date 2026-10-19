import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ApplicationPanel } from "../components/ApplicationPanel";
import { JobCard } from "../components/JobCard";
import { application, applicationDetail, applicationList } from "../test/applicationFixtures";
import { json, mockFetch } from "../test/fetchMock";
import { job } from "../test/jobFixtures";
import { needsConfirmation } from "../utils/applicationLabels";
import { ApplicationsPage } from "./ApplicationsPage";

function renderPage(path = "/applications") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/applications" element={<ApplicationsPage />} />
        <Route path="/applications/:id" element={<p>Application page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function query(spy: { mock: { calls: unknown[][] } }, n = -1): URLSearchParams {
  const calls = spy.mock.calls.filter((c) => String(c[0]).includes("/api/applications"));
  const url = String(calls.at(n)![0]);
  return new URL(url, "http://localhost").searchParams;
}

describe("Applications page", () => {
  const items = [
    application(),
    application({
      id: 4,
      job_id: null,
      job_title: "AI Intern",
      company: "Adatum",
      status: "interview",
      status_label: "Interview",
      applied_on: "2026-10-01",
      interview_at: "2026-10-22T14:30:00",
      follow_up_on: "2026-10-15",
      follow_up_due: true,
      match_score: null,
    }),
  ];

  it("lists applications with their stage, dates and flags", async () => {
    mockFetch({ "GET /api/applications": () => json(applicationList(items)) });
    renderPage();
    const intern = (await screen.findByRole("link", { name: "AI Intern" })).closest("li")!;
    expect(within(intern).getByText("Interview", { selector: ".status-badge" })).toBeInTheDocument();
    expect(within(intern).getByText(/added by you/)).toBeInTheDocument();
    expect(within(intern).getByText(/· due/)).toBeInTheDocument();
    expect(within(intern).getByText(/14:30/)).toBeInTheDocument();
    const grad = screen.getByRole("link", { name: "Graduate Python Developer" }).closest("li")!;
    expect(within(grad).getByText("82% match")).toBeInTheDocument();
    expect(screen.getByText("2 of 2 applications")).toBeInTheDocument();
  });

  it("filters by stage from the link and the chips, and sorts", async () => {
    const user = userEvent.setup();
    const { spy } = mockFetch({ "GET /api/applications": () => json(applicationList(items)) });
    renderPage("/applications?status=interview");
    await screen.findByRole("link", { name: "AI Intern" });
    expect(query(spy).getAll("status")).toEqual(["interview"]);
    expect(screen.getByRole("checkbox", { name: /Interview 1/ })).toBeChecked();

    await user.click(screen.getByRole("checkbox", { name: /Applied 0/ }));
    expect(query(spy).getAll("status")).toEqual(["interview", "applied"]);

    await user.selectOptions(screen.getByLabelText("Sort by"), "deadline");
    expect(query(spy).get("sort")).toBe("deadline");

    await user.click(screen.getByRole("checkbox", { name: "Needs attention" }));
    expect(query(spy).get("attention")).toBe("true");

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(query(spy).getAll("status")).toEqual([]);
    expect(query(spy).get("attention")).toBeNull();
  });

  it("shows an empty state", async () => {
    mockFetch({ "GET /api/applications": () => json(applicationList([])) });
    renderPage();
    expect(await screen.findByText(/You aren't tracking any applications yet/)).toBeInTheDocument();
  });

  it("adds a job found elsewhere", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/applications": () => json(applicationList([])),
      "POST /api/applications": () => json(applicationDetail({ id: 9, job_id: null }), 201),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Add a job found elsewhere" }));
    await user.type(screen.getByLabelText("Job title"), "ML Intern");
    await user.type(screen.getByLabelText("Company"), "Fabrikam");
    await user.click(screen.getByRole("button", { name: "Add to tracker" }));
    expect(await screen.findByText("Application page")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /api/applications")!.body).toMatchObject({
      job_title: "ML Intern",
      company: "Fabrikam",
      status: "shortlisted",
      deadline: null,
    });
  });

  it("shows why a duplicate can't be added", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/applications": () => json(applicationList([])),
      "POST /api/applications": () =>
        json({ error: { code: "application_exists", message: "You're already tracking ML Intern at Fabrikam.", hint: "Open the existing application to update it." } }, 409),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Add a job found elsewhere" }));
    await user.type(screen.getByLabelText("Job title"), "ML Intern");
    await user.type(screen.getByLabelText("Company"), "Fabrikam");
    await user.click(screen.getByRole("button", { name: "Add to tracker" }));
    expect(await screen.findByText("You're already tracking ML Intern at Fabrikam.")).toBeInTheDocument();
  });
});

describe("Application panel on a job", () => {
  it("tracks the job", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({ "POST /api/applications": () => json(applicationDetail(), 201) });
    render(
      <MemoryRouter initialEntries={["/jobs/1"]}>
        <Routes>
          <Route path="/jobs/:id" element={<ApplicationPanel jobId={1} application={null} />} />
          <Route path="/applications/:id" element={<p>Application page</p>} />
        </Routes>
      </MemoryRouter>,
    );
    await user.click(screen.getByRole("button", { name: "Track this job" }));
    expect(await screen.findByText("Application page")).toBeInTheDocument();
    expect(calls[0].body).toEqual({ job_id: 1, status: "shortlisted" });
  });

  it("links to the existing application", () => {
    render(
      <MemoryRouter>
        <ApplicationPanel jobId={1} application={{ id: 3, status: "applied", status_label: "Applied" }} />
      </MemoryRouter>,
    );
    expect(screen.getByText("Applied")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in tracker" })).toHaveAttribute("href", "/applications/3");
  });
});

describe("Job card", () => {
  it("shows the tracker stage separately from the job's own state", () => {
    render(
      <MemoryRouter>
        <JobCard
          job={job({ user_state: "shortlisted", application: { id: 3, status: "interview", status_label: "Interview" } })}
          onState={() => {}}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText("Shortlisted")).toBeInTheDocument();
    const tracked = screen.getByRole("link", { name: /Tracker · Interview/ });
    expect(tracked).toHaveAttribute("href", "/applications/3");
  });
});

describe("needsConfirmation", () => {
  it("asks once, when first moving to a submitted stage", () => {
    expect(needsConfirmation("shortlisted", "applied", null)).toBe(true);
    expect(needsConfirmation("ready_to_review", "interview", null)).toBe(true);
    expect(needsConfirmation("withdrawn", "applied", "2026-10-01")).toBe(false);
    expect(needsConfirmation("applied", "interview", "2026-10-01")).toBe(false);
    expect(needsConfirmation("shortlisted", "rejected", null)).toBe(false);
  });
});
