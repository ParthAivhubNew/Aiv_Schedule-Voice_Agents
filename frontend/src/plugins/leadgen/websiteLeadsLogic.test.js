import { describe, expect, it } from "vitest";
import { FILTERS, mergePeople, stateOf, whatTheyDid } from "./websiteLeadsLogic";

const form = { id: "f1", name: "Contact us", fields: [{ id: "n", maps_to: "contact_name" }, { id: "c", maps_to: "name" }] };
const answer = (extra) => ({ id: "s1", form_id: "f1", email: "Tom@acme.example", status: "approved", lead_id: "l1", answers: { n: "Tom", c: "Acme" }, created_at: "2026-12-01T10:00:00Z", ...extra });
const visit = (extra) => ({ lead_id: "l1", email: "tom@acme.example", company: "Acme", views: 2, pages: [], last_at: "2026-12-05T10:00:00Z", ...extra });

describe("people on Forms & visitors", () => {
  it("shows someone who answered and visited once, dated by the latest", () => {
    const rows = mergePeople([form], [answer()], {}, [visit()]);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ name: "Tom", company: "Acme", at: "2026-12-05T10:00:00Z" });
    expect(whatTheyDid(rows[0])).toBe("Filled in Contact us · 2 page views");
  });
  it("joins on the email when the answer is not saved yet", () => {
    expect(mergePeople([form], [answer({ lead_id: "", status: "pending" })], {}, [visit({ lead_id: "" })])).toHaveLength(1);
  });
  it("never calls a visitor blocked", () => {
    const [row] = mergePeople([], [], {}, [visit({ lead_id: "" })]);
    expect(stateOf(row)).toBe("visited");
  });
  it("tells saved, checking and blocked apart", () => {
    const state = (extra) => stateOf(mergePeople([form], [answer(extra)], {}, [])[0]);
    expect([state({}), state({ lead_id: "", status: "pending" }), state({ lead_id: "", status: "blocked" })]).toEqual(["lead", "checking", "blocked"]);
  });
  it("skips answers whose form was deleted", () => {
    expect(mergePeople([], [answer()], {}, [])).toEqual([]);
  });
  it("counts only unsaved form answers as not saved", () => {
    const test = FILTERS.find(([id]) => id === "checking")[2];
    expect(test(mergePeople([], [], {}, [visit({ lead_id: "" })])[0])).toBe(false);
  });
});
