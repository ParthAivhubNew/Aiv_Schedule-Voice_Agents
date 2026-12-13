import { describe, expect, it } from "vitest";
import { summaryChips } from "../filterSummary";
import { viewCountText, viewFromFound } from "../assistantUi";
import { filtersToForm, formToFilters } from "./findLogic";

// Tester, 13 Dec: the assistant's search reached Find Leads changed (its sector words became keywords, a council area was dropped), so
// the two screens counted different searches.
describe("an assistant search reaches Find Leads exactly as it ran", () => {
  it("keeps sector words as a sector and keyword words as keywords", () => {
    const fl = { sector: ["plumbers"], keyword: ["boiler"], towns: ["oxford"] };
    const back = formToFilters(filtersToForm(fl));
    expect(back.sector).toEqual(["plumbers"]);
    expect(back.keyword).toEqual(["boiler"]);
    expect(back.towns).toEqual(["Oxford"]);
  });

  it("carries a filter the panel has no field for, a council area, and shows it as a filter tag you can remove", () => {
    const form = filtersToForm({ sector: ["electricians"], local_authorities: ["Cherwell"] });
    expect(formToFilters(form).local_authorities).toEqual(["Cherwell"]);
    const chip = summaryChips("location", form).find((c) => c.id === "council:Cherwell");
    expect(chip.text).toBe("Council: Cherwell");
    expect(formToFilters({ ...form, ...chip.patch(form) })).not.toHaveProperty("local_authorities");
  });

  it("a word typed into the box after it arrived is a keyword", () => {
    const form = filtersToForm({ sector: ["plumbers"] });
    const back = formToFilters({ ...form, sector: `${form.sector}, heating` });
    expect(back).toMatchObject({ sector: ["plumbers"], keyword: ["heating"] });
  });
});

describe("a count that ran out of time", () => {
  it("shows Counting… on the chat card, not 10,000+", () => {
    const view = viewFromFound({ total: 10000, capped: true, pending: true, filters: {}, summary: "Plumbers" });
    expect(view.pending).toBe(true);
    expect(viewCountText(view)).toBe("Counting…");
    expect(viewCountText(viewFromFound({ total: 10000, capped: true, filters: {} }))).toMatch(/\+$/);
  });
});
