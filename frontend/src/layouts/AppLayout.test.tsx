import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import { applicationList, dashboard } from "../test/applicationFixtures";
import { healthOk, json, mockFetch, ollamaReady } from "../test/fetchMock";

function renderApp(path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe("App layout", () => {
  it("names each page in the browser tab and moves focus to the new page", async () => {
    const user = userEvent.setup();
    mockFetch({
      "GET /api/health": () => json(healthOk),
      "GET /api/health/ollama": () => json(ollamaReady),
      "GET /api/dashboard": () => json(dashboard()),
      "GET /api/applications": () => json(applicationList([])),
    });
    renderApp();
    await screen.findByRole("heading", { name: "Dashboard", level: 1 });
    expect(document.title).toBe("Dashboard · CareerPilot");

    await user.click(screen.getByRole("link", { name: "Applications" }));
    await screen.findByRole("heading", { name: "Applications", level: 1 });
    expect(document.title).toBe("Applications · CareerPilot");
    expect(document.activeElement).toBe(screen.getByRole("main"));
    expect(screen.getByRole("link", { name: "Applications" })).toHaveAttribute("aria-current", "page");
  });

  it("has a menu button for small screens", async () => {
    const user = userEvent.setup();
    mockFetch({ "GET /api/health": () => json(healthOk), "GET /api/health/ollama": () => json(ollamaReady), "GET /api/dashboard": () => json(dashboard()) });
    renderApp();
    // The sidebar landmark is named, so it stays distinct from pages' own side panels.
    expect(screen.getByRole("complementary", { name: "CareerPilot" })).toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "Menu" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAttribute("aria-controls", "main-nav");
    await user.click(toggle);
    expect(screen.getByRole("button", { name: "Close" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("navigation", { name: "Main" })).toHaveClass("is-open");
  });

  it("says when the backend can't be reached, and recovers", async () => {
    const user = userEvent.setup();
    let up = false;
    mockFetch({
      "GET /api/health": () => (up ? json(healthOk) : Promise.reject(new TypeError("Failed to fetch"))),
      "GET /api/health/ollama": () => json(ollamaReady),
      "GET /api/dashboard": () => json(dashboard()),
    });
    renderApp("/");
    expect(await screen.findByText("CareerPilot can't reach its backend.")).toBeInTheDocument();
    up = true;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("CareerPilot can't reach its backend.")).not.toBeInTheDocument());
  });

  it("shows a not-found page", async () => {
    mockFetch({ "GET /api/health": () => json(healthOk) });
    renderApp("/nowhere");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(document.title).toBe("Page not found · CareerPilot");
  });
});
