import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { applicationDetail, applyPack, fillReport } from "../test/applicationFixtures";
import { json, mockFetch } from "../test/fetchMock";
import { ApplyPanel } from "./ApplyPanel";

function renderPanel(app = applicationDetail(), handlers = { onChange: vi.fn(), onSubmitted: vi.fn() }) {
  render(
    <MemoryRouter>
      <ApplyPanel app={app} busy={false} {...handlers} />
    </MemoryRouter>,
  );
  return handlers;
}

describe("Apply panel", () => {
  it("shows what's ready and fills the form", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/applications/3/apply-pack": () => json(applyPack),
      "POST /api/applications/3/fill": () => json(fillReport),
    });
    renderPanel();
    expect(await screen.findByText(/Resume: cv.pdf/)).toBeInTheDocument();
    expect(screen.getByText(/Cover letter: none \(optional\)/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /My original resume/ })).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Open and fill" }));
    expect(await screen.findByText(fillReport.message)).toBeInTheDocument();
    expect(screen.getAllByText("Resume: cv.pdf", { selector: "li" })).toHaveLength(2); // in the list and the report
  });

  it("says what's missing before it can fill", async () => {
    mockFetch({
      "GET /api/applications/3/apply-pack": () =>
        json({ ...applyPack, can_fill: false, why_not: ["Review and approve the tailored resume"], resume: { kind: "tailored", name: "Tailored resume v1", ready: false } }),
    });
    renderPanel();
    expect(await screen.findByText("Review and approve the tailored resume")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open and fill" })).toBeDisabled();
    expect(screen.getByText(/needs approval/)).toBeInTheDocument();
  });

  it("switches between original and tailored resumes", async () => {
    const user = userEvent.setup();
    mockFetch({ "GET /api/applications/3/apply-pack": () => json(applyPack) });
    const handlers = renderPanel(applicationDetail({ resume_versions: [{ id: 7, version: 2, status: "approved" }] }));
    await screen.findByText(/Resume: cv.pdf/);
    await user.click(screen.getByRole("radio", { name: /A tailored resume/ }));
    expect(handlers.onChange).toHaveBeenCalledWith({ resume_choice: "tailored", resume_version_id: 7 }, "You'll send a tailored resume.");
    await user.click(screen.getByRole("button", { name: "I submitted it" }));
    expect(handlers.onSubmitted).toHaveBeenCalled();
  });

  it("explains when the assistant isn't installed", async () => {
    mockFetch({
      "GET /api/applications/3/apply-pack": () =>
        json({ ...applyPack, assistant_available: false, can_fill: false, why_not: ["The browser assistant isn't installed. Run: pip install -r requirements-apply.txt"] }),
    });
    renderPanel();
    expect(await screen.findByText(/browser assistant isn't installed/)).toBeInTheDocument();
  });
});
