import { describe, expect, it } from "vitest";
import { wordDiff } from "./diff";

describe("wordDiff", () => {
  it("marks added and removed words", () => {
    const parts = wordDiff("Built REST services for reporting", "Built REST services with FastAPI for reporting");
    expect(parts.filter((p) => p.type === "added").map((p) => p.text.trim())).toEqual(["with FastAPI"]);
    expect(parts.filter((p) => p.type === "removed")).toEqual([]);
    expect(parts.map((p) => p.text).join("").replace(/\s+/g, " ")).toContain("Built REST services");
  });

  it("handles complete replacement and empty input", () => {
    expect(wordDiff("", "New summary")).toEqual([{ text: "New summary", type: "added" }]);
    expect(wordDiff("Old", "")).toEqual([{ text: "Old", type: "removed" }]);
  });
});
