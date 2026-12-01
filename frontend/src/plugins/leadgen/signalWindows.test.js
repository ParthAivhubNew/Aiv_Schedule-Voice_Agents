import { describe, expect, it } from "vitest";
import { signalName } from "./savedSearchLogic";
import { EMPTY_FORM, filtersToForm, formToFilters, isOn } from "./find/findLogic";
import { summaryChips } from "./filterSummary";

// Plan 16, step 1.2: New company looks back 12 months, 90 or 30 days; New director 90 or 30 days.
describe("how far back New company and New director look", () => {
  it("names the window, the default first", () => {
    expect(signalName(EMPTY_FORM, "new_company")).toBe("New company (last 12 months)");
    expect(signalName({ ...EMPTY_FORM, newCompanyDays: "30" }, "new_company")).toBe("New company (last 30 days)");
    expect(signalName({ ...EMPTY_FORM, newDirectorDays: "30" }, "new_director")).toBe("New director (last 30 days)");
    expect(signalName(EMPTY_FORM, "accounts_due")).toBe("Accounts due in the next 60 days");
  });

  it("sends a chosen window with its signal only, and never the default", () => {
    const form = { ...EMPTY_FORM, signals: ["new_company", "new_director"], newCompanyDays: "90", newDirectorDays: "30" };
    expect(formToFilters(form)).toMatchObject({ signals: ["new_company", "new_director"], new_company_days: 90, new_director_days: 30 });
    expect(formToFilters({ ...EMPTY_FORM, signals: ["new_company"] })).toEqual({ signals: ["new_company"] });
    expect(formToFilters({ ...EMPTY_FORM, signals: ["accounts_due"], newCompanyDays: "30" })).toEqual({ signals: ["accounts_due"] });
  });

  it("comes back from a saved search as it was chosen", () => {
    const back = filtersToForm({ signals: ["new_company"], new_company_days: 30 });
    expect(back.newCompanyDays).toBe("30");
    expect(back.newDirectorDays).toBe("90");
    expect(formToFilters({ ...EMPTY_FORM, ...back })).toEqual({ signals: ["new_company"], new_company_days: 30 });
  });

  it("shows the window on the filter chip, and a window alone doesn't count as a filter", () => {
    const form = { ...EMPTY_FORM, signals: ["new_company"], newCompanyDays: "30" };
    expect(summaryChips("signals", form).map((c) => c.text)).toEqual(["New company (last 30 days)"]);
    expect(isOn({ ...EMPTY_FORM, newCompanyDays: "30" }, "newCompanyDays")).toBe(false);
  });
});
