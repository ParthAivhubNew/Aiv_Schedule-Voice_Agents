import { readFileSync } from "node:fs";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CheckRun, SourceRow, forceChoices, handRerun, runEta, runFinds, seeCompanies, takeRerun, trailLines } from "./CheckCompanies";
import { SelectAllNotice } from "../../components/SelectAllNotice";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
const JOB = {
  job_id: "j1", status: "running", done: 1, total: 2, started_at: "2026-12-01T10:00:00", sources: [{ key: "records", label: "Our records" }, { key: "email", label: "Email address" }],
  now: [{ id: "b", name: "Fordingbridge", step: "Asking Hunter", source: "email" }],
  found: [{ id: "a", name: "Southern Water", findings: [{ field: "email", value: "sales@sw.co.uk", source: "Hunter" }, { field: "phone", value: "0330 303 0368", source: "Google Places" }] }],
};
const check = (job) => ({ job, pause() {}, resume() {}, cancel() {}, dismiss() {} });

describe("Enrich contact runs in its own window", () => {
  it("counts what has been found so far, newest last, with who found it", () => {
    const { counts, feed } = runFinds(JOB);
    expect(counts).toEqual({ email: 1, phone: 1, website: 0 });
    expect(feed.map((f) => [f.field, f.value, f.source])).toEqual([["email", "sales@sw.co.uk", "Hunter"], ["phone", "0330 303 0368", "Google Places"]]);
    expect(runFinds(null).feed).toEqual([]);
  });

  it("says how long is left only once a company is through, and never for a paused or finished run", () => {
    const tenSecondsIn = new Date("2026-12-01T10:00:10Z").getTime();
    expect(runEta(JOB, tenSecondsIn)).toBe("less than a minute left");
    expect(runEta({ ...JOB, done: 0 }, tenSecondsIn)).toBe("");
    expect(runEta({ ...JOB, pause: true }, tenSecondsIn)).toBe("");
    expect(runEta({ ...JOB, status: "done" }, tenSecondsIn)).toBe("");
    expect(runEta({ ...JOB, done: 1, total: 20 }, new Date("2026-12-01T10:01:00Z").getTime())).toBe("about 19 min left");
  });

  it("shows a small pill at the foot of the screen until it is opened", () => {
    const html = renderToStaticMarkup(<CheckRun check={check(JOB)} title="Enriching" />);
    expect(html).toContain('class="cr-pill"');
    expect(html).toContain("Enriching · 1 of 2");
    expect(html).toContain("2 finds");
    expect(renderToStaticMarkup(<CheckRun check={check(null)} />)).toBe("");
  });

  it("opens the run window from Start in Find Leads and on saved Companies, in place of the panel over the list", () => {
    const results = read("./find/ResultsCard.jsx");
    expect(results).toContain("<CheckRun check={contactCheck} openSignal={runShown}");
    expect(results).toContain("setRunShown((k) => k + 1); return contactCheck.start(b);");
    expect(results).not.toContain("<CheckProgress");
    const saved = read("./accounts/AccountsView.jsx");
    expect(saved).toContain("<CheckRun check={check} openSignal={runShown}");
    expect(saved).not.toContain("<CheckProgress");
  });
});

describe("a tighter top of Find Leads", () => {
  it("puts the search, Filters and Saved searches in the top bar on a wide screen", () => {
    const search = read("./find/FindLeadsSearch.jsx");
    expect(search).toContain("headSlot && wideHead && fitsBar ? (shown ? createPortal(node, headSlot) : null) : node");
    expect(search).toContain("useHeadSlotFits(680)"); // only when they fit on one line in the bar: an open assistant panel leaves less room
    expect(read("./LeadGenerationPlugin.jsx")).toContain('slot={(view === "find_leads" || SAVED_VIEWS.includes(view) || view === "administration" || view === "team" || view === "territory" || view === "meeting_hours" || WEBSITE_VIEWS.includes(view)) && !isLocked}');
    expect(read("../../hub/PluginShell.jsx")).toContain('ref={setHeadSlot} className="app-head-slot"');
  });

  it("shows the count once, on the selection bar, and the line under it only to offer selecting every match", () => {
    const sel = { count: 2, everything: false, ids: new Set(["a", "b"]), clear() {} };
    expect(renderToStaticMarkup(<SelectAllNotice sel={sel} pageIds={["a", "b", "c"]} total={10000} capped quiet />)).toBe("");
    const page = renderToStaticMarkup(<SelectAllNotice sel={{ ...sel, ids: new Set(["a", "b", "c"]), count: 3 }} pageIds={["a", "b", "c"]} total={10000} quiet onSelectAll={() => {}} />);
    expect(page).toContain("Select all 10,000");
    expect(read("./find/useSelectionActions.js")).toContain("} selected`;");
  });
});

describe("what a run did, company by company", () => {
  const RESULTS = { ...JOB, status: "done", found: null, results: [
    { id: "a2", name: "Hydro Hotel", verdict: "verified", new: [], checks: { phone: { state: "ok", note: "BT landline" } } },
    { id: "a1", name: "Fordingbridge", verdict: "verified", new: [{ field: "email", value: "info@fb.co.uk", source: "Hunter" }, { field: "website", value: "https://fb.co.uk", source: "" }], checks: {} },
  ] };

  it("counts new details from each company's result, with who gave them", () => {
    const { counts, feed } = runFinds(RESULTS);
    expect(counts).toEqual({ email: 1, phone: 0, website: 1 });
    expect(feed.map((f) => [f.company, f.field, f.source])).toEqual([["Fordingbridge", "email", "Hunter"], ["Fordingbridge", "website", "Our records"]]);
  });

  it("opens the run's companies in Lists, Companies, and tags new details in both tables", () => {
    expect(read("./find/ResultsCard.jsx")).toContain('onShowCompanies={() => { const ids = lastRun ? lastRun.ids : []; setRunFound(ids); setEnrichedIds(ids); }}');
    const saved = read("./accounts/AccountsView.jsx");
    expect(saved).toContain("useState(takePendingRun)");
    expect(saved).toContain("All my companies");
    expect(saved).toContain(".filter((a) => !runOnly || runOnly.includes(a.id))");
    expect(saved).toContain('{isNew(a, "website") ? <NewTag /> : null}');
    expect(read("./FindLeadsParts.jsx").match(/\(newOn\[c\.id\] \|\| \[\]\)\.includes\("(website|phone|email)"\) \? <NewTag \/>/g)).toHaveLength(3);
  });
});


describe("after a run, what each ticked source did", () => {
  const DONE = {
    status: "done", done: 2, total: 2,
    picked: [
      { id: "ds_companies_house", name: "Companies House (UK)", step: "records" }, { id: "ds_ico", name: "ICO register of fee payers", step: "records" },
      { id: "telnyx_lookup", name: "Phone number check", step: "phone" }, { id: "provero_tps", name: "TPS & CTPS screening", step: "screening" },
      { id: "icypeas", name: "Icypeas", step: "email" }, { id: "hunter", name: "Hunter", step: "email" },
    ],
    trail: {
      records: { asked: 2, found: 2, skipped: {}, by: {}, sources: { ds_companies_house: 2 } },
      phone: { asked: 2, found: 2, skipped: {}, by: {}, sources: {} },
      finder: { asked: 0, found: 0, skipped: { no_contact: 2 }, by: {}, sources: {} },
      screening: { asked: 2, found: 2, skipped: {}, by: {}, sources: {}, result: { clear: 2, listed: 0, ctps: 0, couldnt_check: 0 } },
    },
  };

  it("gives every ticked source one line with a short status, and the detail behind it", () => {
    const rows = Object.fromEntries(trailLines(DONE).map((r) => [r.key, r]));
    expect(rows.records.chip).toEqual({ text: "2 of 2 found", tone: "good" });
    expect(rows.records.lines).toEqual(["Sources: Companies House (UK), ICO register of fee payers.", "Asked about 2 companies: 2 found in our records.",
      "Held by Companies House (UK) 2.", "Not in ICO register of fee payers."]);
    expect(rows.phone.names).toEqual([]); // "Phone number check" is the title already: not said twice
    expect(rows.phone.chip).toEqual({ text: "2 of 2 answered", tone: "good" });
    expect(rows.screening.chip).toEqual({ text: "2 clear", tone: "good" });
    expect(rows.screening.lines).toEqual(["2 numbers: 2 clear.", "2 numbers screened in this run."]);
  });

  it("says why a ticked source wasn't asked, instead of leaving it out", () => {
    const finders = trailLines(DONE).find((r) => r.key === "finder");
    expect(finders.names).toEqual(["Icypeas", "Hunter"]);
    expect(finders.chip).toEqual({ text: "Skipped · no contact or director", tone: "skip" });
    expect(finders.lines[1]).toBe("Not asked for 2 companies: no contact name, and no current director on the company register to look up instead.");
    const byDirector = trailLines({ trail: { finder: { asked: 2, found: 1, skipped: {}, by: { Hunter: 1 }, via: { director: 2 } } } })[0];
    expect(byDirector.chip).toEqual({ text: "1 of 2 found", tone: "good" });
    expect(byDirector.lines).toEqual(["Asked about 2 companies: 1 with an email found (Hunter 1).", "2 companies had no contact, so a director from Companies House was looked up."]);
    const social = trailLines({ trail: { social: { asked: 0, found: 0, skipped: { search_off: 2 } } } })[0];
    expect(social.chip).toEqual({ text: "Skipped · off in company rules", tone: "skip" });
    expect(social.lines).toEqual(["Not asked for 2 companies: web search is switched off in your company's rules, so only their own websites were read."]);
    const tpsListed = trailLines({ trail: { screening: { asked: 2, found: 2, skipped: {}, result: { clear: 1, listed: 1 } } } })[0];
    expect(tpsListed.chip).toEqual({ text: "1 on TPS · 1 clear", tone: "warn" });
    const tickedOnly = trailLines({ picked: [{ id: "key_tavily", name: "Tavily (search key)", step: "research" }], trail: {} });
    expect(tickedOnly).toEqual([{ key: "research", title: "Web research", names: ["Tavily (search key)"], chip: { text: "Not used", tone: "skip" }, lines: ["Sources: Tavily (search key).", "Not asked in this run."],
      rerun: ["key_tavily"] }]); // ticked but not reached: it can be run from here
    expect(trailLines(null)).toEqual([]);
  });

  it("shows the list once the run is over, renames '+ Data sources', and keeps Add data source inside Leads", () => {
    const src = read("./CheckCompanies.jsx");
    expect(src).toContain("{ended && job.trail && trailLines(job).length ? <SourceTrail job={job} onRerun={onMore ? (ids) => { handRerun(ids); setOpen(false); onMore(job); } : null} /> :");
    expect(src).toContain("{running || foundAll ? ("); // nothing found: no row of zeros
    expect(src).toContain('<details key={r.id} className="cr-co">'); // one line per company, opened for the detail
    expect(src).not.toContain("+ Data sources");
    expect(src).toContain(">Try other sources</button>");
    expect(src).toContain('if (String(hash || "").startsWith("#/leadgen")) navigateHash("#/leadgen/connectors");');
    expect(src).toContain("onClick={() => { onClose(); addSource(); }}>+ Add new</button>");
    expect(src).toContain('const pickedKey = pickedList ? `[${pickedList.sort().join(",")}]` : "";');
  });
});


describe("the Enrich window names each source as Data sources does (plan 17, A1)", () => {
  const items = [
    { id: "key_google_places", name: "Google Places (key)", status: "connected", why: "", logo: "" },
    { id: "key_apollo", name: "Apollo (key)", status: "connected", why: "", logo: "people" },
    { id: "hunter", name: "Hunter", status: "connected", why: "", logo: "email" },
  ];

  it("shows the catalogue's names on the chips, and still shows Apollo's logo now that it isn't called plain 'Apollo'", () => {
    const html = renderToStaticMarkup(<SourceRow items={items} picked={new Set(["key_google_places", "key_apollo"])} onToggle={() => {}} />);
    expect(html).toContain("Google Places (key)");
    expect(html).toContain("Apollo (key)");
    expect(html).toContain('aria-label="Apollo"');
    expect(html).toContain("Hunter");
  });

  it("titles a one-source step with that source's name, matched by id, and never says it twice", () => {
    const rows = Object.fromEntries(trailLines({ picked: [{ id: "provero_tps", name: "TPS & CTPS screening", step: "screening" },
      { id: "key_google_places", name: "Google Places (key)", step: "web" }], trail: {} }).map((r) => [r.key, r]));
    expect(rows.screening.title).toBe("TPS & CTPS screening");
    expect(rows.screening.names).toEqual([]);
    expect(rows.web.title).toBe("Web search");
    expect(rows.web.names).toEqual(["Google Places (key)"]);
    expect(read("./CheckCompanies.jsx")).not.toContain('s.name === "Apollo"');
  });
});


describe("asking a source again where the run would skip it (plan 17, A2)", () => {
  const on = (id, name, logo = "") => ({ id, name, status: "connected", why: "", logo });
  const SRC = {
    records: [on("ds_companies_house", "Companies House (UK)", "companies_house")],
    register: [on("companies_house", "Companies House (live register)", "companies_house")],
    web: [on("key_google_places", "Google Places (key)")],
    research: [on("key_tavily", "Tavily (search key)", "web")],
    email: [on("hunter", "Hunter", "email"), on("icypeas", "Icypeas", "email"), { ...on("findymail", "Findymail", "email"), status: "not_connected" }],
    phone: [on("telnyx_lookup", "Phone number check", "phone")],
    screening: [on("provero_tps", "TPS & CTPS screening", "tps")],
  };

  it("offers a chip only for ticked sources that can be skipped, the finders as one, and says which skip it overrides", () => {
    const picked = new Set(["key_google_places", "hunter", "icypeas", "telnyx_lookup", "provero_tps", "key_tavily"]);
    const got = forceChoices(SRC, picked);
    expect(got.map((c) => [c.step, c.ids, c.name])).toEqual([
      ["web", ["key_google_places"], "Google Places (key)"], ["finder", ["hunter", "icypeas"], "Email finders"], ["screening", ["provero_tps"], "TPS & CTPS screening"]]);
    expect(got[0].tip).toBe("Google Places (key) is usually skipped when the register already confirms the company exists. Tick to ask it anyway.");
    expect(got[1].tip).toContain("Email finders are usually skipped when the email on file already matches the contact");
    // the phone check is never skipped, unticked sources can't be forced, and research is only skipped in Check & improve
    expect(forceChoices(SRC, new Set(["telnyx_lookup", "companies_house"])).map((c) => c.step)).toEqual(["register"]);
    expect(forceChoices(SRC, new Set(["key_tavily"]), { research: true }).map((c) => c.ids)).toEqual([["key_tavily"]]);
    expect(forceChoices(SRC, new Set(["hunter"])).map((c) => c.name)).toEqual(["Hunter"]);
    expect(forceChoices(null, picked)).toEqual([]);
  });

  it("sends the forced, ticked sources with the estimate and with Start, and the chips are off by default", () => {
    const src = read("./CheckCompanies.jsx");
    expect(src).toContain("const forceList = choices.filter((c) => forced.has(c.step)).flatMap((c) => c.ids);");
    expect(src.match(/sources: pickedList, force: forceList \}/g)).toHaveLength(2);
    expect(src).toContain("const [forced, setForced] = useState(() => new Set());");
    expect(src).toContain("Ask again even where we already have the details:");
  });

  it("says a source was asked again by choice, and offers to run a skipped source again", () => {
    const rows = Object.fromEntries(trailLines({
      picked: [{ id: "key_google_places", name: "Google Places (key)", step: "web" }, { id: "hunter", name: "Hunter", step: "email" }],
      trail: {
        web: { asked: 3, found: 1, skipped: {}, by: {}, forced: 2 },
        finder: { asked: 0, found: 0, skipped: { email_on_file: 2 }, by: {} },
        screening: { asked: 0, found: 0, skipped: { no_phone: 2 }, result: {} },
      },
    }).map((r) => [r.key, r]));
    expect(rows.web.lines).toContain("Asked again, as you chose, for 2 companies we already had the details for.");
    expect(rows.web.rerun).toBeUndefined(); // it was asked: nothing to run again
    expect(rows.finder.chip.text).toBe("Skipped · email on file");
    expect(rows.finder.rerun).toEqual(["hunter"]);
    expect(rows.screening.rerun).toBeUndefined(); // no numbers: asking again wouldn't change anything
    const google = trailLines({ trail: { web: { asked: 0, found: 0, skipped: { already_known: 4 } } } })[0];
    expect(google.rerun).toEqual(["key_google_places"]); // nothing was ticked in that run: the source the run used
    expect(read("./CheckCompanies.jsx")).toContain('{r.chip.text === "Not used" ? "Run it" : "Run it anyway"}</button>');
  });

  it("says plainly why a step wasn't needed (tester 1.5)", () => {
    const rows = Object.fromEntries(trailLines({ trail: {
      web: { asked: 0, found: 0, skipped: { already_known: 1 } },
      register: { asked: 0, found: 0, skipped: { records_recent: 1 } },
      screening: { asked: 0, found: 0, skipped: { no_phone: 1 }, result: {} },
    } }).map((r) => [r.key, r]));
    expect(rows.web.chip.text).toBe("Skipped · company confirmed");
    expect(rows.web.lines[0]).toContain("doesn't look for a phone, email or website");
    expect(rows.register.chip.text).toBe("Skipped · up to date");
    expect(rows.screening.chip.text).toBe("Skipped · no number to check");
    expect(rows.screening.lines).toEqual(["Not asked for 1 company: there's no phone number to check, so nothing was checked or charged."]);
    expect(rows.screening.rerun).toBeUndefined();
  });

  it("words the open-in-Lists button for one company or many (tester 1.6)", () => {
    expect(seeCompanies(1).label).toBe("See this company");
    expect(seeCompanies(1).tip).not.toMatch(/these/);
    expect(seeCompanies(3).label).toBe("See these 3 companies");
    expect(read("./CheckCompanies.jsx")).not.toContain("Connect another with Connect another");
  });

  it("hands the source to the next box only, and only for a few seconds", () => {
    handRerun(["key_google_places"]);
    expect(takeRerun()).toEqual(["key_google_places"]);
    expect(takeRerun(Date.now() + 6000)).toBeNull();
  });
});
