import React, { useState } from "react";
import { Download, GitMerge, Megaphone, ShieldCheck, Trash2, UserPlus, X } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { LOCK_TIP } from "./CheckCompanies";
import { listsWord, mergedName, splitLocked } from "./listsBulkLogic";

// What you can do with several lists ticked together: a bar above the table, and the merge box.
const text = { fontFamily: FONT_BODY };

const CSS = `
.lb-bar{position:sticky;bottom:12px;z-index:5;display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:10px 12px;border-radius:12px;
  background:${C.surface};color:${C.ink};border:1px solid ${C.lineStrong};box-shadow:0 8px 28px rgba(20,28,50,.16),0 1px 3px rgba(20,28,50,.08)}
.lb-sum{display:flex;flex-direction:column;min-width:0;margin-right:auto}
.lb-sum b{font:700 14px ${FONT_BODY};color:${C.ink}}
.lb-sum span{font:400 12px ${FONT_BODY};color:${C.slate}}
.lb-btn{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:0 14px;border-radius:8px;cursor:pointer;
  font:600 13px ${FONT_BODY};color:${C.ink};background:${C.surface};border:1px solid ${C.lineStrong};box-shadow:0 1px 2px rgba(20,28,50,.08);white-space:nowrap;
  transition:background .12s,border-color .12s,box-shadow .12s}
.lb-btn:hover{background:${C.paperSoft};border-color:var(--ui-accent,${C.cobalt})}
.lb-btn:active{box-shadow:none;transform:translateY(1px)}
.lb-btn:focus-visible{outline:2px solid var(--ui-accent,${C.cobalt});outline-offset:2px}
.lb-btn[aria-disabled="true"]{opacity:.45;cursor:not-allowed;box-shadow:none}
.lb-btn[aria-disabled="true"]:hover{background:${C.surface};border-color:${C.lineStrong}}
.lb-btn--main{background:var(--ui-accent,${C.cobalt});border-color:var(--ui-accent,${C.cobalt});color:${C.onAccent}}
.lb-btn--main:hover{background:var(--ui-accent,${C.cobalt});filter:brightness(1.08)}
.lb-btn--main[aria-disabled="true"]:hover{background:var(--ui-accent,${C.cobalt});border-color:var(--ui-accent,${C.cobalt});filter:none}
.lb-btn--danger{color:${C.red};border-color:${C.redSoft}}
.lb-btn--danger:hover{background:${C.redSoft};border-color:${C.red}}
.lb-x{all:unset;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:8px;border:1px solid transparent;color:${C.slate}}
.lb-x:hover{background:${C.paperSoft};border-color:${C.lineStrong};color:${C.ink}}
.lb-x:focus-visible{outline:2px solid var(--ui-accent,${C.cobalt})}
@media (max-width:640px){.lb-bar{bottom:0;border-radius:12px 12px 0 0}.lb-btn span.lb-t{display:none}.lb-btn{padding:0 10px}}
`;

export function Btn({ icon: Icon, label, title, onClick, disabled, kind = "", short = false }) {
  return (
    <button type="button" className={`lb-btn ${kind ? `lb-btn--${kind}` : ""}`} aria-disabled={disabled || undefined} title={title || label} aria-label={label}
      onClick={() => { if (!disabled) onClick(); }}>
      <Icon size={15} aria-hidden="true" />{short ? null : <span className="lb-t">{label}</span>}
    </button>
  );
}

// The light bar itself, for any screen that ticks rows: a summary on the left, its buttons, and a clear button.
export function BulkFrame({ title, sub, label, onClear, children }) {
  return (
    <div className="lb-bar" role="region" aria-label={label}>
      <style>{CSS}</style>
      <div className="lb-sum" aria-live="polite"><b>{title}</b>{sub ? <span>{sub}</span> : null}</div>
      {children}
      <button type="button" className="lb-x" aria-label="Clear the ticks" title="Clear the ticks" onClick={onClear}><X size={16} /></button>
    </div>
  );
}

export function BulkBar({ rows, summary, admin, canExport, locked, busy, onClear, onCampaign, onCheck, onMerge, onGive, onDelete, onExport }) {
  const { held } = splitLocked(rows, locked);
  const none = !summary.companies;
  const noEmail = !summary.withEmail;
  return (
    <div className="lb-bar" role="region" aria-label="Actions for the lists you ticked">
      <style>{CSS}</style>
      <div className="lb-sum" aria-live="polite">
        <b>{listsWord(summary.lists)} ticked</b>
        <span>{summary.companies.toLocaleString()} {summary.companies === 1 ? "company" : "companies"}, counted once each · {summary.withEmail.toLocaleString()} with an email</span>
      </div>
      <Btn icon={Megaphone} kind="main" label="Start campaign" disabled={busy || noEmail}
        title={noEmail ? "None of these companies has an email yet. Use Enrich contact first." : summary.lists > 1 ? "Make one list from these and start an email campaign on it" : "Start an email campaign on this list"} onClick={onCampaign} />
      <Btn icon={ShieldCheck} label="Check companies" disabled={busy || none} title="Check every company in these lists. You see the cost before anything is spent" onClick={onCheck} />
      <Btn icon={GitMerge} label="Merge" disabled={busy || summary.lists < 2} title={summary.lists < 2 ? "Tick two or more lists to merge them" : "Put the companies of these lists into one new list"} onClick={onMerge} />
      {admin ? <Btn icon={UserPlus} label="Give to…" disabled={busy} title="Hand these lists to a person" onClick={onGive} /> : null}
      {canExport ? <Btn icon={Download} label="Export" disabled={busy || none} title="Export the companies in these lists as one spreadsheet" onClick={onExport} /> : null}
      <Btn icon={Trash2} kind="danger" label="Delete" disabled={busy || held.length === rows.length} title={held.length === rows.length ? LOCK_TIP : rows.some((r) => r.virtual) ? "Delete these lists. The companies in no list are deleted for good; you are asked first" : "Delete these lists only. The companies stay in your account"} onClick={onDelete} />
      <button type="button" className="lb-x" aria-label="Clear the ticks" title="Clear the ticks" onClick={onClear}><X size={16} /></button>
    </div>
  );
}

// Merge: one new list holding every company of the ticked lists, with the choice to remove the originals.
export function MergeDialog({ rows, summary, locked, onClose, onDone }) {
  const [name, setName] = useState(mergedName(rows.map((r) => r.name)));
  const [drop, setDrop] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { held } = splitLocked(rows, locked);
  const go = async () => {
    setBusy(true);
    setError("");
    let made;
    try {
      made = (await api.createLeadList(name.trim(), summary.ids)).list;
    } catch (e) {
      setError(e.message || "Couldn't make the list.");
      setBusy(false);
      return;
    }
    let removed = 0;
    if (drop) {
      for (const r of splitLocked(rows, locked).free) {
        try { await api.deleteLeadList(r.id); removed += 1; } catch (_) { /* the merged list is made; an original that would not go stays */ }
      }
    }
    onDone(made, removed);
  };
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div role="dialog" aria-label="Merge lists" onClick={(e) => e.stopPropagation()} className="ui-card" style={{ width: "min(100%, 460px)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink }}>Merge {listsWord(rows.length)} into one</div>
        <div style={{ ...text, fontSize: 13, color: C.slate }}>The new list holds {summary.companies.toLocaleString()} {summary.companies === 1 ? "company" : "companies"}. One in several lists is added once.</div>
        <input className="ui-input" autoFocus value={name} maxLength={80} aria-label="New list name" onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && name.trim() && !busy) go(); }} />
        <label style={{ ...text, fontSize: 13, color: C.textInk, display: "flex", gap: 8, alignItems: "flex-start" }}>
          <input type="checkbox" checked={drop} onChange={(e) => setDrop(e.target.checked)} style={{ marginTop: 3 }} />
          <span>Delete the {rows.length} original lists afterwards. The companies stay in your account and in the new list.
            {drop && held.length ? <span style={{ display: "block", color: C.slate }}>{listsWord(held.length)} with a company being checked will be kept.</span> : null}</span>
        </label>
        {error ? <div role="alert" style={{ ...text, fontSize: 13, color: C.red }}>{error}</div> : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="ui-btn ui-btn--primary" disabled={busy || !name.trim()} onClick={go}>{busy ? "Merging…" : "Merge lists"}</button>
        </div>
      </div>
    </div>
  );
}
