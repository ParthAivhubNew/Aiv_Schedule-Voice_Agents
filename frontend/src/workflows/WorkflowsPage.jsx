import { createPortal } from "react-dom";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ChevronRight, Check, Copy, Mic, Plus, RotateCcw, Search, Share2, Square, Users, Workflow, X } from "lucide-react";
import { api } from "../api/apiClient";
import { Loader } from "../app/Loader";
import { C, FONT_BODY } from "../tokens";
import { PLUGIN_NAME, STATUS_LABEL, blankWorkflow, blockText, chipText, conditionText, quoteLine, when, whenText, whereItIs } from "./workflowModel";
import { setWorkflowsOpen } from "./openWorkflows";
import { useHeadSlot, useWideHead } from "../hub/headSlot";
import { GlobalAssistant } from "../hub/GlobalAssistant";
import { useConnections } from "../hooks/useConnections";
import { useFlash } from "../components/useFlash";
import { failText } from "../components/flash";
import { Select, WorkflowEditor, editorCss } from "./WorkflowEditor";

// Workflows: "when this happens, do that", for the whole company. Opened from the hub or from a plugin's sidebar; it is one page, so a workflow can
// use Leads, Voice and Social together and nothing is kept per plugin.
//
// The list groups workflows by app, one line each (a switch, its name, what it does in a sentence and how its last runs went). Choosing a line opens
// its story, its recent runs and Edit / Delete beside the list. Activity shows every run. Starting a new one begins with a search for what triggers it,
// or an example; the builder (WorkflowEditor) lets anyone build a whole workflow from nothing.

const css = `
[data-wf-anchor]{z-index:125 !important}
.app-head-slot > :not([data-wf-tabs]){display:none !important}
.wf{position:fixed;inset:0;right:var(--as-w,0px);z-index:120;background:var(--ui-bg,#F5F6F8);overflow-y:auto;font-family:${FONT_BODY};color:var(--ui-ink,#111827)}
.wf-top{position:sticky;top:0;z-index:3;display:flex;align-items:center;gap:10px;min-height:56px;padding:8px clamp(12px,4vw,32px);background:var(--ui-surface,#fff);border-bottom:1px solid var(--ui-line,#E3E6EB)}
.wf-top h1{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wf-main{width:100%;margin:0 auto;box-sizing:border-box;padding:16px clamp(12px,3vw,28px) 72px;display:grid;gap:16px;align-content:start}
.wf-link{all:unset;cursor:pointer;color:var(--ui-accent,#3457D5);font-size:13px;font-weight:600;border-radius:4px}
.wf-link:hover{text-decoration:underline;text-underline-offset:3px}
.wf-link:focus-visible,.wf-seg button:focus-visible,.wf-r:focus-visible,.wf-opt:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wf-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.wf-h1{margin:0;font-size:28px;letter-spacing:-.025em;font-weight:700}
.wf-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.wf-stat{background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;padding:14px 16px;display:grid;gap:3px;min-width:0}
.wf-stat-l{font-size:12.5px;font-weight:600;color:var(--ui-muted,#6B7280)}
.wf-stat-v{font-size:24px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1.2}
.wf-stat-v small{font-size:14px;font-weight:500;color:var(--ui-muted,#6B7280)}
.wf-stat-s{font-size:12.5px;color:var(--ui-muted,#6B7280)}
.wf-tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 4px}
.wf-search{position:relative;flex:1 1 220px;max-width:380px}
.wf-search svg{position:absolute;left:11px;top:11px;color:var(--ui-muted,#6B7280)}
.wf-search input{width:100%;padding-left:34px}
.wf-seg{display:flex;background:var(--ui-hover,#F0F2F5);border-radius:9px;padding:3px}
.wf-seg button{all:unset;box-sizing:border-box;cursor:pointer;padding:5px 12px;border-radius:7px;color:var(--ui-muted,#6B7280);font-size:13.5px;font-weight:500;min-height:30px;display:flex;align-items:center}
.wf-seg button[aria-pressed="true"],.wf-seg button[aria-selected="true"]{background:var(--ui-surface,#fff);color:var(--ui-ink,#111827);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.08)}
.wf-lane{margin-top:6px}
.wf-lane-h{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 4px 8px}
.wf-lane-h>span{display:flex;align-items:center;gap:8px;min-width:0}
.wf-lane-h h2{font-size:14px;color:var(--ui-ink,#111827);font-weight:700;margin:0}
.wf-lane-ic{width:22px;height:22px;border-radius:6px;background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent,#3457D5);display:inline-grid;place-items:center;flex:none}
.wf-lane-n{font-size:12px;font-weight:600;background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151);padding:1px 8px;border-radius:99px;font-variant-numeric:tabular-nums}
.wf-lane-w{font-size:12.5px;color:var(--ui-muted,#6B7280);white-space:nowrap}
.wf-rows{background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:12px;overflow:hidden}
.wf-r{display:grid;grid-template-columns:auto minmax(150px,1.1fr) minmax(0,2fr) auto 16px;gap:16px;align-items:center;padding:14px 18px;border-top:1px solid var(--ui-line,#E3E6EB);cursor:pointer}
.wf-r:first-child{border-top:0}
.wf-r:hover,.wf-r[aria-current="true"]{background:var(--ui-sunken,#F8F9FB)}
.wf-r b{display:block;font-size:14.5px;overflow-wrap:anywhere}
.wf-runs-sub{display:block;font-size:12.5px;color:var(--ui-muted,#6B7280);font-variant-numeric:tabular-nums;margin-top:2px}
.wf-flow{display:flex;align-items:center;flex-wrap:wrap;gap:5px;min-width:0}
.wf-fc{font-size:12px;font-weight:500;color:var(--ui-ink-2,#374151);background:var(--ui-hover,#F0F2F5);border:1px solid var(--ui-line,#E3E6EB);border-radius:6px;padding:2px 8px;max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wf-fc--t{background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent-ink,#26409E);border-color:transparent;font-weight:600}
.wf-fa{font-size:12px;color:var(--ui-muted,#6B7280)}
.wf-r[data-off="true"] b,.wf-r[data-off="true"] .wf-flow{opacity:.6}
.wf-health{display:inline-flex;align-items:center;gap:6px;font-size:12.5px;font-weight:500;color:var(--ui-ink-2,#374151);background:var(--ui-sunken,#F8F9FB);border:1px solid var(--ui-line,#E3E6EB);padding:4px 10px;border-radius:99px;white-space:nowrap;font-variant-numeric:tabular-nums}
.wf-health--w{background:#FDEFD0;color:#8A5A06;border-color:transparent}
.wf-health--f{background:#FDE4E1;color:#B42318;border-color:transparent}
.wf-chev{color:var(--ui-muted,#6B7280);display:inline-flex;transition:transform .15s}
.wf-r:hover .wf-chev{transform:translateX(2px);color:var(--ui-ink,#111827)}
.wf-dot{width:8px;height:8px;border-radius:50%;background:var(--ui-good,#0F7B55);flex:none}
.wf-dot--w{background:#E8A317}.wf-dot--f{background:var(--ui-bad,#B4390A)}.wf-dot--o{background:var(--ui-line-strong,#9CA3AF)}
.wf-switch{appearance:none;-webkit-appearance:none;flex:none;width:38px;height:22px;border-radius:999px;background:#9CA3AF;position:relative;cursor:pointer;margin:0;transition:background .15s}
.wf-switch::before{content:"";position:absolute;inset:-10px -4px}
.wf-switch::after{content:"";position:absolute;top:2px;left:2px;width:18px;height:18px;border-radius:50%;background:#fff;transition:transform .15s}
.wf-switch:checked{background:var(--ui-accent,#3457D5)}
.wf-switch:checked::after{transform:translateX(16px)}
.wf-switch:disabled{opacity:.5;cursor:default}
.wf-switch:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wf-empty{text-align:center;padding:56px 20px;background:var(--ui-surface,#fff);border:1px dashed var(--ui-line-strong,#CBD1D9);border-radius:14px;margin-top:14px;display:grid;gap:10px;justify-items:center}
.wf-empty h2{font-size:20px;margin:0}
.wf-chips{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;align-items:center}
.wf-chips button{all:unset;box-sizing:border-box;cursor:pointer;border:1px solid var(--ui-line,#E3E6EB);background:var(--ui-surface,#fff);border-radius:99px;padding:5px 12px;font-size:13.5px;min-height:32px;display:inline-flex;align-items:center}
.wf-chips button:hover{background:var(--ui-hover,#F0F2F5)}.wf-chips button:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wf-back{position:sticky;top:0;width:100%;z-index:20;background:rgba(15,23,26,.36);display:flex;justify-content:flex-end}
.wf-drawer{width:100%;max-width:480px;height:100%;background:var(--ui-surface,#fff);border-left:1px solid var(--ui-line,#E3E6EB);box-shadow:0 16px 32px rgba(16,24,40,.14);display:flex;flex-direction:column;overflow:hidden}
.wf-dh{padding:18px 20px;border-bottom:1px solid var(--ui-line,#E3E6EB);display:flex;align-items:flex-start;justify-content:space-between;gap:12px}
.wf-db{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:22px}
.wf-dh h2{margin:0;font-size:17px;overflow-wrap:anywhere}
.wf-h3{font-size:13px;font-weight:700;margin:0 0 8px}
.wf-story{display:flex;flex-direction:column;gap:8px}
.wf-si{display:flex;align-items:flex-start;gap:10px;padding:10px 12px;background:var(--ui-sunken,#F8F9FB);border:1px solid var(--ui-line,#E3E6EB);border-radius:8px;font-size:13.5px;overflow-wrap:anywhere}
.wf-sb{font-size:11px;font-weight:700;padding:2px 7px;border-radius:4px;background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent-ink,#26409E);flex:none;margin-top:1px}
.wf-sbr{margin-left:18px;padding-left:12px;border-left:2px solid var(--ui-line,#E3E6EB);display:flex;flex-direction:column;gap:6px}
.wf-sbl{font-size:12px;font-weight:600;color:var(--ui-muted,#6B7280)}
.wf-confirm{background:#FDE4E1;color:#B42318;border-radius:10px;padding:10px 12px;display:grid;gap:8px;font-size:13.5px}
.wf-pill{font-size:12px;font-weight:600;border-radius:99px;padding:1px 9px;white-space:nowrap}
.wf-pill--done{background:#DDF5EA;color:#0F7B55}.wf-pill--waiting,.wf-pill--approval{background:#FDEFD0;color:#9A5B05}.wf-pill--failed{background:#FDE4E1;color:#B42318}
.wf-pill--skipped,.wf-pill--stopped,.wf-pill--running{background:var(--ui-hover,#F0F2F5);color:var(--ui-muted,#6B7280)}
.wf-runs{display:grid;gap:0}
.wf-run{border-top:1px solid var(--ui-line,#E3E6EB);padding:10px 0}
.wf-run:first-child{border-top:0}
.wf-run-head{display:flex;justify-content:space-between;gap:8px;align-items:center}
.wf-run-head button.t{all:unset;cursor:pointer;min-width:0;flex:1}
.wf-run-head button.t:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px;border-radius:6px}
.wf-log{background:var(--ui-hover,#F0F2F5);border-radius:8px;padding:8px 10px;display:grid;gap:3px;font-size:13px;margin:8px 0 0;list-style:none}
.wf-log li{display:flex;gap:8px}
.wf-card{background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:12px;padding:16px 18px}
.wf-start{margin:24px 0;width:100%;display:grid;gap:4px}
.wf-start h1{font-size:32px;letter-spacing:-.025em;margin:0}
.wf-start input.wf-find{width:100%;max-width:720px;border:2px solid var(--ui-ink,#111827);border-radius:12px;padding:13px 16px;font-size:16px;background:var(--ui-surface,#fff);margin:16px 0 6px;color:var(--ui-ink,#111827)}
.wf-start input.wf-find:focus{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wf-grp{font-size:12px;font-weight:600;color:var(--ui-muted,#6B7280);padding:12px 12px 4px}
.wf-evs{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;margin-bottom:10px}
.wf-opt{all:unset;box-sizing:border-box;cursor:pointer;display:flex;flex-direction:column;gap:5px;width:100%;padding:14px;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;transition:border-color .15s}
.wf-opt:hover{border-color:var(--ui-accent,#3457D5)}
.wf-opt[disabled]{opacity:.5;cursor:default}
.wf-opt b{font-size:13.5px}
.wf-opt small{color:var(--ui-muted,#6B7280);font-size:12.5px;line-height:1.4}
.wf-start-in{display:flex;align-items:center;gap:6px}
@media (max-width:900px){
  .wf-strip{grid-template-columns:repeat(2,minmax(0,1fr))}
  .wf-r{grid-template-columns:auto minmax(0,1fr) auto 16px}
  .wf-r .wf-flow{grid-column:2/-1;grid-row:2}
  .wf-h1{font-size:24px}
}
@media (max-width:640px){
  .wf-r{grid-template-columns:auto minmax(0,1fr) 16px;gap:10px 12px;padding:12px}
  .wf-r .wf-health{grid-column:2/-1;grid-row:3;justify-self:start}
  .wf-r .wf-flow{grid-column:2/-1}
  .wf-drawer{max-width:none}
}
@media (prefers-reduced-motion:reduce){.wf *{transition:none!important;animation:none!important}}
${editorCss}
`;

const text = { fontFamily: FONT_BODY, fontSize: 14, color: C.ink };
const muted = { fontFamily: FONT_BODY, fontSize: 13, color: C.slate };

// "When a call ends (no answer) → Plan a follow-up → Send me a notification": the whole workflow on one line.
function lineOf(w, meta) {
  const info = meta.event_info[w.event];
  const trigger = `When ${info ? info.hint.replace(/^when /i, "") : w.event}${whenText(w, meta) ? ` (${whenText(w, meta)})` : ""}`;
  const only = (w.conditions || []).map((c) => `only if ${conditionText(c, meta).toLowerCase()}`);
  return [trigger, ...only, ...(w.do || []).map((b) => chipText(b, meta))].join(" → ");
}

// How its latest runs went: red when something failed, amber when runs are waiting, grey when it has not run yet.
function healthOf(st = {}) {
  if (st.failed) return "f";
  if (st.waiting) return "w";
  return st.runs ? "" : "o";
}

// The row's path as chips: what starts it, then its first two steps and how many more there are.
function FlowChips({ w, meta }) {
  const info = meta.event_info[w.event];
  const start = `${info ? info.label : w.event}${whenText(w, meta) ? ` (${whenText(w, meta)})` : ""}`;
  const steps = w.do || [];
  return (
    <span className="wf-flow" title={lineOf(w, meta)}>
      <span className="wf-fc wf-fc--t">{start}</span>
      {steps.slice(0, 2).map((b, i) => <React.Fragment key={i}><span className="wf-fa" aria-hidden="true">›</span><span className="wf-fc">{blockText(b, meta)}</span></React.Fragment>)}
      {steps.length > 2 ? <><span className="wf-fa" aria-hidden="true">›</span><span className="wf-fc">+{steps.length - 2} more</span></> : null}
    </span>
  );
}

// The workflow told as When / If / Do lines; an if shows both of its paths.
function Story({ steps, meta }) {
  if (!steps.length) return <div className="wf-sbl">Does nothing</div>;
  return steps.map((b, i) => (b.type === "if" ? (
    <React.Fragment key={i}>
      <div className="wf-si"><span className="wf-sb">If</span><span>{conditionText(b.cond, meta)}</span></div>
      <div className="wf-sbr">
        <div className="wf-sbl">Yes</div><Story steps={b.then} meta={meta} />
        <div className="wf-sbl" style={{ marginTop: 4 }}>Otherwise</div><Story steps={b.else} meta={meta} />
      </div>
    </React.Fragment>
  ) : (
    <div key={i} className="wf-si"><span className="wf-sb">{b.type === "wait" ? "Wait" : b.type === "stop" ? "Stop" : "Do"}</span><span>{blockText(b, meta)}</span></div>
  )));
}

function RunTitle({ r, meta, showFlow }) {
  return (
    <span style={{ display: "block", minWidth: 0 }}>
      <span style={{ ...text, fontWeight: 600, display: "block", overflowWrap: "anywhere" }}>{showFlow ? `${r.workflow_name}${r.lead_name ? " · " : ""}` : ""}{r.lead_name || (showFlow ? "" : r.workflow_name)}</span>
      <span style={{ ...muted, display: "block" }}>{showFlow ? `${meta.events[r.event] || r.event} · ` : ""}{when(r.created_at)}{r.status === "waiting" && r.resume_at ? ` · carries on ${new Date(r.resume_at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : ""}</span>
    </span>
  );
}

const runsApi = (own) => (own ? api.myWorkflowRuns : api.workflowRuns);

function RunItem({ r, meta, canEdit, own = false, onAct, open = true, onToggle = null, showFlow = false }) {
  return (
    <div className="wf-run">
      <div className="wf-run-head">
        {onToggle ? (
          <button type="button" className="t" aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} what ${r.workflow_name} did`} onClick={onToggle}>
            <RunTitle r={r} meta={meta} showFlow={showFlow} />
          </button>
        ) : <span style={{ minWidth: 0, flex: 1 }}><RunTitle r={r} meta={meta} showFlow={showFlow} /></span>}
        <span className={`wf-pill wf-pill--${r.status}`}>{STATUS_LABEL[r.status] || r.status}</span>
      </div>
      {whereItIs(r) ? <div style={{ ...muted, marginTop: 4 }}>{whereItIs(r)}</div> : null}
      {open ? (
        r.log.length ? (
          <ol className="wf-log">
            {r.log.map((l, i) => (
              <li key={i}>
                {l.ok === false ? <X size={14} color={C.red} aria-label="failed" style={{ marginTop: 2, flex: "none" }} /> : l.label === "Skipped" ? <Square size={11} color={C.slate} aria-label="skipped" style={{ marginTop: 4, flex: "none" }} /> : <Check size={14} color={C.green} aria-label="ok" style={{ marginTop: 2, flex: "none" }} />}
                <span style={{ minWidth: 0, overflowWrap: "anywhere" }}><strong>{l.label}</strong> <span style={{ color: C.slate }}>{l.result}</span></span>
              </li>
            ))}
          </ol>
        ) : <div style={{ ...muted, marginTop: 6 }}>No steps have run yet.</div>
      ) : null}
      {r.status === "approval" ? (
        <div role="group" aria-label="This run needs your approval" style={{ ...text, marginTop: 8, background: C.amberSoft, borderRadius: 10, padding: "8px 10px" }}>
          {r.approval?.problem ? <span style={{ color: C.red }}>{r.approval.problem}</span> : quoteLine(r.approval) || "It needs your approval before it spends credits."}
          {canEdit ? (
            <div style={{ marginTop: 8, display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!!r.approval?.problem} onClick={() => onAct(() => api.approveWorkflowRun(r.id, "approve"), "Approved. The check is starting.")}>Approve and run{r.approval?.credits ? ` (up to ${r.approval.credits} credits)` : ""}</button>
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => onAct(() => api.approveWorkflowRun(r.id, "decline"), "Stopped. Nothing was spent.")}>Stop here</button>
            </div>
          ) : <div style={muted}>An admin can approve it.</div>}
        </div>
      ) : null}
      {canEdit && (r.status === "failed" || r.status === "waiting") ? (
        <div style={{ marginTop: 8, display: "flex", gap: 8 }}>
          {r.status === "failed" && !own ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => onAct(() => api.retryWorkflowRun(r.id), "Trying it again.")}><RotateCcw size={13} /> Try again</button> : null}
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onAct(() => (own ? api.cancelMyWorkflowRun(r.id) : api.cancelWorkflowRun(r.id)), "Stopped.")}><Square size={12} /> Stop</button>
        </div>
      ) : null}
    </div>
  );
}

// The most credits automated steps (assistant plans and workflows) may spend in one UK day. Everyone sees today's use; an admin can change it.
function DailyLimit({ canEdit, flash }) {
  const [lim, setLim] = useState(null);
  const [val, setVal] = useState("");
  const load = useCallback(() => api.agentLimit().then((r) => { setLim(r); setVal(String(r.cap)); }).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  if (!lim) return null;
  const save = async () => {
    try { setLim(await api.setAgentLimit(Number(val))); flash("Daily limit saved."); } catch (e) { flash(failText(e, "That did not save."), true); }
  };
  return (
    <div className="wf-card" style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", margin: "0 0 12px" }}>
      <span style={{ ...text, flex: "1 1 260px" }}>Automated steps today: <strong>{lim.used}</strong> of <strong>{lim.cap}</strong> credits used. A check or enrich that would go over this does not start.</span>
      {canEdit ? (
        <>
          <input className="ui-input" type="number" min={0} max={100000} aria-label="Daily limit in credits" style={{ width: 110 }} value={val} onChange={(e) => setVal(e.target.value)} />
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={val === "" || Number(val) === lim.cap} onClick={save}>Save limit</button>
        </>
      ) : null}
    </div>
  );
}

// ── Activity: every run, newest first ───────────────────────────────────────
function Activity({ meta, workflowId, setWorkflowId, canEdit, own, flash }) {
  const [runs, setRuns] = useState(null);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => runsApi(own)(workflowId, status).then((r) => { setRuns(r.runs); setError(""); }).catch((e) => setError(e.message || "Could not load the activity.")), [workflowId, status, own]);
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, [load]);
  const act = async (fn, done) => { try { await fn(); await load(); flash(done); } catch (e) { flash(failText(e, "That did not work."), true); } };
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <div className="wf-row">
        <Select label="Workflow" value={workflowId} onChange={setWorkflowId}><option value="">All workflows</option>{meta.workflows.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>
        <Select label="Status" value={status} onChange={setStatus}><option value="">Any status</option>{Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
      </div>
      {error ? <div role="alert" style={{ ...muted, color: C.red }}>{error}</div> : null}
      {!runs ? <Loader compact label="Loading" /> : !runs.length ? (
        <div className="wf-card" style={muted}>{meta.workflows.length ? "Nothing has run yet. Each time a workflow starts, it shows up here with what every step did, and why one was skipped." : "Nothing has run yet, and there are no workflows. Create one and its runs will show up here."}</div>
      ) : (
        <div className="wf-rows" style={{ padding: "4px 16px" }}>
          <div className="wf-runs">
            {runs.map((r) => <RunItem key={r.id} r={r} meta={meta} canEdit={canEdit} own={own} onAct={act} showFlow open={open === r.id} onToggle={() => setOpen(open === r.id ? "" : r.id)} />)}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Starting a new one: search for what triggers it ─────────────────────────
function Start({ meta, first, canEdit, onPick, onTemplate }) {
  const [q, setQ] = useState("");
  const order = [first, ...["voice", "leads", "social"].filter((p) => p !== first)].filter(Boolean); // the app the person came from first, all of them listed
  const hit = (v, p) => !q.trim() || `${v.label} ${v.hint} ${PLUGIN_NAME[p]}`.toLowerCase().includes(q.trim().toLowerCase());
  const any = order.some((p) => Object.values(meta.event_info).some((v) => v.plugin === p && hit(v, p)));
  return (
    <div className="wf-start">
      <h1>What should start it?</h1>
      <div style={muted}>Search for the event that sets it off, or start from an example. You choose every step next, or build it from nothing.</div>
      <input className="wf-find" type="search" autoFocus aria-label="Search events" placeholder="Search events, for example “reply” or “call”" value={q} onChange={(e) => setQ(e.target.value)} />
      {order.map((p) => {
        const list = Object.entries(meta.event_info).filter(([, v]) => v.plugin === p && hit(v, p));
        return list.length ? (
          <div key={p}>
            <div className="wf-grp">{PLUGIN_NAME[p]}</div>
            <div className="wf-evs">
              {list.map(([k, v]) => <button key={k} type="button" className="wf-opt" disabled={!canEdit} onClick={() => onPick(k)}><b>{v.label}</b><small>{v.hint}</small></button>)}
            </div>
          </div>
        ) : null;
      })}
      {!any ? <div style={{ ...muted, padding: "12px" }}>No event matches that. Try another word.</div> : null}
      {meta.templates.length ? (
        <div className="wf-chips" style={{ justifyContent: "flex-start", marginTop: 18 }}>
          <span style={muted}>Examples:</span>
          {meta.templates.map((t) => <button key={t.id} type="button" disabled={!canEdit} title={t.about} onClick={() => onTemplate(t)}>{t.name}</button>)}
        </div>
      ) : null}
    </div>
  );
}

// The side panel for the workflow chosen in the list.
function Drawer({ w, meta, canEdit, own, busy, askDelete, setAskDelete, onClose, onEdit, onDelete, onDuplicate, onToggle, onSeeAll, flash, top }) {
  const [runs, setRuns] = useState(null);
  const info = meta.event_info[w.event];
  const load = useCallback(() => runsApi(own)(w.id, "").then((r) => setRuns(r.runs.slice(0, 6))).catch(() => setRuns([])), [w.id, own]);
  useEffect(() => { setRuns(null); load(); }, [load, w.stats?.runs]);
  const act = async (fn, done) => { try { await fn(); await load(); flash(done); } catch (e) { flash(failText(e, "That did not work."), true); } };
  const st = w.stats || {};
  return (
    <div className="wf-back" style={{ height: `calc(100vh - ${top}px)`, marginBottom: `calc(${top}px - 100vh)` }} onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <aside className="wf-drawer" role="dialog" aria-label={`${w.name} details`}>
        <div className="wf-dh">
          <div style={{ minWidth: 0 }}>
            <label className="wf-row" style={{ gap: 10, marginBottom: 6 }}>
              <input type="checkbox" role="switch" className="wf-switch" checked={w.enabled} disabled={!canEdit || busy || !!w.off_by_admin} aria-label={`Turn ${w.name} ${w.enabled ? "off" : "on"}`} onChange={(e) => onToggle(e.target.checked)} />
              <span style={muted}>{w.off_by_admin ? "Switched off by your administrator" : w.enabled ? "Switched on" : "Switched off"} · {st.runs || 0} {st.runs === 1 ? "run" : "runs"}</span>
            </label>
            <h2>{w.name}</h2>
          </div>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label="Close" onClick={onClose}><X size={14} /></button>
        </div>
        <div className="wf-db">
          {canEdit ? (
            <div className="wf-row">
              <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={onEdit}>Edit workflow</button>
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={onDuplicate}><Copy size={13} aria-hidden="true" /> Duplicate</button>
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ color: C.red }} onClick={() => setAskDelete(w.id)}>Delete</button>
            </div>
          ) : null}
          {canEdit && askDelete === w.id ? (
            <div className="wf-confirm" role="group" aria-label={`Delete ${w.name}?`}>
              <span>Delete this workflow{st.waiting ? ` and stop ${st.waiting} waiting` : ""}? Past runs stay.</span>
              <span className="wf-row">
                <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setAskDelete("")}>Keep it</button>
                <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ color: C.red }} disabled={busy} onClick={onDelete}>Delete workflow</button>
              </span>
            </div>
          ) : null}
          <div>
            <h3 className="wf-h3">What this workflow does</h3>
            <div className="wf-story">
              <div className="wf-si"><span className="wf-sb">When</span><span>{info ? info.hint.replace(/^when /i, "") : w.event}{whenText(w, meta) ? `: ${whenText(w, meta)}` : ""}</span></div>
              {(w.conditions || []).map((c, i) => <div key={i} className="wf-si"><span className="wf-sb">Only if</span><span>{conditionText(c, meta).toLowerCase()}</span></div>)}
              <Story steps={w.do || []} meta={meta} />
            </div>
          </div>
          <div>
            <div className="wf-row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
              <h3 className="wf-h3" style={{ margin: 0 }}>Recent runs</h3>
              {st.runs || st.skipped ? <button type="button" className="wf-link" onClick={onSeeAll}>See all activity</button> : null}
            </div>
            {!runs ? <Loader compact label="Loading" /> : runs.length ? (
              <div className="wf-runs">{runs.map((r) => <RunItem key={r.id} r={r} meta={meta} canEdit={canEdit} own={own} onAct={act} />)}</div>
            ) : <p style={muted}>No runs yet. Runs show here once it starts for a company.</p>}
          </div>
        </div>
      </aside>
    </div>
  );
}

function OwnNote({ meta }) {
  return (
    <div className="wf-card" style={{ ...text, margin: "0 0 12px" }}>
      These are your own workflows. They start only from what you log in My territory, on businesses in your territory, and can plan a follow-up, add a note or remind you. Your administrator can see them and switch them off. You can have up to {meta.max || 10}.
    </div>
  );
}

// Administrators see the workflows advisors made for their own territory, and can switch one off.
function AdvisorFlows({ meta, flash, onChanged }) {
  const [busy, setBusy] = useState("");
  const flip = async (w, on) => {
    setBusy(w.id);
    try { await api.setAdvisorWorkflowEnabled(w.id, on); await onChanged(); flash(`${w.name} is ${on ? "on" : "off"}.`); } catch (e) { flash(failText(e, "That did not save."), true); }
    setBusy("");
  };
  return (
    <div className="wf-lane">
      <div className="wf-lane-h">
        <span><span className="wf-lane-ic" aria-hidden="true"><Users size={13} /></span><h2>Advisors' own workflows</h2><span className="wf-lane-n">{meta.advisor_workflows.length}</span></span>
        <span className="wf-lane-w">They run only on what each advisor logs in their own territory</span>
      </div>
      <div className="wf-rows">
        {meta.advisor_workflows.map((w) => (
          <div key={w.id} className="wf-r" data-off={!w.enabled} style={{ cursor: "default" }}>
            <input type="checkbox" role="switch" className="wf-switch" checked={w.enabled} disabled={busy === w.id} aria-label={`Turn ${w.name} by ${w.owner_name || "an advisor"} ${w.enabled ? "off" : "on"}`} onChange={(e) => flip(w, e.target.checked)} />
            <span style={{ minWidth: 0 }}>
              <b>{w.name}</b>
              <span className="wf-runs-sub">{w.owner_name || "An advisor"} · {w.stats?.runs || 0} {w.stats?.runs === 1 ? "run" : "runs"}</span>
            </span>
            <FlowChips w={w} meta={meta} />
            <span className="wf-health"><span className={`wf-dot${w.enabled ? "" : " wf-dot--o"}`} aria-hidden="true" />{w.enabled ? "On" : "Off"}{w.stats?.last ? ` · ${when(w.stats.last)}` : ""}</span>
            <span aria-hidden="true" />
          </div>
        ))}
      </div>
    </div>
  );
}

// ── The page ────────────────────────────────────────────────────────────────
export function WorkflowsPage({ context, onClose, canEdit: companyEdit = true }) {
  const [meta, setMeta] = useState(null);
  const own = Boolean(meta?.own); // an advisor without company settings builds their own, for what they log in My territory
  const canEdit = companyEdit || own;
  const [tab, setTab] = useState("workflows");
  const [plugin, setPlugin] = useState("");
  const [find, setFind] = useState("");
  const [sel, setSel] = useState("");
  const [mode, setMode] = useState("list"); // list | start | edit
  const [editing, setEditing] = useState(null);
  const [runsFor, setRunsFor] = useState("");
  const [error, setError] = useState("");
  const { plugins: owned } = useConnections();
  const chatPlugin = ["leads", "voice", "social"].find((p) => owned[p]) || "";
  const [toast, flash] = useFlash();
  const heading = useRef(null);
  const mainRef = useRef(null);
  const focusTop = () => (heading.current || mainRef.current)?.focus();
  const [ownRefused, setOwnRefused] = useState(""); // why this person cannot have their own workflows (no territory yet), in the server's words
  const read = useCallback(() => (companyEdit ? api.getWorkflows() : api.getMyWorkflows().catch((e) => { if (e.status !== 403) throw e; setOwnRefused(e.message || ""); return api.getWorkflows(); })), [companyEdit]);
  const load = useCallback(() => read().then(setMeta).catch((e) => setError(e.message || "Could not load your workflows.")), [read]);
  useEffect(() => { load(); focusTop(); }, [load]);
  // A workflow that reaches a check or enrich shows its price in a popup. Approve starts it; Stop here ends that run and nothing is spent.
  const [asking, setAsking] = useState(null);
  const [later, setLater] = useState([]); // "Later" puts the popup away; the run stays in Activity with its own Approve and Stop here
  const watchApproval = useCallback(() => (!companyEdit ? Promise.resolve() : api.workflowRuns("", "approval").then((r) => setAsking((r.runs || []).find((x) => !later.includes(x.id)) || null))).catch(() => {}), [later, companyEdit]);
  useEffect(() => { watchApproval(); const t = setInterval(watchApproval, 8000); return () => clearInterval(t); }, [watchApproval]);
  const answer = async (action, done) => {
    try { await api.approveWorkflowRun(asking.id, action); flash(done); } catch (e) { flash(failText(e, "That did not work."), true); }
    watchApproval();
  };
  const inFlow = mode !== "list";
  const back = () => { setMode("list"); setEditing(null); setError(""); };
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (sel && !inFlow) { setSel(""); setAskDelete(""); return; } // the details panel closes first
      (inFlow ? back : onClose)();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [inFlow, onClose, sel]);
  useEffect(() => { focusTop(); }, [mode]);

  // The plugin's own menu stays visible and usable: the page starts where the menu ends, and choosing a menu item closes the page.
  useEffect(() => { setWorkflowsOpen(true); return () => setWorkflowsOpen(false); }, []);
  const [left, setLeft] = useState(0);
  const [top, setTop] = useState(0); // where the app's own top bar ends; 0 when the app has none (the home screen)
  useEffect(() => {
    const side = document.querySelector(".app-sidebar");
    const bar = () => document.querySelector("[data-wf-anchor]");
    const measure = () => {
      setLeft(side && window.innerWidth > 820 ? Math.max(0, Math.round(side.getBoundingClientRect().right)) : 0); // on a phone the menu slides over the page
      setTop(bar() ? Math.round(bar().getBoundingClientRect().bottom) : 0);
    };
    measure();
    const ro = typeof ResizeObserver === "function" && side ? new ResizeObserver(measure) : null;
    if (side) ro?.observe(side);
    if (bar()) ro?.observe(bar());
    window.addEventListener("resize", measure);
    const onPick = (e) => {
      if (e.target.closest?.("[data-leaves-page]")) { onClose(); return; }
      const item = e.target.closest?.(".app-sidebar button, .app-sidebar a, .app-sidebar [role='button']");
      if (!item || item.classList.contains("sidebar-toggle")) return;
      const label = `${item.textContent} ${item.getAttribute("title") || ""} ${item.getAttribute("aria-label") || ""}`;
      if (!/workflows/i.test(label)) onClose();
    };
    document.addEventListener("click", onPick, true);
    return () => { ro?.disconnect(); window.removeEventListener("resize", measure); document.removeEventListener("click", onPick, true); };
  }, [onClose]);

  const strip = (w) => { const { stats, ...rest } = w; return rest; };
  // Every change starts from what the server holds now and is applied by id, which narrows the window for two quick changes or a second tab
  // to overwrite each other. It does not close it: the API has no version check, so a save between this read and this write is still lost.
  const persist = async (change) => {
    const fresh = (await (own ? api.getMyWorkflows() : api.getWorkflows())).workflows.map(strip);
    await (own ? api.saveMyWorkflows(change(fresh)) : api.saveWorkflows(change(fresh)));
    await load();
  };
  const [busyId, setBusyId] = useState("");
  const [askDelete, setAskDelete] = useState("");
  const act = async (id, change, done) => {
    setBusyId(id); setError("");
    try { await persist(change); flash(done); } catch (e) { flash(failText(e, "That did not save."), true); }
    setBusyId(""); setAskDelete("");
  };
  const shown = useMemo(() => {
    if (!meta) return [];
    const needle = find.trim().toLowerCase();
    return meta.workflows.filter((w) => (!plugin || meta.event_info[w.event]?.plugin === plugin) && (!needle || `${w.name} ${lineOf(w, meta)}`.toLowerCase().includes(needle)));
  }, [meta, plugin, find]);
  const totals = useMemo(() => {
    const all = meta?.workflows || [];
    return { on: all.filter((w) => w.enabled).length, runs: all.reduce((n, w) => n + (w.stats?.runs || 0), 0), waiting: all.reduce((n, w) => n + (w.stats?.waiting || 0), 0), failed: all.reduce((n, w) => n + (w.stats?.failed || 0), 0) };
  }, [meta]);
  const chosen = meta && sel ? meta.workflows.find((w) => w.id === sel) : null;
  const fromTemplate = (t) => ({ ...blankWorkflow(t.event), name: t.name, when: t.when || {}, do: JSON.parse(JSON.stringify(t.do)) });
  const editNew = (workflow) => { setEditing({ id: "", workflow }); setMode("edit"); };
  const edit = (w) => { setEditing({ id: w.id, workflow: JSON.parse(JSON.stringify(strip(w))) }); setMode("edit"); };
  const tabsNode = (
    <div className="wf-seg" role="tablist" aria-label="Workflows or activity">
      {[["workflows", `Workflows${meta?.workflows.length ? ` (${meta.workflows.length})` : ""}`], ["activity", "Activity"]].map(([k, label]) => (
        <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => { setTab(k); if (k === "activity") setSel(""); }}>{label}</button>
      ))}
    </div>
  );
  const headSlot = useHeadSlot();
  const wideHead = useWideHead();
  const inBar = Boolean(top && headSlot && wideHead && !inFlow); // the tabs sit in the app's top bar beside the page name; elsewhere they stay on the page
  const newButton = <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" aria-label="New workflow" onClick={() => setMode("start")}><Plus size={14} aria-hidden="true" /> New<span className="hide-mobile"> workflow</span></button>;
  const title = mode === "start" ? "New workflow" : mode === "edit" ? (editing?.id ? "Edit workflow" : "New workflow") : "Workflows";

  return (
    <div className="wf" role="dialog" aria-modal="false" aria-label="Workflows" style={{ left, top }}>
      <style>{css}</style>
      {top ? null : (
        <div className="wf-top">
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={inFlow ? back : onClose} aria-label={inFlow ? "Back to your workflows" : "Back"}><ArrowLeft size={14} aria-hidden="true" /> Back</button>
          <Workflow size={18} aria-hidden="true" />
          <h1 ref={heading} tabIndex={-1} style={{ margin: 0, fontSize: 17, fontWeight: 600, outline: "none" }}>{title}</h1>
          <span style={{ ...muted, flex: 1 }} className="hide-mobile">{inFlow ? "" : own ? "Your own workflows: when you log something in My territory, do something automatically." : "When something happens in Leads, Voice or Social, do something automatically."}</span>
          {!inFlow && canEdit && meta && meta.workflows.length ? newButton : null /* an empty page has one create button, in its card */}
          {/* No app is open behind this page (the home screen), so it carries its own chat: the first app the company has. */}
          {chatPlugin ? <GlobalAssistant plugin={chatPlugin} /> : null}
        </div>
      )}
      {chosen && tab === "workflows" && mode === "list" ? (
        <Drawer w={chosen} meta={meta} canEdit={canEdit} own={own} busy={busyId === chosen.id} askDelete={askDelete} setAskDelete={setAskDelete} flash={flash} top={top}
          onClose={() => { setSel(""); setAskDelete(""); }} onEdit={() => edit(chosen)}
          onToggle={(on) => act(chosen.id, (list) => list.map((x) => (x.id === chosen.id ? { ...x, enabled: on } : x)), `${chosen.name} is ${on ? "on" : "off"}.`)}
          onDuplicate={() => act(chosen.id, (list) => [...list, { ...JSON.parse(JSON.stringify(strip(chosen))), id: undefined, name: `${chosen.name} (copy)`.slice(0, 80), enabled: false }], `${chosen.name} copied. The copy is off.`)}
          onDelete={() => act(chosen.id, (list) => list.filter((x) => x.id !== chosen.id), `${chosen.name} deleted.`).then(() => setSel(""))}
          onSeeAll={() => { setRunsFor(chosen.id); setTab("activity"); setSel(""); }} />
      ) : null}
      <div className="wf-main" ref={mainRef} tabIndex={-1} style={{ outline: "none" }}>
        {top && inFlow ? (
          <div className="wf-row">
            <button type="button" className="wf-link" onClick={back}>Workflows</button><ChevronRight size={12} color="#9AA1AD" aria-hidden="true" />
            <span style={{ ...text, fontWeight: 600 }}>{title}</span>
          </div>
        ) : null}
        {error ? <div role="alert" style={{ ...muted, color: C.red }}>{error}</div> : null}
        {!meta ? <Loader compact label="Loading" /> : mode === "start" ? (
          <Start meta={meta} first={context?.from} canEdit={canEdit} onPick={(event) => editNew(own ? { ...blankWorkflow(event), do: [{ type: "action", action: "territory_follow_up", value: "", days: 7 }] } : blankWorkflow(event))} onTemplate={(t) => editNew(fromTemplate(t))} />
        ) : mode === "edit" ? (
          <WorkflowEditor meta={meta} initial={editing.workflow} canEdit={canEdit} onCancel={back}
            onSave={async (w) => { await persist((list) => (editing.id ? list.map((x) => (x.id === editing.id ? w : x)) : [...list, w])); back(); setTab("workflows"); flash(`${w.name || "Workflow"} saved.`); }} />
        ) : (
          <div>
            <div style={{ minWidth: 0, display: "grid", gap: 16 }}>
              <div className="wf-tools">
                {inBar ? createPortal(<div data-wf-tabs="" style={{ marginLeft: 14 }}>{tabsNode}</div>, headSlot) : tabsNode}
                {tab === "workflows" && meta.workflows.length ? (
                  <>
                    <label className="wf-search">
                      <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Search workflows</span>
                      <Search size={15} aria-hidden="true" />
                      <input className="ui-input" type="search" placeholder="Search workflows" value={find} onChange={(e) => setFind(e.target.value)} />
                    </label>
                    <div className="wf-seg" role="group" aria-label="Show workflows from">
                      {[["", "All"], ["leads", "Leads"], ["voice", "Voice"], ["social", "Social"]].map(([k, label]) => <button key={k || "all"} type="button" aria-pressed={plugin === k} onClick={() => setPlugin(k)}>{label}</button>)}
                    </div>
                  </>
                ) : null}
                {top && canEdit && meta.workflows.length ? <span style={{ marginLeft: "auto" }}>{newButton}</span> : null}
              </div>

              {tab === "workflows" && meta.workflows.length ? (
                <div className="wf-strip" role="group" aria-label="Workflows overview">
                  <div className="wf-stat"><span className="wf-stat-l">Working workflows</span><span className="wf-stat-v">{totals.on} <small>/ {meta.workflows.length}</small></span><span className="wf-stat-s">{meta.workflows.length - totals.on} switched off</span></div>
                  <div className="wf-stat"><span className="wf-stat-l">Total runs</span><span className="wf-stat-v">{totals.runs}</span><span className="wf-stat-s">Across all apps</span></div>
                  <div className="wf-stat"><span className="wf-stat-l">In progress</span><span className="wf-stat-v" style={totals.waiting ? { color: "#8A5A06" } : undefined}>{totals.waiting}</span><span className="wf-stat-s">Waiting on a step or approval</span></div>
                  <div className="wf-stat"><span className="wf-stat-l">Needs attention</span><span className="wf-stat-v" style={{ color: totals.failed ? "#B42318" : "#0F7B55" }}>{totals.failed}</span><span className="wf-stat-s">{totals.failed ? "Open a workflow to try again" : "All healthy"}</span></div>
                </div>
              ) : null}
              {own ? <OwnNote meta={meta} /> : <DailyLimit canEdit={canEdit} flash={flash} />}
              {tab === "workflows" ? (
                !meta.workflows.length ? (
                  <div className="wf-empty">
                    <h2>No workflows yet</h2>
                    <div style={{ ...muted, maxWidth: 520 }}>{own ? "Your own workflow starts when you log a visit, call, letter or note in My territory. It can plan a follow-up, add a note to the business, or remind you, after a wait if you like. It runs only for what you log yourself. Your administrator can see it and switch it off." : <>A workflow waits for one event, like a call ending or a reply arriving, then does the steps you set: move the lead, add a note, plan a follow-up, send an email. You can build one from nothing, or start from an example. It does nothing until you save it and switch it on.</>}</div>
                    {canEdit ? <button type="button" className="ui-btn ui-btn--primary" onClick={() => setMode("start")}><Plus size={14} /> Create a workflow</button> : <div style={muted}>{ownRefused || "Only people who can edit company settings can create one. Ask your administrator to set one up for you, or to give you that access."}</div>}
                    {canEdit && meta.templates.length ? (
                      <div className="wf-chips"><span style={muted}>Or start from an example:</span>{meta.templates.slice(0, 4).map((t) => <button key={t.id} type="button" title={t.about} onClick={() => editNew(fromTemplate(t))}>{t.name}</button>)}</div>
                    ) : null}
                  </div>
                ) : !shown.length ? (
                  <div className="wf-empty"><h2>No match</h2><div style={muted}>Try another word or app.</div></div>
                ) : ["leads", "voice", "social"].map((p) => {
                  const group = shown.filter((w) => meta.event_info[w.event]?.plugin === p);
                  if (!group.length) return null;
                  const LaneIcon = { leads: Users, voice: Mic, social: Share2 }[p];
                  return (
                    <div key={p} className="wf-lane">
                      <div className="wf-lane-h">
                        <span><span className="wf-lane-ic" aria-hidden="true"><LaneIcon size={13} /></span><h2>{PLUGIN_NAME[p]}</h2><span className="wf-lane-n">{group.length}</span></span>
                        <span className="wf-lane-w">{group.filter((x) => x.enabled).length} working</span>
                      </div>
                      <div className="wf-rows">
                        {group.map((w) => {
                          const st = w.stats || {};
                          const dot = healthOf(st);
                          const flip = (patch) => act(w.id, (list) => list.map((x) => (x.id === w.id ? { ...x, ...patch } : x)), `${w.name} is ${patch.enabled ? "on" : "off"}.`);
                          const pick = () => { setSel(sel === w.id ? "" : w.id); setAskDelete(""); };
                          return (
                            <div key={w.id} className="wf-r" role="button" tabIndex={0} aria-current={sel === w.id ? "true" : undefined} data-off={!w.enabled}
                              onClick={pick} onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); pick(); } }}>
                              <input type="checkbox" role="switch" className="wf-switch" checked={w.enabled} disabled={!canEdit || busyId === w.id || !!w.off_by_admin} aria-label={`Turn ${w.name} ${w.enabled ? "off" : "on"}`}
                                onClick={(e) => e.stopPropagation()} onChange={(e) => flip({ enabled: e.target.checked })} />
                              <span style={{ minWidth: 0 }}>
                                <b>{w.name}</b>
                                <span className="wf-runs-sub">
                                  {st.runs || 0} {st.runs === 1 ? "run" : "runs"}
                                  {st.waiting ? <span style={{ color: "#8A5A06", fontWeight: 500 }}> · {st.waiting} waiting</span> : null}
                                  {st.failed ? <span style={{ color: "#B42318", fontWeight: 500 }}> · {st.failed} failed</span> : null}
                                </span>
                              </span>
                              <FlowChips w={w} meta={meta} />
                              <span className={`wf-health${w.enabled && dot === "f" ? " wf-health--f" : w.enabled && dot === "w" ? " wf-health--w" : ""}`}>
                                <span className={`wf-dot${w.enabled ? (dot ? ` wf-dot--${dot}` : "") : " wf-dot--o"}`} aria-hidden="true" />
                                {w.off_by_admin ? "Off: by your administrator" : !w.enabled ? "Off" : dot === "f" ? "Failed" : dot === "w" ? "Waiting" : st.runs ? "OK" : "No runs yet"}{st.last ? ` · ${when(st.last)}` : ""}
                              </span>
                              <span className="wf-chev" aria-hidden="true"><ChevronRight size={15} /></span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })
              ) : <Activity meta={meta} workflowId={runsFor} setWorkflowId={setRunsFor} canEdit={canEdit} own={own} flash={flash} />}
              {tab === "workflows" && meta.advisor_workflows?.length ? <AdvisorFlows meta={meta} flash={flash} onChanged={load} /> : null}
            </div>
          </div>
        )}
      </div>
      {toast}
      {companyEdit && asking ? (
        <div role="presentation" style={{ position: "fixed", inset: 0, zIndex: 130, background: "rgba(18,20,28,.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
          <div role="alertdialog" aria-modal="true" aria-labelledby="wf-ap-title" aria-describedby="wf-ap-text" style={{ background: "#fff", borderRadius: 14, padding: 20, width: "min(440px, 100%)", fontFamily: FONT_BODY, color: C.ink, boxShadow: "0 16px 48px rgba(18,20,28,.3)" }}>
            <div id="wf-ap-title" style={{ fontSize: 15, fontWeight: 600 }}>{asking.workflow_name} needs your approval</div>
            <div id="wf-ap-text" style={{ fontSize: 13.5, lineHeight: 1.5, margin: "8px 0 0" }}>
              {asking.approval?.problem ? <span style={{ color: C.red }}>{asking.approval.problem}</span> : <>This will use up to <strong>{asking.approval?.credits} credits</strong>. {quoteLine(asking.approval)}</>}
            </div>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16 }}>
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => { setLater((l) => [...l, asking.id]); setAsking(null); }}>Later</button>
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => answer("decline", "Stopped. Nothing was spent.")}>Stop here</button>
              <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!!asking.approval?.problem} onClick={() => answer("approve", "Approved. The check is starting.")}>Approve and run{asking.approval?.credits ? ` (up to ${asking.approval.credits} credits)` : ""}</button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
