import { detailMissing } from "../searchGuard";
import { useEffect, useRef, useState } from "react";
import { SOCIAL } from "../PickOptions";
import { api } from "../../../api/apiClient";
import { domainOf, emailFor, phoneFor } from "../accounts/accountsLogic";
import { useCompanyCheck, useLocked } from "../CheckCompanies";
import { useCallDialog } from "../CallFlow";
import { useConnection } from "../../../hooks/useConnections";
import { announceCreditsChanged } from "../CreditsChip";
import { announceCompanyChanged, mergeChanged, onCompanyChanged } from "../../../api/companySync";
import { asAccount } from "./findLogic";
import { numbersToCheck } from "../phoneNumbers";

// Find Leads contact actions: free reveals, one-click web look-ups for a missing website or phone, calling, and Enrich contact for many companies. Moved out of FindLeadsSearch unchanged; it takes what it uses and returns what the screen uses.
export function useContactActions({ companies = [], setCompanies, setOpenCo, setPeople = () => {}, store, tab, view }) {
  const saveOne = (c) => store.save([asAccount(c)]);
  // One click on an empty website or phone: look on the web (and, if that finds no website, the deeper search), fill the row.
  const [lookups, setLookups] = useState({}); // `${company id}:${website|phone}` -> "busy" | "none": each button has its own lookup
  const [peopleOf, setPeopleOf] = useState(null); // how many companies match, of which peopleTotal have people on file
  const [pick, setPick] = useState(null); // {company, kind, options}: a lookup that was not sure, waiting for the person to choose
  useEffect(() => { setPick(null); setMarked({}); }, [tab, view]); // a pop-up for a company never follows the person to another view
  const [waiting, setWaiting] = useState({}); // `${company id}:${kind}` -> the matches the person has not chosen from yet
  // Anything that changed a company anywhere (its page, the drawer, a lookup, a check run) shows on the rows and the open drawer here too.
  useEffect(() => onCompanyChanged((d) => {
    setCompanies((rows) => rows.map((x) => mergeChanged(x, d)));
    setPeople((rows) => rows.map((p) => (p.company && (d.ids || []).includes(p.company.id) ? { ...p, company: mergeChanged(p.company, d) } : p)));
    setOpenCo((o) => (o ? mergeChanged(o, d) : o));
  }), []); // eslint-disable-line react-hooks/exhaustive-deps
  const applyCompany = (id, company) => {
    if (!company) return;
    setCompanies((rows) => rows.map((x) => (x.id === id ? { ...x, ...company, saved: x.saved } : x)));
    setPeople((rows) => rows.map((p) => (p.company.id === id ? { ...p, company: { ...p.company, ...company, saved: p.company.saved } } : p)));
    setOpenCo((o) => (o && o.id === id ? { ...o, ...company, saved: o.saved } : o));
  };
  // Opens one contact our registry holds. Free, once; it stays visible after that. It never searches for anything.
  const reveal = async (c, kind) => {
    const key = `${c.id}:${kind}`;
    if (lookups[key] === "busy") return;
    setLookups((m) => ({ ...m, [key]: "busy" }));
    try { const r = await api.revealContact(c.id, kind); applyCompany(c.id, r.company); store.toast(`${kind[0].toUpperCase()}${kind.slice(1)} opened for ${c.name}.`); } catch (err) { store.toast(err.message || "Couldn't open that."); }
    setLookups((m) => { const n = { ...m }; delete n[key]; return n; });
  };
  // Opens everything our registry holds for these companies. Free: no credits are used.
  const revealMany = async (rows) => {
    const ids = rows.filter((c) => Object.keys(c.closed || {}).length).map((c) => c.id);
    if (!ids.length) return;
    try {
      const r = await api.revealMany(ids);
      (r.companies || []).forEach((co) => applyCompany(co.id, co));
      store.toast(`Opened ${(r.companies || []).length.toLocaleString()} ${(r.companies || []).length === 1 ? "company" : "companies"}. Free.`);
    } catch (err) { store.toast(err.message || "Couldn't open them."); }
  };
  const revealRow = (c) => revealMany([c]);
  const findSite = async (c, kind = "website") => {
    const key = `${c.id}:${kind}`;
    if (lookups[key] === "busy") return;
    if (lookups[key] === "options" && waiting[key]) { setPick({ company: c, kind, options: waiting[key] }); return; }
    setLookups((m) => ({ ...m, [key]: "busy" }));
    try {
      const r = SOCIAL.includes(kind) ? await api.findSocial(c.id, kind) : await api.findCompanyWebsite(c.id, kind);
      if (r.charged) announceCreditsChanged();
      if (r.company) {
        setCompanies((rows) => rows.map((x) => (x.id === c.id ? { ...x, ...r.company, saved: x.saved } : x)));
        setPeople((rows) => rows.map((p) => (p.company.id === c.id ? { ...p, company: { ...p.company, ...r.company, saved: p.company.saved } } : p)));
      }
      setOpenCo((o) => (o && o.id === c.id && r.company ? { ...o, ...r.company, saved: o.saved } : o));
      const matches = !r.found && (r.options || []).length ? r.options : null;
      setLookups((m) => { const n = { ...m }; if (r.found) delete n[key]; else n[key] = matches ? "options" : "none"; return n; });
      const listed = !r.found && r.listing && r.listing.url; // no site of its own, but the company's exact directory page: shown in the cell, no box
      if (!r.found && !listed) setPick({ company: c, kind, options: matches || [] }); // a miss opens the box too, so the person can add details and search again
      if (matches) setWaiting((w) => ({ ...w, [key]: matches }));
      if (r.found || !matches || listed) store.toast(r.found ? `Found the ${kind} for ${c.name}${r.source === "deep" ? " with the deep web search" : r.source === "web" ? " with the web search" : ""}${r.charged ? ". Credits used for this find" : ""}.` : r.note || "Nothing found.");
    } catch (err) {
      setLookups((m) => { const n = { ...m }; delete n[key]; return n; });
      store.toast(err.message || "The lookup didn't finish. Nothing was charged.");
    }
  };
  const call = useCallDialog(store.toast);
  const { available: canCall } = useConnection("call_leads");
  // The saved copy of a search result, saving it first when it isn't saved yet. Calling needs a saved company
  // so the call, its result and any meeting stay with it.
  const savedCopy = async (c) => {
    const have = store.accounts.find((a) => (a.business_record_id && a.business_record_id === c.id) || (domainOf(c.website) && a.domain === domainOf(c.website)) || a.name.toLowerCase() === String(c.name || "").toLowerCase());
    if (have) return have;
    const r = await store.save([asAccount(c)], "Unsorted", { quiet: true });
    return r?.accounts?.[0] || null;
  };
  const callOne = async (c) => {
    const row = await savedCopy(c);
    if (!row) return;
    call.open({ kind: "one", id: row.id, name: row.name });
  };
  // Enrich contact for many ticked companies at once: the ones not saved yet are saved to Unsorted, then the same cost box as in
  // Lists opens, showing the most it can cost and what comes back. Nothing is charged until the person confirms there.
  const contactCheck = useCompanyCheck({ onToast: store.toast, reload: store.reload });
  const enrichPairs = useRef({}); // see getContacts
  const locked = useLocked();
  const [marked, setMarked] = useState({}); // saved company id -> the row on screen, for every row sent to Enrich in this search
  // What each enriched row is doing, so it can be coloured and stay where it is: "enriching" while the check runs, then "problem" for a company
  // that has ended (dissolved) or "done" once it has been checked.
  const rowStates = {};
  const newOn = {}; // row on screen -> the details Enrich filled in from blank ("website", "phone", "email"), shown with a NEW tag
  const runningNow = contactCheck.job?.status === "running";
  for (const [savedId, rowId] of Object.entries(marked)) {
    const a = store.accounts.find((x) => x.id === savedId);
    rowStates[rowId] = a?.verification?.verdict === "problem" ? "problem" : locked.has(savedId) && runningNow ? "enriching" : "done";
    const filled = (a?.found?.filled || []).map((f) => f.field);
    if (filled.length) newOn[rowId] = filled;
  }
  // When an Enrich run ends and the saved companies are reloaded, the rows on screen take what was found: before this they kept showing their old, empty values.
  // The run ends before the reload comes back, so this runs again on the reload and applies what is new for each company (what it last applied is
  // remembered, so a row is not rewritten twice with the same values).
  const appliedValues = useRef({}); // saved company id -> "phone|email|website" last applied to its row
  useEffect(() => {
    const job = contactCheck.job;
    if (!job) return; // also while it runs: each company shows what was found as soon as the reload brings it
    const pairs = enrichPairs.current || {};
    store.accounts.filter((a) => pairs[a.id]).forEach((a) => {
      const found = { ...(a.phone ? { phone: a.phone } : {}), ...(a.email ? { email: a.email } : {}), ...(a.website ? { website: a.website } : {}) };
      const sig = `${job.job_id}:${found.phone || ""}|${found.email || ""}|${found.website || ""}`;
      if (appliedValues.current[a.id] === sig) return;
      appliedValues.current[a.id] = sig;
      applyCompany(pairs[a.id], found);
      const searched = a.researched_at || a.verification?.checked_at ? { at: a.researched_at || a.verification.checked_at, researched: Boolean(a.researched_at), checked: Boolean(a.verification?.checked_at) } : null;
      announceCompanyChanged([pairs[a.id]], { ...found, ...(searched ? { searched } : {}) }, "check"); // the drawer and the full page for it read again too
    });
  }, [contactCheck.job, store.accounts]); // eslint-disable-line react-hooks/exhaustive-deps
  const heldValue = (a, k) => a[k] || (k === "phone" ? phoneFor(a)?.text : k === "email" ? emailFor(a)?.text : "") || "";
  const enrichedAccounts = store.accounts.filter((a) => (a.researched_at || a.verification?.checked_at) && ["phone", "email", "website"].some((k) => heldValue(a, k)));
  useEffect(() => {
    if (!enrichedAccounts.length) return;
    const byRecord = new Map(enrichedAccounts.filter((a) => a.business_record_id).map((a) => [a.business_record_id, a]));
    const byDomain = new Map(enrichedAccounts.filter((a) => a.domain).map((a) => [a.domain, a]));
    const byName = new Map(enrichedAccounts.map((a) => [String(a.name || "").toLowerCase(), a]));
    setCompanies((rows) => {
      let changed = false;
      const next = rows.map((c) => {
        const a = byRecord.get(c.id) || (domainOf(c.website) && byDomain.get(domainOf(c.website))) || byName.get(String(c.name || "").toLowerCase());
        if (!a) return c;
        const fill = {};
        ["phone", "email", "website"].forEach((k) => { const v = heldValue(a, k); if (!c[k] && v) fill[k] = v; });
        if (!Object.keys(fill).length) return c;
        changed = true;
        return { ...c, ...fill };
      });
      return changed ? next : rows;
    });
  }, [store.accounts, companies]); // eslint-disable-line react-hooks/exhaustive-deps
  const autoOpened = useRef(new Set());
  // A company that has been enriched has nothing "Held" any more: what the register holds for it is opened too (free), so the whole contact is visible.
  useEffect(() => {
    if (!enrichedAccounts.length) return;
    const recordIds = new Set(enrichedAccounts.map((a) => a.business_record_id).filter(Boolean));
    const names = new Set(enrichedAccounts.map((a) => String(a.name || "").toLowerCase()));
    const ids = companies
      .filter((c) => Object.keys(c.closed || {}).length && !autoOpened.current.has(c.id) && (recordIds.has(c.id) || names.has(String(c.name || "").toLowerCase())))
      .map((c) => c.id);
    if (!ids.length) return;
    ids.forEach((id) => autoOpened.current.add(id));
    api.revealMany(ids).then((r) => (r.companies || []).forEach((co) => applyCompany(co.id, co))).catch(() => ids.forEach((id) => autoOpened.current.delete(id)));
  }, [store.accounts, companies]); // eslint-disable-line react-hooks/exhaustive-deps
  const [checking, setChecking] = useState(null);
  const [lastRun, setLastRun] = useState(null); // { ids } of the last Enrich run, so more data sources can be added to it
  const [preparing, setPreparing] = useState(false);
  // A detail the register holds but we haven't shown yet (c.closed) is not missing: Reveal shows it, free. Enrich contact is only for what we have nowhere.
  const missingDetail = detailMissing;
  const getContacts = async (list) => {
    const savedOf = (c, pool) => pool.find((a) => (a.business_record_id && a.business_record_id === c.id) || (domainOf(c.website) && a.domain === domainOf(c.website)) || a.name.toLowerCase() === String(c.name || "").toLowerCase());
    setPreparing(true);
    try {
      const missing = list.filter((c) => !savedOf(c, store.accounts));
      let fresh = [];
      if (missing.length) {
        const r = await store.save(missing.map(asAccount), "Unsorted", { quiet: true });
        if (!r) return;
        fresh = r.accounts || [];
      }
      const pool = [...fresh, ...store.accounts];
      const ids = [...new Set(list.map((c) => savedOf(c, pool)).filter(Boolean).map((a) => a.id))];
      const pairs = {}; // saved company id -> the row on screen it came from, so the row can take the new values when the run ends
      list.forEach((c) => { const a = savedOf(c, pool); if (a) pairs[a.id] = c.id; });
      enrichPairs.current = pairs;
      setMarked(pairs);
      if (ids.length) setChecking({ ids });
      else store.toast("Couldn't get these companies ready. Try again.");
    } finally {
      setPreparing(false);
    }
  };
  // Check TPS/CTPS for the ticked companies: the ones not saved yet are saved to Unsorted first, so each result stays with its company.
  const [tpsNumbers, setTpsNumbers] = useState(null);
  const openTps = async (list) => {
    if (!list.some((c) => c.phone)) { store.toast("None of the ticked companies has a phone number yet. Use Enrich contact first."); return; }
    const savedOf = (c, pool) => pool.find((a) => (a.business_record_id && a.business_record_id === c.id) || (domainOf(c.website) && a.domain === domainOf(c.website)) || a.name.toLowerCase() === String(c.name || "").toLowerCase());
    setPreparing(true);
    try {
      const missing = list.filter((c) => c.phone && !savedOf(c, store.accounts));
      let fresh = [];
      if (missing.length) {
        const r = await store.save(missing.map(asAccount), "Unsorted", { quiet: true });
        if (!r) return;
        fresh = r.accounts || [];
      }
      const pool = [...fresh, ...store.accounts];
      const numbers = numbersToCheck(list.map((c) => savedOf(c, pool)).filter(Boolean));
      if (numbers.length) setTpsNumbers(numbers);
      else store.toast("Couldn't get these numbers ready. Try again.");
    } finally {
      setPreparing(false);
    }
  };
  const callAll = async (list) => {
    const withPhone = list.filter((c) => c.phone);
    if (!withPhone.length) { store.toast("None of these companies has a phone number yet."); return; }
    // The ones not saved yet are saved in one go; the call box then shows how many will be called and what it costs.
    const savedOf = (c, pool) => pool.find((a) => (a.business_record_id && a.business_record_id === c.id) || (domainOf(c.website) && a.domain === domainOf(c.website)) || a.name.toLowerCase() === String(c.name || "").toLowerCase());
    const missing = withPhone.filter((c) => !savedOf(c, store.accounts));
    let fresh = [];
    if (missing.length) {
      const r = await store.save(missing.map(asAccount), "Unsorted", { quiet: true });
      if (!r) return;
      fresh = r.accounts || [];
    }
    const pool = [...fresh, ...store.accounts];
    const rows = withPhone.map((c) => savedOf(c, pool)).filter(Boolean);
    if (rows.length) call.open({ kind: "selected", ids: [...new Set(rows.map((r) => r.id))], name: `${rows.length.toLocaleString()} ${rows.length === 1 ? "company" : "companies"} from your search` });
    else store.toast("Couldn't save these companies for calling. Try again.");
  };
  return { rowStates, newOn, applyCompany, call, callAll, callOne, canCall, checking, lastRun, setLastRun, contactCheck, findSite, getContacts, openTps, tpsNumbers, setTpsNumbers, lookups, missingDetail, peopleOf, pick, preparing, reveal, revealMany, revealRow, saveOne, setChecking, setLookups, setPeopleOf, setPick, setWaiting };
}
