import { describe, expect, it } from "vitest";
import { checkState, checkedOn, lastRunId } from "./accountsLogic";

const row = (id, job, at) => ({ id, verification: job ? { job_id: job, checked_at: at } : undefined });

describe("which companies the latest check has just been through", () => {
  const rows = [row("a", "chk_1", "2026-11-30T09:00:00Z"), row("b", "chk_1", "2026-11-30T09:01:00Z"), row("c", "chk_2", "2026-12-01T10:00:00Z"), row("d"), row("e", "chk_2", "2026-12-01T10:02:00Z")];

  it("the latest run is the one on the newest saved result", () => {
    expect(lastRunId(rows)).toBe("chk_2");
    expect(lastRunId([])).toBe("");
    expect(lastRunId([row("x")])).toBe("");
  });
  it("tells now, new, before and never apart", () => {
    const now = new Set(["d"]);
    expect(checkState(rows[3], "chk_2", now)).toBe("now");
    expect(checkState(rows[2], "chk_2", now)).toBe("new");
    expect(checkState(rows[0], "chk_2", now)).toBe("before");
    expect(checkState(row("z"), "chk_2", new Set())).toBe("never");
  });
  it("after the next five are checked, the first five become before and the new five are new", () => {
    const first = [row("a", "chk_1", "2026-12-01T09:00:00Z"), row("b", "chk_1", "2026-12-01T09:01:00Z")];
    expect(first.map((r) => checkState(r, lastRunId(first), new Set()))).toEqual(["new", "new"]);
    const both = [...first, row("c", "chk_2", "2026-12-01T11:00:00Z")];
    expect(both.map((r) => checkState(r, lastRunId(both), new Set()))).toEqual(["before", "before", "new"]);
  });
  it("a company in the running check is now even if an earlier run checked it", () => {
    expect(checkState(rows[0], "chk_2", new Set(["a"]))).toBe("now");
  });
  it("writes the day it was checked", () => {
    expect(checkedOn(rows[0])).toMatch(/30 Nov 2026/);
    expect(checkedOn(row("q"))).toBe("");
  });
});
