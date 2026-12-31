import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Check, Copy, ExternalLink, EyeOff, FileText, GripVertical, Link2, Pause, Play, Plus, Search, Trash2, X } from "lucide-react";
import { CardsSkeleton } from "../../app/Loader";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { askConfirm, askText } from "./Dialogs";
import { Pill } from "../../app/ui";
import { Figure } from "../../components/Figures";
import { Pager } from "../../components/Pager";
import { CSS as LISTS_CSS, SortHead } from "./ListsAdmin";
import { BulkFrame, Btn } from "./ListsBulk";
import { fieldTypeLabel, formLinks, isSiteForm, moveItem, newField, whenShort } from "./inboundFormLogic";

// Inbound forms: build a web form, share its link or iframe, and review the answers. An answer waits as
// "pending" until its email domain can receive mail (a quick automatic check) or you approve it; only then
// does it become a company in your leads and land in the list you chose.

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };
const label = { ...text, fontSize: 12, fontWeight: 600, color: C.slate, display: "block", marginBottom: 4 };
const FIELD_TYPES = ["name", "email", "phone", "text", "dropdown", "checkbox"];
const MAP_CHOICES = [["", "Keep as the form's own question"], ["contact_name", "Contact name"], ["email", "Email"], ["phone", "Phone"], ["name", "Company name"], ["website", "Website"], ["contact_title", "Job title"], ["industry", "Industry"], ["region", "Region"], ["notes", "Notes"]];
const css = ".ifm .ui-input{width:100%;box-sizing:border-box}.ifm .ifm-auto{width:auto}.ifm .ui-table td{white-space:normal;overflow-wrap:anywhere}";
const GREEN = { ink: C.successInk, bg: C.successBg, solid: C.green };
const RED = { ink: C.pillBadInk, bg: C.dangerBg, solid: C.redSolid };
const seg = (on) => ({ border: "none", cursor: "pointer", borderRadius: 7, padding: "7px 16px", font: "600 13px Inter, sans-serif", background: on ? C.surface : "transparent", color: on ? C.ink : "var(--ui-muted)", boxShadow: on ? "0 1px 2px rgba(15,23,42,.12)" : "none" });
const MAP_NAME = Object.fromEntries(MAP_CHOICES.map(([k, v]) => [k, v]));
const savesTo = (f) => (f.maps_to && !f.maps_to.startsWith("custom:") ? MAP_NAME[f.maps_to] || f.maps_to : "the form's own question");
const STATUS_TEXT = { pending: "Checking", approved: "Saved as a lead", blocked: "Blocked" };

export function InboundFormsView({ toast, onOpenLead, onEditing }) {
  const [forms, setForms] = useState(null);
  const [openId, setOpenId] = useState("");
  const load = useCallback(async () => {
    try { setForms((await api.listInboundForms()).forms || []); } catch (e) { setForms([]); toast?.(e.message || "Couldn't load your forms."); }
  }, [toast]);
  useEffect(() => { load(); }, [load]);
  const back = useCallback(() => { setOpenId(""); load(); }, [load]);
  useEffect(() => { onEditing?.(Boolean(openId)); }, [openId, onEditing]);

  if (forms === null) return <CardsSkeleton count={3} label="Loading your forms" />;
  if (openId && isSiteForm(forms.find((f) => f.id === openId))) return <SiteForm id={openId} toast={toast} onOpenLead={onOpenLead} onBack={back} />;
  if (openId) return <FormEditor id={openId} toast={toast} onOpenLead={onOpenLead} onBack={back} />;

  const create = async () => {
    const name = await askText({ title: "Name your form", label: "For example Contact us", confirm: "Create form", maxLength: 80 });
    if (!name) return;
    try { setOpenId((await api.createInboundForm(name.trim())).id); toast?.("Form created. Add fields, then publish it."); } catch (e) { toast?.(e.message || "Couldn't create the form."); }
  };
  return <FormsOverview forms={forms} create={create} open={setOpenId} reload={load} toast={toast} />;
}

const FORM_SORTS = {
  name: (f) => (f.name || "").toLowerCase(),
  status: (f) => (isSiteForm(f) ? (f.status === "collecting" ? 4 : 3) : f.status === "published" ? (f.dirty ? 1 : 2) : 0),
  answers: (f) => f.submissions || 0,
  pending: (f) => f.pending || 0,
  changed: (f) => Date.parse(f.updated_at || "") || 0,
};
const formDir = (k) => (k === "name" ? "asc" : "desc");
const PAGE = 10;
const SITE_DELETE = "Its answers here are deleted. Leads already saved stay in your lists. The form on your website keeps working, and it comes back here the next time someone sends it. To stop that, pause it instead.";
const FILTERS = [["all", "All"], ["published", "Published"], ["draft", "Draft"], ["site", "On your website"]];
const groupOf = (f) => (isSiteForm(f) ? "site" : f.status === "published" ? "published" : "draft");
const statusPill = (f) => (isSiteForm(f) ? (f.status === "collecting" ? <Pill tone="green" dot>Collecting</Pill> : <Pill tone="slate">Paused</Pill>) : f.status === "published" ? (f.dirty ? <Pill tone="amber">Published, edits not live</Pill> : <Pill tone="green" dot>Published</Pill>) : <Pill tone="slate">Draft</Pill>);

// The forms overview, laid out like Lists: a switch and search above, a table with sortable headings, and a few actions on every row.
function FormsOverview({ forms, create, open, reload, toast }) {
  const [filter, setFilter] = useState("all");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState({ key: "changed", dir: "desc" });
  const [picked, setPicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState(1);
  const counts = { all: forms.length, published: 0, draft: 0, site: 0 };
  forms.forEach((f) => { counts[groupOf(f)] += 1; });
  const totals = { answers: forms.reduce((n, f) => n + (f.submissions || 0), 0), waiting: forms.reduce((n, f) => n + (f.pending || 0), 0) };
  const shown = forms
    .filter((f) => (filter === "all" || groupOf(f) === filter))
    .filter((f) => !q.trim() || (f.name || "").toLowerCase().includes(q.trim().toLowerCase()))
    .map((f, i) => [f, i])
    .sort(([a, i], [b, j]) => {
      const x = FORM_SORTS[sort.key](a); const y = FORM_SORTS[sort.key](b);
      return (x < y ? -1 : x > y ? 1 : 0) * (sort.dir === "asc" ? 1 : -1) || i - j;
    })
    .map(([f]) => f);
  const at = Math.min(page, Math.max(1, Math.ceil(shown.length / PAGE)));
  const rows = shown.slice((at - 1) * PAGE, at * PAGE);
  const copy = async (f) => {
    try { await navigator.clipboard.writeText(formLinks(window.location.origin, f.public_key).page); toast?.(`Copied the link to ${f.name}.`); } catch (_) { toast?.("Couldn't copy the link."); }
  };
  const remove = async (f) => {
    if (!(await askConfirm({ title: `Delete ${f.name}?`, body: isSiteForm(f) ? SITE_DELETE : "Its link stops working and its answers are deleted. Leads already saved stay in your lists.", confirm: "Delete form", danger: true }))) return;
    try { await api.deleteInboundForm(f.id); toast?.(`Deleted ${f.name}.`); await reload(); } catch (e) { toast?.(e.message || "Couldn't delete the form."); }
  };
  const pickedForms = forms.filter((f) => picked.has(f.id));
  const live = pickedForms.filter((f) => f.status === "published");
  const tickedHere = shown.filter((f) => picked.has(f.id)).length;
  const toggle = (id) => setPicked((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const toggleAll = () => setPicked((cur) => { const n = new Set(cur); if (tickedHere === shown.length) shown.forEach((f) => n.delete(f.id)); else shown.forEach((f) => n.add(f.id)); return n; });
  const bulk = async (fn, done) => {
    setBusy(true);
    try { await fn(); toast?.(done); setPicked(new Set()); await reload(); } catch (e) { toast?.(e.message || "That didn't work."); await reload(); } finally { setBusy(false); }
  };
  const bulkDelete = async () => {
    const n = pickedForms.length;
    if (!(await askConfirm({ title: `Delete ${n} ${n === 1 ? "form" : "forms"}?`, body: `Their links stop working and their answers are deleted. Leads already saved stay in your lists.${pickedForms.some(isSiteForm) ? " Forms on your own website come back the next time someone sends them, unless you pause them." : ""}`, confirm: "Delete", danger: true }))) return;
    bulk(async () => { for (const f of pickedForms) await api.deleteInboundForm(f.id); }, `Deleted ${n} ${n === 1 ? "form" : "forms"}.`);
  };
  const bulkUnpublish = () => bulk(async () => { for (const f of live) await api.unpublishInboundForm(f.id); }, `Took ${live.length} ${live.length === 1 ? "form" : "forms"} offline.`);
  const bulkCopy = async () => {
    try { await navigator.clipboard.writeText(live.map((f) => `${f.name}: ${formLinks(window.location.origin, f.public_key).page}`).join("\n")); toast?.(`Copied ${live.length} ${live.length === 1 ? "link" : "links"}.`); } catch (_) { toast?.("Couldn't copy the links."); }
  };
  if (!forms.length) {
    return (
      <div className="ui-card" style={{ padding: "40px 24px", textAlign: "center", display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
        <FileText size={28} color={C.cobalt} />
        <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink }}>No forms yet</div>
        <div style={{ ...muted, maxWidth: 420 }}>A form asks for a name and email, plus anything else you add. Visitors fill it in on a page we host, or in an iframe on your own site. Already have forms on your website? Switch on collecting in Website setup and they appear here.</div>
        <button type="button" className="ui-btn ui-btn--primary" onClick={create}>Create your first form</button>
      </div>
    );
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <style>{LISTS_CSS}</style>
      <section aria-label="Forms summary" style={{ display: "flex", gap: 28, flexWrap: "wrap" }}>
        <Figure value={totals.answers} label="Answers" />
        <Figure value={totals.waiting} label="Checking email" />
        <Figure value={counts.published} label="Published forms" />
        <Figure value={counts.draft} label="Drafts" />
      </section>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <div role="group" aria-label="Show forms" className="lad-seg">
          {FILTERS.map(([k, name]) => <button key={k} type="button" aria-pressed={filter === k} data-on={filter === k} onClick={() => setFilter(k)}>{name} {counts[k]}</button>)}
        </div>
        <label style={{ position: "relative", flex: "1 1 200px", maxWidth: 320 }}>
          <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Search forms</span>
          <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, top: 11, color: C.slate }} />
          <input className="ui-input" value={q} placeholder="Search forms" onChange={(e) => setQ(e.target.value)} style={{ height: 36, paddingLeft: 30, width: "100%" }} />
        </label>
        <span style={{ flex: 1 }} />
        <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={create}><Plus size={14} /> New form</button>
      </div>
      <div className="ui-card" style={{ overflow: "hidden" }}>
        <div className="ui-scroll" style={{ overflowX: "auto" }}>
          <table className="ui-table" style={{ minWidth: 640 }}>
            <thead>
              <tr>
                <th className="lb-c" style={{ width: 48, padding: 0 }}>
                  <label className="row-tick" title="Tick every form shown"><input type="checkbox" aria-label="Tick every form shown" checked={!!shown.length && tickedHere === shown.length}
                    ref={(el) => { if (el) el.indeterminate = tickedHere > 0 && tickedHere < shown.length; }} disabled={!shown.length} onChange={toggleAll} /></label>
                </th>
                <SortHead label="Form" k="name" sort={sort} onSort={setSort} dirFor={formDir} />
                <SortHead label="Status" k="status" sort={sort} onSort={setSort} dirFor={formDir} />
                <SortHead label="Answers" k="answers" sort={sort} onSort={setSort} right dirFor={formDir} title="Answers received" />
                <SortHead label="Waiting" k="pending" sort={sort} onSort={setSort} right dirFor={formDir} title="Answers still being checked" />
                <SortHead label="Last changed" k="changed" sort={sort} onSort={setSort} dirFor={formDir} />
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {rows.map((f) => (
                <tr key={f.id} data-picked={picked.has(f.id)} style={{ cursor: "pointer" }} onClick={() => open(f.id)}>
                  <td className="lb-c" style={{ padding: 0, width: 48 }} onClick={(e) => e.stopPropagation()}><label className="row-tick" title="Tick this form"><input type="checkbox" aria-label={`Tick ${f.name}`} checked={picked.has(f.id)} onChange={() => toggle(f.id)} /></label></td>
                  <td><span style={{ ...text, fontWeight: 600, color: C.ink }}>{f.name}</span><div style={{ ...muted, fontSize: 12 }}>{isSiteForm(f) ? `On your website · ${f.page_url.replace(/^https?:\/\//, "")}` : `${(f.fields || []).length} ${(f.fields || []).length === 1 ? "field" : "fields"}`}</div></td>
                  <td>{statusPill(f)}</td>
                  <td style={{ textAlign: "right" }}>{(f.submissions || 0).toLocaleString()}</td>
                  <td style={{ textAlign: "right", color: f.pending ? C.ink : C.slate }}>{f.pending ? f.pending.toLocaleString() : "–"}</td>
                  <td style={{ color: C.slate }}>{whenShort(f.updated_at)}</td>
                  <td style={{ whiteSpace: "nowrap", textAlign: "right" }} onClick={(e) => e.stopPropagation()}>
                    {f.status === "published" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Copy the link to the form page" onClick={() => copy(f)}><Copy size={14} /> Copy link</button> : null}
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => open(f.id)}>Open</button>
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={`Delete ${f.name}`} title="Delete this form" onClick={() => remove(f)}><Trash2 size={14} /></button>
                  </td>
                </tr>
              ))}
              {!shown.length ? <tr><td colSpan={7} style={{ ...muted, textAlign: "center", padding: 24 }}>No forms match. Clear the search or pick All.</td></tr> : null}
            </tbody>
          </table>
        </div>
        <Pager page={at} size={PAGE} total={shown.length} shown={rows.length} onPage={setPage} />
      </div>
      {pickedForms.length ? (
        <BulkFrame label="Actions for the forms you ticked" title={`${pickedForms.length} ${pickedForms.length === 1 ? "form" : "forms"} ticked`}
          sub={`${live.length} published · ${pickedForms.reduce((n, f) => n + (f.submissions || 0), 0).toLocaleString()} answers`} onClear={() => setPicked(new Set())}>
          <Btn icon={Link2} label="Copy links" disabled={busy || !live.length} title={live.length ? "Copy the links of the published forms you ticked" : "None of the forms you ticked is published"} onClick={bulkCopy} />
          <Btn icon={EyeOff} label="Unpublish" disabled={busy || !live.length} title={live.length ? "Take the links of the published forms offline. You can publish them again later" : "None of the forms you ticked is published"} onClick={bulkUnpublish} />
          <Btn icon={Trash2} kind="danger" label="Delete" disabled={busy} title="Delete the forms you ticked and their answers" onClick={bulkDelete} />
        </BulkFrame>
      ) : null}
    </div>
  );
}

// A form found on the customer's own website: it is changed there, so here you choose where its leads go, pause it and read its answers.
function SiteForm({ id, toast, onBack, onOpenLead }) {
  const [form, setForm] = useState(null);
  const [lists, setLists] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    api.getInboundForm(id).then((f) => { if (live) setForm(f); }).catch((e) => { toast?.(e.message || "Couldn't open the form."); onBack(); });
    api.listLeadLists().then((r) => { if (live) setLists(r.lists || []); }).catch(() => {});
    return () => { live = false; };
  }, [id, toast, onBack]);
  if (!form) return <CardsSkeleton count={2} label="Opening the form" />;
  const run = async (fn, done) => {
    setBusy(true);
    try { setForm(await fn()); toast?.(done); } catch (e) { toast?.(e.message || "That didn't work."); } finally { setBusy(false); }
  };
  const on = form.status === "collecting";
  const remove = async () => {
    if (!(await askConfirm({ title: `Delete ${form.name}?`, body: SITE_DELETE, confirm: "Delete form", danger: true }))) return;
    try { await api.deleteInboundForm(id); toast?.(`Deleted ${form.name}.`); onBack(); } catch (e) { toast?.(e.message || "Couldn't delete the form."); }
  };
  const pickList = (e) => {
    const l = lists.find((x) => x.id === e.target.value);
    run(() => api.saveInboundForm(id, { settings: { list_id: l ? l.id : "", list_name: l ? l.name : "Website form leads" } }), "Saved. New leads go there.");
  };
  return (
    <div className="ifm" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <style>{css}</style>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onBack}>← All forms</button>
        <span style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{form.name}</span>
        {statusPill(form)}
        <span style={{ flex: 1 }} />
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} onClick={remove}><Trash2 size={14} /> Delete</button>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={() => run(() => api.collectInboundForm(id, !on), on ? "Paused. New answers are not collected." : "Collecting again.")}>{on ? <><Pause size={14} /> Pause</> : <><Play size={14} /> Resume</>}</button>
      </div>
      <div className="ui-card" style={{ padding: 16, display: "flex", gap: 20, alignItems: "flex-end", flexWrap: "wrap" }}>
        <div style={{ flex: "1 1 260px" }}>
          <div style={{ ...text, fontSize: 14, color: C.ink }}>This form is on your website. Change its questions there.</div>
          <a href={form.page_url} target="_blank" rel="noreferrer" style={{ ...muted, overflowWrap: "anywhere" }}>{form.page_url}</a>
        </div>
        <div style={{ flex: "0 1 280px" }}>
          <label style={label} htmlFor="sf_list">Save new leads to</label>
          <select id="sf_list" className="ui-input" disabled={busy} value={form.settings.list_id || ""} onChange={pickList}>
            <option value="">Website form leads</option>
            {lists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        </div>
      </div>
      <Answers formId={id} toast={toast} onOpenLead={onOpenLead} />
    </div>
  );
}

function FormEditor({ id, toast, onBack, onOpenLead }) {
  const [form, setForm] = useState(null);
  const [draft, setDraft] = useState(null); // { name, fields, settings }: what the screen holds before Save
  const [tab, setTab] = useState("fields");
  const [lists, setLists] = useState([]);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState("");

  const adopt = useCallback((f) => { setForm(f); setDraft({ name: f.name, fields: f.fields, settings: f.settings }); }, []);
  useEffect(() => {
    let live = true;
    api.getInboundForm(id).then((f) => { if (live) adopt(f); }).catch((e) => { toast?.(e.message || "Couldn't open the form."); onBack(); });
    api.listLeadLists().then((r) => { if (live) setLists(r.lists || []); }).catch(() => {});
    return () => { live = false; };
  }, [id, adopt, toast, onBack]);

  const changed = useMemo(() => !!form && !!draft && (draft.name !== form.name || JSON.stringify(draft.fields) !== JSON.stringify(form.fields) || JSON.stringify(draft.settings) !== JSON.stringify(form.settings)), [form, draft]);
  if (!form || !draft) return <CardsSkeleton count={2} label="Opening the form" />;

  const run = async (fn, done) => {
    setBusy(true);
    try { const f = await fn(); if (f) adopt(f); if (done) toast?.(done); return true; } catch (e) { toast?.(e.message || "That didn't work."); return false; } finally { setBusy(false); }
  };
  const save = () => run(() => api.saveInboundForm(id, draft), "Saved.");
  const publish = async () => {
    if (changed && !(await save())) return;
    run(() => api.publishInboundForm(id), "Published. The link is live.");
  };
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const setSettings = (patch) => setDraft((d) => ({ ...d, settings: { ...d.settings, ...patch } }));
  const setField = (fid, patch) => set({ fields: draft.fields.map((f) => (f.id === fid ? { ...f, ...patch } : f)) });
  const links = formLinks(window.location.origin, form.public_key);

  return (
    <div className="ifm" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <style>{css}</style>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={async () => { if (!changed || await askConfirm({ title: "Leave without saving?", body: "Your edits to this form will be lost.", confirm: "Leave" })) onBack(); }}>← All forms</button>
        <span aria-hidden="true" style={{ color: C.lineStrong }}>/</span>
        <input aria-label="Form name" value={draft.name} maxLength={80} onChange={(e) => set({ name: e.target.value })} className="ui-input ifm-auto" style={{ ...text, fontSize: 16, fontWeight: 600, minWidth: 200, flex: "1 1 200px", maxWidth: 360 }} />
        {form.status === "published" ? (form.dirty || changed ? <Pill tone="amber">Published, edits not live</Pill> : <Pill tone="green" dot>Published</Pill>) : <Pill tone="slate">Draft</Pill>}
        <span style={{ flex: 1 }} />
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} onClick={async () => { if (await askConfirm({ title: `Delete ${form.name}?`, body: "Its link stops working and its answers are deleted. Leads already saved stay in your lists.", confirm: "Delete form", danger: true })) { if (await run(() => api.deleteInboundForm(id).then(() => null), `Deleted ${form.name}.`)) onBack(); } }}><Trash2 size={14} /> Delete</button>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy || !changed} onClick={save}>Save</button>
        <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy || (form.status === "published" && !changed && !form.dirty)} onClick={publish}>{form.status === "published" ? "Publish changes" : "Publish"}</button>
        {form.status === "published" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} title="Take the link offline. You can publish again later." onClick={() => run(() => api.unpublishInboundForm(id), "Unpublished.")}>Unpublish</button> : null}
      </div>

      <div role="tablist" aria-label="Form editor sections" style={{ display: "inline-flex", alignSelf: "flex-start", gap: 3, padding: 3, borderRadius: 10, background: "var(--ui-sunken)", border: "1px solid var(--ui-line)" }}>
        {[["fields", "Fields"], ["settings", "Settings"], ["share", "Share"], ["answers", `Answers (${form.submissions || 0})`]].map(([k, name]) => (
          <button key={k} role="tab" aria-selected={tab === k} type="button" style={seg(tab === k)} onClick={() => setTab(k)}>{name}</button>
        ))}
      </div>

      {tab === "fields" && (
        <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", alignItems: "start" }}>
          <div className="ui-card" style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <div>
                <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink }}>Form fields</div>
                <div style={{ ...muted, fontSize: 12 }}>Click any field to edit its label or mapping.</div>
              </div>
              <span style={{ padding: "2px 8px", borderRadius: 99, background: "var(--ui-sunken)", color: C.slate, font: "600 11px Inter, sans-serif", fontVariantNumeric: "tabular-nums" }}>{draft.fields.length} / 20</span>
            </div>
            {draft.fields.map((f, i) => {
              const open = selected === f.id;
              return (
                <div key={f.id} style={{ border: open ? `2px solid ${C.cobalt}` : `1px solid ${C.border}`, background: open ? `color-mix(in srgb, ${C.cobalt} 6%, ${C.surface})` : C.surface, borderRadius: 12, padding: open ? 11 : 12, display: "flex", flexDirection: "column", gap: 10 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <GripVertical size={16} aria-hidden="true" color={C.slate} style={{ flex: "none" }} />
                    <button type="button" aria-expanded={open} onClick={() => setSelected(open ? "" : f.id)} style={{ flex: 1, minWidth: 0, textAlign: "left", background: "none", border: "none", padding: 0, cursor: "pointer" }}>
                      <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <span style={{ ...text, fontSize: 14, fontWeight: 600, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{f.label}</span>
                        {f.required ? <span style={{ padding: "1px 8px", borderRadius: 99, background: "var(--ui-sunken)", color: C.slate, font: "600 11px Inter, sans-serif" }}>Required</span> : null}
                      </span>
                      <span style={{ ...muted, fontSize: 12, display: "block" }}>{fieldTypeLabel(f.type)} · Saves to {f.type === "email" ? "Email" : savesTo(f)}</span>
                    </button>
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Move up" aria-label={`Move ${f.label} up`} disabled={i === 0} onClick={() => set({ fields: moveItem(draft.fields, i, -1) })}><ArrowUp size={14} /></button>
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Move down" aria-label={`Move ${f.label} down`} disabled={i === draft.fields.length - 1} onClick={() => set({ fields: moveItem(draft.fields, i, 1) })}><ArrowDown size={14} /></button>
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title={f.type === "email" ? "Every form needs its email field" : "Remove this field"} aria-label={`Remove ${f.label}`} disabled={f.type === "email"} onClick={() => set({ fields: draft.fields.filter((x) => x.id !== f.id) })}><X size={14} /></button>
                  </div>
                  {open ? (
                    <div style={{ display: "grid", gap: 8, paddingTop: 10, borderTop: `1px solid ${C.border}` }}>
                      <div style={{ display: "grid", gap: 8, gridTemplateColumns: f.type !== "checkbox" ? "repeat(auto-fit, minmax(140px, 1fr))" : "1fr" }}>
                        <div><label style={label} htmlFor={`l_${f.id}`}>Label</label><input id={`l_${f.id}`} className="ui-input" maxLength={80} value={f.label} onChange={(e) => setField(f.id, { label: e.target.value })} /></div>
                        {f.type !== "checkbox" ? <div><label style={label} htmlFor={`p_${f.id}`}>Placeholder</label><input id={`p_${f.id}`} className="ui-input" maxLength={120} value={f.placeholder} onChange={(e) => setField(f.id, { placeholder: e.target.value })} /></div> : null}
                      </div>
                      {f.type === "dropdown" ? <div><label style={label} htmlFor={`o_${f.id}`}>Choices, one per line</label><textarea id={`o_${f.id}`} className="ui-input" rows={3} value={(f.options || []).join("\n")} onChange={(e) => setField(f.id, { options: e.target.value.split("\n").slice(0, 30) })} /></div> : null}
                      <div style={{ display: "flex", gap: 10, alignItems: "flex-end" }}>
                        {f.type !== "email" ? (
                          <div style={{ flex: 1 }}><label style={label} htmlFor={`m_${f.id}`}>Save answer to</label>
                            <select id={`m_${f.id}`} className="ui-input" value={f.maps_to.startsWith("custom:") ? "" : f.maps_to} onChange={(e) => setField(f.id, { maps_to: e.target.value || `custom:${f.id}` })}>
                              {MAP_CHOICES.filter(([k]) => k !== "email").map(([k, name]) => <option key={k} value={k}>{name}</option>)}
                            </select></div>
                        ) : <div style={{ ...muted, flex: 1 }}>Email is always required.</div>}
                        {f.type !== "email" ? <label style={{ ...text, fontSize: 13, display: "flex", gap: 6, alignItems: "center", paddingBottom: 10, whiteSpace: "nowrap" }}><input type="checkbox" checked={!!f.required} onChange={(e) => setField(f.id, { required: e.target.checked })} /> Required</label> : null}
                      </div>
                      {f.maps_to === "phone" || f.maps_to === "website" ? (
                        <label style={{ ...text, fontSize: 13, display: "flex", gap: 8, alignItems: "flex-start" }} htmlFor={`sh_${f.id}`}>
                          <input id={`sh_${f.id}`} type="checkbox" style={{ marginTop: 3 }} checked={!!f.share_to_company} onChange={(e) => setField(f.id, { share_to_company: e.target.checked })} />
                          <span>Add this answer to the company's details, shown as given by the business and not verified. Only used when the form is opened from a link in an email you sent, and the form tells the person.</span>
                        </label>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
            <div style={{ paddingTop: 12, borderTop: `1px solid ${C.border}`, display: "grid", gap: 8 }}>
              <span style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink }}>Add a field</span>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {FIELD_TYPES.filter((t) => t !== "email" || !draft.fields.some((f) => f.type === "email")).map((t) => (
                  <button key={t} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ borderRadius: 99 }} onClick={() => { if (draft.fields.length >= 20) { toast?.("A form can hold up to 20 fields."); return; } const nf = newField(t, draft.fields); set({ fields: [...draft.fields, nf] }); setSelected(nf.id); }}>+ {fieldTypeLabel(t)}</button>
                ))}
              </div>
              <span style={{ ...muted, fontSize: 12 }}>Up to 20 fields.</span>
            </div>
          </div>
          <FormPreview name={draft.name} fields={draft.fields} consent={draft.settings.consent_text} privacy={draft.settings.privacy_url} link={form.status === "published" ? links.page : ""} />
        </div>
      )}

      {tab === "settings" && (
        <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", alignItems: "start" }}>
          <div className="ui-card" style={{ padding: 20, display: "grid", gap: 16 }}>
            <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink }}>Lead destination</div>
            <div>
              <label style={label} htmlFor="s_list">Save new leads to</label>
              <select id="s_list" className="ui-input" value={draft.settings.list_id || ""} onChange={(e) => { const l = lists.find((x) => x.id === e.target.value); setSettings({ list_id: e.target.value, list_name: l ? l.name : draft.settings.list_name }); }}>
                <option value="">New list</option>
                {lists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>
              {!draft.settings.list_id ? <input aria-label="Name for the new list" placeholder="List name" className="ui-input" style={{ marginTop: 8 }} maxLength={80} value={draft.settings.list_name || ""} onChange={(e) => setSettings({ list_name: e.target.value })} /> : null}
            </div>
            <div>
              <label style={label} htmlFor="s_thanks">Message after sending</label>
              <input id="s_thanks" className="ui-input" maxLength={300} value={draft.settings.thanks || ""} onChange={(e) => setSettings({ thanks: e.target.value })} />
            </div>
          </div>
          <div className="ui-card" style={{ padding: 20, display: "grid", gap: 16 }}>
            <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink }}>Email rules</div>
            <label style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12, padding: 12, borderRadius: 12, background: "var(--ui-sunken)", border: "1px solid var(--ui-line)", cursor: "pointer" }}>
              <span>
                <span style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink, display: "block" }}>Work emails only</span>
                <span style={{ ...muted, fontSize: 12 }}>Refuse Gmail, Outlook and other free mailboxes</span>
              </span>
              <input type="checkbox" style={{ marginTop: 3 }} checked={!!draft.settings.block_free_email} onChange={(e) => setSettings({ block_free_email: e.target.checked })} />
            </label>
            <ListEditor id="s_dom" title="Only accept these email domains" hint="For example acme.co.uk. Leave empty to accept any." value={draft.settings.allowed_email_domains || []} onChange={(v) => setSettings({ allowed_email_domains: v })} />
            <div>
              <label style={label} htmlFor="s_max">Daily answer limit</label>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input id="s_max" className="ui-input ifm-auto" type="number" min={1} max={5000} value={draft.settings.daily_limit || 200} onChange={(e) => setSettings({ daily_limit: Math.max(1, Math.min(5000, Number(e.target.value) || 200)) })} style={{ width: 110 }} />
                <span style={muted}>most per 24 hours. Stops a flood of fake answers.</span>
              </div>
            </div>
          </div>
          <div className="ui-card" style={{ padding: 20, display: "grid", gap: 16, gridColumn: "1 / -1", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))" }}>
            <div>
              <label style={label} htmlFor="s_consent">Consent wording next to the tick-box</label>
              <input id="s_consent" className="ui-input" maxLength={300} placeholder="I agree that you may contact me by email about my enquiry." value={draft.settings.consent_text || ""} onChange={(e) => setSettings({ consent_text: e.target.value })} />
              <div style={muted}>Every form has this box, never pre-ticked, and nothing is saved unless it is ticked. The exact wording, time and IP address are saved as proof with each answer.</div>
              <label style={{ ...label, marginTop: 12 }} htmlFor="s_privacy">Privacy notice link</label>
              <input id="s_privacy" className="ui-input" type="url" maxLength={300} placeholder="https://yourcompany.com/privacy" value={draft.settings.privacy_url || ""} onChange={(e) => setSettings({ privacy_url: e.target.value })} />
              <div style={muted}>Shown beside the box. Leave empty to use the platform's notice.</div>
            </div>
            <ListEditor id="s_org" title="Allowed embed sites" hint="For example acme.com. Leave empty to allow any site. This only controls where the form can be shown in a frame. It does not stop anyone from sending answers to your link. Your own hosted link always works." value={draft.settings.allowed_origins || []} onChange={(v) => setSettings({ allowed_origins: v })} />
          </div>
          <div style={{ ...muted, gridColumn: "1 / -1" }}>Save, then Publish changes to put edits on the live form.</div>
        </div>
      )}

      {tab === "share" && (
        <div className="ui-card" style={{ padding: 16, display: "grid", gap: 14, maxWidth: 720 }}>
          {form.status !== "published" ? (
            <div style={{ textAlign: "center", display: "grid", justifyItems: "center", gap: 10, padding: 12 }}>
              <div style={{ ...text, fontSize: 14, color: C.slate }}>Publish this form to get its link</div>
              <button type="button" className="ui-btn ui-btn--primary" disabled={busy} onClick={publish}>Publish</button>
            </div>
          ) : (<>
            <CopyRow title="Link to the form page" value={links.page} toast={toast} open={links.page} />
            <CopyRow title="iframe for your website" value={links.iframe} multiline toast={toast} />
            <div style={muted}>The link is public: anyone who has it can send an answer. If it gets misused, make a new one and the old link stops working at once.</div>
            <div><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={async () => { if (await askConfirm({ title: "Make a new link?", body: "The current link and any iframe using it stop working.", confirm: "Make new link", danger: true })) run(() => api.rotateInboundFormKey(id), "New link made."); }}>Make a new link</button></div>
          </>)}
        </div>
      )}

      {tab === "answers" && <Answers formId={id} toast={toast} onOpenLead={onOpenLead} onChanged={() => api.getInboundForm(id).then((f) => setForm((p) => ({ ...p, submissions: f.submissions, pending: f.pending })))} />}
    </div>
  );
}

function ListEditor({ id, title, hint, value, onChange }) {
  const [raw, setRaw] = useState(value.join(", "));
  return (
    <div>
      <label style={label} htmlFor={id}>{title}</label>
      <input id={id} className="ui-input" value={raw} placeholder="acme.co.uk, acme.com" onChange={(e) => { setRaw(e.target.value); onChange(e.target.value.split(/[,\s]+/).map((s) => s.trim()).filter(Boolean)); }} />
      <div style={muted}>{hint}</div>
    </div>
  );
}

function CopyRow({ title, value, multiline, disabled, toast, open }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); setDone(true); setTimeout(() => setDone(false), 1800); } catch (_) { toast?.("Couldn't copy. Select the text and copy it."); }
  };
  return (
    <div>
      <label style={label} htmlFor={`c_${title}`}>{title}</label>
      <div style={{ display: "flex", gap: 8, alignItems: multiline ? "flex-start" : "center" }}>
        {multiline ? <textarea id={`c_${title}`} readOnly rows={3} className="ui-input" style={{ flex: 1, fontFamily: "monospace", fontSize: 12 }} value={value} onFocus={(e) => e.target.select()} />
          : <input id={`c_${title}`} readOnly className="ui-input" style={{ flex: 1 }} value={value} onFocus={(e) => e.target.select()} />}
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={disabled} onClick={copy}>{done ? <><Check size={14} /> Copied</> : <><Copy size={14} /> Copy</>}</button>
        {open ? <a className="ui-btn ui-btn--primary ui-btn--sm" href={open} target="_blank" rel="noreferrer"><ExternalLink size={14} /> Open form</a> : null}
      </div>
    </div>
  );
}

function FormPreview({ name, fields, consent, privacy, link }) {
  return (
    <div style={{ background: "var(--ui-sunken)", border: "1px solid var(--ui-line)", borderRadius: 14, padding: 20, display: "grid", gap: 14 }} aria-label="Preview of the form">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8, ...muted, fontSize: 12, fontWeight: 600, textTransform: "uppercase", letterSpacing: ".06em" }}><span style={{ width: 8, height: 8, borderRadius: 99, background: GREEN.solid }} /> Live preview</span>
        {link ? <a href={link} target="_blank" rel="noreferrer" style={{ ...text, fontSize: 12.5, fontWeight: 600, color: "var(--ui-accent, #3457D5)", display: "inline-flex", alignItems: "center", gap: 4, textDecoration: "none" }}>Open public form <ExternalLink size={13} aria-hidden="true" /></a> : null}
      </div>
      <div className="ui-card" style={{ padding: 24, width: "100%", maxWidth: 460, margin: "0 auto", boxSizing: "border-box" }}>
        <div style={{ ...text, fontSize: 18, fontWeight: 600, color: C.ink, marginBottom: 6 }}>{name}</div>
        {fields.map((f) => (
          <div key={f.id} style={{ marginTop: 12 }}>
            {f.type === "checkbox" ? (
              <label style={{ ...text, fontSize: 14, display: "flex", gap: 8 }}><input type="checkbox" disabled /> {f.label}</label>
            ) : (
              <>
                <label style={{ ...text, fontSize: 13, fontWeight: 600, display: "block", marginBottom: 4 }}>{f.label}{f.required ? <span style={{ color: RED.solid }}> *</span> : null}</label>
                {f.type === "dropdown" ? <select className="ui-input" disabled><option>{f.placeholder || "Choose one"}</option></select> : <input className="ui-input" disabled placeholder={f.placeholder} />}
              </>
            )}
          </div>
        ))}
        <label style={{ ...text, fontSize: 13, display: "flex", gap: 8, marginTop: 14 }}>
          <input type="checkbox" disabled aria-label="Consent, not ticked" />
          <span>{consent || "I agree that you may contact me by email about my enquiry."} <a href={privacy || "#"} onClick={(e) => e.preventDefault()} style={{ color: "var(--ui-accent, #3457D5)" }}>Privacy notice</a></span>
        </label>
        <button type="button" className="ui-btn ui-btn--primary" disabled style={{ marginTop: 16, width: "100%" }}>Submit</button>
      </div>
    </div>
  );
}

function Answers({ formId, toast, onOpenLead, onChanged }) {
  const [rows, setRows] = useState(null);
  const [labels, setLabels] = useState({});
  const load = useCallback(async () => {
    try { const r = await api.listInboundSubmissions(formId); setRows(r.submissions || []); setLabels(r.labels || {}); } catch (e) { setRows([]); toast?.(e.message || "Couldn't load the answers."); }
  }, [formId, toast]);
  useEffect(() => { load(); }, [load]);
  if (rows === null) return <CardsSkeleton count={2} label="Loading answers" />;
  if (!rows.length) return <div className="ui-card" style={{ padding: 24, ...muted }}>No answers yet. They appear here a few seconds after someone sends the form.</div>;
  const act = async (fn, msg) => { try { await fn(); toast?.(msg); await load(); onChanged?.(); } catch (e) { toast?.(e.message || "That didn't work."); } };
  return (
    <div className="ui-card" style={{ overflow: "hidden" }}>
      <div className="ui-scroll" style={{ overflowX: "auto" }}>
        <table className="ui-table" style={{ minWidth: 640 }}>
          <thead><tr><th style={{ textTransform: "uppercase", fontSize: 11 }}>Received</th><th style={{ textTransform: "uppercase", fontSize: 11 }}>Email</th><th style={{ textTransform: "uppercase", fontSize: 11 }}>Answers</th><th style={{ textTransform: "uppercase", fontSize: 11 }}>Status</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                <td style={{ color: C.slate, whiteSpace: "nowrap" }}>{whenShort(s.created_at)}</td>
                <td>{s.email}</td>
                <td style={{ minWidth: 220, maxWidth: 360 }}>{Object.entries(s.answers || {}).filter(([k]) => !/email/.test(k) && labels[k]).map(([k, v]) => `${labels[k]}: ${v}`).join(" · ")}</td>
                <td title={s.reason || ""}>{s.status === "approved" ? <Pill tone="green">{STATUS_TEXT.approved}</Pill> : s.status === "blocked" ? <span style={{ ...text, fontSize: 13, fontWeight: 600, color: RED.solid }}>Blocked{s.reason ? ` · ${s.reason}` : ""}</span> : <Pill tone="amber">{STATUS_TEXT[s.status] || s.status}</Pill>}</td>
                <td style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                  {s.status === "approved" && s.lead_id && onOpenLead ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onOpenLead(s.lead_id)}>Open lead</button> : null}
                  {s.status !== "approved" ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => act(() => api.approveInboundSubmission(s.id), "Saved as a lead.")}>Save as lead</button> : null}
                  {s.status === "pending" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => act(() => api.blockInboundSubmission(s.id), "Blocked.")}>Block</button> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
