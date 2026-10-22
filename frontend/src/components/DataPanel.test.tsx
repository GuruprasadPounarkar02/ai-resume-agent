import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { dataSummary } from "../test/dataFixtures";
import { json, mockFetch } from "../test/fetchMock";
import { DataPanel } from "./DataPanel";

const action = (title: string) => screen.getByText(title).closest("li")!;

describe("Your data", () => {
  it("shows what's stored and offers an export", async () => {
    mockFetch({ "GET /api/data/summary": () => json(dataSummary()) });
    render(<DataPanel />);
    expect(await screen.findByText("/home/alex/careerpilot/backend/data")).toBeInTheDocument();
    expect(screen.getByText("3 tracked")).toBeInTheDocument();
    expect(screen.getByText(/1\.1 MB/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download my data (JSON)" })).toHaveAttribute("href", "/api/data/export");
    expect(within(action("Delete job listings you haven't acted on")).getByText(/31 of 40 listings/)).toBeInTheDocument();
  });

  it("deletes only after DELETE is typed", async () => {
    const user = userEvent.setup();
    let summary = dataSummary();
    const { calls } = mockFetch({
      "GET /api/data/summary": () => json(summary),
      "POST /api/data/delete": () => {
        summary = dataSummary({ applications: 0 });
        return json({ scope: "applications", rows: { application_events: 7, applications: 3 }, files: 0 });
      },
    });
    render(<DataPanel />);
    const row = await screen.findByText("Delete all applications");
    await user.click(within(row.closest("li")!).getByRole("button", { name: "Delete…" }));
    const input = screen.getByLabelText(/Type DELETE to confirm/);
    const confirm = within(row.closest("li")!).getByRole("button", { name: "Delete" });
    await user.type(input, "delete");
    expect(confirm).toBeDisabled();
    await user.clear(input);
    await user.type(input, "DELETE");
    await user.click(confirm);
    expect(await screen.findByText("Deleted all applications: 10 records removed.")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /api/data/delete")!.body).toEqual({ scope: "applications", confirm: "DELETE" });
    expect(await screen.findByText("0 tracked")).toBeInTheDocument();
  });

  it("can be cancelled, and has nothing to delete when empty", async () => {
    const user = userEvent.setup();
    const { calls } = mockFetch({ "GET /api/data/summary": () => json(dataSummary({ generated: { files: 0, bytes: 0 } })) });
    render(<DataPanel />);
    const files = await screen.findByText("Delete generated DOCX files");
    expect(within(files.closest("li")!).getByRole("button", { name: "Nothing to delete" })).toBeDisabled();
    await user.click(within(action("Delete everything")).getByRole("button", { name: "Delete…" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText(/Type DELETE/)).not.toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /api/data/delete")).toBe(false);
  });

  it("shows a retryable error", async () => {
    mockFetch({});
    render(<DataPanel />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
