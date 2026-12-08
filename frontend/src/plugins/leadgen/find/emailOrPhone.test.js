import { describe, expect, it } from "vitest";
import { EMPTY_FORM, filtersToForm, formToFilters } from "./findLogic";

describe("Email or phone, from the assistant's Narrow down the list", () => {
  it("reaches the Find Leads search as it came, and Clear drops it", () => {
    const fl = { towns: ["oxford"], sector: ["accountants"], has_email_or_phone: true };
    expect(formToFilters(filtersToForm(fl)).has_email_or_phone).toBe(true);
    expect(formToFilters(EMPTY_FORM)).not.toHaveProperty("has_email_or_phone");
  });
});
