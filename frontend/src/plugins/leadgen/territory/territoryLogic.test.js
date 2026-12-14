import { describe, expect, it } from "vitest";
import { NEW_MAX, clampNewSize, ago, lastLine, newHeading, newPaging, permissionLine, pillOf, readyLine, showMoreText, territoryQuery, tileCards,
  PENDING_CALL_KEY, exportRange, methodsFor, actionsFor, canTakeEmailYes, editBody, sheetStart, dueLine, recentLine, activityBody, clearPendingCall, historyLine, outcomeChoices, readPendingCall, savePendingCall, sheetProblem, telHref } from "./territoryLogic";

const memory = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };

describe("My territory page logic", () => {
  it("draws each pill from the server's answer: tick, question mark, struck through, or Google", () => {
    expect(pillOf("call", { state: "yes", reason: "ok" })).toMatchObject({ mark: "✓", struck: false, label: "Call" });
    expect(pillOf("email", { state: "ask", reason: "Sole trader: ask permission first" })).toMatchObject({ mark: "?", struck: false });
    expect(pillOf("visit", { state: "no", reason: "Asked not to be contacted" })).toMatchObject({ struck: true, mark: "" });
    expect(pillOf("call", { state: "google", reason: "x" }).mark).toBe("G");
    expect(pillOf("call", undefined).struck).toBe(true); // no answer is never shown as allowed
  });

  it("keeps the four tiles in the note's order with the server's counts", () => {
    const cards = tileCards({ all: 10, call: 3, email: 4, visit: 2, tps_due: 5 });
    expect(cards.map((c) => [c.label, c.count])).toEqual([["All businesses", 10], ["Can call now", 3], ["Can email now", 4], ["Visit or post first", 2], ["Needs TPS check", 5], ["Follow-ups due", 0]]);
  });

  it("says who last touched a business and when", () => {
    const now = Date.parse("2026-12-04T12:00:00Z");
    expect(ago("2026-12-04T09:00:00Z", now)).toBe("today");
    expect(lastLine({ kind: "visit", at: "2026-12-01T09:00:00Z", by_name: "Sam" }, now)).toBe("Visited 3 days ago by Sam");
    expect(lastLine(null)).toBe("");
  });

  it("builds the list query and leaves defaults out", () => {
    expect(territoryQuery({})).toBe("");
    expect(territoryQuery({ tile: "call", q: " bn1 ", page: 2, forId: "op_1" })).toBe("?tile=call&q=bn1&page=2&for=op_1");
  });

  it("writes a permission record as a sentence", () => {
    const line = permissionLine({ channel: "email", granted: true, method: "visit", person_name: "Jo", by_name: "Sam", at: "2026-12-01T10:00:00Z" });
    expect(line).toMatch(/^Said yes to email \(Jo\), on a visit, recorded by Sam on 1 Dec 2026$/);
    expect(permissionLine({ channel: "call", granted: false, method: "call" })).toBe("Withdrew phone calls, on a call");
  });

  it("offers more rows only while some are left", () => {
    expect(showMoreText(50, 120)).toBe("Show more (70 left)");
    expect(showMoreText(120, 120)).toBe("");
  });

  it("says the territory is being got ready on its first open", () => {
    expect(readyLine(["BN1", "BN2"])).toBe("Getting your territory (BN1, BN2) ready. The first time takes about half a minute; this page fills in by itself.");
  });

  it("keeps the New in your areas page size between 1 and 50, ten when it makes no sense", () => {
    expect([5, 10, 25, 50, 7, "33"].map(clampNewSize)).toEqual([5, 10, 25, 50, 7, 33]);
    expect([0, 51, -3, "abc", null, undefined].map(clampNewSize)).toEqual([5, 5, 5, 5, 5, 5]);
    expect(NEW_MAX).toBe(50);
  });
  it("heads New in your areas with the count and pages it ten at a time", () => {
    expect(newHeading(null)).toBe("");
    expect(newHeading({ days: 30, total: 0, rows: [] })).toBe("Nothing new in your areas in the last 30 days.");
    expect(newHeading({ days: 30, total: 99, rows: [] })).toBe("99 new in your areas in the last 30 days");
    expect(newPaging({ total: 99, page: 1, size: 10 })).toEqual({ from: 1, to: 10, total: 99, page: 1, pages: 10, prev: false, next: true });
    expect(newPaging({ total: 99, page: 10, size: 10 })).toEqual({ from: 91, to: 99, total: 99, page: 10, pages: 10, prev: true, next: false });
    expect(newPaging({ total: 3, page: 1, size: 10 }).pages).toBe(1);
    expect(newPaging(null)).toMatchObject({ from: 0, to: 0, total: 0, pages: 1 });
  });

  // plan 17, C2
  it("requires an outcome for a visit or a call, but not for a letter or a note", () => {
    const now = Date.parse("2026-12-02T12:00:00Z");
    expect(sheetProblem({ kind: "visit", outcome: "", now })).toBe("Choose what happened.");
    expect(sheetProblem({ kind: "call", outcome: "", now })).toBe("Choose what happened.");
    expect(sheetProblem({ kind: "note", outcome: "", note: "x", now })).toBe("");
    expect(sheetProblem({ kind: "letter", now })).toBe("");
    expect(sheetProblem({ kind: "visit", outcome: "interested", note: "x".repeat(1001), now })).toMatch(/1,000/);
  });
  it("refuses a time in the future or more than 30 days back, and a date follow-up with no date", () => {
    const now = Date.parse("2026-12-02T12:00:00Z");
    expect(sheetProblem({ kind: "visit", outcome: "interested", when: "2026-12-02T14:00:00Z", now })).toBe("That time is in the future.");
    expect(sheetProblem({ kind: "visit", outcome: "interested", when: "2026-10-30T12:00:00Z", now })).toMatch(/30 days/);
    expect(sheetProblem({ kind: "visit", outcome: "interested", when: "2026-11-30T12:00:00Z", now })).toBe("");
    expect(sheetProblem({ kind: "note", note: "x", followUp: "date", followDate: "", now })).toBe("Choose the follow-up date.");
  });
  it("sends only what the kind takes", () => {
    expect(activityBody({ kind: "call", outcome: "voicemail", spokeTo: "", note: " hi ", followUp: "1w", clientId: "act_x" }))
      .toEqual({ kind: "call", outcome: "voicemail", note: "hi", follow_up: "1w", client_id: "act_x" });
    expect(activityBody({ kind: "note", outcome: "interested", spokeTo: "owner", note: "n", followUp: "date", followDate: "2026-12-20" }))
      .toEqual({ kind: "note", note: "n", follow_up: "2026-12-20" });
  });
  it("offers Call only when allowed, Visit and Letter unless do-not-contact, Note always", () => {
    const ch = (call) => ({ channels: { call: { state: call } }, dnc: false });
    expect(actionsFor(ch("yes"))).toEqual(["call", "visit", "letter", "note"]);
    expect(actionsFor(ch("no"))).toEqual(["visit", "letter", "note"]);
    expect(actionsFor({ ...ch("no"), dnc: true })).toEqual(["note"]);
    expect(actionsFor(ch("yes"), { canEdit: false })).toEqual([]);
  });
  it("keeps a started call for two hours, then forgets it", () => {
    const store = memory();
    savePendingCall(store, { business_id: "b1", name: "Alpha", started_at: 1000 });
    expect(readPendingCall(store, 1000 + 60000)).toMatchObject({ business_id: "b1" });
    expect(readPendingCall(store, 1000 + 2 * 3600 * 1000 + 1)).toBe(null);
    expect(store.getItem(PENDING_CALL_KEY)).toBe(null);
    savePendingCall(store, { business_id: "b1", started_at: 5 });
    clearPendingCall(store);
    expect(readPendingCall(store, 6)).toBe(null);
    expect(telHref("01273 100 001")).toBe("tel:01273100001");
  });
  it("reads the outcomes from the server and writes a history line", () => {
    expect(outcomeChoices("call", { call: [{ code: "no_answer", label: "No answer or not in" }] })).toEqual([{ code: "no_answer", label: "No answer or not in" }]);
    expect(outcomeChoices("call", null)).toEqual([]);
    const now = Date.parse("2026-12-04T12:00:00Z");
    expect(historyLine({ kind: "call", at: "2026-12-01T09:00:00Z", by_name: "Sam", outcome_label: "Spoke: interested", follow_up_due: "2026-12-09" }, now))
      .toBe("Called 3 days ago by Sam · Spoke: interested · follow up 9 Dec");
    expect(historyLine({ kind: "note", at: "2026-12-04T09:00:00Z", by_name: "Sam" }, now)).toBe("Note today by Sam");
  });
  it("says when a follow-up is due (plan 17, C3)", () => {
    const now = new Date(2026, 11, 4, 12).getTime();
    expect(dueLine("2026-12-04", now)).toBe("Follow-up due today");
    expect(dueLine("2026-12-02", now)).toBe("Follow-up overdue since 2 Dec");
    expect(dueLine("2026-12-09", now)).toBe("Follow-up due 9 Dec");
    expect(dueLine("", now)).toBe("");
  });
  it("says another advisor contacted the business recently (plan 17, C4)", () => {
    const now = Date.parse("2026-12-04T12:00:00Z");
    expect(recentLine({ by_name: "Sam", kind: "letter", at: "2026-12-01T09:00:00Z" }, now)).toBe("Another advisor (Sam) wrote 3 days ago");
    expect(recentLine(null)).toBe("");
  });
  it("offers They said yes to email only to a sole trader or partnership the server says may give it (plan 17, C5)", () => {
    const ask = { state: "ask", reason: "Sole trader: ask permission first", action: "record_permission" };
    expect(canTakeEmailYes({ kind: "sole_trader", channels: { email: ask } })).toBe(true);
    expect(canTakeEmailYes({ kind: "partnership", channels: { email: { state: "no", reason: "No email address yet", action: "record_permission" } } })).toBe(true);
    expect(canTakeEmailYes({ kind: "company", channels: { email: ask } })).toBe(false);
    expect(canTakeEmailYes({ kind: "sole_trader", channels: { email: { state: "yes" } } })).toBe(false);
    expect(canTakeEmailYes({ kind: "sole_trader", dnc: true, channels: { email: ask } })).toBe(false);
    expect(activityBody({ kind: "visit", outcome: "interested", followUp: "none", emailYes: true, email: " sam@x.co.uk ", wording: "Yes" }).email_permission)
      .toEqual({ granted: true, email: "sam@x.co.uk", wording: "Yes" });
    expect(sheetProblem({ kind: "visit", outcome: "interested", emailYes: true, email: "nope" })).toBe("Give the email address they said yes for.");
  });
  it("shows Calls to check only when the server counted them, and the flag in the history (plan 17, C6)", () => {
    expect(tileCards({ all: 1 }).map((c) => c.id)).not.toContain("flagged");
    expect(tileCards({ all: 1, flagged: 2 }).find((c) => c.id === "flagged")).toMatchObject({ label: "Calls to check", count: 2 });
    expect(historyLine({ kind: "call", at: "2026-12-04T09:00:00Z", by_name: "Sam", outcome_label: "Spoke: interested", flag: "Number is on TPS" },
      Date.parse("2026-12-04T12:00:00Z"))).toBe("Called today by Sam · Spoke: interested · To check: Number is on TPS");
  });
  it("starts a change from the saved entry and sends no id with it (plan 17, C7)", () => {
    const start = sheetStart({ id: "act_1", kind: "visit", at: "2026-12-02T10:00:00Z", outcome: "not_now", spoke_to: "owner", note: "Busy", follow_up_due: "2026-12-09" });
    expect(start).toMatchObject({ outcome: "not_now", spokeTo: "owner", note: "Busy", followUp: "date", followDate: "2026-12-09" });
    expect(sheetStart(null).followUp).toBe("none");
    const body = editBody({ kind: "visit", outcome: "interested", spokeTo: "owner", note: "x", followUp: "none", clientId: "act_x", emailYes: true, email: "a@b.co" });
    expect(body).toEqual({ outcome: "interested", spoke_to: "owner", note: "x", follow_up: "none" });
  });
  it("offers the soft opt-in for an email permission only, and writes it as a sentence (plan 17, C8)", () => {
    expect(methodsFor("email", true).map((m) => m.id)).toContain("soft_opt_in");
    expect(methodsFor("call", true).map((m) => m.id)).not.toContain("soft_opt_in");
    expect(methodsFor("email", false).map((m) => m.id)).not.toContain("soft_opt_in");
    expect(permissionLine({ channel: "email", granted: true, method: "soft_opt_in", basis: "lapsed_customer", basis_on: "2025-06-01", by_name: "Sam" }))
      .toBe("Soft opt-in for email (past (lapsed) customer since 2025-06-01), recorded by Sam");
  });
  it("asks for the export's period, both ends optional (plan 17, C9)", () => {
    expect(exportRange("", "")).toBe("");
    expect(exportRange("2026-11-01", "2026-11-30")).toBe("?from=2026-11-01&to=2026-11-30");
    expect(exportRange("", "2026-11-30")).toBe("?to=2026-11-30");
  });
});
