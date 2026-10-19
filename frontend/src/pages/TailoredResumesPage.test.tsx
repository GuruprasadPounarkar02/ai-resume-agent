import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { TailorPanel } from "../components/TailorPanel";
import { json, mockFetch } from "../test/fetchMock";
import { resumeVersion } from "../test/tailoringFixtures";
import { TailoredResumesPage } from "./TailoredResumesPage";

describe("Tailored resumes", () => {
  it("lists versions", async () => {
    mockFetch({ "GET /api/resume-versions": () => json([resumeVersion(), resumeVersion({ id: 8, version: 3, status: "approved" })]) });
    render(
      <MemoryRouter>
        <TailoredResumesPage />
      </MemoryRouter>,
    );
    const links = await screen.findAllByRole("link", { name: /Graduate Python Developer · Harbour Analytics/ });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/tailored/7", "/tailored/8"]);
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getAllByText(/75% keyword coverage/)).toHaveLength(2);
  });

  it("shows an empty state", async () => {
    mockFetch({ "GET /api/resume-versions": () => json([]) });
    render(
      <MemoryRouter>
        <TailoredResumesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/No tailored resumes yet/)).toBeInTheDocument();
  });

  it("creates a version from a job page and opens it", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/resume-versions": () => json([]),
      "POST /api/jobs/1/optimise-resume": () => json(resumeVersion(), 201),
    });
    render(
      <MemoryRouter initialEntries={["/jobs/1"]}>
        <Routes>
          <Route path="/jobs/:id" element={<TailorPanel jobId={1} />} />
          <Route path="/tailored/:id" element={<p>Version page</p>} />
        </Routes>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("button", { name: "Create tailored resume" }));
    expect(await screen.findByText("Version page")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /api/jobs/1/optimise-resume")!.body).toEqual({ use_ai: true });
  });

  it("shows why tailoring couldn't start", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/resume-versions": () => json([]),
      "POST /api/jobs/1/optimise-resume": () =>
        json({ error: { code: "no_profile", message: "There's no profile to match jobs against yet.", hint: "Upload your resume." } }, 409),
    });
    render(
      <MemoryRouter>
        <TailorPanel jobId={1} />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("button", { name: "Create tailored resume" }));
    expect(await screen.findByText("There's no profile to match jobs against yet.")).toBeInTheDocument();
  });
});
