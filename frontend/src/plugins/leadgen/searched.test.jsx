import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SearchedMark } from "./SearchedMark";
import { agoWord, checkedFinding, searchedDetail, searchedLabel, searchedOf, searchedTip } from "./searchedLogic";

describe("the researched mark", () => {
  it("is empty when nothing was ever searched", () => {
    expect(searchedOf({ name: "A" }, null)).toBeNull();
    expect(renderToStaticMarkup(<SearchedMark company={{ name: "A" }} />)).toBe("");
  });
  it("takes the newest date across the row and the saved company", () => {
    const info = searchedOf({ searched: { at: "2026-12-08T10:00:00Z", researched: true } }, { verification: { checked_at: "2026-12-09T10:00:00Z" } });
    expect(info.at).toBe("2026-12-09T10:00:00Z");
    expect(info.researched && info.checked).toBe(true);
    expect(searchedLabel(info)).toMatch(/^Enriched 9 Dec/);
    expect(searchedDetail(info).what).toEqual(["Researched", "Checked"]); // what was done stays in the hover
  });
  it("says Enriched on every row, whether it was researched or checked (tester, 13 Dec: two words for one thing)", () => {
    expect(searchedLabel(searchedOf({ verification: { checked_at: "2026-12-09T10:00:00Z" } }))).toMatch(/^Enriched 9 Dec/);
  });
  it("shows on a row", () => {
    expect(renderToStaticMarkup(<SearchedMark company={{ searched: { at: "2026-12-08T10:00:00Z", researched: true } }} />)).toContain("Enriched 8 Dec");
  });

  it("names who did the latest lookup and when, in the tooltip", () => {
    const info = searchedOf({ searched: { at: "2026-12-08T10:00:00Z", researched: true, by: "Ann" } }, { researched_at: "2026-12-10T16:41:00Z", researched_by: "Parth" });
    expect(info.by).toBe("Parth");
    expect(searchedTip(info)).toMatch(/Last researched by Parth on 10 Dec 2026 at /);
    expect(searchedTip(searchedOf({ researched_at: "2026-12-10T16:41:00Z" }))).toMatch(/Last researched on 10 Dec 2026/);
  });

  it("describes the latest enrich for the hover card: what, who, when and how long ago", () => {
    const d = searchedDetail(searchedOf({ researched_at: "2026-12-10T16:41:00Z", researched_by: "Parth" }), Date.parse("2026-12-10T18:41:00Z"));
    expect(d).toMatchObject({ what: ["Researched"], by: "Parth", ago: "2 hours ago" });
    expect(d.when).toMatch(/^10 Dec 2026 at /);
    expect(agoWord("2026-12-10T18:40:30Z", Date.parse("2026-12-10T18:41:00Z"))).toBe("just now");
    expect(renderToStaticMarkup(<SearchedMark company={{ searched: { at: "2026-12-08T10:00:00Z", researched: true, by: "Ann" } }} />)).toContain("Ann");
  });
});

describe("the Research tab for a company not saved yet (tester 1.4)", () => {
  const info = { at: "2026-12-13T13:07:30Z", researched: false, checked: true };
  it("says what the check found, or that it found nothing", () => {
    expect(checkedFinding({ website: "", phone: "", email: "" }, info)).toBe("Looked up on 13 Dec 2026: no website, phone or email was found that we could tie to this company.");
    expect(checkedFinding({ web_email: "a@maydec.co.uk" }, info)).toBe("Looked up on 13 Dec 2026: on file now: email.");
    expect(checkedFinding({}, null)).toBe("");
    expect(checkedFinding({}, { ...info, researched: true })).toBe("");
  });
});
