import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../LeadsMap", () => ({ LeadsMap: () => null })); // Leaflet needs a real browser; the table is what is checked here
// The real table keeps its column choices in a browser-only store, so it is drawn here as the rows it is handed.
vi.mock("../FindLeadsParts", async (importOriginal) => ({
  ...(await importOriginal()),
  CompaniesTable: ({ rows }) => React.createElement("table", null, React.createElement("tbody", null,
    rows.map((r) => React.createElement("tr", { key: r.id }, React.createElement("td", null, r.name))))),
}));

const { ResultsCard } = await import("./ResultsCard");
const { EMPTY_FORM } = await import("./findLogic");
const { mapFiltered } = await import("../mapPins");

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
const noop = () => {};
const found = [
  { id: "a1", name: "Bright Smile Dental", phone: "01273 000000", postcode: "RH1 1AA" },
  { id: "a2", name: "Acme Ltd", website: "acme.co.uk", postcode: "RH1 1AB" },
  { id: "a3", name: "Seaside Care Home", phone: "01273 111111", postcode: "RH1 1AC" },
  { id: "a4", name: "Plain Ltd", postcode: "RH1 1AD" },
];

function card({ mapFilter, view = "list" }) {
  const rows = mapFiltered(found, mapFilter);
  const narrowed = rows !== found;
  return renderToStaticMarkup(
    <ResultsCard controls={null} more={[]}
      results={{ companies: found, rows, total: found.length, capped: false, searched: true, tab: "companies", sort: "best", icp: { loading: false, isSet: true }, icpSet: false, page: 1, pageSize: 50, pageRef: { current: 50 }, ranked: true, tiers: null, savedTotal: 0, people: [], peopleTotal: 0, peopleOf: null, understood: [], setUnderstood: noop, broadenedNote: "", asked: { current: new Set() }, draft: null, setDraft: noop, busy: false, form: EMPTY_FORM, setForm: noop, custom: "", setCustom: noop, isSaved: () => false, statusOf: () => ({}), dropTerm: noop, missingDetail: null }}
      searching={{ search: noop, searchPeople: noop, goPage: noop, changePageSize: noop, changeSort: noop, pickSaved: noop, fillIds: [], fillPeople: noop, fillRun: { current: 0 }, filling: null, setFilling: noop, paused: false, pausedRef: { current: false }, setPaused: noop }}
      mapArea={{ mapFilter, changeMapFilter: noop, mapNarrowed: narrowed, area: [[51.2, -0.2], [51.3, -0.1], [51.2, -0.1]], areaNote: "", areaPending: false, areaStep: { phase: "done", shown: found.length }, setAreaStep: noop, clearArea: noop, countArea: noop, countHold: {}, drawArea: noop, inArea: true, pickAmount: noop, pinCount: found.length, points: {}, stopArea: { current: false }, mapRef: { current: null }, mapActions: {}, removeCompany: noop, view, setView: noop }}
      selection={{ sel: { ids: new Set(), count: 0, everything: false, toggle: noop, togglePage: noop, selectAll: noop, clear: noop }, selecting: false, pickedRows: [], selectAllMatching: noop, selectReach: rows.length, selectedWord: "", bulkSave: noop }}
      contacts={{ store: { accounts: [], save: noop }, openTps: noop, tpsNumbers: null, setTpsNumbers: noop, rowStates: {}, newOn: {}, reveal: noop, revealMany: noop, revealRow: noop, findSite: noop, lookups: {}, getContacts: noop, contactCheck: { job: null }, checking: null, setChecking: noop, lastRun: null, setLastRun: noop, preparing: false, call: { open: noop }, callAll: noop, saveOne: noop, openCo: null, setOpenCo: noop }}
    />,
  );
}

describe("the table under the map follows the map's filter", () => {
  it("lists every company the map found while nothing is filtered", () => {
    const html = card({ mapFilter: { hidden: [], needPhone: false, needSite: false } });
    found.forEach((c) => expect(html).toContain(c.name));
    expect(html).toContain("Showing the 4 companies the map found.");
    expect(html).toContain("Add these 4 to a list");
    expect(html).not.toContain("Show everything");
  });

  it("lists only what the map keeps, says so, and offers to save just those", () => {
    const html = card({ mapFilter: { hidden: ["other"], needPhone: true, needSite: false } });
    expect(html).toContain("Bright Smile Dental");
    expect(html).toContain("Seaside Care Home");
    expect(html).not.toContain("Acme Ltd");
    expect(html).not.toContain("Plain Ltd");
    expect(html).toContain("Showing 2 of the 4 companies the map found");
    expect(html).toContain("Health and care · with a phone");
    expect(html).toContain("Add these 2 to a list");
    expect(html).toContain("Show everything");
  });

  it("says when the filter leaves nothing, instead of an empty table", () => {
    const html = card({ mapFilter: { hidden: ["other", "health"], needPhone: false, needSite: false } });
    expect(html).toContain("None of these companies matches the map");
    expect(html).not.toContain("Add these 0");
  });

  it("Find Leads hands the card the filtered rows, and ticks and Select all use them", () => {
    const search = read("./FindLeadsSearch.jsx");
    const passed = (prop) => search.match(new RegExp(`${prop}=\\{\\{([^}]*)\\}\\}`))[1].split(",").map((s) => s.trim().split(":")[0]).filter(Boolean);
    const card = read("./ResultsCard.jsx");
    ["results", "mapArea"].forEach((prop) => {
      const wanted = card.match(new RegExp(`${prop}: \\{([^}]*)\\}`))[1].split(",").map((s) => s.trim()).filter(Boolean);
      expect(wanted.filter((k) => !passed(prop).includes(k))).toEqual([]);
    });
    expect(search).toContain("rows: shownCompanies");
    expect(search).toContain("useSelectionActions({ cardsById, companies: shownCompanies, excludedRef, inArea: inArea || mapNarrowed,");
    expect(card).toContain("filter={mapFilter} onFilter={changeMapFilter}");
  });

  it("keeps the table its own height under the map, so the map can't squeeze it to the header row", () => {
    const css = read("../../../app/global.css");
    expect(css).toContain('.fl-fit .fl-card[data-map="true"] > .fl-table { flex: 0 0 auto; min-height: 200px; max-height: 70vh; }');
  });
});
