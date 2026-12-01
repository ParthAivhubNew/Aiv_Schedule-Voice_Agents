import { describe, expect, it } from "vitest";
import { nothingNew } from "./accountsLogic";

const v = (extra = {}) => ({ checked_at: "2026-12-01T10:00:00Z", stages: ["our_records", "registry", "website", "email"], web_searched: true, nothing_new: true, ...extra });

describe("a search that found nothing new", () => {
  it("names the sources searched and the day", () => {
    const n = nothingNew(v());
    expect(n.sources).toEqual(["Our records", "Outreach register", "Company website", "Email address", "Web research"]);
    expect(n.when).toMatch(/1 Dec 2026/);
  });
  it("says nothing when something was found, when the web was not searched, or when nothing was checked", () => {
    expect(nothingNew(v({ nothing_new: false }))).toBeNull();
    expect(nothingNew(v({ web_searched: false }))).toBeNull();
    expect(nothingNew(undefined)).toBeNull();
    expect(nothingNew({})).toBeNull();
  });
});
