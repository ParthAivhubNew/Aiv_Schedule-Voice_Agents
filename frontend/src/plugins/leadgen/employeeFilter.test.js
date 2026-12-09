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
    expect(summaryChips("size", form).map((c) => c.text)).toContain("Employees 11 to 50 (filed accounts)");
  });
});
