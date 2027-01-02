import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../../api/apiClient", () => ({ api: {}, apiRequest: () => new Promise(() => {}) }));

import { EnrichingMark, rowRunState } from "../CheckCompanies";

const job = { status: "running", now: [{ id: "a", step: "Looking for an email" }], results: [{ id: "done" }] };
const locked = new Set(["a", "b", "done"]);

describe("a row says when its company is being enriched", () => {
  it("knows the company being worked on, the ones waiting, and the ones finished", () => {
    expect(rowRunState("a", job, locked)).toEqual({ state: "now", step: "Looking for an email" });
    expect(rowRunState("b", job, locked)).toEqual({ state: "waiting", step: "" });
    expect(rowRunState("done", job, locked)).toBeNull();
    expect(rowRunState("other", job, locked)).toBeNull();
    expect(rowRunState("b", { ...job, pause: true, now: [] }, locked)).toEqual({ state: "paused", step: "" });
    expect(rowRunState("b", { ...job, status: "done" }, locked)).toBeNull();
    expect(rowRunState("x", null, new Set(), true)).toEqual({ state: "now", step: "" }); // one lookup started from the row
  });
  it("shows a mark with a work-in-progress note, and nothing when idle", () => {
    const now = renderToStaticMarkup(<EnrichingMark run={{ state: "now", step: "Looking for an email" }} />);
    expect(now).toContain("Enriching now");
    expect(now).toContain("Work in progress");
    expect(renderToStaticMarkup(<EnrichingMark run={{ state: "waiting", step: "" }} />)).toContain("Waiting to enrich");
    expect(renderToStaticMarkup(<EnrichingMark run={null} />)).toBe("");
  });
});
