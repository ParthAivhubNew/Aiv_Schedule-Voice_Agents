import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Pager } from "../FindLeadsParts";
import { summaryKey } from "./findLogic";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

describe("paging through Find Leads", () => {
  it("offers rows per page beside the page buttons", () => {
    const html = renderToStaticMarkup(<Pager page={2} size={25} total={10000} shown={25} onPage={() => {}} sizes={[25, 50, 100]} onSize={() => {}} />);
    expect(html).toContain('aria-label="Rows per page"');
    expect(html).toContain("per page");
    expect(html).toContain("2 of 400");
    expect(renderToStaticMarkup(<Pager page={1} size={25} total={50} shown={25} onPage={() => {}} />)).not.toContain("Rows per page");
  });

  it("keys the figures on the search, not the page: same filters, hidden companies and saved count give the same key", () => {
    const a = summaryKey({ postcode_prefixes: ["BN1"] }, ["x2", "x1"], 893);
    expect(summaryKey({ postcode_prefixes: ["BN1"] }, ["x1", "x2"], 893)).toBe(a);
    expect(summaryKey({ postcode_prefixes: ["BN1"] }, ["x1", "x2"], 894)).not.toBe(a); // a save counts again
    expect(summaryKey({ postcode_prefixes: ["BN2"] }, ["x1", "x2"], 893)).not.toBe(a);
  });

  it("asks for the figures only for a new search, doesn't read pages ahead, and wires the picker", () => {
    const search = read("./FindLeadsSearch.jsx");
    expect(search).toContain("if (sumKey !== lastSummary.current) {");
    expect(search.match(/loadSummary\(/g)).toHaveLength(1); // one call, inside the "new search" check
    // Reading the next page ahead doubled the big reads and helped overload the database on 2026-12-02: each page is read when asked.
    expect(search).not.toContain("offset: next }).catch(() => {})");
    expect(read("./ResultsCard.jsx")).toContain("sizes={PAGE_SIZES} onSize={changePageSize}");
  });
});
