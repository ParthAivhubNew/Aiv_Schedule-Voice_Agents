import { describe, expect, it } from "vitest";
import { MISSING, bucket, completenessOf, duplicateFlags, missingOf, firstSeen, listStats, openPicks } from "./listLogic";

const row = (id, extra = {}) => ({ id, name: `Co ${id}`, ...extra });
const ready = (id, extra = {}) => row(id, {
  email: `a@${id}.co.uk`, phone: "0113 496 0000", phone_screening: { status: "clear", ctps: false }, completeness: { pct: 100 },
  verification: { verdict: "verified", reasons: ["Company register: Active (checked live)"], email: { state: "verified" } }, ...extra,
});

describe("which tab a company is on", () => {
  it("puts anyone already in touch under contacted, even with a good email", () => {
    expect(bucket(ready("a", { connection: { last_contact_at: "2026-11-01T10:00:00Z" } }))).toBe("contacted");
    expect(bucket(ready("b", { connection: { last_called_at: "2026-11-01T10:00:00Z" } }))).toBe("contacted");
    expect(bucket(ready("c", { connection: { stage: "interested" } }))).toBe("contacted");
    expect(bucket(ready("d", { connection: { stage: "new" } }))).toBe("ready");
  });
  it("needs an unblocked email to be ready, and sends the rest to needs contact", () => {
    expect(bucket(ready("a"))).toBe("ready");
    expect(bucket(ready("b", { send_block: { code: "consent", reason: "x" } }))).toBe("needs");
    expect(bucket(row("c"))).toBe("needs");
    expect(bucket(ready("e", { email_route: { group: "reach_other_way", email: false, reason: "sole trader" } }))).toBe("other");
    expect(bucket(row("d", { phone: "0113 496 0000" }))).toBe("needs");
  });
  it("is not ready until every phone number has its TPS and CTPS result", () => {
    expect(bucket(ready("a"))).toBe("ready");
    expect(bucket(ready("b", { phone_screening: null }))).toBe("needs");
    expect(bucket(ready("c", { research: { phones: ["0113 496 1111"] } }))).toBe("needs"); // an extra number nobody screened
    expect(bucket(ready("d", { research: { phones: ["0113 496 1111"], phones_screening: [{ status: "listed", ctps: false }] } }))).toBe("ready"); // listed is still a result
  });
  it("is ready only when checked live, working and complete", () => {
    expect(bucket(ready("a", { verification: { verdict: "verified", reasons: ["Our records: Active, updated 3 days ago"], email: { state: "verified" } } }))).toBe("needs"); // stored copy, not checked
    expect(bucket(ready("b", { verification: { verdict: "looks_ok", reasons: ["Company register: Active (checked live)"], email: { state: "verified" } } }))).toBe("needs");
    expect(bucket(ready("c", { completeness: { pct: 86 } }))).toBe("needs"); // a detail is missing
    expect(bucket(ready("d", { verification: { verdict: "verified", reasons: ["Company register: Active (checked live)"], email: { state: "invalid" } } }))).toBe("needs");
    expect(bucket(ready("e", { verification: { verdict: "verified", reasons: ["Company register: Active (checked live)"], email: { state: "verified" }, phone: { verified: false } } }))).toBe("needs");
  });
});

describe("answers waiting for a choice", () => {
  it("ignores picks already applied and other kinds of fix", () => {
    const a = row("a", { verification: { fixes: [{ kind: "pick", field: "phone" }, { kind: "pick", field: "email", applied: true }, { kind: "fix", field: "website" }] } });
    expect(openPicks(a).map((f) => f.field)).toEqual(["phone"]);
    expect(openPicks(row("b"))).toEqual([]);
  });
});

describe("possible duplicates and shared phones", () => {
  it("marks rows with the same company number, domain, or name and postcode", () => {
    const flags = duplicateFlags([
      row("1", { registration_number: "01234567" }), row("2", { registration_number: "01234567" }),
      row("3", { domain: "acme.co.uk" }), row("4", { domain: "ACME.co.uk" }),
      row("5", { name: "Bright Cafe", postcode: "LS1 4AP" }), row("6", { name: "bright cafe", postcode: "ls14ap" }),
      row("7", { name: "Lone", postcode: "LS1 4AP" }),
    ]);
    ["1", "2", "3", "4", "5", "6"].forEach((id) => expect(flags[id]).toContain("duplicate"));
    expect(flags["7"]).toBeUndefined();
  });
  it("ignores phone formatting, and one company twice is not a shared phone", () => {
    const flags = duplicateFlags([
      row("1", { phone: "0113 496 0000", registration_number: "AAA11111" }), row("2", { phone: "01134960000", registration_number: "BBB22222" }),
      row("3", { phone: "0161 496 0000", registration_number: "CCC33333" }), row("4", { phone: "0161 496 0000", registration_number: "CCC33333" }),
    ]);
    expect(flags["1"]).toEqual(["shared_phone"]);
    expect(flags["2"]).toEqual(["shared_phone"]);
    expect(flags["3"]).toEqual(["duplicate"]);
  });
});

describe("duplicate flags ignore what is not a duplicate", () => {
  it("does not flag different contacts at one company, or companies sharing a mail or social host", () => {
    const flags = duplicateFlags([
      row("1", { registration_number: "01234567", contact_name: "Ann" }), row("2", { registration_number: "01234567", contact_name: "Bob" }),
      row("3", { domain: "gmail.com" }), row("4", { domain: "gmail.com" }),
      row("5", { domain: "facebook.com" }), row("6", { domain: "m.facebook.com" }),
    ]);
    expect(flags).toEqual({});
    const same = duplicateFlags([row("7", { registration_number: "09", contact_name: "Ann" }), row("8", { registration_number: "09", contact_name: "ann" })]);
    expect(same["7"]).toEqual(["duplicate"]);
  });
});

describe("list numbers", () => {
  it("words where a company first came from", () => {
    expect(firstSeen({ source: "import", created_at: "2026-11-03T10:00:00Z" })).toBe("Imported from your file · 3 Nov 2026");
    expect(firstSeen({ source: "weird" })).toBe("Added by hand");
    // the origins the server writes that used to show as "Added by hand" (plan 10, Phase 0)
    expect(firstSeen({ source: "inbound_call" })).toBe("Called you");
    expect(firstSeen({ source: "social" })).toBe("Engaged on social media or booked through your page");
    expect(firstSeen({ source: "api" })).toBe("Added through the API");
    expect(firstSeen({ source: "scout" })).toBe("Found with Find Leads");
  });
  it("averages only scored rows, counts ready ones, and says Mixed without a clear majority", () => {
    const rows = [ready("a", { source: "import", fit: { score: 80 } }), row("b", { source: "scout", fit: { score: 40 } }), row("c", { source: "import" }), row("d", { source: "manual" })];
    expect(listStats(rows)).toEqual({ ready: 1, avgFit: 60, source: "Mixed", held: 0 });
    expect(listStats([row("x", { source: "import" }), row("y", { source: "import" })])).toEqual({ ready: 0, avgFit: null, source: "Your file", held: 0 });
    expect(listStats([])).toEqual({ ready: 0, avgFit: null, source: "", held: 0 });
  });
});

describe("what is missing before a company is Ready", () => {
  const keys = (a) => missingOf(a).sort();
  it("a company with nothing missing is Ready and has no gaps", () => {
    expect(missingOf(ready("a"))).toEqual([]);
    expect(bucket(ready("a"))).toBe("ready");
  });
  it("one company can miss several things at once, so the gaps overlap", () => {
    const a = ready("b", { phone_screening: null, completeness: { pct: 86 }, verification: { verdict: "verified", reasons: ["Our records: Active"], email: { state: "verified" } } });
    expect(keys(a)).toEqual(["details", "register", "tps"]);
    expect(bucket(a)).toBe("needs");
  });
  it("no email and no phone are gaps of their own", () => {
    const a = row("c");
    expect(keys(a)).toContain("email");
    expect(keys(a)).toContain("phone");
    expect(keys(a)).not.toContain("tps"); // no number, so nothing to screen
  });
  it("a company that has an email and a phone is never filed under no email", () => {
    const a = ready("d", { completeness: { pct: 71 } });
    expect(keys(a)).toEqual(["details"]);
    expect(bucket(a)).toBe("needs");
  });
  it("an email that was not confirmed, one that is blocked and a phone found wrong each show", () => {
    expect(keys(ready("e", { verification: { verdict: "verified", reasons: ["Company register: Active (checked live)"], email: { state: "unchecked" } } }))).toContain("emailcheck");
    expect(keys(ready("f", { send_block: { code: "consent", reason: "x" } }))).toContain("blocked");
    expect(keys(ready("g", { verification: { verdict: "verified", reasons: ["Company register: Active (checked live)"], email: { state: "verified" }, phone: { verified: false } } }))).toContain("phonecheck");
  });
  it("every gap has a label and a next step", () => {
    MISSING.forEach(([key, label, tip]) => { expect(key && label && tip).toBeTruthy(); });
    expect(new Set(MISSING.map(([k]) => k)).size).toBe(MISSING.length);
  });
});

describe("completeness counts the checks as well as the details", () => {
  const full = { pct: 100, have: ["Website", "Phone", "Email", "Address", "Industry", "People", "Size"], missing: [] };
  it("is 100% only when the company is Ready", () => {
    const a = ready("a", { completeness: full });
    expect(completenessOf(a).pct).toBe(100);
    expect(completenessOf(a).missing).toEqual([]);
    expect(bucket(a)).toBe("ready");
  });
  it("is below 100% when the details are full but a check is missing", () => {
    const a = ready("b", { completeness: full, phone_screening: null, verification: { verdict: "verified", reasons: ["Our records: Active"], email: { state: "unchecked" } } });
    const c = completenessOf(a);
    expect(c.pct).toBeLessThan(100);
    expect(c.missing).toEqual(expect.arrayContaining(["Register checked live", "Email confirmed", "TPS and CTPS checked"]));
    expect(bucket(a)).toBe("needs");
  });
  it("counts the 7 details and the 4 checks, 11 in all", () => {
    const c = completenessOf(ready("c", { completeness: full, phone_screening: null }));
    expect(c.pct).toBe(Math.round((100 * 10) / 11)); // only TPS missing: 10 of 11
  });
  it("is null when the server sent no count", () => {
    expect(completenessOf(row("d"))).toBeNull();
  });
});
