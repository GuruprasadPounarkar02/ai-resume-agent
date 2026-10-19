import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import { resumeVersion } from "../test/tailoringFixtures";
import { ResumeVersionPage } from "./ResumeVersionPage";

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/tailored/7"]}>
      <Routes>
        <Route path="/tailored/:id" element={<ResumeVersionPage />} />
        <Route path="/jobs/:id" element={<p>Job page</p>} />
      </Routes>
    </MemoryRouter>,
  );

describe("ResumeVersionPage", () => {
  it("shows each change with its reason, requirement, evidence and a word diff", async () => {
    mockFetch({ "GET /api/resume-versions/7": () => json(resumeVersion()) });
    renderPage();
    expect(await screen.findByRole("heading", { name: /Tailored resume v2/ })).toBeInTheDocument();
    expect(screen.getByText(/Your master resume and profile are never changed/)).toBeInTheDocument();

    const good = screen.getAllByRole("article")[0];
    expect(within(good).getByText("with FastAPI", { exact: false, selector: "ins" })).toBeInTheDocument();
    expect(within(good).getByText(/Brings out FastAPI/)).toBeInTheDocument();
    expect(within(good).getByText(/Required: FastAPI/)).toBeInTheDocument();
    expect(within(good).getByRole("checkbox", { name: "Use this change" })).toBeChecked();

    const blocked = screen.getAllByRole("article")[1];
    expect(within(blocked).getByRole("checkbox", { name: "Blocked" })).toBeDisabled();
    expect(within(blocked).getByText(/Adds a number that isn't in this part of your resume: 45%/)).toBeInTheDocument();
    expect(within(blocked).getByText("Your original wording is kept.")).toBeInTheDocument();

    expect(screen.getByText(/1 change you can use, 1 blocked/)).toBeInTheDocument();
    expect(screen.getByText("Kubernetes")).toBeInTheDocument();
  });

  it("accepts and rejects changes, then approves and offers the download", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/resume-versions/7": () => json(resumeVersion()),
      "PATCH /api/resume-versions/7": () =>
        json(resumeVersion({ changes_accepted: 0, changes: resumeVersion().changes.map((c) => ({ ...c, accepted: false })) })),
      "POST /api/resume-versions/7/approve": () =>
        json(resumeVersion({ status: "approved", approved_at: "2026-10-19T11:00:00Z" })),
    });
    renderPage();
    await user.click(await screen.findByRole("checkbox", { name: "Use this change" }));
    expect(calls.find((c) => c.key === "PATCH /api/resume-versions/7")!.body).toEqual({
      decisions: { "bullet-1": false },
    });
    expect(await screen.findByRole("checkbox", { name: "Use this change" })).not.toBeChecked();

    expect(screen.queryByRole("link", { name: "Download DOCX" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    const download = await screen.findByRole("link", { name: "Download DOCX" });
    expect(download).toHaveAttribute("href", "/api/resume-versions/7/download");
    expect(screen.getByText("Approved")).toBeInTheDocument();
  });

  it("previews the tailored and master resumes and shows the ATS check", async () => {
    const user = userEvent.setup();
    mockFetch({ "GET /api/resume-versions/7": () => json(resumeVersion()) });
    renderPage();
    await user.click(await screen.findByRole("tab", { name: "Preview" }));
    const tailored = screen.getByRole("article", { name: "Tailored resume" });
    expect(within(tailored).getByText("Built REST services with FastAPI for internal reporting")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Master" }));
    const master = screen.getByRole("article", { name: "Master resume" });
    expect(within(master).getByText("Built REST services for internal reporting")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /ATS check/ }));
    expect(screen.getByText(/no tool can guarantee/)).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument();
    expect(screen.getByText("Date format")).toBeInTheDocument();
    expect(screen.getByText("MM/YYYY: 1")).toBeInTheDocument();
  });

  it("explains a partly tailored version and a changed profile", async () => {
    mockFetch({
      "GET /api/resume-versions/7": () =>
        json(
          resumeVersion({
            generation: "partial",
            generation_note: "Wording was only partly improved: Could not connect to Ollama.",
            model: null,
            profile_changed_since: true,
          }),
        ),
    });
    renderPage();
    expect(await screen.findByText("Only part of the tailoring was done.")).toBeInTheDocument();
    expect(screen.getByText(/Could not connect to Ollama/)).toBeInTheDocument();
    expect(screen.getByText("Your profile has changed since this version was made.")).toBeInTheDocument();
    expect(screen.getByText(/no AI wording/)).toBeInTheDocument();
  });

  it("deletes a version after confirmation", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/resume-versions/7": () => json(resumeVersion()),
      "DELETE /api/resume-versions/7": () => new Response(null, { status: 204 }),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    expect(calls.some((c) => c.key === "DELETE /api/resume-versions/7")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Delete version" }));
    expect(await screen.findByText("Job page")).toBeInTheDocument();
  });
});
