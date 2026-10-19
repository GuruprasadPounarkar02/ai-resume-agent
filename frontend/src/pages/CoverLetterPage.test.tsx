import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { CoverLetterPanel } from "../components/CoverLetterPanel";
import { json, mockFetch } from "../test/fetchMock";
import { coverLetter } from "../test/letterFixtures";
import { CoverLetterPage, fullLetter, groupBySentence } from "./CoverLetterPage";
import { CoverLettersPage } from "./CoverLettersPage";

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/letters/4"]}>
      <Routes>
        <Route path="/letters/:id" element={<CoverLetterPage />} />
        <Route path="/jobs/:id" element={<p>Job page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Cover letter page", () => {
  it("shows the letter, removed sentences and coverage", async () => {
    mockFetch({ "GET /api/cover-letters/4": () => json(coverLetter()) });
    renderPage();
    const body = (await screen.findByLabelText("Body")) as HTMLTextAreaElement;
    expect(body.value).toContain("Northwind Analytics");
    expect(screen.getByLabelText("Greeting")).toHaveValue("Dear Hiring Manager,");
    expect(screen.getByText(/drafted by llama3.2:3b/)).toBeInTheDocument();
    const removed = screen.getByRole("region", { name: /Taken out of the draft \(1\)/ });
    expect(within(removed).getByText("I have deployed services on Kubernetes clusters.")).toBeInTheDocument();
    expect(screen.getByText(/Python, FastAPI/)).toBeInTheDocument();
    expect(screen.getByText("Docker")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Download DOCX" })).not.toBeInTheDocument();
  });

  it("saves edits and shows the new checks", async () => {
    const user = userEvent.setup();
    const issue = { sentence: "I have five years of Kubernetes experience.", kind: "unsupported" as const, message: "Says you have Kubernetes." };
    const { calls } = mockFetch({
      "GET /api/cover-letters/4": () => json(coverLetter()),
      "PATCH /api/cover-letters/4": (init) => {
        const sent = JSON.parse(String(init?.body));
        return json(coverLetter({ ...sent, edited: true, issues: [issue] }));
      },
    });
    renderPage();
    const body = await screen.findByLabelText("Body");
    const approve = screen.getByRole("button", { name: "Approve" });
    await user.type(body, " I have five years of Kubernetes experience.");
    expect(screen.getByText(/Unsaved changes/)).toBeInTheDocument();
    expect(approve).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Says you have Kubernetes.")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "PATCH /api/cover-letters/4")!.body).toMatchObject({
      greeting: "Dear Hiring Manager,",
      closing: "Kind regards,",
      signature: "Alex Morgan",
    });
    expect(screen.getByText(/edited by you/)).toBeInTheDocument();
    // Unsupported sentences need confirming before approval.
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /checked the sentence not found in my resume/ }));
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });

  it("approves with confirmation and offers the download", async () => {
    const user = userEvent.setup();
    const issue = { sentence: "I enjoy Rust.", kind: "unsupported" as const, message: "Says you have Rust." };
    const { calls } = mockFetch({
      "GET /api/cover-letters/4": () => json(coverLetter({ issues: [issue] })),
      "POST /api/cover-letters/4/approve": () =>
        json(coverLetter({ issues: [issue], status: "approved", approved_at: "2026-10-18T11:00:00Z" })),
    });
    renderPage();
    await user.click(await screen.findByRole("checkbox", { name: /it is true/ }));
    await user.click(screen.getByRole("button", { name: "Approve" }));
    const link = await screen.findByRole("link", { name: "Download DOCX" });
    expect(link).toHaveAttribute("href", "/api/cover-letters/4/download");
    expect(calls.find((c) => c.key === "POST /api/cover-letters/4/approve")!.body).toEqual({ confirm_unsupported: true });
  });

  it("blocks approval while placeholders remain", async () => {
    const placeholder = { sentence: "[Add a sentence.]", kind: "placeholder" as const, message: "Fill in the text in [brackets]." };
    mockFetch({
      "GET /api/cover-letters/4": () => json(coverLetter({ method: "template", model: null, issues: [placeholder] })),
    });
    renderPage();
    expect(await screen.findByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByText(/Fill in the text in \[brackets\] first/)).toBeInTheDocument();
    expect(screen.getByText(/from the template/)).toBeInTheDocument();
  });

  it("deletes and returns to the job", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/cover-letters/4": () => json(coverLetter()),
      "DELETE /api/cover-letters/4": () => new Response(null, { status: 204 }),
    });
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    await user.click(screen.getByRole("button", { name: "Delete letter" }));
    expect(await screen.findByText("Job page")).toBeInTheDocument();
  });

  it("groups problems by sentence", () => {
    const s = "I have five years of Rust experience.";
    expect(
      groupBySentence([
        { sentence: s, kind: "unsupported", message: "Uses an amount." },
        { sentence: s, kind: "unsupported", message: "Says you have Rust." },
        { sentence: "", kind: "style", message: "Short." },
      ]),
    ).toEqual([
      { sentence: s, messages: ["Uses an amount.", "Says you have Rust."] },
      { sentence: "", messages: ["Short."] },
    ]);
  });

  it("builds the full text for copying", () => {
    expect(fullLetter({ greeting: "Dear Sam,", body: "One.\n\nTwo.", closing: "Kind regards,", signature: "Alex" })).toBe(
      "Dear Sam,\n\nOne.\n\nTwo.\n\nKind regards,\nAlex",
    );
  });
});

describe("Cover letter list and panel", () => {
  it("lists letters", async () => {
    mockFetch({
      "GET /api/cover-letters": () => json([coverLetter(), coverLetter({ id: 5, version: 2, status: "approved", method: "template", model: null })]),
    });
    render(
      <MemoryRouter>
        <CoverLettersPage />
      </MemoryRouter>,
    );
    const links = await screen.findAllByRole("link", { name: /Graduate Python Developer · Harbour Analytics/ });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/letters/4", "/letters/5"]);
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText(/from the template/)).toBeInTheDocument();
  });

  it("drafts a letter from the job page", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({
      "GET /api/cover-letters": () => json([]),
      "POST /api/jobs/1/cover-letter": () => json(coverLetter(), 201),
    });
    render(
      <MemoryRouter initialEntries={["/jobs/1"]}>
        <Routes>
          <Route path="/jobs/:id" element={<CoverLetterPanel jobId={1} />} />
          <Route path="/letters/:id" element={<p>Letter page</p>} />
        </Routes>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("button", { name: "Draft cover letter" }));
    expect(await screen.findByText("Letter page")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /api/jobs/1/cover-letter")!.body).toEqual({ use_ai: true });
  });

  it("suggests the template when the model is unavailable", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/cover-letters": () => json([]),
      "POST /api/jobs/1/cover-letter": () =>
        json({ error: { code: "ollama_unavailable", message: "Could not connect to Ollama.", hint: "Start Ollama." } }, 503),
    });
    render(
      <MemoryRouter>
        <CoverLetterPanel jobId={1} />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("button", { name: "Draft cover letter" }));
    expect(await screen.findByText("Could not connect to Ollama.")).toBeInTheDocument();
    expect(screen.getByText(/start from a template/)).toBeInTheDocument();
  });
});
