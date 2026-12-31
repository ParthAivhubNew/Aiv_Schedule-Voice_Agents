import React, { useState, useEffect, useRef } from "react";
import { ChevronDown, ListPlus, Mail, MoreHorizontal, Pencil, Phone, Trash2, X } from "lucide-react";
import { AccountAvatar } from "../FindLeadsParts";
import { ActionMenu } from "../ActionMenu";
import { AddToListDialog } from "../Lists";
import { askConfirm } from "../Dialogs";
import { useCallDialog } from "../CallFlow";
import { useConnection } from "../../../hooks/useConnections";
import { actionTip, callState, emailState } from "../activityLogic";
import { openJourney } from "../../../utils/openJourney";
import { writeEmail } from "../../../utils/writeEmail";
import { TpsChip } from "../ListFilterBar";
import { PhoneNumbers } from "../NumbersPanel";
import { numberCounts } from "../phoneNumbers";
import { SearchStatus } from "../SearchStatus";
import { C } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { CheckDetails, DetailChecks, EndedBanner, LOCK_TIP, VERDICTS, useLocked } from "../CheckCompanies";
import { LeadActivity, StageBadge } from "../LeadActivity";
import { BottomBar, Collapsible, JourneyControl, ProfileTabs, TabPanel, openNextOn, useProfileTab } from "../ProfileLayout";
import { LatestNote, NotesTab, useNotes } from "../Notes";
import { filledSummary, writeOpen } from "../profileState";
import { niceName } from "../companyLogic";
import { SummaryTab, useCompanyProfile } from "../SummaryParts";
import { Completeness, FoundSummary, SiteLink, TipsCard, muted, text } from "./accountParts";
import { completenessOf } from "../listLogic";
import { contactFor, emailFor, phoneFor, sourceWords } from "./accountsLogic";
import { ResearchTab } from "./ResearchFindings";
import { chosenList, listChoices } from "./addTarget";

// ---------------------------------------------------------------- the account panel
// One canonical field list for both the create form (AddAccountForm) and the edit form here, so
// the two can never drift out of sync with each other (they used to be two hand-typed arrays).
const ACCOUNT_FIELDS = [
  ["name", "Company name"], ["website", "Website"], ["phone", "Phone"], ["email", "Email"],
  ["contact_name", "Contact"], ["contact_title", "Contact's job title"], ["industry", "Industry"], ["region", "Town or region"],
];

function AccountFieldGrid({ fields, form, setForm, minWidth = 190, autoFocusFirst = false }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${minWidth}px), 1fr))`, gap: 10 }}>
      {fields.map(([k, label], i) => (
        <label key={k} style={{ display: "flex", flexDirection: "column", gap: 4, ...text, fontSize: 12.5, color: C.slate }}>
          {label}{k === "name" ? " (required)" : ""}
          <input className="ui-input" value={form[k] || ""} autoFocus={autoFocusFirst && i === 0} onChange={(e) => setForm((f) => ({ ...f, [k]: e.target.value }))} />
        </label>
      ))}
    </div>
  );
}

const PANEL_TABS = [
  { id: "summary", label: "Summary", tip: "The fit, who to contact, the best email and phone, and the next step" },
  { id: "overview", label: "Overview", tip: "Contact details and where they came from, whether they passed our checks, the columns from your file, and editing or removing the company" },
  { id: "research", label: "Research", tip: "Look the company up on the web: fill in missing details, get a summary your AI uses, and see what was found" },
  { id: "notes", label: "Notes", tip: "Notes your team wrote on this company. Everyone in your organisation sees them" },
  { id: "activity", label: "Activity", tip: "Call, email or book a meeting, set the stage, and see everything that has happened" },
];

export function AccountPanel({ account, store, listsStore = null, onClose, onOpenPage, onOpenRegister, page = false }) {
  const live = store.accounts.find((a) => a.id === account.id) || account;
  const lockedIds = useLocked();
  const inCheck = lockedIds.has(live.id);
  // The old single notes field is no longer edited here: notes are a list now (Notes tab), and the old text shows there as "Earlier note".
  const [form, setForm] = useState(() => Object.fromEntries(ACCOUNT_FIELDS.map(([k]) => [k, live[k] || ""])));
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [editing, setEditing] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const changed = ACCOUNT_FIELDS.some(([k]) => (form[k] || "") !== (live[k] || ""));
  const tabs = page ? PANEL_TABS : PANEL_TABS.filter((t) => t.id !== "research"); // Research is only on the full page
  const [tab, setTab] = useProfileTab("account.v2", tabs.map((t) => t.id), "summary");
  const goTab = (t) => { if (t !== "research" || page) { setTab(t); return; } openNextOn("account.v2", "research"); onOpenPage?.(live.id); };
  const summary = useCompanyProfile(live.business_record_id || "", tab === "summary");
  const notesApi = useNotes({ companyId: live.business_record_id || "", accountId: live.id });
  const tabBase = `acct-${live.id}`;
  const custom = Object.entries(live.custom || {});
  const openNotes = () => setTab("notes");
  const [campaign, setCampaign] = useState(null); // the email campaign it is in, as the bottom bar read it
  const [addAsk, setAddAsk] = useState(0); // bumped to open the bottom bar's menu of campaigns
  const [listing, setListing] = useState(false); // the Add to a list box is open
  const voice = useConnection("call_leads");
  const call = useCallDialog(store.toast);
  const stage = live.connection?.stage || "new";
  const canCall = callState({ lead: { ...(live.connection || {}), stage }, phone: phoneFor(live)?.text || "", voice });
  const canEmail = emailState({ lead: { stage }, email: emailFor(live)?.text || "" });
  const complete = live.completeness ? completenessOf(live) : null;
  const removeCompany = async () => {
    if (!(await askConfirm({ title: `Remove ${niceName(live.name)}?`, body: "It leaves your account and every list for good.", confirm: "Remove", danger: true }))) return;
    if (await store.remove(live.id)) onClose();
  };
  useEffect(() => {
    if (page) return undefined;
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, page]);
  // Research can fill empty fields: show what it found in any field not being edited.
  const lastResearch = useRef(live.researched_at);
  useEffect(() => {
    if (live.researched_at === lastResearch.current) return;
    lastResearch.current = live.researched_at;
    setForm((f) => Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v || live[k] || ""])));
  }, [live]);

  return (
    <div onClick={page ? undefined : onClose} style={page ? { display: "flex", justifyContent: "center" } : { position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", justifyContent: "flex-end" }}>
      <div role={page ? undefined : "dialog"} aria-label={niceName(live.name)} onClick={(e) => e.stopPropagation()} className="ui-scroll"
        style={page ? { width: "min(100%, 980px)", background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, display: "flex", flexDirection: "column" }
          : { width: "min(100%, 520px)", height: "100%", background: C.surface, overflowY: "auto", display: "flex", flexDirection: "column" }}>
        <div style={{ position: "sticky", top: 0, background: C.surface, zIndex: 4, borderRadius: page ? "14px 14px 0 0" : 0 }}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 8, padding: "16px 16px 10px 20px", flexWrap: "wrap" }}>
          <AccountAvatar a={live} size={44} />
          <div style={{ flex: "1 1 200px", minWidth: 0 }}>
            <div style={{ ...text, fontSize: 17, lineHeight: 1.35, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{niceName(live.name)}</div>
            <div style={{ ...muted, fontSize: 12.5, display: "flex", gap: "0 8px", flexWrap: "wrap" }}>
              {[live.industry, live.region].filter(Boolean).length ? <span>{[live.industry, live.region].filter(Boolean).join(" · ")}</span> : null}
              <SiteLink account={live} />
            </div>
          </div>
          {page && live.business_record_id && onOpenRegister ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="The register page for this company" onClick={() => onOpenRegister(live.business_record_id)}>Register page</button> : null}
          {page ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Go back to the list" onClick={onClose}>Back</button> : <button type="button" className="ui-icon-btn" aria-label="Close the company panel" title="Close the company panel" onClick={onClose}><X size={18} /></button>}
        </div>
        <div style={{ padding: "0 20px 10px", display: "grid", gap: 10 }}>
          <div style={{ display: "flex", gap: "6px 12px", alignItems: "center", flexWrap: "wrap", ...muted, fontSize: 12.5 }}>
            <StageBadge stage={stage} />
            {complete ? <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>Record <Completeness c={complete} /></span> : null}
            <span title="How this company got into your account">{sourceWords(live.source)}</span>
          </div>
          {notesApi.notes[0] ? <LatestNote note={notesApi.notes[0]} onOpen={openNotes} style={{ maxWidth: "100%" }} /> : null}
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {voice.available ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!canCall.ok} title={canCall.ok ? "Have your AI caller phone them. You confirm before it dials" : actionTip("call", canCall)} onClick={() => call.open({ kind: "one", id: live.id, name: live.name })}><Phone size={14} aria-hidden="true" /> Call</button> : null}
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!canEmail.ok} title={actionTip("email", canEmail)} onClick={() => writeEmail(emailFor(live).text)}><Mail size={14} aria-hidden="true" /> Email</button>
            {!page && onOpenPage ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Everything about this company on one page: what you gave us, what we found, checks, research, email campaigns and activity" onClick={() => onOpenPage(live.id)}>Full profile</button> : null}
            <ActionMenu bare icon={MoreHorizontal} ariaLabel="More for this company" title="Edit or remove this company" items={[
              { label: "Edit details", icon: Pencil, title: "Change the saved name, website, phone, email, contact, industry or town", onClick: () => { writeOpen("account:contact", true); setTab("overview"); setEditing(true); } },
              { label: "Remove company", icon: Trash2, danger: true, disabled: inCheck, title: inCheck ? LOCK_TIP : "Remove this company from your account. You will be asked to confirm", onClick: removeCompany },
            ]} />
          </div>
        </div>
        <ProfileTabs fill={!page} idBase={tabBase} label={`${live.name} sections`} value={tab} onChange={setTab} style={{ padding: "0 12px" }}
          tabs={tabs.map((t) => (t.id === "notes" ? { ...t, count: notesApi.notes.length || 0 } : t))} />
        </div>
        <div style={{ padding: "4px 20px 20px", display: "flex", flexDirection: "column", gap: 0, flex: 1 }}>
          <TabPanel idBase={tabBase} id="summary" value={tab}>
            <SummaryTab profile={summary.profile} account={live} loading={summary.loading} error={summary.error} onGoTab={goTab} companyId={live.business_record_id || ""} onPicked={() => { summary.reload(); store?.reload?.(); }}
              campaign={campaign} onCampaign={(open) => (open ? openJourney(campaign.id) : setAddAsk((n) => n + 1))} />
          </TabPanel>
          <TabPanel idBase={tabBase} id="overview" value={tab}>
            <EndedBanner account={live} />
            {["problem", "not_found"].includes(live.verification?.verdict) ? <div style={{ paddingTop: 12 }}><CheckDetails account={live} /></div> : null}
            <Collapsible key={editing ? "edit" : "view"} id="account:contact" defaultOpen title="Contact details"
              summary={editing ? (changed ? "Changes not saved" : "Editing") : filledSummary([live.website, phoneFor(live)?.text, emailFor(live)?.text, contactFor(live)?.text, live.industry, live.region, live.address])}
              right={editing ? null : <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Change the saved name, website, phone, email, contact, industry or town" onClick={() => setEditing(true)}><Pencil size={13} aria-hidden="true" /> Edit</button>}>
              {editing ? (
                <div style={{ display: "flex", flexDirection: "column", gap: 10, paddingBottom: 12 }} data-edit-details>
                  <div style={{ ...muted, fontSize: 12.5 }}>What you type here is kept: Research and Enrich only fill fields that are empty.</div>
                  <AccountFieldGrid fields={ACCOUNT_FIELDS} form={form} setForm={setForm} minWidth={200} autoFocusFirst />
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!changed || !form.name.trim() || savingEdit}
                      onClick={async () => { setSavingEdit(true); try { if (await store.update(live.id, form)) setEditing(false); } finally { setSavingEdit(false); } }}>{savingEdit ? "Saving…" : "Save changes"}</button>
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Put every field back to what is saved and stop editing"
                      onClick={() => { setForm(Object.fromEntries(ACCOUNT_FIELDS.map(([k]) => [k, live[k] || ""]))); setConfirmRemove(false); setEditing(false); }}>Cancel</button>
                    <span style={{ flex: 1 }} />
                    {confirmRemove ? (
                      <>
                        <span style={{ ...muted, fontSize: 12.5 }}>Remove {live.name}?</span>
                        <button title="Remove this company from all your lists for good" type="button" className="ui-btn ui-btn--danger ui-btn--sm" onClick={async () => { if (await store.remove(live.id)) onClose(); }}>Remove</button>
                        <button title="Don't remove it" type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setConfirmRemove(false)}>Keep</button>
                      </>
                    ) : (
                      <button title={inCheck ? LOCK_TIP : "Remove this company from your account. You will be asked to confirm"} type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ color: C.red }} disabled={inCheck} onClick={() => setConfirmRemove(true)}><Trash2 size={13} aria-hidden="true" /> Remove company</button>
                    )}
                  </div>
                </div>
              ) : <FoundSummary account={live} store={store} />}
            </Collapsible>
            <Collapsible id="account:numbers" defaultOpen title="Phone numbers" summary={(() => { const c = numberCounts([live]); return c.total ? `${c.checked} of ${c.total} checked for TPS and CTPS` : ""; })()}>
              <PhoneNumbers account={live} onChecked={() => store.reload()} />
            </Collapsible>
            {complete ? (
              <Collapsible id="account:complete" defaultOpen title="How complete" summary={`${complete.pct}%`}>
                <div style={{ ...muted, fontSize: 13 }}>{complete.missing?.length ? `Still missing: ${complete.missing.join(", ")}.` : "Nothing is missing."}</div>
              </Collapsible>
            ) : null}
            <Collapsible id="account:checks" title="Checks" summary={live.verification?.verdict ? (VERDICTS[live.verification.verdict]?.label || "Checked") : "Not checked yet"}>
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <DetailChecks account={live} />
                {["problem", "not_found"].includes(live.verification?.verdict) ? null : <CheckDetails account={live} />}
              </div>
            </Collapsible>
            {custom.length ? (
              <Collapsible id="account:file" title="From your file" summary={`${custom.length} ${custom.length === 1 ? "column" : "columns"}`}>
                <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) minmax(0, 2fr)", gap: "4px 12px", ...text, fontSize: 13 }}>
                  {custom.map(([k, v]) => (
                    <React.Fragment key={k}>
                      <span style={{ color: C.slate, overflowWrap: "anywhere" }}>{k}</span>
                      <span style={{ color: C.textInk, overflowWrap: "anywhere" }}>{v || "—"}</span>
                    </React.Fragment>
                  ))}
                </div>
              </Collapsible>
            ) : null}
          </TabPanel>
          {page ? <TabPanel idBase={tabBase} id="research" value={tab}>
            <Collapsible id="account:research" defaultOpen title="Research"
              summary={store.researching[live.id] ? "Running now" : live.researched_at ? `Researched ${new Date(live.researched_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}` : "Not researched yet"}>
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <ResearchTab store={store} account={live} onGoOverview={() => setTab("overview")} />
                <TipsCard account={live} />
                {store.researching[live.id] && store.researching[live.id] !== "improve" ? (
                  <SearchStatus title={store.researching[live.id] === "deep" ? `Deep web search on ${live.name}` : store.researching[live.id] === "quick" ? `Checking our records for ${live.name}` : `Looking up ${live.name}`}
                    detail={store.researching[live.id] === "quick" ? "Looking only at our own records. This is free." : "Reading public pages for its people, phone numbers and sources. A credit is used only if something is found."}
                    cancelLabel="Stop waiting" onCancel={() => store.stopWaiting(live.id)} />
                ) : null}
              </div>
            </Collapsible>
          </TabPanel> : null}
          <TabPanel idBase={tabBase} id="notes" value={tab} style={{ paddingTop: 12 }}>
            <NotesTab notesApi={notesApi} />
          </TabPanel>
          <TabPanel idBase={tabBase} id="activity" value={tab}>
            <div style={{ paddingTop: 14 }}><LeadActivity account={live} store={store} onGoTab={setTab} find={page ? { text: "Use Research this company on the Research tab.", tab: "research" } : { text: "Open Full profile and use Research there.", tab: "" }} /></div>
          </TabPanel>
        </div>
        <BottomBar 
          journey={<JourneyControl compact openKey={addAsk} onState={setCampaign} companyId={live.business_record_id || ""} accountId={live.id} companyName={live.name} />}
          actions={listsStore ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Put this company in one of your lists" onClick={() => setListing(true)}><ListPlus size={14} aria-hidden="true" /> Add to a list</button> : null} />
        {listing && listsStore ? <AddToListDialog ids={[live.id]} listsStore={listsStore} onToast={store.toast} onClose={() => setListing(false)} /> : null}
        {call.dialog}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- add by hand
const NEW_LIST = "__new";
const SHOWN_LISTS = 10; // rows visible before the list scrolls
const ROW_H = 36;

// A dropdown that shows ten lists and scrolls for the rest (a plain select cannot be limited in height).
function ListPicker({ choices, value, onChange }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const rows = [...choices.map((l) => [l.id, l.label]), [NEW_LIST, "+ Make a new list…"]];
  const current = rows.find(([id]) => id === value);
  const pick = (id) => { onChange(id); setOpen(false); };
  return (
    <div ref={box} style={{ position: "relative" }} onKeyDown={(e) => { if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false); } }}>
      <button type="button" className="ui-input" aria-label="Save into list" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        style={{ width: "100%", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, textAlign: "left", cursor: "pointer", fontWeight: 400 }}>
        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: current ? undefined : C.slate }}>{current ? current[1] : "Choose a list…"}</span>
        <ChevronDown size={16} aria-hidden="true" />
      </button>
      {open ? (
        <div role="listbox" aria-label="Lists" style={{ position: "absolute", left: 0, right: 0, top: "calc(100% + 4px)", zIndex: 5, maxHeight: SHOWN_LISTS * ROW_H, overflowY: "auto", background: C.surface, border: `1px solid ${C.lineStrong}`, borderRadius: 8, boxShadow: "0 8px 24px rgba(15,18,28,.16)" }}>
          {rows.map(([id, label]) => (
            <button key={id} type="button" role="option" aria-selected={id === value} onClick={() => pick(id)}
              style={{ display: "block", width: "100%", height: ROW_H, padding: "0 12px", border: 0, background: id === value ? "var(--ui-sunken)" : "transparent", textAlign: "left", cursor: "pointer", fontSize: 13.5, fontWeight: id === NEW_LIST ? 600 : 400, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{label}</button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
const BLANK_ACCOUNT = { name: "", website: "", phone: "", email: "", contact_name: "", contact_title: "" };
export function AddAccountForm({ store, onClose, list = null, lists = [] }) {
  const [form, setForm] = useState(BLANK_ACCOUNT);
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState(list ? list.id : lists.length ? "" : NEW_LIST); // the list it is saved into: the open one, else the person's choice, else a new one they name
  const [newName, setNewName] = useState("");
  const picked = chosenList(lists, target) || (list && list.id === target ? list : null);
  const making = target === NEW_LIST;
  const ready = form.name.trim() && (making ? newName.trim() : picked);
  const submit = async (e) => {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    let into = picked;
    if (making) {
      try { into = (await api.createLeadList(newName.trim(), [])).list; } catch (err) { setBusy(false); store.toast?.(err.message || "Couldn't create the list."); return; }
    }
    const r = await store.save([{ ...form, source: "manual" }], into.name, { listId: into.id });
    setBusy(false);
    if (r) onClose();
  };
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <form role="dialog" aria-label="Add an account" onClick={(e) => e.stopPropagation()} onSubmit={submit} className="ui-card"
        style={{ width: "min(100%, 480px)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center" }}>
          <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink, marginRight: "auto" }}>{picked ? `Add an account to ${picked.name}` : "Add an account"}</div>
          <button type="button" className="ui-icon-btn" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </div>
        <div style={{ ...text, fontSize: 12.5, fontWeight: 600, color: C.textInk, display: "grid", gap: 4 }}>Save into list
          <ListPicker choices={listChoices(lists)} value={target} onChange={setTarget} />
        </div>
        {making ? (
          <label style={{ ...text, fontSize: 12.5, fontWeight: 600, color: C.textInk, display: "grid", gap: 4 }}>Name the new list
            <input className="ui-input" value={newName} maxLength={80} autoFocus placeholder="For example Leeds dentists" onChange={(e) => setNewName(e.target.value)} />
          </label>
        ) : null}
        <AccountFieldGrid fields={ACCOUNT_FIELDS.slice(0, 6)} form={form} setForm={setForm} autoFocusFirst />
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 4 }}>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={() => setForm(BLANK_ACCOUNT)} title="Clear every field">Reset</button>
          <button title="Close without saving" type="button" className="ui-btn ui-btn--ghost" onClick={onClose}>Cancel</button>
          <button title="Save this company" type="submit" className="ui-btn ui-btn--primary" disabled={!ready || busy}>{busy ? "Saving…" : "Add account"}</button>
        </div>
      </form>
    </div>
  );
}
