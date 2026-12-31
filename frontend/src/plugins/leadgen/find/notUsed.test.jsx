import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import NotUsed from "./NotUsed";
import { filtersToForm, formToFilters } from "./findLogic";

describe("what a search could not use", () => {
  it("is said above the list, and nothing shows when everything was used", () => {
    expect(renderToStaticMarkup(<NotUsed parts={["Langley", "family-run"]} />)).toContain("I could not use: Langley, family-run.");
    expect(renderToStaticMarkup(<NotUsed parts={[]} />)).toBe("");
  });

  it("a distance read from the sentence reaches the search", () => {
    const near = { postcode: "Banbury", miles: 10, districts: ["OX16", "OX15"] };
    expect(formToFilters(filtersToForm({ sector: ["garage"], near })).near).toEqual(near);
  });
});
