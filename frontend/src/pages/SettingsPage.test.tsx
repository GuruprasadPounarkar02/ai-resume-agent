import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch, ollamaReady } from "../test/fetchMock";
import { dataSummary } from "../test/dataFixtures";
import { jobSources } from "../test/jobFixtures";
import type { AppSettings, JobPreferences } from "../types/api";
import { SettingsPage } from "./SettingsPage";

const prefs: JobPreferences = {
  countries: ["United Kingdom"],
  role_levels: ["graduate", "junior"],
  role_categories: ["AI Engineer"],
  keywords: [],
  work_modes: ["remote", "hybrid"],
  min_match_score: 50,
};

const settings = (p: JobPreferences, w = { skills: 40, experience: 30, role_fit: 20, location: 10 }): AppSettings => ({
  ollama: { base_url: "http://localhost:11434", model: "llama3.2:3b", timeout_seconds: 120, note: "" },
  job_preferences: p,
  match_weights: w,
  max_upload_size_mb: 10,
  environment: "development",
});

const options = {
  role_levels: ["graduate", "fresher", "junior", "entry_level", "internship"],
  work_modes: ["remote", "hybrid", "onsite"],
  role_categories: ["AI Engineer", "Data Engineer"],
  countries: ["United Kingdom", "India", "Germany"],
};

function setup(
  save?: (body: { job_preferences: JobPreferences; match_weights?: Record<string, number> }) => Response,
) {
  const mocks = mockFetch({
    "GET /api/settings": () => json(settings(prefs)),
    "GET /api/settings/options": () => json(options),
    "GET /api/health/ollama": () => json(ollamaReady),
    "GET /api/jobs/sources": () => json(jobSources()),
    "GET /api/data/summary": () => json(dataSummary()),
    "PUT /api/jobs/sources": (init) => {
      const body = JSON.parse(String(init?.body));
      return json(jobSources({ greenhouse_boards: body.greenhouse_boards, lever_sites: body.lever_sites }));
    },
    "PUT /api/settings": (init) => {
      const body = JSON.parse(String(init?.body));
      return save ? save(body) : json(settings(body.job_preferences, body.match_weights));
    },
  });
  render(
    <MemoryRouter>
      <SettingsPage />
    </MemoryRouter>,
  );
  return mocks;
}

describe("SettingsPage", () => {
  it("edits the match score weights, which must add up to 100", async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    const skills = await screen.findByLabelText("Skills");
    await user.clear(skills);
    await user.type(skills, "50");
    expect(screen.getByText("Total: 110% — must be 100%")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save preferences" })).toBeDisabled();

    const location = screen.getByLabelText("Location and work mode");
    await user.clear(location);
    await user.type(location, "0");
    expect(screen.getByText("Total: 100%")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save preferences" }));
    expect(await screen.findByText("Preferences saved")).toBeInTheDocument();
    const saved = calls.find((c) => c.key === "PUT /api/settings")!.body as { match_weights: Record<string, number> };
    expect(saved.match_weights).toEqual({ skills: 50, experience: 30, role_fit: 20, location: 0 });

    await user.click(screen.getByRole("button", { name: "Reset to 40 / 30 / 20 / 10" }));
    expect(screen.getByLabelText("Skills")).toHaveValue(40);
  });

  it("shows job sources with key status and saves source choices", async () => {
    const user = userEvent.setup();
    const { calls } = setup();

    const adzuna = (await screen.findByText("Adzuna")).closest("li") as HTMLElement;
    expect(adzuna).toHaveTextContent("Needs ADZUNA_APP_ID and ADZUNA_APP_KEY in backend/.env");
    expect(adzuna).toHaveTextContent("0 of 200 requests used in the last 24 hours");
    const remotive = screen.getByText("Remotive").closest("li") as HTMLElement;
    expect(remotive).toHaveTextContent("No key needed");

    await user.click(screen.getByRole("checkbox", { name: "Remotive" }));
    await user.type(screen.getByLabelText("Lever companies"), "https://jobs.lever.co/tidewater{Enter}");
    await user.click(screen.getByRole("button", { name: "Save job sources" }));

    expect(await screen.findByText("Job sources saved")).toBeInTheDocument();
    const saved = calls.find((c) => c.key === "PUT /api/jobs/sources")!.body as {
      enabled: Record<string, boolean>;
      greenhouse_boards: string[];
      lever_sites: string[];
    };
    expect(saved.enabled).toEqual({ adzuna: true, remotive: false, greenhouse: true });
    expect(saved.greenhouse_boards).toEqual(["brightwave"]);
    expect(saved.lever_sites).toEqual(["https://jobs.lever.co/tidewater"]);
  });

  it("shows the configured local model", async () => {
    setup();
    expect(await screen.findByText("http://localhost:11434")).toBeInTheDocument();
    expect(screen.getAllByText("llama3.2:3b").length).toBeGreaterThan(0);
  });

  it("edits and saves job preferences", async () => {
    const user = userEvent.setup();
    const { calls } = setup();

    await user.click(await screen.findByRole("button", { name: "+ India" }));
    await user.click(screen.getByRole("checkbox", { name: "Internship" }));
    await user.click(screen.getByRole("checkbox", { name: "Remote" }));
    await user.type(screen.getByLabelText("Keywords"), "FastAPI{Enter}");
    await user.click(screen.getByRole("button", { name: "Save preferences" }));

    expect(await screen.findByText("Preferences saved")).toBeInTheDocument();
    const saved = calls.find((c) => c.key === "PUT /api/settings")!.body as { job_preferences: JobPreferences };
    expect(saved.job_preferences.countries).toEqual(["United Kingdom", "India"]);
    expect(saved.job_preferences.role_levels).toEqual(["graduate", "junior", "internship"]);
    expect(saved.job_preferences.work_modes).toEqual(["hybrid"]);
    expect(saved.job_preferences.keywords).toEqual(["FastAPI"]);
  });

  it("removes a tag", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(await screen.findByRole("button", { name: "Remove United Kingdom" }));
    expect(screen.queryByRole("button", { name: "Remove United Kingdom" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ United Kingdom" })).toBeInTheDocument();
  });

  it("shows validation errors from the backend", async () => {
    const user = userEvent.setup();
    setup(() =>
      json(
        {
          error: {
            code: "validation_error",
            message: "Some of the submitted values are invalid.",
            details: [{ field: "job_preferences.countries", message: "List should have at most 30 items" }],
          },
        },
        422,
      ),
    );
    await user.click(await screen.findByRole("button", { name: "Save preferences" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Some of the submitted values are invalid.");
    expect(screen.getByText("countries: List should have at most 30 items")).toBeInTheDocument();
  });

  it("shows a retryable error when settings cannot load", async () => {
    mockFetch({});
    render(
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Can't reach the CareerPilot backend.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
