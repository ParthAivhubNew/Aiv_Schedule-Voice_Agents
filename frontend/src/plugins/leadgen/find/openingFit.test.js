import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

// 2026-12-02: after a restart the Best fit opening list took 50-71 s and the screen gave up. The server now answers with best match
// (fit_pending) while it works Best fit out; the screen says so and switches by itself.
describe("waiting for Best fit", () => {
  it("shows the server's note and asks again quietly until Best fit is ready", () => {
    const search = read("./FindLeadsSearch.jsx");
    expect(search).toContain('setBroadenedNote(r.fit_pending ? r.fit_pending_note || "" : r.broadened ? r.broadened_note || "" : "");');
    expect(search).toContain("if (r.fit_pending) waitForFit(myRun, query, f);");
    expect(search).toContain("if (mine !== runId.current || fitTries.current >= 24) return;"); // a new search, or two minutes, stops it
    expect(search).toContain('else search(null, f, 0, null, undefined, "fit", true);');
  });
});
