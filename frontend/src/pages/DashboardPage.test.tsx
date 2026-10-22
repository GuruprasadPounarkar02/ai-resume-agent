import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { dashboard } from "../test/applicationFixtures";
import { json, mockFetch, ollamaDown, ollamaReady } from "../test/fetchMock";
import { DashboardPage } from "./DashboardPage";

const renderPage = () =>
  render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );

const tile = (label: string) => screen.getByText(label, { selector: ".stat__label" }).closest("a")!;

describe("Dashboard", () => {
  it("shows job and application numbers", async () => {
    mockFetch({ "GET /api/dashboard": () => json(dashboard()), "GET /api/health/ollama": () => json(ollamaReady) });
    renderPage();
    await screen.findByText("Jobs found");
    expect(within(tile("Jobs found")).getByText("48")).toBeInTheDocument();
    expect(within(tile("New this week")).getByText("12")).toBeInTheDocument();
    expect(within(tile("Applied")).getByText("3")).toBeInTheDocument();
    expect(tile("Interviews")).toHaveAttribute("href", "/applications?status=interview&status=offer");
    expect(within(tile("Tracked")).getByText("3 still open")).toBeInTheDocument();
    expect(screen.queryByText(/local AI isn't ready/)).not.toBeInTheDocument();
  });

  it("lists what's coming up and recent activity", async () => {
    mockFetch({ "GET /api/dashboard": () => json(dashboard()), "GET /api/health/ollama": () => json(ollamaReady) });
    renderPage();
    const upcoming = await screen.findByRole("region", { name: "Coming up" });
    const interview = within(upcoming).getByRole("link", { name: /Graduate Python Developer/ }).closest("li")!;
    expect(within(interview).getByText(/14:30/)).toBeInTheDocument();
    expect(within(upcoming).getByText(/overdue/)).toBeInTheDocument();
    const activity = screen.getByRole("region", { name: "Recent activity" });
    expect(within(activity).getByRole("link", { name: /now Interview/ })).toHaveAttribute("href", "/applications/3");
    const pipeline = screen.getByRole("region", { name: "Applications by stage" });
    expect(within(pipeline).getByRole("link", { name: /Rejected/ })).toHaveAttribute("href", "/applications?status=rejected");
  });

  it("guides a new user and flags the local AI", async () => {
    mockFetch({
      "GET /api/dashboard": () =>
        json(
          dashboard({
            has_profile: false,
            jobs: { total: 0, new_this_week: 0, shortlisted: 0 },
            applications: { ...dashboard().applications, tracked: 0, submitted: 0, interviews: 0, active: 0 },
            upcoming: [],
            activity: [],
          }),
        ),
      "GET /api/health/ollama": () => json(ollamaDown),
    });
    renderPage();
    expect(await screen.findByRole("heading", { name: "Getting started" })).toBeInTheDocument();
    expect(await screen.findByText(/local AI isn't ready/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing yet/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Applications by stage" })).not.toBeInTheDocument();
  });

  it("shows an error with a retry", async () => {
    mockFetch({ "GET /api/health/ollama": () => json(ollamaReady) });
    renderPage();
    expect(await screen.findByRole("button", { name: /Try again|Retry/ })).toBeInTheDocument();
  });
});
