import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import {
  noProfile,
  profile,
  profileData,
  resumeDetail,
  resumeSummary,
  settingsResponse,
} from "../test/profileFixtures";
import type { ProfileData } from "../types/api";
import { ResumeProfilePage } from "./ResumeProfilePage";

const renderPage = () =>
  render(
    <MemoryRouter>
      <ResumeProfilePage />
    </MemoryRouter>,
  );

const pdf = (name = "Alex Morgan CV.pdf") => new File(["%PDF-1.7 test"], name, { type: "application/pdf" });

describe("ResumeProfilePage", () => {
  it("uploads the first resume, reads it automatically and shows the draft profile", async () => {
    const user = userEvent.setup();
    let uploaded = false;
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () =>
        json(uploaded ? [resumeSummary({ parse_status: "parsed", parsed_model: "qwen" })] : []),
      "GET /api/profile": () => json(uploaded ? profile() : noProfile()),
      "POST /api/resumes/upload": () => {
        uploaded = true;
        return json(resumeDetail(), 201);
      },
      "POST /api/resumes/1/parse": () =>
        json({
          resume: resumeDetail({ parse_status: "parsed", parsed_model: "qwen" }),
          profile_updated: true,
          profile_note: null,
        }),
    });
    renderPage();

    await user.upload(await screen.findByLabelText("choose a file"), pdf());

    expect(await screen.findByText("Your profile draft is ready. Review it below and save it.")).toBeInTheDocument();
    expect(calls.map((c) => c.key)).toEqual(
      expect.arrayContaining(["POST /api/resumes/upload", "POST /api/resumes/1/parse"]),
    );
    expect(calls.find((c) => c.key === "POST /api/resumes/upload")!.body).toBeInstanceOf(FormData);
    expect(screen.getByText(/This is an AI draft/)).toBeInTheDocument();
    expect(screen.getByDisplayValue("Alex Morgan")).toBeInTheDocument();
    expect(screen.getByText("1 not found in your resume — keep or remove them")).toBeInTheDocument();
    expect(screen.getByText(/Found in Experience/)).toBeInTheDocument();
  });

  it("rejects an unsupported file before uploading", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([]),
      "GET /api/profile": () => json(noProfile()),
    });
    renderPage();

    await user.upload(await screen.findByLabelText("choose a file"), new File(["hi"], "notes.txt"));
    expect(await screen.findByRole("alert")).toHaveTextContent("isn't a PDF or .docx file");
    expect(calls.some((c) => c.key === "POST /api/resumes/upload")).toBe(false);
  });

  it("shows the server's reason when an upload is refused", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([]),
      "GET /api/profile": () => json(noProfile()),
      "POST /api/resumes/upload": () =>
        json(
          {
            error: {
              code: "ocr_required",
              message: "This PDF has no selectable text. It may be a scanned image or a photo of a page.",
              hint: "Export your resume from Word or Google Docs as a PDF or .docx and upload that.",
            },
          },
          422,
        ),
    });
    renderPage();

    await user.upload(await screen.findByLabelText("choose a file"), pdf("scan.pdf"));
    expect(await screen.findByText(/no selectable text/)).toBeInTheDocument();
    expect(screen.getByText(/Export your resume from Word/)).toBeInTheDocument();
  });

  it("explains a partial read when the AI step fails", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary()]),
      "GET /api/profile": () => json(noProfile()),
      "POST /api/resumes/1/parse": () =>
        json({
          resume: resumeDetail({
            parse_status: "partial",
            parse_error: "Could not connect to Ollama at http://localhost:11434.",
          }),
          profile_updated: true,
          profile_note: null,
        }),
    });
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Read with AI" }));
    const alert = await screen.findByText(/The AI step didn't finish/);
    expect(alert).toBeInTheDocument();
    expect(screen.getByText(/Could not connect to Ollama/)).toBeInTheDocument();
  });

  it("lets the user keep an unverified skill, add a skill, edit fields and save", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary({ parse_status: "parsed" })]),
      "GET /api/profile": () => json(profile()),
      "PUT /api/profile": (init) => {
        const { data } = JSON.parse(String(init?.body)) as { data: ProfileData };
        return json(profile({ status: "confirmed", data, unverified_skill_count: 0 }));
      },
    });
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Keep Kubernetes: I have this skill" }));
    await user.type(screen.getByLabelText("Add a skill"), "Rust");
    await user.click(screen.getByRole("button", { name: "Add skill" }));
    const headline = screen.getByLabelText("Headline");
    await user.clear(headline);
    await user.type(headline, "AI engineer");
    await user.type(screen.getByLabelText("Highlights"), "{Enter}{Enter}");
    expect(screen.getByRole("button", { name: "Remove FastAPI" })).toBeInTheDocument(); // role technologies
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save reviewed profile" }));
    expect(await screen.findByText("Profile saved")).toBeInTheDocument();

    const saved = calls.find((c) => c.key === "PUT /api/profile")!.body as { data: ProfileData };
    expect(saved.data.headline).toBe("AI engineer");
    const skills = Object.fromEntries(saved.data.skills.map((s) => [s.name, s]));
    expect(skills.Kubernetes.user_confirmed).toBe(true);
    expect(skills.Rust).toMatchObject({ user_confirmed: true, origin: "user" });
    expect(saved.data.experience[0].highlights).toEqual(["Built a FastAPI service."]); // blank lines dropped
  });

  it("removes a skill", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary({ parse_status: "parsed" })]),
      "GET /api/profile": () => json(profile()),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Remove Kubernetes" }));
    expect(screen.queryByText("Kubernetes")).not.toBeInTheDocument();
  });

  it("asks for confirmation before deleting a resume", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary()]),
      "GET /api/profile": () => json(noProfile()),
      "DELETE /api/resumes/1": () => new Response(null, { status: 204 }),
    });
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Delete" }));
    const confirm = screen.getByText(/The file is removed from your computer/).closest(".confirm") as HTMLElement;
    expect(calls.some((c) => c.key === "DELETE /api/resumes/1")).toBe(false);
    await user.click(within(confirm).getByRole("button", { name: "Delete file" }));
    expect(await screen.findByText(/Deleted “Alex Morgan CV.pdf”/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "DELETE /api/resumes/1")).toBe(true);
  });

  it("offers to replace a confirmed profile after re-reading", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary({ parse_status: "parsed" })]),
      "GET /api/profile": () => json(profile({ status: "confirmed" })),
      "POST /api/resumes/1/parse": () =>
        json({
          resume: resumeDetail({ parse_status: "parsed" }),
          profile_updated: false,
          profile_note: "Your confirmed profile was not changed.",
        }),
      "POST /api/profile/from-resume/1": () =>
        json(profile({ status: "draft", data: profileData({ headline: "Fresh extraction" }) })),
    });
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Read again" }));
    await user.click(await screen.findByRole("button", { name: "Replace profile with this resume" }));
    expect(await screen.findByDisplayValue("Fresh extraction")).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /api/profile/from-resume/1")).toBe(true);
  });

  it("offers a newer reading of the master resume without losing the current profile", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary({ parse_status: "parsed" })]),
      "GET /api/profile": () =>
        json(
          profile({
            status: "confirmed",
            newer_reading: {
              resume_id: 1,
              resume_filename: "Alex Morgan CV.pdf",
              parsed_at: "2026-10-18T11:00:00Z",
              reason: "reread",
            },
          }),
        ),
      "POST /api/profile/from-resume/1": () =>
        json(profile({ status: "draft", data: profileData({ headline: "Newer reading" }) })),
    });
    renderPage();
    expect(await screen.findByText(/There is a newer reading of your master resume/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Use the newer reading" }));
    expect(await screen.findByDisplayValue("Newer reading")).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /api/profile/from-resume/1")).toBe(true);
  });

  it("lets the user keep the current profile instead", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary({ parse_status: "parsed" })]),
      "GET /api/profile": () =>
        json(
          profile({
            status: "confirmed",
            newer_reading: {
              resume_id: 2,
              resume_filename: "CV v2.docx",
              parsed_at: "2026-10-18T11:00:00Z",
              reason: "different_master",
            },
          }),
        ),
    });
    renderPage();
    expect(await screen.findByText(/Your master resume is now “CV v2.docx”/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep my current profile" }));
    expect(screen.queryByText(/Your master resume is now/)).not.toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith("POST /api/profile/from-resume"))).toBe(false);
  });

  it("shows the extracted text on request", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/settings": () => json(settingsResponse),
      "GET /api/resumes": () => json([resumeSummary()]),
      "GET /api/profile": () => json(noProfile()),
      "GET /api/resumes/1": () => json(resumeDetail({ extracted_text: "Alex Morgan\nSKILLS\nPython, FastAPI" })),
    });
    renderPage();
    await user.click(await screen.findByText(/View extracted text/));
    expect(await screen.findByText(/Python, FastAPI/)).toBeInTheDocument();
  });
});
