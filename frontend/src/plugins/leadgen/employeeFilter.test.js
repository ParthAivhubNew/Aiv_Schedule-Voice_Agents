import { describe, expect, it } from "vitest";
import { EMPTY_FORM, formToFilters, filtersToForm } from "./find/findLogic";
import { summaryChips } from "./filterSummary";

describe("employee numbers (AI-6)", () => {
  it("the form sends employees_min / employees_max, and only includes unknowns when asked", () => {
    const f = formToFilters({ ...EMPTY_FORM, minEmployees: "20" });
    expect(f.employees_min).toBe(20);
    expect(f.employees_max).toBeUndefined();
    expect(f.include_no_employees).toBeUndefined();
    expect(formToFilters({ ...EMPTY_FORM, minEmployees: "20", includeNoEmployees: true }).include_no_employees).toBe(true);
    expect(formToFilters({ ...EMPTY_FORM, includeNoEmployees: true }).include_no_employees).toBeUndefined();
  });

  it("filters fill the form back, and the chip says filed accounts", () => {
    const form = filtersToForm({ employees_min: 11, employees_max: 50 });
    expect(form.minEmployees).toBe("11");
    expect(form.maxEmployees).toBe("50");
    expect(summaryChips("size", form).map((c) => c.text)).toContain("Employees: 11 to 50 (filed accounts)");
  });
});

describe("phone AND email chip (AI-7)", () => {
  it("shows one chip when both are asked for, and clearing it clears both", () => {
    const chips = summaryChips("contact", { ...EMPTY_FORM, hasPhone: true, hasEmail: true });
    expect(chips.map((c) => c.text)).toEqual(["Has phone AND email"]);
    expect(chips[0].patch()).toEqual({ hasPhone: false, hasEmail: false });
  });
});

describe("head offices and holding companies (AI-8)", () => {
  it("includeHolding is sent as include_holding and shows its own chip", () => {
    expect(formToFilters(EMPTY_FORM).include_holding).toBeUndefined();
    const on = { ...EMPTY_FORM, includeHolding: true };
    expect(formToFilters(on).include_holding).toBe(true);
    expect(summaryChips("company", on).map((c) => c.text)).toContain("Including head offices, holding & dormant");
    expect(filtersToForm({ include_holding: true }).includeHolding).toBe(true);
  });
});

describe("already contacted (N-3)", () => {
  it("is left out by default, adjustable, and removable", () => {
    const base = formToFilters(EMPTY_FORM);
    expect(base.include_contacted).toBeUndefined();
    expect(base.contacted_days).toBeUndefined();
    expect(formToFilters({ ...EMPTY_FORM, contactedDays: "30" }).contacted_days).toBe(30);
    const on = { ...EMPTY_FORM, includeContacted: true };
    expect(formToFilters(on).include_contacted).toBe(true);
    expect(summaryChips("company", on).map((c) => c.text)).toContain("Including companies already contacted");
    expect(filtersToForm({ include_contacted: true, contacted_days: 30 })).toMatchObject({ includeContacted: true, contactedDays: "30" });
  });
});
