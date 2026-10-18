import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { healthOk, json, mockFetch, ollamaDown, ollamaReady } from "../test/fetchMock";
import { DashboardPage } from "./DashboardPage";

const renderPage = () =>
  render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );

const row = (title: string) => screen.getByRole("heading", { name: title }).closest("li")!;

describe("DashboardPage", () => {
  it("shows all checks passing when backend, database and Ollama are ready", async () => {
    mockFetch({
      "GET /api/health": () => json(healthOk),
      "GET /api/health/ollama": () => json(ollamaReady),
    });
    renderPage();

    expect(await screen.findByText("4 of 5 checks passing")).toBeInTheDocument();
    expect(within(row("Backend")).getByRole("img", { name: "Working" })).toBeInTheDocument();
    expect(within(row("Local model")).getByText("llama3.2:3b is installed.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run test prompt" })).toBeEnabled();
  });

  it("runs the test prompt and shows the model's reply", async () => {
    const { calls } = mockFetch({
      "GET /api/health": () => json(healthOk),
      "GET /api/health/ollama": () => json(ollamaReady),
      "POST /api/health/ollama/test": () => json({ model: "llama3.2:3b", reply: "Hello from Ollama", seconds: 1.42 }),
    });
    renderPage();

    await userEvent.click(await screen.findByRole("button", { name: "Run test prompt" }));
    expect(await screen.findByText("Hello from Ollama")).toBeInTheDocument();
    expect(screen.getByText("5 of 5 checks passing")).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /api/health/ollama/test")).toBe(true);
  });

  it("explains how to start Ollama when it is not running", async () => {
    mockFetch({
      "GET /api/health": () => json(healthOk),
      "GET /api/health/ollama": () => json(ollamaDown),
    });
    renderPage();

    const ollamaRow = row("Ollama");
    expect(await within(ollamaRow).findByRole("img", { name: "Not working" })).toBeInTheDocument();
    expect(within(ollamaRow).getByText(/ollama serve/)).toBeInTheDocument();
    expect(within(row("Local model")).getByText("Waiting for Ollama.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run test prompt" })).toBeDisabled();
  });

  it("shows a clear error when the backend is not running", async () => {
    mockFetch({}); // every request fails like a refused connection
    renderPage();

    const backendRow = row("Backend");
    expect(await within(backendRow).findByText("Can't reach the CareerPilot backend.")).toBeInTheDocument();
    expect(within(backendRow).getByText(/uvicorn app\.main:app/)).toBeInTheDocument();
    expect(within(row("Database")).getByText("Waiting for the backend.")).toBeInTheDocument();
    expect(screen.getByText("0 of 5 checks passing")).toBeInTheDocument();
  });

  it("shows the backend's error message when the test prompt fails", async () => {
    mockFetch({
      "GET /api/health": () => json(healthOk),
      "GET /api/health/ollama": () => json(ollamaReady),
      "POST /api/health/ollama/test": () =>
        json(
          {
            error: {
              code: "llm_timeout",
              message: "The local model did not respond within 120 seconds.",
              hint: "Try again, use a smaller model, or raise OLLAMA_TIMEOUT_SECONDS.",
            },
          },
          504,
        ),
    });
    renderPage();

    await userEvent.click(await screen.findByRole("button", { name: "Run test prompt" }));
    expect(await screen.findByText(/did not respond within 120 seconds/)).toBeInTheDocument();
    expect(screen.getByText(/OLLAMA_TIMEOUT_SECONDS/)).toBeInTheDocument();
  });
});
