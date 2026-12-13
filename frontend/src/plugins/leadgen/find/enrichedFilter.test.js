import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Reach } from "../FindLeadsParts";
import { summaryChips } from "../filterSummary";
import { EMPTY_FORM, filtersToForm, formToFilters } from "./findLogic";

describe("Enriched / Not enriched yet (tester, 13 Dec)", () => {
  it("goes to the server and comes back, and its filter tag clears it", () => {
    expect(formToFilters({ ...EMPTY_FORM, enriched: "only" }).enriched).toBe("only");
    expect(formToFilters(EMPTY_FORM)).not.toHaveProperty("enriched");
    const form = filtersToForm({ enriched: "not" });
    expect(form.enriched).toBe("not");
    const chip = summaryChips("lists", form).find((c) => c.id === "enriched");
    expect(chip.text).toBe("Not enriched yet");
    expect(formToFilters({ ...form, ...chip.patch(form) })).not.toHaveProperty("enriched");
  });

  it("an enriched row's button says Enrich again", () => {
    const html = (enriched) => renderToStaticMarkup(React.createElement(Reach, { value: "", kind: "phone", quiet: true, first: true, onGet: () => {}, enriched }));
    expect(html("Enriched 13 Dec 2026")).toContain("Enrich again");
    expect(html("")).toContain("Enrich contact");
  });
});
