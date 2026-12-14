import { describe, expect, it } from "vitest";
import { tileMissLine, tpsLine } from "./territoryLogic";
import { letterClientId } from "./OutcomeSheet";

describe("team issues 2.1-2.4", () => {
  it("a letter tapped again soon reuses its id, so a retry is never a second letter", () => {
    const a = letterClientId("biz_1", 1000);
    expect(letterClientId("biz_1", 1000 + 9 * 60000)).toBe(a);
    expect(letterClientId("biz_2", 1000)).not.toBe(a);
    expect(letterClientId("biz_1", 1000 + 11 * 60000)).not.toBe(a);
  });

  it("a search hidden by the picked card says where the match is", () => {
    expect(tileMissLine("email", { all: 1, email: 0 })).toBe('No match under "Can email now". 1 business matches in All businesses.');
    expect(tileMissLine("all", { all: 1 })).toBe("");
    expect(tileMissLine("email", { all: 0 })).toBe("");
  });

  it("explains why few can be called now", () => {
    expect(tpsLine({ tps_due: 0 })).toBe("");
    expect(tpsLine({ tps_due: 4812, tps_aged: 4700 })).toBe(
      "4,812 numbers need a TPS/CTPS recheck before calling: 4,700 last checked more than 14 days ago, the rest never checked.");
    expect(tpsLine({ tps_due: 1, tps_aged: 0 })).toBe("1 number needs a TPS/CTPS recheck before calling.");
  });
});

describe("TPS cell on a row", () => {
  const now = Date.parse("2026-12-14T12:00:00Z");
  it("says when it was checked and when it needs checking again", async () => {
    const { tpsRowLine } = await import("./territoryLogic");
    expect(tpsRowLine(null, now)).toBe("");
    expect(tpsRowLine({ checked_at: null, due: true }, now)).toBe("TPS/CTPS never checked · check before calling");
    expect(tpsRowLine({ checked_at: "2026-11-20T10:00:00Z", due: true }, now)).toBe("TPS/CTPS last checked 20 Nov · recheck due since 4 Dec");
    expect(tpsRowLine({ checked_at: "2026-12-10T10:00:00Z", due: false }, now)).toBe("TPS/CTPS checked 10 Dec · recheck by 24 Dec");
  });

  it("the Can call card holds every number and says how many are ready", async () => {
    const { tileCards, tpsRow } = await import("./territoryLogic");
    const call = tileCards({ all: 10, call: 7, call_ready: 2, tps_due: 5 }).find((c) => c.id === "call");
    expect([call.label, call.count, call.sub]).toEqual(["Can call", 7, "2 ready now · 5 recheck due"]);
    expect(tpsRow({ checked_at: null }, now).tone).toBe("never");
    expect(tpsRow({ checked_at: "2026-12-10T10:00:00Z" }, now).tone).toBe("ok");
  });
});
