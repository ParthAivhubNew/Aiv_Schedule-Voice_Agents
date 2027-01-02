import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LabelTip, MoreMenu } from "../FindLeadsParts";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

// Plan 13, step 6: Find Leads' toolbar is search, Filters and Saved searches; the rest sits on the results.
describe("a calmer Find Leads", () => {
  it("has one Import, in the results' ⋯ menu, and none in the page header or toolbar", () => {
    const search = read("./FindLeadsSearch.jsx");
    expect(search).toContain('label: "Import a spreadsheet"');
    expect(search).not.toContain("<Upload size={14} /> Import");
    // Outside Find Leads, Import is one menu beside the tabs of Lists, where imported companies end up (not on All people, not in an embed).
    const plugin = read("../LeadGenerationPlugin.jsx");
    expect(plugin.match(/onClick: goImport/g)).toHaveLength(1);
    expect(plugin).toContain('{view !== "saved_people" && !embedViews ? (');
    expect(plugin).not.toContain("<Upload size={14} /> Import");
  });

  it("opens on no filters with an ideal customer, and offers its filters under Saved searches instead", () => {
    const search = read("./FindLeadsSearch.jsx");
    expect(search).toContain('search(null, EMPTY_FORM, 0, null, undefined, "fit", true)'); // ranked by the ICP, nothing hidden
    expect(search).toContain("icpFilters={icp.isSet ? icp.filters : null}");
    const saved = read("../SavedSearches.jsx");
    expect(saved).toContain("Your ideal customer");
    expect(saved).toContain("onApply(icpFilters)");
  });

  it("passes every contact action the results use, so Start in Enrich contact never calls something missing", () => {
    // ResultsCard reads these from its `contacts` prop; one left out is undefined, and the Enrich box's Start failed with
    // "He is not a function" (setLastRun) before the check could begin.
    const card = read("./ResultsCard.jsx");
    const wanted = card.match(/contacts: \{([^}]*)\}/)[1].split(",").map((s) => s.trim()).filter(Boolean);
    const search = read("./FindLeadsSearch.jsx");
    const passed = search.match(/contacts=\{\{([^}]*)\}\}/)[1].split(",").map((s) => s.trim()).filter(Boolean);
    expect(wanted.filter((k) => !passed.includes(k))).toEqual([]);
  });

  it("moves Companies / People and List / Map onto the results header once there are results", () => {
    const search = read("./FindLeadsSearch.jsx");
    expect(search).toContain("{showResults || firstLoad ? null : lookFor}");
    expect(search).toContain("<ResultsCard controls={lookFor} more={more}");
    const card = read("./ResultsCard.jsx");
    expect(card).toContain("{controls}");
    expect(card).toContain("<MoreMenu items={more}");
  });

  it("shows filter help as an ⓘ, not a paragraph", () => {
    const panel = read("./FilterPanel.jsx");
    expect(panel).not.toContain("<span style={{ ...muted, fontSize: 12 }}>A common word");
    const html = renderToStaticMarkup(<LabelTip tip="Words are matched">Include</LabelTip>);
    expect(html).toContain("Include");
    expect(html).toContain('aria-label="Words are matched"');
    expect(html).toContain('tabindex="0"');
  });

  it("the ⋯ menu is a labelled button, closed until pressed, and hides with nothing in it", () => {
    const html = renderToStaticMarkup(<MoreMenu items={[{ id: "a", label: "Import a spreadsheet", onClick: () => {} }]} label="More" />);
    expect(html).toContain('aria-label="More"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("Import a spreadsheet");
    expect(renderToStaticMarkup(<MoreMenu items={[null]} />)).toBe("");
  });
});

describe("the collapsed menu", () => {
  it("shows its expand button over the logo on hover, not on a row of its own", () => {
    const css = readFileSync(new URL("../../../app/global.css", import.meta.url), "utf8");
    expect(css).toContain("body.sidebar-collapsed .app-sidebar .sb-head:hover .sidebar-toggle");
    expect(css).not.toContain("body.sidebar-collapsed .app-sidebar .sb-head { flex-direction: column");
  });
});

describe("Find Leads polish", () => {
  it("keeps a row's small extras for hover, but never hides notes that exist", () => {
    const css = readFileSync(new URL("../../../app/global.css", import.meta.url), "utf8");
    expect(css).toContain(".fl-row .fl-row-extra, .fl-row .notes-btn:not(.has-notes) { opacity: 0;");
    expect(css).toMatch(/@media \(hover: hover\) \{\s*\.fl-row \.fl-row-extra/); // touch screens keep everything showing
    expect(read("../Notes.jsx")).toContain('className={count ? "notes-btn has-notes" : "notes-btn"}');
  });

  it("has one describe row, no long line in the page header, and a narrower filter column", () => {
    const panel = read("./FilterPanel.jsx");
    expect(panel).toContain('placeholder="Describe who you\'re after"');
    expect(panel).toContain("{words.trim() || wordsBusy ? (");
    expect(read("../LeadGenerationPlugin.jsx")).toContain('sub={view === "find_leads" ? "" : viewTitles[view]?.desc || ""}');
    expect(read("./FindLeadsSearch.jsx")).toContain(".fl-filters{flex:0 0 272px;");
  });
});

describe("filters: a column beside the results, or a slide-over with less room", () => {
  const search = read("./FindLeadsSearch.jsx");
  it("the slide-over starts closed, and Escape or the backdrop closes it; the column stays until you close it", () => {
    expect(search).toContain("const [filtersOver, setFiltersOver] = useState(false);");
    expect(search).toContain("const filtersShown = docked ? filtersDocked : filtersOver;");
    expect(search).toContain("if (!filtersShown || docked) return undefined;"); // Escape is the slide-over's
    expect(search).toContain('<div className="fl-scrim" data-open={filtersShown}');
    expect(search).toContain('if (e.key === "Escape") setFiltersShown(false);');
    expect(search).toMatch(/\.fl-filters\{position:fixed !important;/);
    expect(read("./FilterPanel.jsx")).toContain("else search(e); if (!docked) onClose?.(); }}>");
  });

  it("shows the filters in use as chips that each take one off and search again", () => {
    expect(search).toContain('className="fl-chips hide-mobile" aria-label="Filters in use"');
    expect(search).toContain("const next = { ...form, ...c.patch(form) };");
    expect(search).toContain(">Edit filters</button>");
  });
});
