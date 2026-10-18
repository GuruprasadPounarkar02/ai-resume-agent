import { describe, expect, it } from "vitest";
import { json, mockFetch } from "../test/fetchMock";
import { api, ApiError } from "./api";

describe("api client", () => {
  it("returns parsed JSON on success", async () => {
    mockFetch({ "GET /api/health": () => json({ status: "ok" }) });
    await expect(api.health()).resolves.toMatchObject({ status: "ok" });
  });

  it("turns the backend error shape into an ApiError", async () => {
    mockFetch({
      "POST /api/health/ollama/test": () =>
        json({ error: { code: "ollama_unavailable", message: "Could not connect.", hint: "Run ollama serve" } }, 503),
    });
    const err = await api.ollamaTest().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 503, code: "ollama_unavailable", hint: "Run ollama serve" });
  });

  it("reports an unreachable backend when fetch rejects", async () => {
    mockFetch({});
    await expect(api.health()).rejects.toMatchObject({ code: "backend_unreachable" });
  });

  it("treats a proxy 502 without a JSON body as an unreachable backend", async () => {
    mockFetch({ "GET /api/health": () => new Response("Bad gateway", { status: 502 }) });
    await expect(api.health()).rejects.toMatchObject({ code: "backend_unreachable" });
  });

  it("sends JSON when saving preferences", async () => {
    const { calls } = mockFetch({ "PUT /api/settings": () => json({}) });
    await api.saveJobPreferences({
      countries: ["India"],
      role_levels: ["junior"],
      role_categories: [],
      keywords: [],
      work_modes: ["remote"],
      min_match_score: 40,
    });
    expect(calls[0].body).toMatchObject({ job_preferences: { countries: ["India"], min_match_score: 40 } });
  });
});
