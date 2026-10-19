import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import { job, jobDetail, jobList, jobSources, matchSummary, searchResult } from "../test/jobFixtures";
import { settingsResponse } from "../test/profileFixtures";
import { JobsPage } from "./JobsPage";

const prefs = {
  ...settingsResponse,
  job_preferences: {
    ...settingsResponse.job_preferences,
    countries: ["United Kingdom", "Remote (Europe)"],
    role_categories: ["Software Engineer", "Python Developer"],
  },
};

const renderPage = () =>
  render(
    <MemoryRouter>
      <JobsPage />
    </MemoryRouter>,
  );

const baseRoutes = {
  "GET /api/settings": () => json(prefs),
  "GET /api/jobs/sources": () => json(jobSources()),
  "GET /api/jobs/searches/latest": () => json(null),
};

describe("JobsPage", () => {
  it("explains what will be searched and shows an empty state", async () => {
    mockFetch({ ...baseRoutes, "GET /api/jobs": () => json(jobList([])) });
    renderPage();
    expect(await screen.findByText(/Software Engineer, Python Developer in United Kingdom, Remote \(Europe\)/)).toBeInTheDocument();
    expect(await screen.findByText(/No jobs yet/)).toBeInTheDocument();
    expect(await screen.findByText(/Using 2 of 3 sources: Remotive, Greenhouse boards/)).toBeInTheDocument();
  });

  it("runs a search, reports each source and lists the stored jobs", async () => {
    const user = userEvent.setup();
    let searched = false;
    const { calls } = mockFetch({
      ...baseRoutes,
      "GET /api/jobs": () =>
        json(
          jobList(
            searched
              ? [
                  job(),
                  job({
                    id: 2,
                    source: "remotive",
                    source_name: "Remotive",
                    attribution: "Source: Remotive",
                    title: "Python Developer",
                    company: "Orbit Labs",
                    location: "Europe",
                    country: "",
                    work_mode: "remote",
                    remote_scope: "europe",
                    experience_level: "unknown",
                    posted_at: null,
                    has_visa_mention: true,
                  }),
                ]
              : [],
          ),
        ),
      "POST /api/jobs/search": () => {
        searched = true;
        return json(searchResult());
      },
    });
    renderPage();

    await user.click(await screen.findByLabelText("Leave out senior, lead and manager roles"));
    await user.click(screen.getByRole("button", { name: "Search now" }));

    expect(await screen.findByText("2 new jobs found")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /api/jobs/search")!.body).toEqual({ exclude_senior: false });
    const table = screen.getByRole("table");
    expect(within(table).getByText("Found 12 listings, kept 2 matching your roles.")).toBeInTheDocument();
    expect(within(table).getByText(/Add ADZUNA_APP_ID and ADZUNA_APP_KEY/)).toBeInTheDocument();
    expect(within(table).getByRole("img", { name: "Needs a key" })).toBeInTheDocument();

    expect(await screen.findByRole("link", { name: "Graduate Software Engineer" })).toHaveAttribute("href", "/jobs/1");
    const remote = screen.getByRole("link", { name: "Python Developer" }).closest("article") as HTMLElement;
    expect(remote).toHaveTextContent("Remote (Europe)");
    expect(remote).toHaveTextContent("Level not stated");
    expect(remote).toHaveTextContent("Posting date not given");
    expect(remote).toHaveTextContent("Mentions visas or sponsorship");
    const source = within(remote).getByRole("link", { name: "Source: Remotive" });
    expect(source).toHaveAttribute("rel", "noopener noreferrer");
    const apply = within(remote).getByRole("link", { name: /Apply on Remotive/ });
    expect(apply).toHaveAttribute("target", "_blank");
  });

  it("filters by country and level and sends them to the backend", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({ ...baseRoutes, "GET /api/jobs": () => json(jobList([job()])) });
    renderPage();
    await screen.findByRole("link", { name: "Graduate Software Engineer" });

    await user.selectOptions(screen.getByLabelText("Country"), "Remote (Europe)");
    await user.selectOptions(screen.getByLabelText("Level"), "graduate");
    await user.selectOptions(screen.getByLabelText("Posted"), "7");

    const last = calls.filter((c) => c.key === "GET /api/jobs").length;
    expect(last).toBeGreaterThanOrEqual(4);
    const urls = (globalThis.fetch as unknown as { mock: { calls: [string][] } }).mock.calls.map((c) => String(c[0]));
    const final = urls.filter((u) => u.startsWith("/api/jobs?")).pop()!;
    expect(final).toContain("country=Remote+%28Europe%29");
    expect(final).toContain("level=graduate");
    expect(final).toContain("posted_within_days=7");
    expect(final).toContain("state=active");
    const first = urls.find((u) => u.startsWith("/api/jobs?"))!;
    expect(first).toContain("country=United+Kingdom&country=Remote+%28Europe%29"); // "My countries" by default
    expect(screen.getAllByRole("button", { name: "Clear filters" }).length).toBeGreaterThan(0);
  });

  it("dismisses a job with undo and shortlists another", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      ...baseRoutes,
      "GET /api/jobs": () => json(jobList([job(), job({ id: 2, title: "Junior Python Developer" })])),
      "PATCH /api/jobs/1": (init) => json(jobDetail({ user_state: JSON.parse(String(init?.body)).user_state })),
      "PATCH /api/jobs/2": (init) =>
        json(jobDetail({ id: 2, user_state: JSON.parse(String(init?.body)).user_state })),
    });
    renderPage();
    const first = (await screen.findByRole("link", { name: "Graduate Software Engineer" })).closest("article")!;
    await user.click(within(first as HTMLElement).getByRole("button", { name: "Not interested" }));
    expect(await screen.findByText("“Graduate Software Engineer” moved out of this list.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Graduate Software Engineer" })).not.toBeInTheDocument();

    const second = screen.getByRole("link", { name: "Junior Python Developer" }).closest("article") as HTMLElement;
    await user.click(within(second).getByRole("button", { name: "Shortlist" }));
    expect(await within(second).findByRole("button", { name: "Remove from shortlist" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Undo" }));
    const patches = calls.filter((c) => c.key === "PATCH /api/jobs/1").map((c) => c.body);
    expect(patches).toEqual([{ user_state: "dismissed" }, { user_state: "new" }]);
  });

  it("points to jobs outside the user's countries instead of saying there are none", async () => {
    const user = userEvent.setup();
    mockFetch({
      ...baseRoutes,
      "GET /api/jobs": () =>
        json(jobList([], { facets: { countries: { Germany: 3 }, sources: {}, levels: {}, work_modes: {} } })),
    });
    renderPage();
    expect(await screen.findByText(/None of your jobs are in your countries yet. 3 jobs are in other places/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show all countries" }));
    expect(screen.getByLabelText("Country")).toHaveValue("");
  });

  it("shows match scores, sorts by best match and hides low scores by default", async () => {
    const user = userEvent.setup();
    mockFetch({
      ...baseRoutes,
      "GET /api/jobs": () =>
        json(
          jobList(
            [
              job({ match: matchSummary() }),
              job({ id: 2, title: "Junior Python Developer", match: matchSummary({ overall_score: 55, has_unmet: true }) }),
            ],
            { has_profile: true },
          ),
        ),
    });
    renderPage();
    const first = (await screen.findByRole("link", { name: "Graduate Software Engineer" })).closest("article") as HTMLElement;
    expect(within(first).getByRole("img", { name: "Match score 82 out of 100, high match" })).toBeInTheDocument();
    expect(first).toHaveTextContent("4 of 5 skills shown in your resume · 3 of 3 required");
    const second = screen.getByRole("link", { name: "Junior Python Developer" }).closest("article") as HTMLElement;
    expect(second).toHaveTextContent("A stated requirement isn't met");

    const urls = () =>
      (globalThis.fetch as unknown as { mock: { calls: [string][] } }).mock.calls
        .map((c) => String(c[0]))
        .filter((u) => u.startsWith("/api/jobs?"));
    expect(urls()[0]).toContain("sort=match");
    expect(urls()[0]).toContain("min_score=50");
    expect(screen.getByLabelText("Sort by")).toHaveValue("match");

    await user.click(screen.getByLabelText("Hide scores below 50"));
    expect(urls().at(-1)).not.toContain("min_score");
  });

  it("says when every job scores below the minimum", async () => {
    const user = userEvent.setup();
    let call = 0;
    mockFetch({
      ...baseRoutes,
      "GET /api/jobs": () => {
        call += 1;
        return json(jobList(call === 1 ? [] : [job({ match: matchSummary({ overall_score: 30 }) })], { has_profile: true }));
      },
    });
    renderPage();
    expect(await screen.findByText(/No jobs score 50 or more/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show all scores" }));
    expect(await screen.findByRole("img", { name: /Match score 30/ })).toBeInTheDocument();
  });

  it("explains that scores need a saved profile", async () => {
    mockFetch({ ...baseRoutes, "GET /api/jobs": () => json(jobList([job()], { has_profile: false })) });
    renderPage();
    expect(await screen.findByText(/Match scores appear once your profile is saved/)).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /Match score/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Best match" })).not.toBeInTheDocument();
  });

  it("shows the backend's error when listing fails", async () => {
    mockFetch({ ...baseRoutes });
    renderPage();
    expect(await screen.findByText("Can't reach the CareerPilot backend.")).toBeInTheDocument();
  });
});
