import { vi } from "vitest";

type Responder = (init: RequestInit | undefined) => Response | Promise<Response>;

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/**
 * Replace global fetch with a route table keyed by "METHOD /path".
 * Unknown routes reject, simulating a backend that is not running.
 */
export function mockFetch(routes: Record<string, Responder>) {
  const calls: { key: string; body?: unknown }[] = [];
  const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const key = `${init?.method ?? "GET"} ${new URL(url, "http://localhost").pathname}`;
    const raw = init?.body;
    calls.push({ key, body: typeof raw === "string" ? JSON.parse(raw) : raw ?? undefined });
    const responder = routes[key];
    if (!responder) throw new TypeError("Failed to fetch");
    return responder(init);
  });
  return { spy, calls };
}

export const healthOk = {
  status: "ok",
  app: "CareerPilot AI",
  version: "0.1.0",
  environment: "development",
  database_ok: true,
  time: "2026-10-17T12:00:00Z",
};

export const ollamaReady = {
  base_url: "http://localhost:11434",
  reachable: true,
  ready: true,
  version: "0.12.0",
  configured_model: "llama3.2:3b",
  model_available: true,
  available_models: ["llama3.2:3b"],
  message: "Ollama is running and 'llama3.2:3b' is installed.",
  hint: null,
  runs_locally: true,
};

export const ollamaDown = {
  ...ollamaReady,
  reachable: false,
  ready: false,
  version: null,
  model_available: false,
  available_models: [],
  message: "Ollama is not reachable at http://localhost:11434.",
  hint: "Start Ollama (run `ollama serve`, or open the Ollama desktop app).",
};
