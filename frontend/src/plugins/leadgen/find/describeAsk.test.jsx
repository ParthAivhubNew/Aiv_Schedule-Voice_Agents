import React from "react";
import { describe, it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { FilterPanel } from "./FilterPanel";
import { EMPTY_FORM } from "./findLogic";
import { summaryChips } from "../filterSummary";

const none = () => {};
const panel = (wordsAsk) => renderToStaticMarkup(<FilterPanel activeIn={() => 0} busy={false} check={() => null} chipsFor={() => []} clearGroup={none} field={{}} label={{}} fillFromWords={none}
  filterCount={0} form={EMPTY_FORM} groups={{}} lookRadius={none} resetSearch={none} search={none} searchPeople={none} setExcluded={none} setField={none} setForm={none} setGroup={none}
  setSicLabels={none} setWords={none} sicLabels={{}} tab="companies" toggleSize={none} words="companies with 20 employees" wordsAsk={wordsAsk} wordsBusy={false} />);

describe("a staff number with no direction", () => {
  it("is asked about under the describe box, one button per meaning", () => {
    const html = panel({ question: "How many employees?", options: [{ label: "20 or more employees", text: "a" }, { label: "20 or fewer employees", text: "b" }] });
    expect(html).toContain("How many employees?");
    expect(html).toMatch(/<button[^>]*>20 or more employees<\/button><button[^>]*>20 or fewer employees<\/button>/);
    expect(panel(null)).not.toContain("How many employees?");
  });

  it("shows a one-sided limit in plain words", () => {
    const chip = (form) => summaryChips("size", { ...EMPTY_FORM, ...form }).map((c) => c.text);
    expect(chip({ maxEmployees: "19" })).toContain("Employees: 19 or fewer (filed accounts)");
    expect(chip({ minEmployees: "20" })).toContain("Employees: 20 or more (filed accounts)");
  });
});

describe("an area inside a town", () => {
  it("is one chip, survives the panel, and can be taken off", async () => {
    const { filtersToForm, formToFilters } = await import("./findLogic");
    const form = filtersToForm({ areas: ["Langley, Slough"], employees_max: 19 });
    expect(formToFilters(form)).toMatchObject({ areas: ["Langley, Slough"], employees_max: 19 });
    const chips = summaryChips("location", form);
    expect(chips.map((c) => c.text)).toEqual(["Langley, Slough"]);
    expect(formToFilters({ ...form, ...chips[0].patch(form) })).not.toHaveProperty("areas");
  });
});
