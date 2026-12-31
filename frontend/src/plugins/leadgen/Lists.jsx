import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { lastList, takePendingList } from "./openList";
import { GridTools } from "../../components/GridTools";
import { CardsSkeleton } from "../../app/Loader";
import { Archive, ArrowLeft, Check, CheckCheck, ClipboardCheck, Download, FolderOpen, Headphones, ListChecks, Megaphone, MoreHorizontal, Pencil, PhoneCall, Plus, ShieldCheck, Trash2, UserPlus, X } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { AccountsView, contactFor, emailFor, openFixes, phoneFor } from "./AccountsViews";
import { SavedPeople } from "./SavedPeople";
import { ExportDialog } from "./ExportDialog";
import { EnrichmentSourcesModal } from "./EnrichmentSourcesModal";
import { LeadSourcesCard } from "./LeadSources";
import { useIcp } from "./FitParts";
import { listStats, nextInList, nextStepOf } from "./listLogic";
import { useConnection } from "../../hooks/useConnections";
import { buildCallList, LISTS_CHANGED, setOpenList, stageCallList } from "../../utils/leadToVoice";
import { navigateHash } from "../../utils/route";
import { useCallDialog } from "./CallFlow";
import { CheckDialog, CheckRun, LOCK_TIP, useCompanyCheck, useLocked } from "./CheckCompanies";
import { askConfirm, askText } from "./Dialogs";
import { offerLists } from "./listOffer";
import { ActionMenu } from "./ActionMenu";
import { AdminBar, CSS as LISTS_CSS, GiveListDialog, PersonSelect, SortHead, SortMenu } from "./ListsAdmin";
import { BulkBar, MergeDialog } from "./ListsBulk";
import { bulkSummary, listsWord, mergedName, splitLocked } from "./listsBulkLogic";
import { filterLists, groupByPerson, peopleOf, personLine, sortLists } from "./listsAdminLogic";
import { ConsentDeclaration } from "./ConsentDeclaration";
import { Pager } from "./FindLeadsParts";

const LIST_PAGE_SIZES = [10, 25, 50, 100];

// Lists: a named group of saved companies. Build one in Saved Accounts, enrich it here, then run a
// campaign on it. A list only remembers which companies are in it; the companies stay in Saved Accounts.

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

// The action buttons sit at the right end of the row with the tabs (LeadGenerationPlugin). That row holds an empty slot and the
// buttons are drawn into it; without one they stay in a row of their own.
export const ACTIONS_SLOT = "saved-actions-slot";
function ActionsRow({ children }) {
  const [slot, setSlot] = useState(null);
  useEffect(() => { const el = document.getElementById(ACTIONS_SLOT); if (el !== slot) setSlot(el); }); // every render: the row moves between the page and the top bar
  if (slot) return createPortal(children, slot);
  return <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }}>{children}</div>;
}

// "Today", "Yesterday" or the date: enough to tell which list was worked on lately.
function whenShort(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "–";
  const days = Math.floor((Date.now() - d.getTime()) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: days > 300 ? "numeric" : undefined });
}

export function useLeadLists(onToast) {
  const [lists, setLists] = useState([]);
  const [accessNotice, setAccessNotice] = useState("");
  const [viewer, setViewer] = useState(null); // who is looking: { id, name, username, admin }
  const [loading, setLoading] = useState(true);
  const reload = useCallback(async () => {
    try {
      const r = await api.listLeadLists();
      setLists(r.lists || []);
      setAccessNotice(r.access_notice || "");
      setViewer(r.viewer || null);
    } catch (e) {
      onToast?.(e.message || "Couldn't load your lists.");
    } finally {
      setLoading(false);
    }
  }, [onToast]);
  useEffect(() => { reload(); }, [reload]);
  useEffect(() => {
    window.addEventListener(LISTS_CHANGED, reload);
    return () => window.removeEventListener(LISTS_CHANGED, reload);
  }, [reload]);
  return { lists, accessNotice, viewer, loading, reload };
}

// The companies in a list, and how many of them have an email we could send to.
export function listReach(list, accounts) {
  const byId = new Map(accounts.map((a) => [a.id, a]));
  const members = list.ids.map((i) => byId.get(i)).filter(Boolean);
  return { members, withEmail: members.filter((a) => emailFor(a)?.text) };
}

// A list's name, editable in place: the pencil (or a click on the name) turns it into a box.
function ListName({ list, editing, onEdit, onSave, onStop, size = 15, pencil = true }) {
  const [draft, setDraft] = useState(list.name);
  useEffect(() => { if (editing) setDraft(list.name); }, [editing, list.name]);
  if (!editing) {
    return (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 }}>
        <span style={{ ...text, fontSize: size, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{list.name}</span>
        {pencil && list.id !== "all" ? (
          <span role="button" tabIndex={0} aria-label={`Rename ${list.name}`} title="Rename this list"
            onClick={(e) => { e.stopPropagation(); onEdit(); }} onKeyDown={(e) => { if (e.key === "Enter") { e.stopPropagation(); onEdit(); } }}
            style={{ display: "inline-flex", cursor: "pointer", color: C.slate, padding: 2 }}><Pencil size={14} /></span>
        ) : null}
      </span>
    );
  }
  const save = () => { const n = draft.trim(); if (n && n !== list.name) onSave(n); else onStop(); };
  return (
    <span onClick={(e) => e.stopPropagation()} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <input className="ui-input" autoFocus value={draft} maxLength={80} aria-label="List name" style={{ height: 30, width: 200 }}
        onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") onStop(); }} />
      <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" title="Save the new name" disabled={!draft.trim()} onClick={save}><Check size={14} /> Save</button>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Keep the old name" onClick={onStop}><X size={14} /></button>
    </span>
  );
}

export function ListsView({ store, listsStore, onGo, onOpen, onAdd, onCampaign, canExport = false }) {
  const { lists, loading, reload } = listsStore;
  // "All companies" is every saved company for an admin, and only the companies in their own lists for anyone else.
  const allIds = listsStore.viewer?.admin === false ? [...new Set(lists.flatMap((l) => l.ids || []))] : store.accounts.map((a) => a.id);
  const { available: canCall } = useConnection("call_leads");
  const call = useCallDialog(store.toast);
  const icp = useIcp();
  const [reach, setReach] = useState({}); // per company: has it been called, is it interested (from the connections view)
  useEffect(() => {
    let live = true;
    api.getConnectionLeads().then((r) => { if (live) setReach(r.leads || {}); }).catch(() => {});
    return () => { live = false; };
  }, [store.accounts, lists]);
  // "18 can be called now · 22 can be emailed now": the stored contact status (the same answer My territory shows), counted over the list's companies.
  const contactLine = (ids) => {
    const known = ids.filter((i) => reach[i]?.contact);
    if (!known.length) return "";
    const n = (ch) => known.filter((i) => reach[i].contact[ch].state === "yes").length;
    return ` · ${n("call").toLocaleString()} can be called now · ${n("email").toLocaleString()} can be emailed now`;
  };
  // "Called 29 of 42 · 6 interested", only once calling is part of the plan.
  const progress = (ids) => {
    if (!canCall) return "";
    const called = ids.filter((i) => reach[i] && reach[i].history !== "never").length;
    const interested = ids.filter((i) => ["interested", "meeting", "won"].includes(reach[i]?.stage)).length;
    return called ? ` · called ${called.toLocaleString()} of ${ids.length.toLocaleString()}${interested ? ` · ${interested.toLocaleString()} interested` : ""}` : "";
  };
  const [openId, setOpenId] = useState(takePendingList); // a list id, "all" for every company, or "" for the overview
  const [listShows, setListShows] = useState("companies"); // a list's page shows its companies or its people
  useEffect(() => { setListShows("companies"); }, [openId]);
  const [busy, setBusy] = useState(false);
  const [renaming, setRenaming] = useState(""); // id of the list whose name is being edited
  const [consentFor, setConsentFor] = useState(""); // id of the list whose consent question is open
  const [exportTarget, setExportTarget] = useState(null); // { list_id } of the list being exported (administrators only)
  const [enrichModalOpen, setEnrichModalOpen] = useState(false);
  // Admins only: whose lists, search, order and grouping. Everyone else just sees their own lists as before.
  const viewer = listsStore.viewer;
  const admin = !!viewer?.admin && !!viewer?.id;
  const [person, setPerson] = useState("all"); // "all", "me" or one person's key
  const [find, setFind] = useState("");
  const [sort, setSort] = useState({ key: "edited", dir: "desc" });
  const [grouped, setGrouped] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10); // the table shows ten lists at a time, so the page itself never scrolls
  useEffect(() => { setPage(1); }, [find, person, grouped, sort, pageSize]);
  const [userSorted, setUserSorted] = useState(false); // everyone else keeps the usual order until they click a heading
  const [giving, setGiving] = useState(null); // the list (or lists) an admin is handing to someone
  const open = lists.find((l) => l.id === openId);
  useEffect(() => { lastList.id = openId; }, [openId]); // so Back from a company opened in this list comes back here, not to all lists
  const rename = async (id, name) => {
    setBusy(true);
    try {
      await api.updateLeadList(id, { name });
      await reload();
      store.toast("Renamed.");
      setRenaming("");
    } catch (e) {
      store.toast(e.message || "Couldn't rename it.");
    } finally {
      setBusy(false);
    }
  };

  // "Review in Voice first": the same companies, opened on the Voice call list to look over and change before calling.
  const reviewInVoice = (name, members) => {
    const list = buildCallList(name, members, phoneFor, contactFor, emailFor);
    if (!list.records.length) { store.toast("None of these companies has a phone number yet. Use Enrich contact on them first."); return; }
    if (!stageCallList(list)) { store.toast("Couldn't pass the list to Voice."); return; }
    navigateHash("#/voice/list");
  };

  // While a list is open, tell the app shell so switching to Voice can offer to bring it along.
  useEffect(() => {
    const current = openId === "all" || open;
    if (!current || !canCall) { setOpenList("leadgen", null); return undefined; }
    const name = open ? open.name : "All companies";
    const { members } = open ? listReach(open, store.accounts) : listReach({ ids: allIds }, store.accounts);
    setOpenList("leadgen", { name, count: members.length, build: () => buildCallList(name, members, phoneFor, contactFor, emailFor) });
    return () => setOpenList("leadgen", null);
  }, [openId, open, canCall, store.accounts]);

  const locked = useLocked();
  const [picked, setPicked] = useState(() => new Set()); // ids of the lists ticked in the overview table
  const [merging, setMerging] = useState(false);
  const [checking, setChecking] = useState(null); // { ids } of the companies a check is being set up for
  const [runShown, setRunShown] = useState(0);
  const check = useCompanyCheck({ onToast: store.toast, reload: store.reload });
  if (loading || store.loading) return <CardsSkeleton count={4} label="Loading your lists" />;
  if (openId === "all" || open) {
    const scope = open ? new Set(open.ids) : null;
    const { members, withEmail } = open ? listReach(open, store.accounts) : listReach({ ids: allIds }, store.accounts);
    const fixIds = members.filter((a) => openFixes(a).length).map((a) => a.id);
    const memberIds = members.map((m) => m.id);
    const reachNow = contactLine(memberIds);
    // Asked only for a list that was imported, or that has someone who could be a sole trader; a list of confirmed register companies has nothing to declare.
    const askHowTheyAgreed = members.some((m) => m.source === "import" || (m.email_route || {}).group !== "ready");
    const act = async (fn, done) => {
      setBusy(true);
      try {
        await fn();
        await reload();
        if (done) store.toast(done);
      } catch (e) {
        store.toast(e.message || "That didn't work.");
      } finally {
        setBusy(false);
      }
    };
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div style={{ display: "flex", gap: "10px 16px", alignItems: "flex-end", flexWrap: "wrap" }}>
          <div style={{ flex: "1 1 320px", minWidth: 0, display: "grid", gap: 4, justifyItems: "start" }}>
            <button title="Back to all your lists" type="button" className="ui-link" style={{ display: "inline-flex", alignItems: "center", gap: 4, minHeight: 28, fontSize: 13 }} onClick={() => setOpenId("")}><ArrowLeft size={14} aria-hidden="true" /> All lists</button>
            <div style={{ display: "flex", gap: "8px 14px", alignItems: "center", flexWrap: "wrap" }}>
              {open ? <ListName list={open} size={20} editing={renaming === open.id} onEdit={() => setRenaming(open.id)} onStop={() => setRenaming("")} onSave={(n) => rename(open.id, n)} />
                : <div style={{ ...text, fontSize: 20, fontWeight: 600, color: C.ink }}>All companies</div>}
              {open ? (
                <div role="tablist" aria-label="What this list shows" className="sv-tabs">
                  {[["companies", "Companies"], ["people", "People"]].map(([id, name]) => (
                    <button key={id} type="button" role="tab" aria-selected={listShows === id} data-on={listShows === id} className="sv-tab" onClick={() => setListShows(id)}>{name}</button>
                  ))}
                </div>
              ) : null}
            </div>
            <span style={muted}>{members.length.toLocaleString()} {members.length === 1 ? "company" : "companies"} · {withEmail.length.toLocaleString()} with an email{/[1-9]/.test(reachNow) ? reachNow : ""}{progress(memberIds)}</span>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            {open && members.length ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Find more companies to put in this list" onClick={() => onGo("find_leads")}><Plus size={14} aria-hidden="true" /> Add companies</button> : null}
            {canExport && open ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setExportTarget({ list_id: open.id })} title="Export the companies in this list as a spreadsheet">
                <Download size={14} /> Export list
              </button>
            ) : null}
            {open ? (
              <button type="button" className={`ui-btn ui-btn--sm ${nextInList(members).step === "campaign" ? "ui-btn--primary" : "ui-btn--secondary"}`} disabled={!withEmail.length} onClick={() => onCampaign(open.id)}
                title={withEmail.length ? "Start an email campaign on this list" : "None of these companies has an email yet. Use Enrich contact first."}>
                <Megaphone size={14} /> Start campaign
              </button>
            ) : null}
            <ActionMenu bare icon={MoreHorizontal} ariaLabel="More list actions" title="Call, rename, delete and more" items={[
            { icon: PhoneCall, label: canCall ? "Call this list" : "Call this list · add Voice", disabled: busy || !members.length, title: "Have your AI caller phone them",
              onClick: () => call.open({ kind: "list", id: open ? open.id : "all", name: open ? open.name : "All companies" }, !canCall) },
            canCall ? { label: "Review in Voice", icon: Headphones, disabled: busy || !members.length, title: "Open these companies on the Voice call list to look them over first", onClick: () => reviewInVoice(open ? open.name : "All companies", members) } : null,
            open && askHowTheyAgreed ? { label: "How they agreed", icon: ClipboardCheck, title: "Tell us how these contacts agreed to hear from you, so sole traders among them can be emailed", onClick: () => setConsentFor(consentFor === open.id ? "" : open.id) } : null,
            { label: "Where this data comes from", icon: ShieldCheck, title: "See where the data in this list comes from: the official registers and checks we use", onClick: () => setEnrichModalOpen(true) },
            { label: "Review old contacts", icon: Archive, title: "See contacts you haven't touched in a long time and decide which to keep or delete", onClick: () => onGo("retention") },
            open && admin && !open.virtual ? { label: "Give to…", icon: UserPlus, title: "Give this list to a person", onClick: () => setGiving(open) } : null,
            open ? { label: "Rename", icon: Pencil, disabled: busy, title: "Change the name of this list", onClick: () => setRenaming(open.id) } : null,
            fixIds.length ? { icon: CheckCheck, label: `Accept all fixes (${fixIds.length.toLocaleString()})`, disabled: busy, title: "Apply every suggested fix in this list. The value you had is kept in the company's check details",
              onClick: async () => {
                if (!(await askConfirm({ title: `Apply ${fixIds.length.toLocaleString()} ${fixIds.length === 1 ? "company's" : "companies'"} suggested fixes?`, body: "The values you had stay noted in each company's check details.", confirm: "Apply fixes" }))) return;
                try { const r = await api.acceptCheckFixes(fixIds); await store.reload(); store.toast(r.applied ? `Applied ${r.applied} ${r.applied === 1 ? "fix" : "fixes"}.` : "Nothing to apply."); } catch (e) { store.toast(e.message || "Couldn't apply the fixes."); }
              } } : null,
            open ? { label: "Delete list", icon: Trash2, danger: true, disabled: busy || open.ids.some((i) => locked.has(i)), title: open.ids.some((i) => locked.has(i)) ? LOCK_TIP : "Delete the list only. The companies stay in your account",
              onClick: async () => { if (await askConfirm({ title: `Delete the list ${open.name}?`, body: "The companies stay in your account and in your other lists.", confirm: "Delete list", danger: true })) act(async () => { await api.deleteLeadList(open.id); setOpenId(""); }, "List deleted."); } } : null,
            ]} />
          </div>
        </div>
        {open && consentFor === open.id ? (
          <ConsentDeclaration key={open.id} listId={open.id} scope="list" count={open.ids.length} onClose={() => setConsentFor("")}
            onDone={(_, msg) => { store.toast?.(msg); store.reload?.(); }} />
        ) : null}
        {open && listShows === "people" ? (
          <SavedPeople store={{ ...store, accounts: store.accounts.filter((a) => scope && scope.has(a.id)) }} onOpen={onOpen} onGo={onGo} />
        ) : (
          <AccountsView store={store} listsStore={listsStore} onOpen={onOpen} onAdd={() => onAdd(open ? { id: open.id, name: open.name } : null)} onGo={onGo} onCampaign={onCampaign} scopeIds={scope} listId={open ? open.id : ""} moreInHeader canExport={canExport} />
        )}
        {call.dialog}
        {giving ? <GiveListDialog lists={Array.isArray(giving) ? giving : [giving]} onClose={() => setGiving(null)} onDone={(_, who, n) => { setGiving(null); setPicked(new Set()); reload(); store.toast(`Gave ${n > 1 ? `${n} lists` : "the list"} to ${who ? who.name : "them"}.`); }} /> : null}
        {exportTarget && canExport ? <ExportDialog kind="companies" scope={exportTarget} onClose={() => setExportTarget(null)} /> : null}
        <EnrichmentSourcesModal open={enrichModalOpen} onClose={() => setEnrichModalOpen(false)} />
      </div>
    );
  }
  const everyone = listReach({ ids: allIds }, store.accounts);
  const rowsAll = [{ id: "all", name: "All companies", ...everyone }, ...lists.map((l) => ({ ...l, ...listReach(l, store.accounts) }))].map((full) => ({ ...full, stats: listStats(full.members) }));
  const showFit = icp.isSet && rowsAll.some((r) => r.stats.avgFit != null); // a column appears only once it has something to show
  const showOwner = rowsAll.some((r) => r.owner);
  return (
    <div className={pageSize > LIST_PAGE_SIZES[0] ? undefined : "ls-fit"} style={{ display: "flex", flexDirection: "column", gap: 14, flex: 1, minHeight: 0 }}>
      <ActionsRow>
        <button
          type="button"
          className="ui-btn ui-btn--ghost ui-btn--sm ls-where"
          onClick={() => setEnrichModalOpen(true)}
          title="See where the data in your lists comes from: the official registers and checks we use"
        >
          <ShieldCheck size={15} aria-hidden="true" /> Where this data comes from
        </button>
        <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" title="Create an empty list, then add companies to it" onClick={async () => {
          const name = await askText({ title: "Name your new list", label: "For example Leeds dentists", confirm: "Create list", maxLength: 80 });
          if (!name) return;
          try {
            const r = await api.createLeadList(name.trim(), []);
            await reload();
            setOpenId(r.list.id);
            store.toast(`Created the list ${name.trim()}.`);
          } catch (e) {
            store.toast(e.message || "Couldn't create the list.");
          }
        }}><Plus size={14} /> New list</button>
      </ActionsRow>
      {!lists.length && !store.accounts.length ? (
        <div className="ui-card" style={{ padding: "40px 24px", textAlign: "center", display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
          <ListChecks size={28} color={C.cobalt} />
          <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink }}>No lists yet</div>
          <div style={{ ...muted, maxWidth: 420 }}>Search for companies or import your own file in Find Leads. What you save lands here as a list.</div>
          <button title="Search for companies or import a file" type="button" className="ui-btn ui-btn--primary" onClick={() => onGo("find_leads")}>Go to Find Leads</button>
        </div>
      ) : (() => {
        const mine = rowsAll.filter((r) => r.id !== "all");
        const people = admin ? peopleOf(mine, viewer) : [];
        const shown = admin ? sortLists(filterLists(mine, { person, q: find, viewer }), sort) : userSorted ? sortLists(mine, sort) : mine;
        const headSort = admin || userSorted ? sort : { key: "", dir: "asc" };
        const onHeadSort = (v) => { setUserSorted(true); setSort(v); };
        const pinned = rowsAll[0]; // "All companies" stays on top when nothing is filtered
        const flat = admin ? (person === "all" && !find.trim() && !grouped ? [pinned, ...shown] : shown) : userSorted ? [pinned, ...shown] : rowsAll;
        const ownerCol = admin || showOwner;
        const cols = 8 + (showFit ? 1 : 0) + (ownerCol ? 1 : 0) + (admin ? 1 : 0);
        // The "All companies" row sits on top of every page as a summary; the page count and "Lists 1 to 10 of N" cover real lists only.
        const paged = admin && grouped ? shown : flat.filter((r) => r.id !== "all");
        const summaryRow = flat.find((r) => r.id === "all");
        const pages = Math.max(1, Math.ceil(paged.length / pageSize));
        const at = Math.min(page, pages);
        const pageRows = paged.slice((at - 1) * pageSize, at * pageSize);
        const selectable = pageRows.filter((r) => r.id !== "all");
        const pickedRows = mine.filter((r) => picked.has(r.id));
        const summary = bulkSummary(pickedRows);
        const tickedHere = selectable.filter((r) => picked.has(r.id)).length;
        const toggle = (id) => setPicked((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
        const toggleAll = () => setPicked((cur) => {
          const n = new Set(cur);
          if (tickedHere === selectable.length) selectable.forEach((r) => n.delete(r.id)); else selectable.forEach((r) => n.add(r.id));
          return n;
        });
        const clear = () => setPicked(new Set());
        const bulk = async (fn, done) => {
          setBusy(true);
          try { await fn(); await reload(); if (done) store.toast(done); } catch (e) { store.toast(e.message || "That didn't work."); } finally { setBusy(false); }
        };
        const bulkCampaign = async () => {
          if (pickedRows.length === 1) { onCampaign(pickedRows[0].id); return; }
          const name = mergedName(pickedRows.map((r) => r.name));
          setBusy(true);
          try {
            const r = await api.createLeadList(name, summary.ids);
            await reload();
            store.toast(`Made the list ${name} so one campaign can run on all ${listsWord(pickedRows.length)}. Your originals are unchanged.`);
            clear();
            onCampaign(r.list.id);
          } catch (e) { store.toast(e.message || "Couldn't set up the campaign."); } finally { setBusy(false); }
        };
        const bulkDelete = async () => {
          const { free, held } = splitLocked(pickedRows, locked);
          if (!free.length) return;
          const ok = await askConfirm({ title: `Delete ${listsWord(free.length)}?`, body: `${free.map((r) => r.name).slice(0, 6).join(", ")}${free.length > 6 ? ` and ${free.length - 6} more` : ""}. The companies stay in your account and in your other lists.${held.length ? ` ${listsWord(held.length)} with a company being checked will be kept.` : ""}`, confirm: `Delete ${listsWord(free.length)}`, danger: true });
          if (!ok) return;
          let gone = 0;
          await bulk(async () => { for (const r of free) { try { await api.deleteLeadList(r.id); gone += 1; } catch (_) { /* counted below */ } } }, "");
          store.toast(gone === free.length ? `Deleted ${listsWord(gone)}.` : `Deleted ${listsWord(gone)}. ${listsWord(free.length - gone)} could not be deleted.`);
          clear();
        };
        const head = (
          <thead>
            <tr>
              <th className="lb-c" style={{ width: 48, padding: 0 }}>
                <label className="row-tick" title="Tick every list shown"><input type="checkbox" aria-label="Tick every list shown" checked={!!selectable.length && tickedHere === selectable.length}
                  ref={(el) => { if (el) el.indeterminate = tickedHere > 0 && tickedHere < selectable.length; }} disabled={!selectable.length} onChange={toggleAll} /></label>
              </th>
              <SortHead label="List name" k="name" sort={headSort} onSort={onHeadSort} />
              <SortHead label="Companies" k="size" sort={headSort} onSort={onHeadSort} right title="Companies in the list" />
              <SortHead label="Ready to email" k="ready" sort={headSort} onSort={onHeadSort} right title="Checked on the company register, email confirmed and working, every phone number checked against TPS and CTPS, every detail filled in, and not contacted yet" />
              <SortHead label="With an email" k="email" sort={headSort} onSort={onHeadSort} right title="How many have an email we can send to" />
              {showFit ? <SortHead label="Avg fit" k="fit" sort={headSort} onSort={onHeadSort} right title="The average fit score of the companies that have one" /> : null}
              {ownerCol ? <SortHead label="Owner" k="owner" sort={headSort} onSort={onHeadSort} /> : null}
              <SortHead label="Source" k="source" sort={headSort} onSort={onHeadSort} title="Where most of these companies came from" />
              {admin ? <SortHead label="Made" k="made" sort={headSort} onSort={onHeadSort} title="When the list was made" /> : null}
              <SortHead label={admin ? "Last edited" : "Last changed"} k="edited" sort={headSort} onSort={onHeadSort} title={admin ? "When its name or companies last changed" : "When companies were last added or taken out"} />
              <th className="ls-do">Next step</th>
              <th className="ls-menu" aria-label="More actions" />
            </tr>
          </thead>
        );
        const NEXT = {
          add: ["Add companies", "This list is empty. Find companies to put in it", () => onGo("find_leads")],
          check: ["Check details", "Some companies here still miss something before you can email them", (l) => setOpenId(l.id)],
          campaign: ["Start campaign", "Everyone still to contact is ready. Start an email campaign on this list", (l) => onCampaign(l.id)],
          open: ["Open list", "See the companies in this list", (l) => setOpenId(l.id)],
        };
        const row = (l) => {
          const all = l.id === "all";
          const [nextLabel, nextTip, goNext] = NEXT[all ? "open" : nextStepOf(l.members)];
          const reachLine = (contactLine(l.members.map((m) => m.id)) + progress(l.members.map((m) => m.id))).replace(/^ · /, "");
          return (
          <tr key={l.id} title={`Open ${l.name}`} data-picked={picked.has(l.id) || undefined} style={{ cursor: "pointer" }} onClick={() => { if (renaming !== l.id) setOpenId(l.id); }}>
            <td className="lb-c" style={{ padding: 0, width: 48 }} onClick={(e) => e.stopPropagation()}>
              {all ? null : <label className="row-tick" title="Tick this list"><input type="checkbox" aria-label={`Tick ${l.name}`} checked={picked.has(l.id)} onChange={() => toggle(l.id)} /></label>}
            </td>
            <td className="ls-name">
              <ListName list={l} pencil={false} editing={renaming === l.id} onEdit={() => setRenaming(l.id)} onStop={() => setRenaming("")} onSave={(n) => rename(l.id, n)} size={14} />
              {l.stats.held ? <div style={{ ...muted, fontSize: 12.5 }}>{l.stats.held.toLocaleString()} moved to Choose contact details after the register check</div> : null}
              {/[1-9]/.test(reachLine) ? <div style={{ ...muted, fontSize: 12.5 }}>{reachLine}</div> : null}
            </td>
            <td className="ls-num" data-label="Companies">{l.members.length.toLocaleString()}</td>
            <td className="ls-num" data-label="Ready to email"><span className="ls-pill" data-ok={l.stats.ready > 0}>{l.stats.ready.toLocaleString()}</span></td>
            <td className="ls-num" data-label="With an email">{l.withEmail.length.toLocaleString()}</td>
            {showFit ? <td className="ls-num" data-label="Avg fit" data-empty={l.stats.avgFit == null}>{icp.isSet && l.stats.avgFit != null ? l.stats.avgFit : "–"}</td> : null}
            {ownerCol ? <td className="ls-quiet" data-label="Owner" data-empty={all || !l.owner}>{all ? "–" : l.owner || "–"}</td> : null}
            <td className="ls-quiet" data-label="Source" data-empty={!l.stats.source}>{l.stats.source || "–"}</td>
            {admin ? <td className="ls-quiet ls-made">{all ? "–" : whenShort(l.created_at)}</td> : null}
            <td className="ls-quiet" data-label="Edited" data-empty={!(l.updated_at || l.created_at)}>{whenShort(l.updated_at || l.created_at)}</td>
            <td className="ls-do" onClick={(e) => e.stopPropagation()}><button type="button" className="ls-next" title={nextTip} onClick={() => goNext(l)}>{nextLabel}</button></td>
            <td className="ls-menu" style={{ textAlign: "right" }} onClick={(e) => e.stopPropagation()}>
              <ActionMenu bare icon={MoreHorizontal} ariaLabel={`More for ${l.name}`} title="More for this list" items={[
                { label: "Open", icon: FolderOpen, title: `Open ${l.name}`, onClick: () => setOpenId(l.id) },
                all ? null : { label: "Start email campaign", icon: Megaphone, disabled: !l.withEmail.length, title: l.withEmail.length ? "Start an email campaign on this list" : "None of these companies has an email yet. Use Enrich contact first.", onClick: () => onCampaign(l.id) },
                all ? null : { label: "Rename", icon: Pencil, disabled: busy, title: "Change the name of this list", onClick: () => setRenaming(l.id) },
                canExport ? { label: "Export", icon: Download, title: `Export ${l.name} as a spreadsheet`, onClick: () => setExportTarget({ list_id: l.id }) } : null,
                admin && !all ? { label: "Give to…", icon: UserPlus, title: "Give this list to a person", onClick: () => setGiving(l) } : null,
              ]} />
            </td>
          </tr>
          );
        };
        const who = people.find((p) => p.key === person) || (person === "me" ? people.find((p) => p.me) : null);
        const table = (
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="ui-card" style={{ overflow: "hidden", flex: "0 1 auto", minHeight: 120, display: "flex", flexDirection: "column" }}>
            {admin ? null : <div className="ls-phone" style={{ padding: 6 }}><SortMenu sort={headSort} onSort={onHeadSort} /></div>}
            {admin ? null : <GridTools id="my-lists" />}
            <div className="ui-scroll" style={{ overflowX: "auto", overflowY: pageSize > LIST_PAGE_SIZES[0] ? "visible" : "auto", flex: "0 1 auto", minHeight: 0 }}>
              <table className="ui-table ls-tbl ls-lists" style={{ minWidth: admin ? 940 : 820 }}>
                {head}
                <tbody>
                  {admin && grouped
                    ? groupByPerson(pageRows, viewer).map((g) => (
                      <React.Fragment key={g.key}>
                        <tr className="lad-grp"><td colSpan={cols}>{personLine(g)}</td></tr>
                        {g.rows.map(row)}
                      </React.Fragment>
                    ))
                    : [...(summaryRow ? [summaryRow] : []), ...pageRows].map(row)}
                  {admin && !flat.length && !(grouped && shown.length) ? <tr className="ls-none"><td colSpan={cols} style={{ color: C.slate, padding: 16 }}>{find.trim() ? "No list or person matches that search." : "No lists to show here."}</td></tr> : null}
                </tbody>
              </table>
            </div>
            {paged.length ? <Pager page={at} size={pageSize} total={paged.length} shown={pageRows.length} onPage={setPage} sizes={LIST_PAGE_SIZES} onSize={setPageSize} unit="Lists" /> : null}
          </div>
          {(store.accounts || []).length ? <div style={{ flex: "0 0 auto" }}><LeadSourcesCard /></div> : null}
          </div>
        );
        const bar = pickedRows.length ? (
          <BulkBar rows={pickedRows} summary={summary} admin={admin} canExport={canExport} locked={locked} busy={busy} onClear={clear}
            onCampaign={bulkCampaign} onCheck={() => setChecking({ ids: summary.ids })} onMerge={() => setMerging(true)}
            onGive={() => setGiving(pickedRows)} onDelete={bulkDelete} onExport={() => setExportTarget({ ids: summary.ids })} />
        ) : null;
        const dialogs = (
          <>
            <style>{LISTS_CSS}</style>
            <CheckRun check={check} openSignal={runShown} title="Checking" onMore={(job) => setChecking({ ids: summary.ids, alreadyUsed: job.selected || null })} />
            {merging ? <MergeDialog rows={pickedRows} summary={summary} locked={locked} onClose={() => setMerging(false)}
              onDone={(made, removed) => { setMerging(false); clear(); reload(); store.toast(`Made the list ${made?.name || ""} with ${summary.companies.toLocaleString()} companies.${removed ? ` Deleted ${listsWord(removed)}.` : ""}`); }} /> : null}
            {checking ? <CheckDialog ids={checking.ids} alreadyUsed={checking.alreadyUsed} onStart={(b) => { setRunShown((k) => k + 1); return check.start(b); }} onClose={() => setChecking(null)} /> : null}
          </>
        );
        if (!admin) return <>{dialogs}{table}{bar}</>;
        return (
          <div className="lad" style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", flexDirection: "column", gap: 10, minWidth: 0, flex: 1, minHeight: 0 }}>
              {who ? <div style={{ ...text, fontSize: 14, fontWeight: 600, color: C.ink }}>{person === "me" ? "Your lists" : `${who.label}'s lists`} · {who.lists} · {who.companies.toLocaleString("en-GB")} companies <button type="button" className="ui-link" style={{ fontWeight: 500, marginLeft: 6 }} onClick={() => setPerson("all")}>Show everyone</button></div> : null}
              <AdminBar lead={<PersonSelect people={people} total={mine.length} person={person} onPick={setPerson} />} q={find} onQ={setFind} sort={sort} onSort={setSort} group={grouped} onGroup={setGrouped} />
              {table}
              {bar}
            </div>
            {dialogs}
          </div>
        );
      })()}
      {giving ? <GiveListDialog lists={Array.isArray(giving) ? giving : [giving]} onClose={() => setGiving(null)} onDone={(_, who, n) => { setGiving(null); setPicked(new Set()); reload(); store.toast(`Gave ${n > 1 ? `${n} lists` : "the list"} to ${who ? who.name : "them"}.`); }} /> : null}
      {exportTarget && canExport ? <ExportDialog kind="companies" scope={exportTarget} onClose={() => setExportTarget(null)} /> : null}
      <EnrichmentSourcesModal open={enrichModalOpen} onClose={() => setEnrichModalOpen(false)} />
    </div>
  );
}

// What the server really did, so "36 selected" never reads as "36 added" when some were already in the list or are not saved companies.
export function addedMessage(r, asked) {
  const added = r?.added ?? asked;
  const noun = (n) => `${n.toLocaleString()} ${n === 1 ? "company" : "companies"}`;
  let text = `Added ${noun(added)} to the list.`;
  if (r?.already) text += ` ${noun(r.already)} ${r.already === 1 ? "was" : "were"} already in it.`;
  if (r?.missing) text += ` ${noun(r.missing)} could not be added because ${r.missing === 1 ? "it is" : "they are"} not saved in Leads yet.`;
  return text;
}

// "Add to list" box on Saved Accounts: pick an existing list or name a new one.
export function AddToListDialog({ ids, listsStore, onToast, onClose }) {
  const choices = listsStore.lists.filter((l) => !l.virtual); // "not in any list" is a view, not somewhere to add to
  const [target, setTarget] = useState(choices[0]?.id || "new");
  const [touched, setTouched] = useState(false);
  const [name, setName] = useState("");
  // The lists can arrive or change after the dialog opens: follow them until the person picks one.
  const firstId = choices[0]?.id || "";
  useEffect(() => {
    if (target !== "new" && !choices.some((l) => l.id === target)) setTarget(firstId || "new");
    else if (!touched && target === "new" && firstId) setTarget(firstId);
  }, [firstId, choices.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const go = async () => {
    setBusy(true);
    setError("");
    try {
      const r = target === "new" ? await api.createLeadList(name, ids) : await api.updateLeadList(target, { add: ids });
      await listsStore.reload();
      onToast(addedMessage(r, ids.length));
      onClose();
      if (r?.list) offerLists(target === "new" ? r.list : { ...r.list, count: (r.list.ids || []).length }, target === "new" ? ids.length : undefined, { created: target === "new" });
    } catch (e) {
      setError(e.message || "Couldn't add them.");
      setBusy(false);
    }
  };
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div role="dialog" aria-label="Add to list" onClick={(e) => e.stopPropagation()} className="ui-card" style={{ width: "min(100%, 420px)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink }}>Add {ids.length.toLocaleString()} {ids.length === 1 ? "company" : "companies"} to a list</div>
        <select className="ui-input" value={target} onChange={(e) => { setTouched(true); setTarget(e.target.value); }} aria-label="List">
          {choices.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          <option value="new">+ A new list</option>
        </select>
        {target === "new" ? <input className="ui-input" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, for example Leeds dentists" aria-label="New list name" /> : null}
        {error ? <div role="alert" style={{ ...text, fontSize: 13, color: C.red }}>{error}</div> : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button title="Back to the first list and clear the name" type="button" className="ui-btn ui-btn--ghost" onClick={() => { setTouched(false); setTarget(firstId || "new"); setName(""); setError(""); }}>Reset</button>
          <button title="Close without saving" type="button" className="ui-btn ui-btn--ghost" onClick={onClose}>Cancel</button>
          <button title="Add these companies to the list" type="button" className="ui-btn ui-btn--primary" disabled={busy || (target === "new" && !name.trim())} onClick={go}>{busy ? "Adding…" : "Add"}</button>
        </div>
      </div>
    </div>
  );
}
