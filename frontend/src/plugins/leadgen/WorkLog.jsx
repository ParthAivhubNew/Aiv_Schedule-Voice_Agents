import React, { useEffect, useState } from "react";
import { ArrowUpRight, Check, ChevronRight, RotateCcw, X } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { actView, logOf, logSummary, msText, planRows } from "./workLogData";

const CSS = `
.wl{display:grid;gap:8px;font-family:${FONT_BODY};white-space:normal}
.wl-say{font-size:13px;line-height:1.5;color:var(--ui-ink,${C.ink})}
.wl-say--past{color:var(--ui-muted,${C.slate})}
.wl-rows{display:grid;gap:8px;border-left:2px solid var(--ui-line,#E3E6EF);margin-left:7px;padding-left:12px}
.wl-row{display:grid;grid-template-columns:18px minmax(0,1fr) auto;gap:8px;align-items:start;font-size:12.5px;line-height:1.4;animation:mo-rise .25s var(--mo-ease,ease) both}
.wl-ico{width:16px;height:16px;border-radius:99px;display:grid;place-items:center;margin-top:1px;flex:none}
.wl-ico--ok{background:${C.tealSoft};color:${C.teal}}
.wl-ico--bad{background:#FDEEE8;color:${C.red}}
.wl-ico--todo{border:1.5px dashed #C4CAD3}
.wl-ico--now{border:2px solid #CFE7E3;border-top-color:${C.teal};animation:wl-spin 1s linear infinite}
.wl-ico--stop{border:1.5px solid #C4CAD3;background:var(--ui-sunken,#F8FAFC)}
@keyframes wl-spin{to{transform:rotate(360deg)}}
.wl-title{font-weight:600;color:var(--ui-ink,${C.ink})}
.wl-arg{color:var(--ui-muted,${C.slate})}
.wl-res{display:block;color:var(--ui-muted,${C.slate});font-size:12px;margin-top:1px}
.wl-res--bad{color:${C.red}}
.wl-t{color:var(--ui-muted,#8A919C);font-size:11.5px;font-variant-numeric:tabular-nums;white-space:nowrap}
.wl-link{all:unset;cursor:pointer;color:${C.teal};font-size:11.5px;font-weight:600;display:inline-flex;align-items:center;gap:2px}
.wl-link:hover{text-decoration:underline}
.wl-link:focus-visible{outline:2px solid ${C.teal};outline-offset:2px;border-radius:3px}
.wl-detail{margin-top:5px;background:var(--ui-sunken,#F8FAFC);border:1px solid var(--ui-line,#E3E6EF);border-radius:8px;padding:7px 9px;font-size:11.8px;color:var(--ui-muted,${C.slate});display:grid;gap:3px}
.wl-detail b{color:var(--ui-ink,${C.ink});font-weight:600}
.wl-plan{border:1px solid var(--ui-line,#E3E6EF);border-radius:10px;padding:9px 11px;background:var(--ui-surface,#fff)}
.wl-plan-h{display:flex;justify-content:space-between;font-size:11.5px;font-weight:700;color:var(--ui-muted,${C.slate});margin-bottom:6px}
.wl-plan ol{margin:0;padding:0;list-style:none;display:grid;gap:5px;font-size:12.5px}
.wl-plan li{display:flex;gap:8px;align-items:center;color:var(--ui-ink,${C.ink})}
.wl-plan li[data-state="done"] span{color:var(--ui-muted,${C.slate});text-decoration:line-through;text-decoration-color:#B9C0CA}
.wl-plan li[data-state="now"] span{font-weight:600}
.wl-plan li[data-state="failed"] span{color:${C.red}}
.wl-fold{all:unset;box-sizing:border-box;cursor:pointer;justify-self:start;display:inline-flex;align-items:center;gap:6px;min-height:28px;margin-left:-8px;padding:3px 8px;font-size:12.5px;line-height:1.4;color:var(--ui-muted,${C.slate});border-radius:8px}
.wl-fold:hover,.wl-fold[aria-expanded="true"]:hover{background:var(--ui-sunken,#F1F3F8);color:var(--ui-ink,${C.ink})}
.wl-fold:focus-visible{outline:2px solid ${C.teal};outline-offset:1px}
.wl-fold:hover:not(:disabled),.wl-chip:hover:not(:disabled),.wl-link:hover:not(:disabled){box-shadow:none !important}
.wl-chev{transition:transform .2s var(--mo-ease,ease)}
.wl-chev[data-open="true"]{transform:rotate(90deg)}
.wl-fix{display:flex;justify-content:space-between;align-items:center;gap:8px;background:#FDEEE8;border:1px solid #F3CDBE;border-radius:10px;padding:8px 10px;font-size:12.5px;color:#7A2A0A}
.wl-status{display:flex;align-items:center;gap:10px;min-height:28px;font-family:${FONT_BODY};font-size:13px}
.wl-status-label{flex:1;min-width:0;display:flex;align-items:center;gap:8px}
.wl-status-label span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:500;background:linear-gradient(90deg,var(--ui-muted,#8A919C) 0%,var(--ui-ink,${C.ink}) 45%,var(--ui-muted,#8A919C) 90%);background-size:220% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;animation:wl-shine 2.2s linear infinite}
@keyframes wl-shine{from{background-position:120% 0}to{background-position:-120% 0}}
.wl-status-side{flex:none;display:flex;align-items:center;gap:4px;color:var(--ui-muted,${C.slate});font-size:12px}
.wl-status-time{font-variant-numeric:tabular-nums;min-width:22px;text-align:right}
.wl-sep{width:3px;height:3px;border-radius:99px;background:currentColor;opacity:.5;margin:0 4px}
.wl-chip{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:3px;padding:3px 8px;border-radius:99px;font-size:12px;font-weight:500;color:var(--ui-muted,${C.slate})}
.wl-chip:hover{background:var(--ui-sunken,#F1F3F8);color:var(--ui-ink,${C.ink})}
.wl-chip:focus-visible{outline:2px solid ${C.teal};outline-offset:1px}
.wl-stop{color:var(--ui-ink,${C.ink});border:1px solid var(--ui-line,#E3E6EF)}
.wl-stop i{width:7px;height:7px;border-radius:2px;background:currentColor;display:inline-block}
@media (prefers-reduced-motion:reduce){.wl-status-label span{animation:none;color:var(--ui-ink,${C.ink});background:none}.wl-row{animation:none}.wl-ico--now{animation-duration:3s}.wl-chev{transition:none}}
`;

const OPEN_KEY = "aivhub_steps_open";
const OPEN_EVENT = "aivhub:steps-open";
const readOpen = () => { try { return localStorage.getItem(OPEN_KEY) === "1"; } catch { return false; } };

// Outside, the chat looks like a plain chat; the steps in depth are one click away, and that choice is kept for the next answers.
export function useStepsOpen() {
  const [open, setOpenState] = useState(readOpen);
  useEffect(() => {
    const on = () => setOpenState(readOpen());
    window.addEventListener(OPEN_EVENT, on);
    return () => window.removeEventListener(OPEN_EVENT, on);
  }, []);
  const setOpen = (v) => {
    try { localStorage.setItem(OPEN_KEY, v ? "1" : "0"); } catch { /* kept for this visit only */ }
    setOpenState(v);
    window.dispatchEvent(new Event(OPEN_EVENT));
  };
  return [open, setOpen];
}

function Icon({ state }) {
  if (state === "done") return <span className="wl-ico wl-ico--ok" aria-label="Done"><Check size={11} strokeWidth={3} /></span>;
  if (state === "failed") return <span className="wl-ico wl-ico--bad" aria-label="Failed"><X size={11} strokeWidth={3} /></span>;
  if (state === "now") return <span className="wl-ico wl-ico--now" aria-label="Working" />;
  if (state === "stopped") return <span className="wl-ico wl-ico--stop" aria-label="Stopped" />;
  return <span className="wl-ico wl-ico--todo" aria-label="Not started" />;
}

function ActRow({ a, onShow, now }) {
  const [open, setOpen] = useState(false);
  const v = actView(a);
  const state = !a.done ? (now ? "now" : "stopped") : v.failed ? "failed" : "done";
  const canShow = v.open && onShow && onShow(v.open, true);
  const hasDetail = v.extra.length > 0;
  const elapsed = a.done ? msText(a.ms) : "";
  return (
    <li className="wl-row" data-state={state}>
      <Icon state={state} />
      <div style={{ minWidth: 0 }}>
        <span className="wl-title">{v.title}</span>{a.arg ? <span className="wl-arg"> · {a.arg}</span> : null}
        {state === "now" && a.steps?.length ? (
          <span className="wl-res">{a.steps.map((x) => x.label).join(" ✓ · ")} ✓ · {a.steps[a.steps.length - 1].label === "Built the search" ? "waiting for the database" : "working"}</span>
        ) : v.result || hasDetail || canShow || state === "stopped" ? (
          <span className={"wl-res" + (v.failed ? " wl-res--bad" : "")}>
            {state === "stopped" ? "Stopped before it finished" : v.result}
            {hasDetail ? <>{v.result ? " · " : ""}<button type="button" className="wl-link" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? "hide details" : "details"}</button></> : null}
            {canShow ? <>{v.result || hasDetail ? " · " : ""}<button type="button" className="wl-link" onClick={() => onShow(v.open)}>Show me <ArrowUpRight size={11} aria-hidden="true" /></button></> : null}
          </span>
        ) : null}
        {open && hasDetail ? (
          <div className="wl-detail">
            {v.extra.map((s, i) => <span key={i}><b>{s.label}</b>{s.detail ? `: ${s.detail}` : ""}{s.ms ? ` (${msText(s.ms)})` : ""}</span>)}
          </div>
        ) : null}
      </div>
      <span className="wl-t">{elapsed}</span>
    </li>
  );
}

function Rows({ items, onShow, now, pastSay }) {
  const out = [];
  let run = [];
  const flush = () => { if (run.length) { out.push(<ol key={`r${out.length}`} className="wl-rows" style={{ listStyle: "none", margin: 0 }}>{run}</ol>); run = []; } };
  items.forEach((x, i) => {
    if (x.kind === "say") { flush(); out.push(<div key={`s${i}`} className={"wl-say" + (pastSay ? " wl-say--past" : "")}>{x.text}</div>); }
    else run.push(<ActRow key={x.id || i} a={x} onShow={onShow} now={now} />);
  });
  flush();
  return out;
}

export function PlanList({ log }) {
  const rows = planRows(log);
  if (rows.length < 2) return null;
  const done = rows.filter((r) => r.state === "done").length;
  return (
    <div className="wl-plan" role="group" aria-label="Plan">
      <div className="wl-plan-h"><span>Plan</span><span>{done} of {rows.length} done</span></div>
      <ol>{rows.map((r) => <li key={r.id} data-state={r.state}><Icon state={r.state} /><span>{r.label}</span></li>)}</ol>
    </div>
  );
}

function Depth({ log, onShow, now = false, pastSay = false }) {
  const lead = log.items[0]?.kind === "say" ? log.items[0] : null;
  return (
    <>
      {lead ? <div className={"wl-say" + (pastSay ? " wl-say--past" : "")}>{lead.text}</div> : null}
      <PlanList log={log} />
      <Rows items={lead ? log.items.slice(1) : log.items} onShow={onShow} now={now} pastSay={pastSay} />
    </>
  );
}

// While the AI works: what it said it would do, the checklist, and each action as it starts and finishes.
export function LiveLog({ log, onShow }) {
  if (!log || (!log.items.length && log.plan.length < 2)) return null;
  return (
    <div className="wl wl-live" aria-live="polite">
      <style>{CSS}</style>
      <Depth log={log} onShow={onShow} now />
    </div>
  );
}

// The one line shown while the AI works: what it is doing now, how long, the steps (one click) and Stop.
export function StatusLine({ label, elapsed, log, open, onToggle, onStop, spinner }) {
  const n = (log?.items || []).filter((x) => x.kind === "act").length;
  const canOpen = n > 0 || (log?.plan || []).length > 1;
  return (
    <div className="wl-status" role="status" aria-live="polite">
      <style>{CSS}</style>
      <div className="wl-status-label">{spinner}<span>{label}</span></div>
      <div className="wl-status-side">
        <span className="wl-status-time">{elapsed}s</span>
        {canOpen ? (
          <>
            <i className="wl-sep" aria-hidden="true" />
            <button type="button" className="wl-chip" aria-expanded={open} onClick={() => onToggle(!open)}>
              {open ? "Hide steps" : `${n} ${n === 1 ? "step" : "steps"}`}
              <ChevronRight size={12} className="wl-chev" data-open={open} aria-hidden="true" />
            </button>
          </>
        ) : null}
        <button type="button" className="wl-chip wl-stop" onClick={onStop} aria-label="Stop the answer"><i aria-hidden="true" /> Stop</button>
      </div>
    </div>
  );
}

// What a search took from the balance, said beside the time it took. Nothing is said for a free answer.
export function usedLine(charged) {
  const n = Number(charged) || 0;
  return n > 0 ? `${n} ${n === 1 ? "credit" : "credits"} used` : "";
}

// Under a finished answer: one quiet line, like a plain chat; opened, the full log with the checklist, details, Show me and times.
export function WorkLog({ message, onShow, onRetry, busy }) {
  const log = logOf(message);
  const sum = logSummary(log, message?.tookMs);
  const [open, setOpen] = useStepsOpen();
  if (!sum.steps) return null;
  const failedAct = log.items.find((x) => x.kind === "act" && actView(x).failed && x.retry);
  return (
    <div className="wl" style={{ marginBottom: 6 }}>
      <style>{CSS}</style>
      <button type="button" className="wl-fold" aria-expanded={open} title={open ? "Hide the steps" : "Show the steps"} onClick={() => setOpen(!open)}>
        <span>
          {sum.time ? `Worked for ${sum.time}` : "What I did"} · {sum.steps} {sum.steps === 1 ? "step" : "steps"}
          {sum.failed ? <span style={{ color: C.red }}> · {sum.note}</span> : sum.note !== "all done" ? ` · ${sum.note}` : null}
          {usedLine(message?.charged) ? ` · ${usedLine(message.charged)}` : null}
        </span>
        <ChevronRight size={13} className="wl-chev" data-open={open} aria-hidden="true" />
      </button>
      {open ? <Depth log={log} onShow={onShow} pastSay /> : null}
      {failedAct && onRetry ? (
        <div className="wl-fix">
          <span>{failedAct.label} did not finish.</span>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ background: "#fff" }} disabled={busy} onClick={() => onRetry(failedAct)}>
            <RotateCcw size={13} aria-hidden="true" /> Retry this step
          </button>
        </div>
      ) : null}
    </div>
  );
}
