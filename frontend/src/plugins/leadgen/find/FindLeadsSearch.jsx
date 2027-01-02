import { detailMissing, hiddenNow, isLate, searchKey, skipRepeat } from "../searchGuard";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useHeadSlot, useHeadSlotFits, useWideHead } from "../../../hub/headSlot";
import { PickOptions, SOCIAL } from "../PickOptions";
import { Spinner, TableSkeleton, TopBar } from "../../../app/Loader";
import { writeEmail } from "../../../utils/writeEmail";
import { AlertTriangle, Building2, Check, List, Mail, Map as MapIcon, SlidersHorizontal, Phone, Plus, RefreshCw, RotateCcw, Search, Sparkles, Star, Upload, Users, X, ArrowLeft } from "lucide-react";
import { C } from "../../../tokens";
import { Banner } from "../../../app/ui";
import { api } from "../../../api/apiClient";
import { domainOf } from "../accounts/accountsLogic";
import { ImportView } from "../accounts/ImportView";
import { useCompanyCheck } from "../CheckCompanies";
import { PAGE_SIZES } from "../drawShape";
import { useHold } from "../SearchStatus";
import { askList, askText } from "../Dialogs";
import { offerIfNew } from "../listOffer";
import { PaneSwitch } from "../../../components/PaneSwitch";
import { useConnection } from "../../../hooks/useConnections";
import { useIcp } from "../FitParts";
import { CompanyDrawer } from "../CompanyDrawer";
import { fromEnrich, noneAreRight, saveContactPick } from "../contactPicks";
import { notesChanged } from "../Notes";
import { announceCreditsChanged } from "../CreditsChip";
import { useBulkSelect } from "../../../components/bulkSelect";
import { notice } from "../../../utils/notice";
import { SearchField } from "../../../components/SearchField";
import { SavedSearches } from "../SavedSearches";
import { cleanFilters, nearFromReply } from "../savedSearchLogic";
import { summaryChips } from "../filterSummary";
import { filterNarrowed } from "../filterNarrowed";
import { AccessNotice } from "../AccessNotice";
import { isOutsideAccess, limitedLine } from "../accessLogic";
import { appliedWords, asAccount, asPersonAccount, personKey, personName, sameName, EMPTY_FORM, FAVOURITES, filtersToForm, FIRST_KEY, formToFilters, GROUP_KEYS, isOn, moreLikeThis, SELECT_ALL_LIMIT, splitList, summaryKey } from "./findLogic";
import { CHECK_TIPS, muted, text } from "./findParts";
import { ContactsPanel } from "./ContactsPanel";
import { PersonPanel } from "./PersonPanel";
import { useMapArea } from "./useMapArea";
import { FilterPanel } from "./FilterPanel";
import { ResultsCard } from "./ResultsCard";
import { GoogleGroup } from "./GoogleGroup";
import { staffLookupLine } from "./staffLookup";
import NotUsed from "./NotUsed";
import { useSelectionActions } from "./useSelectionActions";
import { useFavourites } from "./useFavourites";
import { campaignQuestion, freeListName, trimPeople } from "../listPickerLogic";
import { useContactActions } from "./useContactActions";
import { ExclusionSidePanel } from "../../../brand/ExclusionSidePanel";
import { DOCK_FROM, readDocked, saveDocked, useWiderThan } from "./useDockedFilters";
import { NO_MAP_FILTER, mapFilterOn, mapFiltered, mapKeeps } from "../mapPins";

// Find Leads layout and control styles.
const CHAT_CSS = `
.fl-filters{flex:0 0 272px;max-width:100%;position:sticky;top:8px;max-height:calc(100vh - 24px);overflow-y:auto}
@media (min-width:821px){
  .fl-filters{position:fixed !important;top:0;left:0;bottom:0;width:380px;max-width:92vw;max-height:none !important;z-index:300;border-radius:0 !important;border-width:0 1px 0 0 !important;
    transform:translateX(-104%);visibility:hidden;transition:transform .2s ease,visibility .2s;box-shadow:0 24px 70px rgba(15,23,42,.22);padding:4px 20px 0 !important}
  .fl-filters[data-open="true"]{transform:none;visibility:visible}
  .fl-scrim{position:fixed;inset:0;z-index:299;background:rgba(15,23,42,.3);opacity:0;pointer-events:none;transition:opacity .2s}
  .fl-scrim[data-open="true"]{opacity:1;pointer-events:auto}
}
@media (max-width:820px){.fl-scrim{display:none}}
.fl-count{display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;padding:0 5px;margin-left:2px;border-radius:999px;background:var(--ui-accent);color:${C.onAccent};font-size:11px;font-weight:600}
/* With room for both, the filters are a column beside the results instead of a panel over them. */
@media (min-width:821px){
  .fl-root[data-docked="true"] .fl-body{gap:0 !important}
  .fl-root[data-docked="true"] .fl-filters{position:static !important;flex:0 0 272px;width:272px;transform:none;transition:none;box-shadow:none;z-index:auto;border:1px solid var(--ui-line) !important;border-radius:8px !important;margin-right:12px;padding:4px 14px 0 !important}
  .fl-root[data-docked="true"] .fl-filters[data-open="false"]{display:none !important}
  .fl-root[data-docked="true"] .fl-scrim{display:none}
}
.fl-chips{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:-2px}
.fl-chip{display:inline-flex;align-items:center;gap:4px;max-width:280px;height:28px;padding:0 4px 0 10px;border-radius:999px;background:var(--ui-accent-soft);color:var(--ui-accent-ink);font:500 12.5px Inter,sans-serif}
.fl-chip button{all:unset;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border-radius:999px}
.fl-chip button:hover,.fl-chip button:focus-visible{background:var(--ui-ring)}
.fl-chips-edit{all:unset;cursor:pointer;font:500 12.5px Inter,sans-serif;color:var(--ui-muted);padding:0 6px;height:28px;display:inline-flex;align-items:center}
.fl-chips-edit:hover,.fl-chips-edit:focus-visible{color:var(--ui-ink);text-decoration:underline}
.fl-filters.ui-card{background:${C.surface};border-color:${C.border}}
.fl-filters .fl-pin{background:${C.surface};border-bottom-color:${C.lineStrong}}
.fl-main{flex:1 1 560px;min-width:0}
.app-head-slot .fl-toolbar{gap:8px;flex-wrap:nowrap;width:100%;margin-left:14px}
.app-head-slot .fl-toolbar .ui-btn{height:36px !important}
.app-head-slot .search-field{height:36px !important}
[data-wf-anchor]:has(.app-head-slot .fl-toolbar) .acct-bar > .hide-xs{min-width:0 !important}
[data-wf-anchor]:has(.app-head-slot .fl-toolbar) .acct-bar > .hide-xs > span{display:none}
.app-page.fl-fit{padding-top:14px !important}
@media (max-width:820px){.fl-filters{flex-basis:100%;position:static;max-height:none}}
.fl-bar{position:absolute;top:0;left:0;right:0;height:3px;overflow:hidden;z-index:5;background:var(--ui-accent-soft,#EEF2FE)}
.fl-bar::after{content:"";position:absolute;top:0;bottom:0;width:35%;background:var(--ui-accent,#3457D5);animation:flBar 1s ease-in-out infinite}
@keyframes flBar{0%{left:-35%}100%{left:100%}}
.fl-pin{position:sticky;top:0;z-index:6;background:${C.surface};padding:10px 0 12px;border-bottom:1px solid var(--ui-line-soft);display:flex;flex-direction:column;gap:8px}
.fl-collapse{all:unset;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:8px;color:var(--ui-muted)}
.fl-collapse:hover,.fl-collapse:focus-visible{background:var(--ui-hover);color:var(--ui-ink)}
.fl-seg{display:inline-flex;height:36px;box-sizing:border-box;background:var(--ui-sunken);border:1px solid var(--ui-line);border-radius:10px;padding:3px;gap:3px}
.fl-seg-btn{border:none;cursor:pointer;border-radius:7px;padding:0 12px;font:600 13px Inter,sans-serif;display:inline-flex;align-items:center;gap:6px;background:transparent;color:var(--ui-muted)}
.fl-seg-btn[data-on="true"]{background:${C.surface};color:var(--ui-ink);box-shadow:0 1px 3px rgba(0,0,0,.12)}
.fl-seg-btn:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
@media (max-width:820px){
  .fl-seg{height:auto}
  .fl-toolbar .fl-seg{flex:1 1 calc(50% - 6px)}
  .fl-seg-btn{flex:1;justify-content:center;min-height:40px;padding:0 10px}
}
`;

const isLinkedInAddress = (v) => /linkedin\.com\/(in|company)\//i.test(String(v || ""));

function FindLeadsSearch({ access, store, listsStore, incoming, onFilters, onAskAssistant, onOpenCompany, onSetIcp, onImport, onCampaign, isAdmin = false, shown = true }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [applied, setApplied] = useState({});
  const [chips, setChips] = useState([]);
  const [companies, setCompanies] = useState([]);
  const [total, setTotal] = useState(0);
  const [capped, setCapped] = useState(false);
  const [counting, setCounting] = useState(false); // the real total is still being worked out, so the tiles say so instead of "10,000+"
  const excludedRef = useRef([]); // declared before the first line that assigns it: a ref used earlier crashes the page
  const selKeyRef = useRef("");
  const [excluded, setExcluded] = useState([]);
  excludedRef.current = excluded;
  const [searched, setSearched] = useState(false);
  const [tab, showTab] = useState("companies"); // companies | people
  const tabRef = useRef("companies"); // the tab as of now, for a search started before the screen has redrawn
  const setTab = (next) => { tabRef.current = next; showTab(next); };
  const [sort, setSort] = useState("best");
  const icp = useIcp();
  const [icpSet, setIcpSet] = useState(false); // what the server said for the list on screen
  const [page, setPage] = useState(1);
  const [ranked, setRanked] = useState(true); // false until the server has ranked the register: results are then newest first
  const [tiers, setTiers] = useState(null); // {full, partial, basic}: how many results are in each group
  const [savedTotal, setSavedTotal] = useState(null); // null until the count is known: a loading dash, never a wrong 0
  const [selKey, setSelKey] = useState(""); // the search the ticks belong to: a new search (not a new page) clears them
  const sel = useBulkSelect(selKey);
  const [hiddenPeople, setHiddenPeople] = useState(() => new Set()); // people taken out of this search with Remove
  selKeyRef.current = selKey;
  const cardsById = useRef(new Map()); // every company card seen in this search, so ticks on other pages still have their row
  const lastQuery = useRef(null); // the request behind the results on screen, for "Select all"
  const [selecting, setSelecting] = useState(false);
  const [openCo, setOpenCo] = useState(null); // the company whose profile is open in the side drawer
  const [openPerson, setOpenPerson] = useState(null); // the person it was opened from (People tab), or null
  const [personEmails, setPersonEmails] = useState({}); // personKey -> {busy | email, status | none | error}: shared by the table and the drawer
  const [draft, setDraft] = useState(null); // { asked }: the list the AI assistant opened here, until the person is done with it
  // Docked beside the results on a wide page (open until you close it, remembered in this browser); a panel over them on a narrower one.
  const [rootRef, docked] = useWiderThan(DOCK_FROM);
  const [filtersOver, setFiltersOver] = useState(false);
  const [filtersDocked, setFiltersDocked] = useState(readDocked);
  const filtersShown = docked ? filtersDocked : filtersOver;
  const setFiltersShown = useCallback((v) => {
    if (!docked) { setFiltersOver(v); return; }
    setFiltersDocked((was) => { const next = typeof v === "function" ? v(was) : v; saveDocked(next); return next; });
  }, [docked]);
  const [rulesShown, setRulesShown] = useState(false); // the exclusion list, as a narrower column beside the filters
  useEffect(() => { if (!filtersShown) setRulesShown(false); }, [filtersShown]);
  useEffect(() => {
    if (!filtersShown || docked) return undefined;
    const esc = (e) => { if (e.key === "Escape") setFiltersShown(false); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [filtersShown, docked, setFiltersShown]);
  const drawerOpener = useRef(null);
  const drawerOpen = Boolean(openCo);
  useEffect(() => {
    const seen = (e) => { if (!(e.target.closest && e.target.closest("[id^='drawer-'], [role='dialog']"))) drawerOpener.current = e.target; };
    document.addEventListener("focusin", seen);
    return () => document.removeEventListener("focusin", seen);
  }, []);
  const drawerWas = useRef(false);
  useEffect(() => {
    if (drawerOpen) { drawerWas.current = true; return; }
    if (!drawerWas.current) return;
    drawerWas.current = false;
    const back = drawerOpener.current;
    if (back && back !== document.body && back.isConnected && typeof back.focus === "function") back.focus();
  }, [drawerOpen]);
  const filtersOpener = useRef(null);
  useEffect(() => {
    if (docked) { filtersOpener.current = null; return; } // a column in the page: nothing to come back from
    if (filtersShown) { filtersOpener.current = document.activeElement; return; }
    const back = filtersOpener.current;
    filtersOpener.current = null;
    if (back && back !== document.body && back.isConnected && typeof back.focus === "function") back.focus();
  }, [filtersShown, docked]);
  const [groups, setGroups] = useState({ industry: true });
  const [allPeople, setPeople] = useState([]);
  const [openedCos, setOpenedCos] = useState(() => new Set()); // companies whose every person is shown
  const { shown: people, more: morePeople } = useMemo(() => trimPeople(allPeople.filter((p) => !hiddenPeople.has(p.id)), openedCos), [allPeople, hiddenPeople, openedCos]);
  const peopleSel = useBulkSelect(JSON.stringify(["people", selKey, tab, page])); // ticks on people; a new search or page starts clear
  const [peopleMore, setPeopleMore] = useState(undefined); // whether there is a next page of people
  const [peopleTotal, setPeopleTotal] = useState(0); // companies that have people on file
  const [fillIds, setFillIds] = useState([]);
  const [filling, setFilling] = useState(null); // null, or {done, of} while the registry is being read for people
  const fillRun = useRef(0);
  const fillTried = useRef("");
  const fillingNow = useRef(false);
  const peopleAsked = useRef(""); // the People search now running, so the same one is not sent twice
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [contactGap, setContactGap] = useState(null); // an empty result for a phone/email search: what is held, what could be looked up
  const [noFigure, setNoFigure] = useState(0); // companies a staff-number search left out for having no employee figure
  const [noFigureInfo, setNoFigureInfo] = useState({ more: false, known: true, coverage: "", counting: false });
  const noFigureRun = useRef(0);
  // D-2: past 10,000 the no-figure count goes on slice by slice, like the total, so the note ends on the real number.
  const countNoFigure = async (filtersObj) => {
    const mine = ++noFigureRun.current;
    const SPLIT = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
    const queue = Array.from({ length: 27 }, (_, part) => ({ part, prefix: "" }));
    let sum = 0;
    let partial = false;
    setNoFigureInfo((i) => ({ ...i, counting: true }));
    try {
      while (queue.length) {
        const { part, prefix } = queue.shift();
        const r = await api.searchCountPart({ filters: filtersObj, part, prefix, no_employee_figure: true });
        if (mine !== noFigureRun.current) return;
        if (r.count == null) {
          if (part < 26 && prefix.length < 2) queue.unshift(...SPLIT.map((c) => ({ part, prefix: (prefix || String.fromCharCode(65 + part)) + c })));
          else partial = true;
          continue;
        }
        sum += r.count;
        if (sum > 0) setNoFigure((n) => Math.max(n, sum));
      }
      setNoFigure(partial ? (n) => Math.max(n, sum) : sum);
      setNoFigureInfo((i) => ({ ...i, more: partial, known: true, counting: false }));
    } catch {
      if (mine === noFigureRun.current) setNoFigureInfo((i) => ({ ...i, counting: false }));
    }
  };
  const [accessNotice, setAccessNotice] = useState(""); // set by the server when this account's areas narrowed or refused the search
  // Phones: which pane shows. Search holds the Filters drop-down; Results holds the companies.
  const [pane, setPane] = useState("chat");

  const [view, setView] = useState("list");
  const [points, setPoints] = useState({}); // company id -> [lat, lng]
  const asked = useRef(new Set());
  const [custom, setCustom] = useState(""); // a number typed as "how many"
  // How many companies the list loads at a time; remembered in the browser.
  const [pageSize, setPageSize] = useState(() => {
    try { const n = Number(localStorage.getItem("aivhub_find_page_size")); return PAGE_SIZES.includes(n) ? n : 25; } catch { return 25; }
  });
  const pageRef = useRef(pageSize);
  // How the typed words were read ("dentist" also looks for "dental"), and the words the user took out.
  const [understood, setUnderstood] = useState([]);
  // Too few companies had the trade as their main activity, so side-activity ones were included: the server's sentence saying so.
  const [broadenedNote, setBroadenedNote] = useState("");
  const [slowNote, setSlowNote] = useState(""); // a very broad search shown in register order: the list is there, with this warning
  const [dropTerms, setDropTerms] = useState([]);
  const dropFor = useRef("");
  // Every search can be cancelled: a newer run id makes the older one's answer be ignored when it arrives.
  const runId = useRef(0);
  const runSig = useRef(""); // the search now running
  // ...and its request is dropped too, so the server stops working on an answer nobody will read (a few quick filter changes used
  // to leave several 25-second searches running behind the one that mattered).
  const runAbort = useRef(null);
  const dropRunning = () => { runAbort.current?.abort(); runAbort.current = null; peopleAsked.current = ""; };
  const openLinkedIn = async (url) => {
    try {
      const r = await api.leadsByLinkedIn(url.trim());
      if (r.business_id && onOpenCompany) { onOpenCompany(r.business_id); return; }
      const who = r.person ? `${r.person.name}${r.person.company_name ? ` at ${r.person.company_name}` : ""}` : "";
      notice(who ? `We know ${who}, but not their company yet. Open the profile with our extension to match it.` : "We don't hold anything for that LinkedIn address yet. Open it with our extension to add it.");
    } catch (e) { notice(e.message || "That LinkedIn address couldn't be looked up."); }
  };
  const lastSummary = useRef(""); // the search the figures on screen were counted for
  const fitTries = useRef(0); // quiet re-asks while Best fit is being worked out (see waitForFit)
  const [didYouMean, setDidYouMean] = useState({}); // a mistyped town and the town it probably meant
  const pausedRef = useRef(false);
  const [paused, setPaused] = useState(false);
  const countHold = useHold();
  // The drawn map area: its shape, its count, and showing its companies in steps (find/useMapArea.js).
  const { area, setArea, areaNote, setAreaNote, areaStep, setAreaStep, stopArea, supersedeArea, countArea, drawArea, resetArea, inArea, areaPending, pickAmount } = useMapArea({
    applied, companies, countHold, dropTerms, excludedRef, form, pausedRef, runId, setApplied, setBroadenedNote, setBusy, setCapped, setChips,
    setCompanies, setError, setExcluded, setPaused, setPoints, setSearched, setSelKey, setTotal, setUnderstood,
  });


  // Map view: bring the map into view when it is chosen and whenever a search starts or finishes, so nobody scrolls to it each time.
  const mapRef = useRef(null);
  useEffect(() => {
    if (view === "map" && mapRef.current) mapRef.current.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [view, busy, area, areaStep?.phase]);
  const savedKeys = useMemo(() => new Set(store.accounts.flatMap((a) => [a.business_record_id, a.domain, a.name.toLowerCase()]).filter(Boolean)), [store.accounts]);
  const isSaved = (c) => {
    const d = domainOf(c.website);
    // By the register record, or by the company's own website. A name alone is not enough: another company can share it.
    return savedKeys.has(c.id) || Boolean(d && savedKeys.has(d));
  };
  const setField = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const [words, setWords] = useState("");
  const [wordsBusy, setWordsBusy] = useState(false);
  const [notUsed, setNotUsed] = useState([]); // parts of the sentence the search on screen could not use
  const [wordsAsk, setWordsAsk] = useState(null); // { question, options: [{ label, text }] }: what the sentence left unclear
  // A sentence fills the filter boxes below (including the leave-out ones) and runs the search; the filters stay editable.
  const fillFromWords = async (e, answer = "") => {
    e.preventDefault();
    const t = (answer || words).trim();
    if (!t || wordsBusy) return;
    setWordsBusy(true);
    setWordsAsk(null);
    try {
      const r = await api.understandFilters(t, formToFilters(form));
      if (!r.understood && r.options?.length) { setWordsAsk({ question: r.message, options: r.options }); return; }
      if (!r.understood) { notice(r.message || "I couldn't turn that into filters. Try something like: accountants in Leeds, leave out charities."); return; }
      const next = { ...filtersToForm(r.filters), title: form.title };
      setForm(next);
      setGroups((g) => ({ ...g, industry: true, location: true, company: true, sources: true, status: true, size: true, contact: true }));
      setWords("");
      notice(`Searching: ${(r.chips || []).join(" · ") || "your filters"}. ${(r.changes || []).join(". ")}${(r.changes || []).length ? ". " : ""}Change any filter and search again.`);
      if (tab === "people") searchPeople(null, next, 0); else search(null, next, 0, null, undefined, undefined, true); // Enter runs the search, like the AI Assistant
      setNotUsed(r.unused || []); // after the search call, which clears the last sentence's
    } catch (err) {
      notice(err.message || "Couldn't read that. Try again.");
    } finally {
      setWordsBusy(false);
    }
  };
  // Phase 4: names for the SIC codes picked here, and the radius lookup (the districts inside N miles of a postcode)
  const [sicLabels, setSicLabels] = useState({});
  const lookRadius = async (postcode, miles) => {
    const pc = String(postcode || "").trim();
    if (!pc) { setForm((f) => ({ ...f, near: null, nearError: "" })); return; }
    try {
      const r = await api.radiusDistricts(pc, miles);
      setForm((f) => ({ ...f, near: nearFromReply(pc, miles, r), nearError: "" }));
    } catch (err) {
      setForm((f) => ({ ...f, near: null, nearError: err.message || "That postcode could not be looked up." }));
    }
  };
  const applySaved = (filters) => {
    const f = { ...EMPTY_FORM, ...filtersToForm(cleanFilters(filters)) };
    supersedeArea(); setArea(null); setAreaStep(null); setAreaNote("");
    setExcluded([]); setForm(f); setTab("companies"); search(null, f, 0, null, undefined, undefined, true);
  };
  const toggleSize = (s) => setForm((f) => ({ ...f, sizes: f.sizes.includes(s) ? f.sizes.filter((x) => x !== s) : [...f.sizes, s] }));

  // Map pins: look up the points for whatever is on screen, once per company.
  useEffect(() => {
    if (view !== "map") return;
    const need = companies.map((c) => c.id).filter((id) => !asked.current.has(id));
    if (!need.length) return;
    need.forEach((id) => asked.current.add(id));
    (async () => {
      for (let i = 0; i < need.length; i += 200) {
        try {
          const r = await api.geocodeCompanies(need.slice(i, i + 200));
          setPoints((p) => ({ ...p, ...(r.points || {}) }));
        } catch { need.slice(i, i + 200).forEach((id) => asked.current.delete(id)); }
      }
    })();
  }, [view, companies]);

  // "Map all": the map shows the page on screen. This reads the rest of the same search (up to MAP_ALL_LIMIT) page by page, finds each
  // company's point, and hands the map the lot. A new search forgets it.
  const [mapAll, setMapAll] = useState({ key: "", running: false, done: 0, target: 0, extra: [], noPostcode: 0, finished: false });
  const mapAllRun = useRef(0);
  useEffect(() => { mapAllRun.current += 1; setMapAll((m) => (m.key || m.running ? { key: "", running: false, done: 0, target: 0, extra: [], noPostcode: 0, finished: false } : m)); }, [selKey]);
  const startMapAll = async () => {
    const q = lastQuery.current;
    if (!q) return;
    const run = ++mapAllRun.current;
    const target = Math.min(total, MAP_ALL_LIMIT);
    const seen = new Set(companies.map((c) => c.id));
    const extra = [];
    let missing = 0;
    setMapAll({ key: selKey, running: true, done: companies.length, target, extra: [], noPostcode: 0, finished: false });
    try {
      for (let offset = 0; offset < target && run === mapAllRun.current; offset += 250) {
        const r = await api.searchCompanies({ ...q, limit: 250, offset });
        if (run !== mapAllRun.current) return;
        const fresh = (r.companies || []).filter((c) => !seen.has(c.id));
        fresh.forEach((c) => seen.add(c.id));
        if (!r.companies?.length) break;
        const ids = fresh.map((c) => c.id).filter((id) => !asked.current.has(id));
        ids.forEach((id) => asked.current.add(id));
        let got = {};
        for (let i = 0; i < ids.length; i += 200) {
          try { got = { ...got, ...((await api.geocodeCompanies(ids.slice(i, i + 200))).points || {}) }; } catch { ids.slice(i, i + 200).forEach((id) => asked.current.delete(id)); }
        }
        if (run !== mapAllRun.current) return;
        setPoints((p) => ({ ...p, ...got }));
        extra.push(...fresh);
        missing += fresh.filter((c) => !got[c.id]).length;
        setMapAll({ key: selKey, running: true, done: Math.min(target, companies.length + extra.length), target, extra: [...extra], noPostcode: missing, finished: false });
      }
    } catch { /* what was read stays on the map */ }
    if (run === mapAllRun.current) setMapAll({ key: selKey, running: false, done: companies.length + extra.length, target, extra: [...extra], noPostcode: missing, finished: true });
  };
  const stopMapAll = () => { mapAllRun.current += 1; setMapAll((m) => ({ ...m, running: false, finished: true })); };
  const mapMore = !area && tab === "companies" && total > companies.length ? {
    companies: mapAll.key === selKey && mapAll.extra.length ? [...companies, ...mapAll.extra] : companies,
    more: { total, limit: MAP_ALL_LIMIT, running: mapAll.running, done: mapAll.done, target: mapAll.target, noPostcode: mapAll.noPostcode, all: mapAll.finished && mapAll.key === selKey,
            shown: companies.length + (mapAll.key === selKey ? mapAll.extra.length : 0), capped: total > MAP_ALL_LIMIT || capped, onAll: startMapAll, onStop: stopMapAll },
  } : null;

  // Opening Find Leads shows the whole register within the person's limits (their areas, the organisation's rules), with no
  // filters set. With an ideal customer it is in best-fit order: the ICP ranks companies, it never hides any. Filters then narrow it.
  const browsed = useRef(false);
  useEffect(() => {
    if (browsed.current || icp.loading) return;
    browsed.current = true;
    if (icp.isSet) {
      setSort("fit");
      if (!seenIncoming.current) search(null, EMPTY_FORM, 0, null, undefined, "fit", true);
      return;
    }
    // The opening list this browser saw last time shows at once, then the fresh one replaces it quietly.
    try {
      const kept = JSON.parse(localStorage.getItem(FIRST_KEY) || "null");
      if (kept && Array.isArray(kept.companies) && kept.companies.length) {
        setCompanies(kept.companies); setTotal(kept.total || 0); setCapped(Boolean(kept.capped)); setTiers(kept.tiers || null);
        setRanked(kept.ranked !== false); setSearched(true);
      }
    } catch { /* nothing kept: the placeholder rows show instead */ }
    search(null, EMPTY_FORM, 0, null);
  }, [icp.loading]); // eslint-disable-line react-hooks/exhaustive-deps

  // The opening list never stays empty: if it failed (server busy, a restart, a slow first sort) or came back empty, it is tried
  // again by itself, up to three times, until the person starts a search of their own. A drawn map area is their own search: it
  // empties the list on purpose while it is counted, and a retry then would replace the count with the whole register.
  const openingActive = useRef(true);
  const openingTries = useRef(0);
  useEffect(() => {
    if (area) { openingActive.current = false; return undefined; }
    if (tab === "people") return undefined; // its company list is empty on purpose
    const emptyOpening = searched && !busy && companies.length === 0;
    if (!(error || emptyOpening) || busy || !openingActive.current || openingTries.current >= 3) return undefined;
    const n = openingTries.current;
    const timer = setTimeout(() => {
      if (!openingActive.current) return;
      openingTries.current = n + 1;
      search(null, EMPTY_FORM, 0, null, undefined, undefined, true);
    }, [2000, 5000, 10000][n]);
    return () => clearTimeout(timer);
  }, [error, busy, searched, companies.length, area, tab]); // eslint-disable-line react-hooks/exhaustive-deps

  // Taking a filter away refreshes the list by itself, on both the Companies and People tabs: no need to press search again.
  // With none left it is the whole register. Adding or editing a filter still waits for the search button.
  const ranFor = useRef(null); // the filters the screen was last asked for, even if that search failed (so a failure is never retried in a loop)
  useEffect(() => {
    if (!searched || area || busy || !ranFor.current) return undefined;
    const now = { ...formToFilters(form), ...(tab === "people" && String(form.title || "").trim() ? { title: String(form.title).trim() } : {}) };
    if (!filterNarrowed(ranFor.current, now)) return undefined;
    const none = !Object.keys(now).length;
    const timer = setTimeout(() => {
      if (tab === "people") searchPeople(null, none ? EMPTY_FORM : form, 0);
      else search(null, none ? EMPTY_FORM : form, 0, null, undefined, undefined, true);
    }, none ? 400 : 900);
    return () => clearTimeout(timer);
  }, [form, searched, area, busy, tab]); // eslint-disable-line react-hooks/exhaustive-deps

  const searchHold = useHold();
  // Phones: a search shows its progress, then its companies or its error, on the Results pane.
  useEffect(() => {
    if (busy) setPane("results");
  }, [busy]);

  // The AI assistant reads the filters on screen, so a condition edited here by hand is what its next follow-up refines (N-2).
  const formFilters = JSON.stringify(formToFilters(form));
  useEffect(() => { onFilters?.(JSON.parse(formFilters)); }, [formFilters]); // eslint-disable-line react-hooks/exhaustive-deps

  // A search the AI assistant sent over: its filters fill the panel and the search runs, as if they had been typed here.
  const seenIncoming = useRef(null);
  useEffect(() => {
    if (!incoming || incoming.id === seenIncoming.current) return;
    seenIncoming.current = incoming.id;
    if (incoming.meta?.reset) { resetSearch(); return; } // a new assistant chat starts the Find Leads page clean too
    if (incoming.meta?.thinking) { openingActive.current = false; lastSummary.current = ""; runId.current += 1; setDraft(null); setCompanies([]); setTotal(0); setCapped(false); sumRun.current += 1; setCounting(false); setBusy(true); return; } // D-8
    if (incoming.meta?.thinking === false) { setBusy(false); search(null, form, 0, null, undefined, undefined, true); return; }
    const f = filtersToForm(incoming.filters || {});
    // "Give me 20": the table shows exactly those 20, best first, instead of a page of 25.
    const asked = Number(incoming.meta?.asked) || 0;
    pageRef.current = asked ? Math.min(asked, 250) : pageSize;
    setDraft({ asked, sample: Boolean(incoming.meta?.sample), own: Boolean(incoming.meta?.own) });
    setExcluded([]); setForm(f); setTab("companies"); search(null, f, 0, null, undefined, undefined, true);
  }, [incoming]); // eslint-disable-line react-hooks/exhaustive-deps

  const search = async (e, overrideForm, offset = 0, areaOverride, dropOverride, sortOverride, force = false) => {
    if (e) e.preventDefault();
    if (e || (overrideForm && overrideForm !== EMPTY_FORM)) openingActive.current = false; // the person's own search: no more automatic retries
    const f = overrideForm || form;
    // An empty search from the search bar is "show everything": a map area left over from before, or companies hidden with Remove, must not narrow it.
    const wipe = Boolean(e) && !Object.keys(formToFilters(f)).length;
    if (wipe) { setArea(null); setAreaStep(null); setExcluded([]); }
    const fresh = Boolean(e); // a search the person just pressed starts without the companies they hid before
    const shape = wipe ? null : areaOverride !== undefined ? areaOverride : area;
    if (tabRef.current === "people" && !shape) { searchPeople(null, f, offset, sortOverride); return; } // companies must never land on the People tab
    // A different search pressed while one is running replaces it (the old answer is dropped); only an exact repeat is ignored.
    const sig = searchKey(formToFilters(f), offset, shape, { tab: "companies", sort: sortOverride || sort, drop: dropOverride });
    if (skipRepeat(busy, force, sig, runSig.current)) return;
    if (!offset) setNotUsed([]);
    runSig.current = sig;
    if (!shape) ranFor.current = formToFilters(f);
    // New words start with a fresh reading; removing a word from the reading keeps the others as they are.
    let drop = dropOverride;
    if (drop === undefined) {
      drop = f.sector === dropFor.current ? dropTerms : [];
      if (drop !== dropTerms) setDropTerms(drop);
    }
    dropFor.current = f.sector;
    if (shape) { countArea(shape, f, drop); return; }
    stopFilling();
    supersedeArea(); // no area now: an area scan still reading must not write over this list
    setBusy(true);
    setError("");
    setAccessNotice("");
    const myRun = ++runId.current;
    // The last results stay (dimmed) while the next page loads, so the screen never goes empty; if the search fails, only the
    // error shows, not results that belong to something else.
    let r;
    const query = { filters: formToFilters(f), exclude_ids: fresh ? [] : excluded, drop_terms: drop, sort: sortOverride || sort };
    // A search for something different empties the old list at once (the loading rows show), so results of the last search never sit under the new one.
    // ...and the last search's count, still adding up its slices, must stop too, or it writes its number beside the new search (D-1).
    if (!offset && JSON.stringify(lastQuery.current?.filters || {}) !== JSON.stringify(query.filters)) { sumRun.current += 1; setCounting(false); setCompanies([]); setTotal(0); setCapped(false); }
    try {
      dropRunning();
      const ctl = runAbort.current = new AbortController();
      r = await api.searchCompanies({ ...query, limit: pageRef.current, offset }, { signal: ctl.signal });
    } catch (err) {
      // A later page that couldn't be read keeps the page already on screen; a first page that failed leaves nothing that belongs to it.
      if (myRun === runId.current) searchHold.settle(() => { if (myRun !== runId.current) return; if (!offset) { lastSummary.current = ""; sumRun.current += 1; setCounting(false); setCompanies([]); setTotal(0); setCapped(false); setTiers(null); setSlowNote(""); } if (isOutsideAccess(err)) { setAccessNotice(err.message); } else { setError(err.message || "The search didn't finish. Try again."); } setBusy(false); });
      return;
    }
    if (myRun !== runId.current) return; // cancelled while it was running
    // If the search was paused, its answer waits here until Resume.
    searchHold.settle(() => {
      if (myRun !== runId.current) return;
      if (r.points) setPoints((p) => ({ ...p, ...r.points }));
      setCompanies(r.companies);
      setIcpSet(Boolean(r.icp_set));
      setPage(Math.floor(offset / pageRef.current) + 1);
      lastQuery.current = query;
      setSelKey(JSON.stringify([query.filters, query.sort, query.drop_terms]));
      setAccessNotice(r.access_notice || "");
      setNoFigure(r.no_employee_figure_known === false ? 1 : Number(r.no_employee_figure) || 0);
      setNoFigureInfo({ more: Boolean(r.no_employee_figure_more), known: r.no_employee_figure_known !== false, coverage: r.employee_coverage || "", counting: false, lookup: r.staff_lookup?.count ? r.staff_lookup : null });
      noFigureRun.current += 1;
      if (!offset && (r.no_employee_figure_more || r.no_employee_figure_known === false)) countNoFigure(query.filters);
      setContactGap(r.contact_gap || null);
      setRanked(r.ranked !== false);
      // The slower figures (real total, group counts, saved) arrive a moment after the page is already on screen. They belong to the
      // search, not the page: another page of the same search keeps the figures already shown and doesn't count them again
      // (counting took 10-15 s on live, and asking on every page slowed paging for everyone).
      const sumFilters = r.query_filters || formToFilters(f); // counted on the filters the search really ran, so the figures match the list shown
      const sumExclude = hiddenNow(query.exclude_ids, excludedRef.current);
      const sumKey = summaryKey(sumFilters, sumExclude, store.accounts.length);
      if (sumKey !== lastSummary.current) {
        lastSummary.current = sumKey;
        setTiers(r.tiers || null);
        setSavedTotal(r.saved_total ?? null);
        setTotal(r.total_all ?? r.total);
        setCapped(r.total_all == null && r.total_capped);
        setCounting(true);
        loadSummary(sumFilters, sumExclude, Boolean(r.broadened), r.total_all == null && Boolean(r.total_capped));
      }
      setApplied(r.filters);
      setChips(r.chips || []);
      setDidYouMean(r.did_you_mean || {});
      setUnderstood(r.understood || []);
      setBroadenedNote(r.fit_pending ? r.fit_pending_note || "" : r.broadened ? r.broadened_note || "" : "");
      setSlowNote(r.slow_note || "");
      setSearched(true);
      setBusy(false);
      // Best fit wasn't worked out yet, so the server answered with best match and is working it out. Ask again quietly every few
      // seconds; once it's ready, show it. A new search by the person stops this (its run number moves on).
      if (r.fit_pending) waitForFit(myRun, query, f);
      else fitTries.current = 0;
      if (!offset && !Object.keys(formToFilters(f)).length && !(sortOverride || sort !== "best")) {
        try {
          localStorage.setItem(FIRST_KEY, JSON.stringify({ companies: r.companies.slice(0, 50).map((c) => ({ ...c, saved: false })), total: r.total_all ?? r.total, capped: r.total_all == null && r.total_capped, tiers: r.tiers || null, ranked: r.ranked !== false }));
        } catch { /* too big or blocked: the next visit just shows placeholder rows */ }
      }
    });
  };

  const waitForFit = (mine, query, f) => {
    setTimeout(async () => {
      if (mine !== runId.current || fitTries.current >= 24) return; // another search since, or two minutes gone: the best-match list stays
      fitTries.current += 1;
      try {
        const again = await api.searchCompanies({ ...query, limit: pageRef.current, offset: 0 });
        if (mine !== runId.current) return;
        if (again.fit_pending) waitForFit(mine, query, f);
        else search(null, f, 0, null, undefined, "fit", true); // ready: shown the usual way (it is kept now, so this is quick)
      } catch { if (mine === runId.current) waitForFit(mine, query, f); }
    }, 5000);
  };

  const sumRun = useRef(0);
  // A big count is added up slice by slice, and the figure on screen grows with it until the real total is known.
  const sliceStop = useRef(0); // the run whose slices are no longer needed (the summary already gave the real total)
  const slicing = useRef(0); // the run whose slices are still being added up
  const countInSlices = async (filtersObj, mine, broadened) => {
    slicing.current = mine;
    let sum = 0;
    let partial = false; // a slice that ran out of time even when cut finer: the figure is then "over N", never presented as exact
    const SPLIT = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
    const queue = Array.from({ length: 27 }, (_, part) => ({ part, prefix: "" }));
    try {
      while (queue.length && mine === sumRun.current && sliceStop.current !== mine) {
        const { part, prefix } = queue.shift();
        const r = await api.searchCountPart({ filters: filtersObj, part, broadened, prefix });
        if (mine !== sumRun.current || sliceStop.current === mine) return;
        if (r.count == null) {
          // A letter that took too long is cut by its next character; one already cut that finely is left out and the figure stays "over".
          if (part < 26 && prefix.length < 2) queue.unshift(...SPLIT.map((c) => ({ part, prefix: (prefix || String.fromCharCode(65 + part)) + c })));
          else partial = true;
          continue;
        }
        sum += r.count;
        if (sum > 10000) setTotal(sum);
      }
      if (mine === sumRun.current && sliceStop.current !== mine) { setTotal(Math.max(sum, 10000)); setCapped(partial); }
    } catch { /* the summary's own count, or "over 10,000", stays */ } finally {
      if (slicing.current === mine) slicing.current = 0;
      if (mine === sumRun.current) setCounting(false);
    }
  };
  const loadSummary = async (filtersObj, excludeIds = [], broadened = false, capped = false) => {
    const mine = ++sumRun.current;
    if (capped && !excludeIds.length && !filtersObj.saved) countInSlices(filtersObj, mine, broadened);
    try {
      const r = await api.searchSummary({ filters: filtersObj, exclude_ids: excludeIds });
      if (mine !== sumRun.current) return;
      if (r.tiers) setTiers(r.tiers);
      if (r.saved_total != null) setSavedTotal(r.saved_total);
      if (r.total_all != null) { sliceStop.current = mine; setTotal(r.total_all); setCapped(false); }
      // The page's own count ran out of time and stood at "10,000+": the summary's count is the real one, however small.
      else if (r.total != null && !r.total_capped) { sliceStop.current = mine; setTotal(r.total); setCapped(false); }
    } catch { /* the page is already there; the extra figures just stay as they were */ }
    if (mine === sumRun.current && slicing.current !== mine) setCounting(false);
  };

  const cancelSearch = () => {
    runId.current += 1;
    dropRunning();
    searchHold.clear();
    setBusy(false);
    setSearched(true); // what was already on screen stays; nothing claims "0 companies" for a search that was stopped
  };
  // Back to a clean start: empty filters, no area, no results, nothing running.
  const resetSearch = () => {
    runId.current += 1;
    dropRunning();
    setDraft(null); // D-8: the opening list is not the AI's draft
    searchHold.clear();
    supersedeArea();
    pausedRef.current = false;
    setPaused(false);
    stopFilling();
    setPeople([]);
    setPeopleTotal(0);
    setFillIds([]);
    setTiers(null);
    setSavedTotal(0);
    lastSummary.current = "";
    sel.clear();
    lastQuery.current = null;
    setSelKey("");
    setPage(1);
    setForm(EMPTY_FORM);
    setExcluded([]);
    setArea(null);
    setAreaStep(null);
    setCompanies([]);
    setTotal(0);
    setCapped(false);
    setChips([]);
    setUnderstood([]);
    setBroadenedNote("");
    setDropTerms([]);
    setSearched(false);
    setError("");
    setBusy(false);
    // With every filter gone the list is the whole register within whatever limits apply (the person's areas, the
    // organisation's rules), never an empty page. The server applies those limits; the screen only asks.
    const order = icp.isSet ? "fit" : "best";
    setSort(order);
    search(null, EMPTY_FORM, 0, null, undefined, order, true);
  };

  const changePageSize = (n) => {
    pageRef.current = n;
    setPageSize(n);
    try { localStorage.setItem("aivhub_find_page_size", String(n)); } catch { /* the choice just isn't remembered */ }
    if (searched && !area && !busy) search(null, form, 0, null); // reload the list at the new size
  };

  const goPage = (n) => {
    if (tab === "people") searchPeople(null, form, (n - 1) * pageRef.current);
    else search(null, form, (n - 1) * pageRef.current, null);
  };
  const changeSort = (v) => {
    setSort(v);
    if (!searched || area) return;
    if (tab === "people") searchPeople(null, form, 0, v);
    else search(null, form, 0, null, undefined, v);
  };
  const changeTab = (next) => {
    if (next === tab) return;
    setTab(next);
    if (area) return;
    if (next === "people") searchPeople(null, form, 0);
    else search(null, form, 0, null);
  };
  // Total / Net new / Saved: tapping one searches again with that filter on (tap again to clear it).
  const pickSaved = (v) => {
    const f = { ...form, saved: v };
    setForm(f);
    if (tab === "people") searchPeople(null, f, 0);
    else search(null, f, 0, null);
  };
  const pickNotes = (on) => {
    const f = { ...form, notes: on ? "only" : "" };
    setForm(f);
    if (tab === "people") searchPeople(null, f, 0);
    else search(null, f, 0, null);
  };

  // The People tab: the people the registry lists at the companies that match. Companies whose people have not been
  // read yet are read from the registry (free), the best-ranked first, and the list is searched again.
  const stopFilling = () => { if (!fillingNow.current) return; fillRun.current += 1; fillingNow.current = false; fillTried.current = ""; setFilling(null); };
  const searchPeople = async (e, overrideForm, offset = 0, sortOverride, { afterFill = false } = {}) => {
    if (e) e.preventDefault();
    const f = overrideForm || form;
    const sig = searchKey(formToFilters(f), offset, null, { tab: "people", sort: sortOverride || sort, title: f.title || "" });
    if (!afterFill && peopleAsked.current === sig) return; // this very search is already running
    if (!afterFill) stopFilling(); // or the last search's read would end by putting its own list over this one
    if (!offset) setNotUsed([]);
    ranFor.current = { ...formToFilters(f), ...(String(f.title || "").trim() ? { title: String(f.title).trim() } : {}) };
    runSig.current = sig;
    setBusy(true);  // a new search replaces one still running (the older answer is dropped by the run id)
    setError("");
    setAccessNotice("");
    const myRun = ++runId.current;
    dropRunning();
    sumRun.current += 1; // the companies' count must not write its figures here, and is made again on the way back
    lastSummary.current = "";
    setCounting(false);
    setSlowNote(""); // the list empties while the people are read, and so does a warning about an earlier list
    setPeople([]);
    setCompanies([]);
    setTotal(0);
    let r;
    peopleAsked.current = sig;
    try {
      const ctl = runAbort.current = new AbortController();
      r = await api.searchPeople({ filters: formToFilters(f), limit: pageRef.current, offset, title: f.title || "", sort: sortOverride || sort }, { signal: ctl.signal });
      if (myRun === runId.current) peopleAsked.current = "";
    } catch (err) {
      if (myRun === runId.current) {
        peopleAsked.current = "";
        setPeopleTotal(0); setPeopleOf(null); setCapped(false); setFillIds([]); // the last search's figures don't belong to one that failed
        if (isOutsideAccess(err)) setAccessNotice(err.message); else setError(err.message || "The search didn't finish. Try again.");
        setBusy(false);
      }
      return;
    }
    if (myRun !== runId.current) return;
    setAccessNotice(r.access_notice || "");
    setNoFigure(0); noFigureRun.current += 1;
    setContactGap(null);
    setSlowNote(r.slow_note || "");
    setPeople(r.people);
    setPeopleTotal(r.companies_total);
    setPeopleMore(r.more);
    setPeopleOf(r.companies_matching ?? null);
    setTotal(r.companies_total);
    setCapped(r.total_capped);
    setApplied(r.filters);
    setChips(r.chips || []);
    setBroadenedNote(r.broadened ? r.broadened_note || "" : "");
    setFillIds(r.fill_ids || []);
    setPage(Math.floor(offset / pageRef.current) + 1);
    setSearched(true);
    setBusy(false);
    const key = JSON.stringify(formToFilters(f));
    if (!offset && !afterFill && r.fill_ids?.length && r.people.length < 10 && fillTried.current !== key) {
      fillTried.current = key;
      fillPeople(r.fill_ids, f);
    }
    return true;
  };
  const showFilled = () => { // stopped by the person: the same search does not start reading again by itself
    fillRun.current += 1;
    fillingNow.current = false;
    setFilling(null);
    return searchPeople(null, form, 0, undefined, { afterFill: true });
  };
  const fillPeople = async (ids, f = form) => {
    const mine = ++fillRun.current;
    fillingNow.current = true;
    let done = 0;
    setFilling({ done, of: ids.length });
    const queue = [...ids];
    const fresh = [];
    let failed = 0;
    let why = "";
    const worker = async () => {
      while (queue.length && fillRun.current === mine) {
        const id = queue.shift();
        try {
          const r = await api.companyContacts(id, { include_web: false });
          if (r.officers?.length) fresh.push(...r.officers.map((o) => ({ ...o, id: `${r.company.id}:${o.name}`, company: r.company, isNew: true })));
          else if (/couldn't reach/i.test(r.officers_note || "")) { failed += 1; why = why || r.officers_note; }
        } catch (err) { failed += 1; why = why || err.message || ""; }
        done += 1;
        if (fillRun.current === mine) setFilling({ done, of: ids.length });
      }
    };
    await Promise.all([worker(), worker(), worker()]);
    if (fillRun.current !== mine) return;
    fillingNow.current = false;
    setFilling(null);
    if (!(await searchPeople(null, f, 0, undefined, { afterFill: true })) || fillRun.current !== mine) return;
    const word = String(f.title || "").trim().toLowerCase();
    const found = fresh.filter((p) => !word || `${p.role} ${p.name}`.toLowerCase().includes(word));
    const ids2 = new Set(found.map((p) => p.id));
    if (found.length) setPeople((prev) => [...found, ...prev.filter((p) => !ids2.has(p.id))]);
    const at = new Set(found.map((p) => p.company.id)).size;
    const said = found.length ? `Found ${found.length.toLocaleString()} ${found.length === 1 ? "person" : "people"} at ${at} of ${ids.length} companies. They are at the top of the list.` : failed < ids.length ? "The register lists no matching people at these companies." : "";
    notice([said, failed ? `${failed} of ${ids.length} companies couldn't be read. ${why}` : ""].filter(Boolean).join(" "));
  };

  const dropTerm = (term) => {
    const next = [...dropTerms, term];
    setDropTerms(next);
    search(null, form, 0, undefined, next);
  };


  const clearArea = () => {
    resetArea();
    search(null, form, 0, null, undefined, undefined, true); // back to the normal list for the filters (with none, the whole register), never an empty screen
  };

  const removeCompany = (c) => {
    setExcluded((ex) => [...ex, c.id]);
    setCompanies((prev) => prev.filter((x) => x.id !== c.id));
    setTotal((t) => Math.max(0, t - 1));
  };

  const pinCount = companies.filter((c) => points[c.id]).length;
  // The map's legend filter (kinds, has a phone / website). The table, its ticks and "Select all" follow it, so a list saved
  // from the map holds what the map shows. A new search or a new area starts from everything; it stays when the map is closed.
  const [mapFilter, setMapFilter] = useState(NO_MAP_FILTER);
  useEffect(() => { setMapFilter(NO_MAP_FILTER); }, [selKey, area]);
  const mapNarrowed = mapFilterOn(mapFilter);
  // Favourites are an ordinary list called Favourites, so they can be enriched and emailed like any other.
  const { isFavourite } = useFavourites({ listsStore, store });
  const shownCompanies = useMemo(() => mapFiltered(companies, mapFilter, form.sector).map((c) => (isFavourite(c) ? { ...c, favourite: true } : c)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [companies, mapFilter, form.sector, listsStore?.lists, store.accounts]);
  const changeMapFilter = (next) => {
    setMapFilter(next);
    // Ticked companies the new filter hides are unticked, so saving never takes more than the table shows.
    if (mapFilterOn(next) && sel.count) {
      const gone = [...sel.ids].filter((id) => { const c = cardsById.current.get(id); return c && !mapKeeps(c, next, form.sector); });
      if (gone.length) sel.drop(gone);
    }
  };
  const { chooseHere, rowStates, newOn, applyCompany, call, callAll, callOne, savedRow, canCall, checking, contactCheck, findSite, lastRun, setLastRun, getContacts, openTps, tpsNumbers, setTpsNumbers, lookups, missingDetail, peopleOf, pick, preparing, reveal, revealMany, revealRow, saveOne, setChecking, setLookups, setPeopleOf, setPick, setWaiting } = useContactActions({ companies, setCompanies, setOpenCo, setPeople, store, tab, view });
  const statusOf = (c) => ({ saved: isSaved(c), favourite: isFavourite(c) });
  const mapActions = {
    onSave: saveOne,
    onFavourite: (c) => store.save([asAccount(c)], FAVOURITES),
    onAddToList: async (c) => { const name = await askList({ title: `Add ${c.name} to a list`, confirm: "Add" }); if (name) offerIfNew(await store.save([asAccount(c)], name)); },
    onRemove: (c) => { removeCompany(c); sel.drop([c.id]); store.toast(`Hid ${c.name} from this search.`); },
    onCall: canCall ? callOne : null,
    // A note goes in the company's shared notes list, with your name and the time. The company doesn't need saving first.
    onNote: async (c) => {
      const note = await askText({ title: `Note on ${c.name}`, label: "Your note", multiline: true, confirm: "Add note", maxLength: 2000 });
      if (!note || !note.trim()) return;
      try {
        await api.addLeadNoteEntry({ companyId: c.id, text: note.trim() });
        notice("Note added.");
        notesChanged();
      } catch (e) {
        notice(e.message || "The note wasn't added. Try again.");
      }
    },
  };

  const filterCount = Object.keys(formToFilters(form)).length;
  // Like Apollo: opening a group closes the others, so only one is open at a time.
  const setGroup = (k) => setGroups((g) => (g[k] ? { ...g, [k]: false } : { [k]: true }));
  const firstLoad = busy && (tab === "people" ? !people.length : !companies.length && view !== "map");
  const toggleFilters = () => setFiltersShown((v) => !v);
  // The filters in use, as chips under the search: × takes one off and searches again.
  const activeChips = Object.keys(GROUP_KEYS).filter((k) => k !== "name").flatMap((k) => summaryChips(k, form, sicLabels).map((c) => ({ ...c, key: `${k}:${c.id}` })));
  const dropChip = (c) => {
    const next = { ...form, ...c.patch(form) };
    setForm(next);
    setExcluded([]);
    if (tab === "people") searchPeople(null, next, 0); else search(null, next, 0, null, undefined, undefined, true);
    setTimeout(() => document.querySelector(".fl-chips-edit")?.focus(), 0);
  };
  const activeIn = (k) => GROUP_KEYS[k].filter((key) => isOn(form, key)).length;
  // Removing a chip or clearing a group re-runs the search by itself (300 ms after the last change), once a search has been run.
  const rerunTimer = useRef(null);
  const rerunSoon = (next) => {
    if (!searched) return;
    clearTimeout(rerunTimer.current);
    rerunTimer.current = setTimeout(() => {
      setExcluded([]);
      if (tab === "people") searchPeople(null, next, 0); else search(null, next, 0, null, undefined, undefined, true);
    }, 300);
  };
  useEffect(() => () => { clearTimeout(rerunTimer.current); runAbort.current?.abort(); }, []); // leaving the page stops its search too
  const clearGroup = (k) => {
    const next = { ...form, ...Object.fromEntries(GROUP_KEYS[k].map((key) => [key, EMPTY_FORM[key]])) };
    setForm(next);
    rerunSoon(next);
  };
  // What a closed group shows under its name: its values as chips, each removing just that value.
  const chipsFor = (k) => summaryChips(k, form, sicLabels).map((c) => ({ id: c.id, text: c.text, onRemove: () => { const next = { ...form, ...c.patch(form) }; setForm(next); rerunSoon(next); } }));
  companies.forEach((c) => cardsById.current.set(c.id, c));
  // The people ticked on this page, and the companies they work at (a company appears once however many of its people are ticked).
  const pickedPeople = people.filter((p) => peopleSel.ids.has(p.id));
  const pickedPeopleCompanies = [...new Map(pickedPeople.map((p) => [p.company.id, p.company])).values()];
  // A ticked person is saved as a contact with their company behind them, so the list shows who and where they work.
  const bulkSavePeople = async (listName) => {
    if (!pickedPeople.length) return;
    const r = await store.save(pickedPeople.map((p) => asPersonAccount(p, personEmails[personKey(p)]?.email || p.work_email || "")), listName);
    if (r) { peopleSel.clear(); offerIfNew(r); }
    return Boolean(r);
  };
  const [makingList, setMakingList] = useState(false);
  // Ticked rows straight into a new campaign: the list is made here, without the "go to Lists?" question a normal save asks.
  const startCampaign = onCampaign ? async () => {
    const onPeople = tab === "people";
    const own = pickedPeople.map((p) => personEmails[personKey(p)]?.email || p.work_email || "");
    const picked = onPeople ? pickedPeople.map((p, i) => ({ row: asPersonAccount(p, own[i]), co: p.company })) : pickedRows.map((c) => ({ row: asAccount(c), co: c }));
    if (!picked.length) return;
    const rows = picked.map(({ row, co }) => ({ ...row, email: row.email || co.web_email || "" }));
    const q = campaignQuestion({ rows, people: onPeople, personal: own });
    const name = await askText({ title: q.title, body: q.body, label: "List name", initial: freeListName(q.name, listsStore?.lists), confirm: "Make list and open campaign", maxLength: 80 });
    if (!name || !name.trim()) return;
    setMakingList(true);
    try {
      const r = await store.save(rows, freeListName(name, listsStore?.lists), { quiet: true });
      if (!r) return;
      if (!r.list?.id || !((r.added || 0) + (r.matched || 0))) { await offerIfNew(r); return; }
      if (r.excluded_total || r.outside_access) await offerIfNew({ ...r, list: null });
      await listsStore?.reload?.();
      (onPeople ? peopleSel : sel).clear();
      onCampaign(r.list.id, "just made from Find Leads");
    } finally { setMakingList(false); }
  } : null;
  const savePerson = (p) => store.save([asPersonAccount(p, personEmails[personKey(p)]?.email || p.work_email || "")]);
  // Find this person's work email: one credit, only if one is found. The answer is kept here so the table and the drawer both show it.
  const findPersonEmail = async (p) => {
    const key = personKey(p);
    if (personEmails[key]?.busy) return;
    setPersonEmails((m) => ({ ...m, [key]: { busy: true } }));
    try {
      const r = await api.findPersonEmail(p.company.id, { name: p.name, first_name: p.first_name, last_name: p.last_name });
      if (r.charged) announceCreditsChanged();
      setPersonEmails((m) => ({ ...m, [key]: r.found ? { email: r.email, status: r.verification_status } : { none: true } }));
    } catch (e) {
      setPersonEmails((m) => ({ ...m, [key]: { error: e.message || "Couldn't look that up." } }));
    }
  };
  const isPersonSaved = (p) => store.accounts.some((a) => a.business_record_id && a.business_record_id === p.company.id && sameName(a.contact_name, personName(p)));
  const removePeople = () => { const gone = new Set(peopleSel.ids); setHiddenPeople((h) => new Set([...h, ...gone])); peopleSel.clear(); notice(`Hid ${gone.size.toLocaleString()} ${gone.size === 1 ? "person" : "people"} from this search.`); };
  const { bulkSave, pickedRows, selectAllMatching, selectReach, selectedWord } = useSelectionActions({ cardsById, companies: shownCompanies, excludedRef, inArea: inArea || mapNarrowed, lastQuery, runId, sel, selKeyRef, setSelecting, store, total, capped });
  const field = { display: "flex", flexDirection: "column", gap: 4, flex: "1 1 0", minWidth: 0 };
  const label = { ...text, fontSize: 12, fontWeight: 600, color: C.slate };
  const check = (k, t) => (
    <label title={CHECK_TIPS[k]} style={{ ...text, fontSize: 13, display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
      <input type="checkbox" checked={form[k]} onChange={(e) => setField(k, e.target.checked)} /> {t}
    </label>
  );

  // Plan 13, step 6: the toolbar keeps search, Filters and Saved searches. What to look for (Companies / People) and how to see it
  // (List / Map) sit on the results' own header, with a "⋯" menu for Import; before there are results they stay in the toolbar.
  const showResults = (searched || view === "map") && !firstLoad;
  const lookFor = (
    <>
        <div role="tablist" aria-label="What to look for" className="fl-seg">
        {[["companies", "Companies", Building2], ["people", "People", Users]].map(([id, name, Icon]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} data-on={tab === id} className="fl-seg-btn" onClick={() => changeTab(id)}>
            <Icon size={15} /> {name}
          </button>
        ))}
      </div>
      {tab === "companies" ? (
        <div role="tablist" aria-label="Results view" className="fl-seg">
          {[["list", "List", List], ["map", "Map", MapIcon]].map(([id, name, Icon]) => (
            <button key={id} type="button" role="tab" aria-selected={view === id} data-on={view === id} className="fl-seg-btn"
              title={id === "map" ? "Search on a map: see the companies as pins and draw an area to search inside it" : "See the results as a list"}
              onClick={() => setView(id)}>
              <Icon size={15} /> {name}
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
  // On a wide screen the search, Filters and Saved searches sit in the top bar beside the page's name (hub/headSlot), not in a band of their own.
  const headSlot = useHeadSlot();
  const wideHead = useWideHead();
  // Filters, the search box and Saved searches need about 680px on one line: with less room in the bar (an open assistant panel takes
  // about 500px of it) they stay on the page, as on a narrower screen, instead of wrapping the bar onto three rows.
  const fitsBar = useHeadSlotFits(680);
  const portalTo = (node) => (headSlot && wideHead && fitsBar ? (shown ? createPortal(node, headSlot) : null) : node); // the page stays mounted when another view is open: then its tools must not stay in the bar
  const more = [
    onImport ? { id: "import", label: "Import a spreadsheet", icon: Upload, title: "Import a spreadsheet of customer records", onClick: onImport } : null,
    { id: "reset", label: "Clear and start again", icon: RotateCcw, title: "Clear every filter, the drawn area and the results", onClick: resetSearch },
  ];

  // The page keeps its search (every state and timer above) while another view is open, but draws nothing: the results table, the map and the
  // drawers are not in the page then, so a hidden Find Leads no longer adds over a thousand elements to every other screen.
  if (!shown) return null;

  return (
    <div ref={rootRef} className="pane-root fl-root" data-docked={docked} data-active={pane} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {call.dialog}
      {pick ? <PickOptions key={`${pick.company.id}:${pick.kind}`} kind={pick.kind} company={pick.company.name} options={pick.options} enrich={fromEnrich(pick.options)} anchorKey={pick.anchor || `${pick.company.id}:${pick.kind}`} onClose={() => setPick(null)}
        onRetry={async (hint) => {
          const { company: co, kind } = pick;
          const key = `${co.id}:${kind}`;
          const r = SOCIAL.includes(kind) ? await api.findSocial(co.id, kind, hint) : await api.findCompanyWebsite(co.id, kind, hint);
          applyCompany(co.id, r.company);
          if (r.charged) announceCreditsChanged();
          const matches = !r.found && (r.options || []).length ? r.options : [];
          setWaiting((w) => ({ ...w, [key]: matches.length ? matches : null }));
          setLookups((m) => { const n = { ...m }; if (r.found) delete n[key]; else n[key] = matches.length ? "options" : "none"; return n; });
          if (r.found) store.toast(`Found the ${kind} for ${co.name}.`);
          return { done: Boolean(r.found), options: matches };
        }}
        onPick={async (o) => { const r = await saveContactPick(pick.company.id, pick.kind, o); applyCompany(pick.company.id, r.company);
          setLookups((m) => { const n = { ...m }; delete n[`${pick.company.id}:${pick.kind}`]; return n; }); if (r.charged) announceCreditsChanged(); store.toast(r.charged ? "Saved. Credits used for this find. It will show for this company from now on." : "Saved. It will show for this company from now on."); }}
        onReject={fromEnrich(pick.options) ? async () => {
          const r = await noneAreRight(pick.kind, pick.options);
          applyCompany(pick.company.id, r.company);
          store.toast("Noted. None of those was saved.");
        } : SOCIAL.includes(pick.kind) ? async (values) => {
          let r = null;
          for (const v of values) r = await api.chooseContact(pick.company.id, { kind: pick.kind, value: v, action: "reject" });
          if (r?.company) applyCompany(pick.company.id, r.company);
          setWaiting((w) => ({ ...w, [`${pick.company.id}:${pick.kind}`]: null }));
          setLookups((m) => ({ ...m, [`${pick.company.id}:${pick.kind}`]: "none" }));
          store.toast("Noted. Those pages won't be offered again for this company.");
        } : undefined}
        onPaste={SOCIAL.includes(pick.kind) ? async (url) => {
          const r = await api.chooseContact(pick.company.id, { kind: pick.kind, value: url, action: "paste" });
          applyCompany(pick.company.id, r.company);
          setLookups((m) => { const n = { ...m }; delete n[`${pick.company.id}:${pick.kind}`]; return n; });
          store.toast("Saved. It will show for this company from now on.");
        } : undefined} /> : null}
      <PaneSwitch value={pane} onChange={setPane}
        panes={[{ id: "chat", label: "Search" }, { id: "results", label: "Results", badge: searched && total ? total.toLocaleString() : "" }]} />
      <style>{CHAT_CSS}</style>
      <>
      {portalTo(
      <div className="fl-toolbar" style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="ui-btn ui-btn--secondary hide-mobile" style={{ height: 40 }} aria-expanded={filtersShown} title="Filter by trade, place, size and more" onClick={toggleFilters}>
          <SlidersHorizontal size={15} /> Filters{filterCount ? <span className="fl-count">{filterCount}</span> : null}
        </button>
        <form onSubmit={(e) => { setExcluded([]); if (isLinkedInAddress(form.name)) { e.preventDefault(); openLinkedIn(form.name); return; } if (tab === "people") searchPeople(e); else search(e); }} style={{ flex: "999 1 320px", minWidth: 0, display: "flex" }}>
          <SearchField label="Company or trade" title="Search by company name or trade" value={form.name} onChange={(v) => setField("name", v)} placeholder="Company name, trade or a LinkedIn address" />
        </form>
        {tab === "companies" ? <SavedSearches filters={formToFilters(form)} hasFilters={Object.keys(formToFilters(form)).some((k) => ["keyword", "sector", "sic_codes", "industry_types", "towns", "postcode_prefixes", "name_contains", "near", "signals"].includes(k))} onApply={applySaved} icpFilters={icp.isSet ? icp.filters : null} /> : null}
        {showResults || firstLoad ? null : lookFor}
      </div>)}
      {activeChips.length ? (
        <div className="fl-chips hide-mobile" aria-label="Filters in use">
          {activeChips.map((c) => (
            <span key={c.key} className="fl-chip">
              <button type="button" title="Edit this condition" aria-label={`Edit ${c.text}`} onClick={() => { setFiltersShown(true); setGroups({ [c.key.split(":")[0]]: true }); }}
                style={{ all: "unset", cursor: "pointer", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.text}</button>
              <button type="button" aria-label={`Remove filter: ${c.text}`} title={`Remove ${c.text}`} disabled={busy} onClick={() => dropChip(c)}><X size={12} /></button>
            </span>
          ))}
          <button type="button" className="fl-chips-edit" onClick={() => setFiltersShown(true)}>Edit filters</button>
          <button type="button" className="fl-chips-edit" onClick={resetSearch}>Clear all</button>
        </div>
      ) : null}
      <div className="pane-root fl-body" data-active={pane} style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "flex-start" }}>
      <div className="fl-scrim" data-open={filtersShown} aria-hidden="true" onClick={() => setFiltersShown(false)} />
      {(
      <FilterPanel open={filtersShown} docked={docked} onClose={() => setFiltersShown(false)} onNewestFirst={() => setSort((v) => (v === "name" ? v : "newest"))} isAdmin={isAdmin} onSeeRules={() => setRulesShown((v) => !v)} activeIn={activeIn} busy={busy} check={check} chipsFor={chipsFor} clearGroup={clearGroup} field={field} fillFromWords={fillFromWords} wordsAsk={wordsAsk} setWordsAsk={setWordsAsk} filterCount={filterCount} form={form} groups={groups} label={label} lookRadius={lookRadius} resetSearch={resetSearch} search={search} searchPeople={searchPeople} setExcluded={setExcluded} setField={setField} setForm={setForm} setGroup={setGroup} setSicLabels={setSicLabels} setWords={setWords} sicLabels={sicLabels} tab={tab} toggleSize={toggleSize} words={words} wordsBusy={wordsBusy} />
      )}
      {filtersShown && rulesShown ? <ExclusionSidePanel onClose={() => setRulesShown(false)} /> : null}
      <div data-pane="results" className="fl-main" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {firstLoad ? (
        <div className="ui-card fl-card" style={{ overflow: "hidden", position: "relative" }}>
          <TopBar />
          <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 14px", borderBottom: `1px solid ${C.border}` }}>
            {lookFor}
            <Spinner size={16} />
            <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink, marginRight: "auto" }}>{tab === "people" ? "Finding the people at matching companies" : searched ? "Searching" : "Opening the register"}{appliedWords(form) ? <span style={{ fontWeight: 400, color: C.slate }}> · {appliedWords(form)}</span> : null}</div>
            {searched ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Stop this search" onClick={cancelSearch}><X size={13} /> Cancel</button> : null}
          </div>
          <TableSkeleton rows={12} cols={tab === "people" ? 6 : 7} label={tab === "people" ? "Finding the people at matching companies" : "Searching the company register"} />
        </div>
      ) : null}
      <NotUsed parts={busy ? [] : notUsed} />
      {!busy && contactGap && !companies.length ? (
        <div role="status" style={{ ...muted, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {contactGap.text}
          {contactGap.offer ? (
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => {
              const off = new Set(contactGap.remove || []);
              const keep = { ...(form.keep || {}) };
              if (off.has("has_email_or_phone")) delete keep.has_email_or_phone; // "email or phone" lives in form.keep: it has no box of its own
              const next = { ...form, keep, ...(off.has("has_email") ? { hasEmail: false } : {}), ...(off.has("has_phone") ? { hasPhone: false } : {}) };
              setForm(next); setContactGap(null); search(null, next, 0, null, undefined, undefined, true);
            }}>{contactGap.offer}</button>
          ) : null}
        </div>
      ) : null}
      {!busy && noFigure > 0 && !form.includeNoEmployees ? (
        <div role="status" style={{ ...muted, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {!noFigureInfo.known ? "Some companies have no employee figure, so they are left out."
            : `${noFigure.toLocaleString()}${noFigureInfo.more || noFigureInfo.counting ? "+" : ""} ${noFigure === 1 && !noFigureInfo.more ? "company has" : "companies have"} no employee figure, so ${noFigure === 1 && !noFigureInfo.more ? "it is" : "they are"} left out.`} Include them?
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => {
            const next = { ...form, includeNoEmployees: true };
            noFigureRun.current += 1; setForm(next); setNoFigure(0); search(null, next, 0, null, undefined, undefined, true);
          }}>Include them</button>
          {noFigureInfo.counting ? <span style={{ fontSize: 12 }}>Counting the rest…</span> : null}
          {noFigureInfo.lookup ? <span style={{ flexBasis: "100%", fontSize: 12 }}>{staffLookupLine(noFigureInfo.lookup)}</span> : null}
          {noFigureInfo.coverage ? <span style={{ flexBasis: "100%", fontSize: 12 }}>{noFigureInfo.coverage}</span> : null}
        </div>
      ) : null}
      {!busy && Object.keys(didYouMean).length ? (
        <div role="status" style={{ ...muted, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          Did you mean {Object.values(didYouMean).join(", ")}?
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => {
            const next = { ...form, town: splitList(form.town).map((t) => didYouMean[t] || t).join(", ") };
            setForm(next); setDidYouMean({}); search(null, next, 0, null, undefined, undefined, true);
          }}>Use {Object.values(didYouMean).join(", ")}</button>
        </div>
      ) : null}
      {access && access.limited && access.districts.length ? <div style={{ ...muted, fontSize: 12.5 }}>{limitedLine(access.districts)}</div> : null}
      <AccessNotice message={accessNotice} />
      {slowNote && !busy ? <Banner tone="warn" icon={AlertTriangle} role="status">{slowNote}.</Banner> : null}
      {error ? (
        <div role="alert" style={{ ...muted, color: C.red, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          {error}
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={() => (tab === "people" ? searchPeople(null, form, 0) : search(null, form, 0, null))}><RefreshCw size={13} /> Try again</button>
        </div>
      ) : null}
      {!busy && !error && !searched && view !== "map" ? (
        <div className="ui-card phone-only" style={{ padding: 20, flexDirection: "column", alignItems: "flex-start", gap: 12 }}>
          <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink }}>No search yet</div>
          <div style={{ ...muted, fontSize: 14 }}>Ask the AI Assistant who you're after, or set the filters. The companies you find show here.</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="ui-btn ui-btn--primary" style={{ minHeight: 44 }} onClick={() => onAskAssistant?.()}><Sparkles size={15} /> Ask AI</button>
            <button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: 44 }} onClick={() => { setPane("chat"); setFiltersShown(true); }}>Set filters</button>
          </div>
        </div>
      ) : null}

      {showResults ? (
        <ResultsCard controls={lookFor} more={more} results={{ companies, rows: shownCompanies, total, capped, counting, searched, failed: Boolean(error), tab, sort, icp, icpSet, page, pageSize, pageRef, ranked, tiers, savedTotal, people, morePeople, showMorePeople: (id) => setOpenedCos((s) => new Set([...s, id])), peopleTotal, peopleMore, peopleOf, understood, setUnderstood, broadenedNote, asked, draft, setDraft, busy, form, setForm, custom, setCustom, isSaved, statusOf, dropTerm, missingDetail }} searching={{ search, searchPeople, goPage, changePageSize, changeSort, pickSaved, pickNotes, fillIds, fillPeople, showFilled, filling, paused, pausedRef, setPaused }} mapArea={{ mapFilter, changeMapFilter, mapNarrowed, area, areaNote, areaPending, areaStep, setAreaStep, clearArea, countArea, countHold, drawArea, inArea, pickAmount, pinCount, points, stopArea, mapRef, mapActions, removeCompany, view, setView, mapMore }} selection={{ sel, selecting, pickedRows, selectAllMatching, selectReach, selectedWord, bulkSave, startCampaign, makingList, peopleSel, pickedPeople, pickedPeopleCompanies, bulkSavePeople, removePeople, savePerson, isPersonSaved, findPersonEmail, personEmails, setOpenPerson }} contacts={{ store, openTps, tpsNumbers, setTpsNumbers, rowStates, newOn, reveal, revealMany, revealRow, findSite, chooseHere, lookups, getContacts, contactCheck, checking, setChecking, lastRun, setLastRun, preparing, call, callAll, saveOne, openCo, setOpenCo }} onSetIcp={onSetIcp} />
      ) : null}
      {showResults && searched && !busy && !error && !inArea && tab === "companies" ? <GoogleGroup filters={applied} /> : null}
      </div>
      </div>
      <CompanyDrawer openCo={openCo} store={store} onClose={() => { setOpenCo(null); setOpenPerson(null); }} onReveal={reveal}
        person={openCo && openPerson && openPerson.company.id === openCo.id ? openPerson : null}
        personTitle={openPerson ? personName(openPerson) : ""}
        personSub={openPerson ? `${openPerson.role || "Officer"}${openPerson.appointed_on ? ` \u00b7 on the register since ${openPerson.appointed_on}` : ""}` : ""}
        personPanel={openCo && openPerson && openPerson.company.id === openCo.id ? <PersonPanel person={openPerson} name={personName(openPerson)} found={personEmails[personKey(openPerson)] || (openPerson.work_email ? { email: openPerson.work_email, status: openPerson.work_email_status || "" } : null)}
          onFindEmail={() => findPersonEmail(openPerson)} onEnrich={() => getContacts([openCo])} onTps={() => openTps([openCo])} saved={isPersonSaved(openPerson)} onSave={() => savePerson(openPerson)} preparing={preparing} /> : null}
        saved={openCo ? store.accounts.find((a) => a.business_record_id && a.business_record_id === openCo.id) || null : null}
        onOpenPage={openCo && onOpenCompany ? () => { const id = openCo.id; setOpenCo(null); onOpenCompany(id); } : null}
        contacts={openCo ? <ContactsPanel key={openCo.id} company={openCo} /> : null}
        onSave={openCo && !(isSaved(openCo) || openCo.saved) ? () => saveOne(openCo) : null}
        saveAction={openCo && openPerson && openPerson.company.id === openCo.id ? (isPersonSaved(openPerson) ? <span style={{ ...text, fontSize: 13, color: C.green, display: "inline-flex", alignItems: "center", gap: 4 }}><Check size={14} /> Saved</span>
          : <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Save this person as a contact, with their company's details" onClick={() => savePerson(openPerson)}><Plus size={14} /> Save contact</button>)
          : openCo ? (isSaved(openCo) || openCo.saved ? <span style={{ ...text, fontSize: 13, color: C.green, display: "inline-flex", alignItems: "center", gap: 4 }}><Check size={14} /> Saved</span>
          : <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Save this company to your Unsorted list" onClick={() => saveOne(openCo)}><Plus size={14} /> Save</button>) : null}
        corner={openCo ? (
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={isFavourite(openCo) ? "In your Favourites list" : "Save to your Favourites list"} aria-pressed={isFavourite(openCo)} disabled={isFavourite(openCo)}
              style={{ ...(isFavourite(openCo) ? { color: C.warningBright, opacity: 1 } : {}) }} onClick={() => store.save([asAccount(openCo)], FAVOURITES)}><Star size={16} fill={isFavourite(openCo) ? "currentColor" : "none"} /></button>
        ) : null}
        actions={openCo ? (
          <>
            {canCall && openCo.phone ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title={savedRow(openCo) ? "Have your AI caller phone them. You confirm before it dials" : "Choose a list to save it in, then have your AI caller phone them. You confirm before it dials"} onClick={() => callOne(openCo)}><Phone size={14} /> {savedRow(openCo) ? "Call" : "Save & call"}</button> : null}
            {savedRow(openCo)?.email || openCo.email ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Write an email to this company" onClick={() => writeEmail(savedRow(openCo)?.email || openCo.email)}><Mail size={14} /> Email</button> : null}
            {onOpenCompany ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="The full page: why now, people and contact details" onClick={() => { const id = openCo.id; setOpenCo(null); onOpenCompany(id); }}>Full summary</button> : null}
            {Object.keys(moreLikeThis(openCo)).length ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Search for companies with the same main activity, size and area. You can change it before it runs." onClick={() => { const f = moreLikeThis(openCo); setOpenCo(null); setOpenPerson(null); applySaved(f); }}><Search size={14} /> More like this</button> : null}
          </>
        ) : null} />


      </>
    </div>
  );
}

const MAP_ALL_LIMIT = 1000; // the most matches "Map all" reads
export function FindLeadsView({ access, store, listsStore, onGo, incoming, onFilters, onAskAssistant, importAsk, onOpenCompany, onCampaign, isAdmin = false, shown = true }) {
  const [sub, setSub] = useState("search");
  useEffect(() => { if (importAsk) setSub("import"); }, [importAsk]);
  return (
    <div className="fl-view" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {sub === "import" ? (
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ alignSelf: "flex-start" }} onClick={() => setSub("search")}>
          <ArrowLeft size={14} /> Back to Find Leads
        </button>
      ) : null}
      <div style={sub === "search" ? { display: "contents" } : { display: "none" }}><FindLeadsSearch shown={shown && sub === "search"} access={access} isAdmin={isAdmin} store={store} listsStore={listsStore} incoming={incoming} onFilters={onFilters} onAskAssistant={onAskAssistant} onOpenCompany={onOpenCompany} onCampaign={onCampaign} onSetIcp={onGo ? () => onGo("business") : undefined} onImport={() => setSub("import")} /></div>
      {sub === "import" && <ImportView store={store} onGo={onGo} onAskAi={() => setSub("search")} />}
    </div>
  );
}
