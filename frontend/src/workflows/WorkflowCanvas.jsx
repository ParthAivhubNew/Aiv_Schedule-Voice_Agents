import React, { useEffect, useMemo, useRef, useState } from "react";
import { CircleSlash, Clock, GitBranch, LayoutGrid, Plus, Send } from "lucide-react";
import { blockText, canMoveTo, childId, conditionText, LIST_ACTIONS } from "./workflowModel";
import { NODE, autoLayout, buildGraph, hasOwnPlaces, placeOf } from "./workflowLayout";

// The canvas: every step is a card that can sit anywhere. The lines between cards follow the order the steps run in, so a card can be dragged
// wherever there is room and the flow stays connected. Drop a card on a "+" point to run it at that point instead.

export const canvasCss = `
.wb-canvas{grid-column:1;grid-row:2;min-width:0;min-height:560px;max-height:calc(100vh - 120px);overflow:auto;position:relative;background-color:var(--ui-sunken,#F8F9FB);background-image:radial-gradient(var(--ui-line,#D5DBE3) 1.2px,transparent 1.2px);background-size:20px 20px;border:1px solid var(--ui-line,#E3E6EB);border-radius:14px}
.wb-board{position:relative;margin:0 auto}
.wb-lines{position:absolute;inset:0;pointer-events:none;overflow:visible}
.wb-lines path{fill:none;stroke:var(--ui-line-strong,#B8C0CC);stroke-width:1.6}
.wb-lines .wb-arrow{fill:var(--ui-line-strong,#B8C0CC)}
.wb-elabel{position:absolute;transform:translate(-50%,0);font-size:12px;font-weight:700;padding:2px 10px;border-radius:99px;background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151);pointer-events:none;white-space:nowrap}
.wb-elabel--y{background:#DDF5EA;color:#0F7B55}
.wb-n{position:absolute;touch-action:none;user-select:none}
.wb-n[data-live="true"]{z-index:8;filter:drop-shadow(0 10px 18px rgba(16,24,40,.18))}
.wb-node{all:unset;box-sizing:border-box;width:100%;height:100%;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;padding:12px 14px;box-shadow:0 1px 2px rgba(16,24,40,.05);cursor:grab;display:flex;align-items:flex-start;gap:11px;overflow:hidden;transition:border-color .15s,box-shadow .15s}
.wb-n[data-live="true"] .wb-node{cursor:grabbing}
.wb-node:hover{border-color:var(--ui-line-strong,#CBD1D9)}
.wb-node:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-node[aria-current="true"]{border-color:var(--ui-accent,#3457D5);box-shadow:0 0 0 2px var(--ui-accent,#3457D5)}
.wb-node[data-bad="true"]{border-color:var(--ui-bad,#B4390A)}
.wb-node[data-bad="true"][aria-current="true"]{box-shadow:0 0 0 2px var(--ui-bad,#B4390A)}
.wb-node[data-sim="active"]{border-color:var(--ui-accent,#3457D5);box-shadow:0 0 0 3px var(--ui-accent-soft,#DCE4FC)}
.wb-node[data-sim="passed"]{border-color:#0F7B55}
.wb-node[data-sim="failed"]{border-color:var(--ui-bad,#B4390A)}
.wb-node[data-sim="skipped"]{opacity:.5;border-style:dashed}
.wb-node[data-sim="idle"]{opacity:.65}
.wb-ni{width:32px;height:32px;border-radius:8px;background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent,#3457D5);display:grid;place-items:center;flex:none}
.wb-ni--t{background:#14262D;color:#8CF0D0}
.wb-ni--l{background:#FEF3C7;color:#B45309}
.wb-ni--s{background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151)}
.wb-nb{flex:1;min-width:0}
.wb-nt{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:13.5px;font-weight:600}
.wb-nt>span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.wb-nbad{font-size:11px;font-weight:600;color:#B42318;background:#FDE4E1;padding:1px 7px;border-radius:99px;flex:none}
.wb-ns{font-size:12.5px;color:var(--ui-muted,#6B7280);margin-top:2px;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
.wb-sim{font-size:11px;font-weight:600;padding:1px 7px;border-radius:99px;flex:none;background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151);white-space:nowrap}
.wb-sim--active{background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent,#3457D5)}
.wb-sim--passed{background:#DDF5EA;color:#0F7B55}
.wb-sim--failed{background:#FDE4E1;color:#B42318}
.wb-plus{position:absolute;z-index:3;width:24px;height:24px}
.wb-plus>button{all:unset;box-sizing:border-box;cursor:pointer;width:24px;height:24px;border-radius:50%;border:1.5px solid var(--ui-line-strong,#CBD1D9);background:var(--ui-surface,#fff);display:grid;place-items:center;color:var(--ui-ink-2,#374151)}
.wb-plus>button:hover,.wb-plus>button[aria-expanded="true"]{border-color:var(--ui-accent,#3457D5);background:var(--ui-accent,#3457D5);color:#fff}
.wb-plus>button:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-plus[data-near="true"]{z-index:9}
.wb-plus[data-near="true"]>button{background:var(--ui-accent,#3457D5);border-color:var(--ui-accent,#3457D5);color:#fff;box-shadow:0 0 0 6px var(--ui-accent-soft,#DCE4FC)}
.wb-plus[data-near="true"]::after{content:"Drop to run it here";position:absolute;left:34px;top:2px;font-size:12px;font-weight:600;color:var(--ui-accent,#3457D5);white-space:nowrap}
.wb-menu{position:absolute;top:32px;left:50%;transform:translateX(-50%);z-index:12;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:12px;box-shadow:0 8px 24px rgba(16,24,40,.14);padding:6px;width:min(260px,86vw);display:grid;gap:1px}
.wb-opt{all:unset;box-sizing:border-box;cursor:pointer;display:flex;gap:10px;align-items:center;padding:9px 10px;border-radius:8px;font-size:14px;font-weight:500}
.wb-opt:hover,.wb-opt:focus-visible{background:var(--ui-hover,#F0F2F5)}
.wb-opt small{display:block;color:var(--ui-muted,#6B7280);font-size:12px;font-weight:400}
.wb-tidy{position:sticky;top:10px;float:right;margin:10px 10px 0 0;z-index:10;display:flex;align-items:center;gap:6px}
.wb-banner{position:sticky;top:0;z-index:11;margin:10px;padding:9px 12px;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;display:flex;gap:10px;align-items:center;justify-content:space-between;font-size:13px;box-shadow:0 2px 8px rgba(16,24,40,.06)}
.wb-banner div{min-width:0}.wb-banner strong{display:block}.wb-banner span{display:block;color:var(--ui-muted,#6B7280);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wb-trav{position:absolute;z-index:20;pointer-events:none;display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;background:#14262D;color:#fff;border:2px solid #8CF0D0;box-shadow:0 10px 24px rgba(15,23,26,.28);font-size:12px;font-weight:600;white-space:nowrap;transform:translate(-50%,-100%);transition:left .55s cubic-bezier(.22,1,.36,1),top .55s cubic-bezier(.22,1,.36,1)}
.wb-trav i{width:8px;height:8px;border-radius:50%;background:#8CF0D0;flex:none}
.wb-lines path[data-lane="taken"]{stroke:#0F7B55;stroke-width:2.4}
.wb-lines path[data-lane="dimmed"]{opacity:.25;stroke-dasharray:5 5}
.wb-elabel[data-lane="taken"]{background:#0F7B55;color:#fff}
.wb-elabel[data-lane="dimmed"]{opacity:.4}
.wb-note{font-size:12.5px;color:var(--ui-muted,#6B7280);text-align:center;max-width:300px}
@media (max-width:1000px){.wb-canvas{min-height:420px;max-height:70vh}}
@media (prefers-reduced-motion:reduce){.wb-node{transition:none}}
`;

export const ADD = [
  ["action", "Do something", "Move a lead, add a note, send an email, plan a follow-up", Send],
  ["wait", "Wait a while", "Pause for hours or days, then carry on", Clock],
  ["if", "If / else", "Do different things depending on the company", GitBranch],
  ["stop", "Stop here", "Ends the whole workflow for this company", CircleSlash],
];
const ICON = { action: Send, wait: Clock, if: GitBranch, stop: CircleSlash };
const ICON_CLASS = { action: "", wait: " wb-ni--l", if: " wb-ni--l", stop: " wb-ni--s" };

export function nodeTitle(b, meta) {
  if (b.type === "wait") return "Wait";
  if (b.type === "stop") return "Stop here";
  if (b.type === "if") return "If / else";
  return meta.actions[b.action] || b.action;
}

function nodeSummary(b, meta) {
  if (b.type === "wait") return `${blockText(b, meta).replace(/^Wait /, "")}, then carry on`;
  if (b.type === "stop") return "Ends the whole workflow for this company.";
  if (b.type === "if") return conditionText(b.cond, meta);
  const v = String(b.value || "").trim();
  if (b.action === "set_stage") return v ? `to ${v.replace(/_/g, " ")}` : "Choose a stage";
  if (b.action === "add_dnc") return "Stops every app from contacting them again.";
  if (LIST_ACTIONS.includes(b.action)) return v || "The list behind the event";
  if (b.action === "territory_follow_up") return `due in ${b.days ?? 7} ${(b.days ?? 7) === 1 ? "day" : "days"}`;
  if (b.action === "follow_up") return `in ${b.days ?? 1} ${(b.days ?? 1) === 1 ? "day" : "days"}${v ? `: ${v}` : ""}`;
  if (b.action === "send_email") return b.subject || v || "Not filled in yet";
  return v || "Not filled in yet";
}

// The + on a line: opens the list of things that can go there.
function AddPoint({ slot, last, depth, near, onPick, noIf }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") { e.preventDefault(); setOpen(false); } };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="wb-plus" ref={box} data-near={near ? "true" : undefined} style={{ left: slot.x - 12, top: slot.y - 12 }}>
      <button type="button" aria-label="Add a step here" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen((v) => !v)}><Plus size={14} /></button>
      {open ? (
        <div className="wb-menu" role="menu">
          {ADD.filter(([k]) => (k !== "if" || (depth < 2 && !noIf)) && (k !== "stop" || last)).map(([k, label, hint, Ico]) => (
            <button key={k} type="button" role="menuitem" className="wb-opt" onClick={() => { setOpen(false); onPick(slot.container, k, slot.index); }}>
              <Ico size={15} aria-hidden="true" /><span>{label}<small>{noIf && k === "action" ? "Plan a follow-up, add a note to the business, or remind you" : noIf && k === "stop" ? "Ends the workflow here" : hint}</small></span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

const SNAP = 60; // how close a dropped card has to be to a "+" to run at that point

export function Canvas({ w, meta, sel, selected, issues, sim, trigger, banner, run, onSelect, onInsert, onMove, onReorder, onTidy }) {
  const wrap = useRef(null);
  const press = useRef(null);
  const [vw, setVw] = useState(900);
  const [live, setLive] = useState(null); // {id, x, y}: the card being dragged
  const [near, setNear] = useState(null); // the "+" it would drop on

  useEffect(() => {
    const el = wrap.current;
    if (!el) return undefined;
    const measure = () => setVw(el.clientWidth);
    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const auto = useMemo(() => autoLayout(w.do), [w.do]);
  const shift = Math.max(NODE.pad, (vw - auto.width) / 2);
  const at = (id) => (live && live.id === id ? { x: live.x, y: live.y } : placeOf(w, id, auto, shift));
  const g = buildGraph(w, at, auto, shift);

  // While a test plays: the card the company is at (it travels from card to card), and which path of each if it took.
  const here = run ? (run.cursor < 0 ? { id: "trigger", day: 0 } : run.entries[run.cursor]) : null;
  const chosen = {};
  if (run) run.entries.slice(0, run.cursor + 1).forEach((e) => { if (e.kind === "if") chosen[e.id] = e.branch; });
  const lane = (tag) => {
    if (!tag) return undefined;
    const cut = tag.lastIndexOf("/");
    const mine = chosen[tag.slice(0, cut)];
    return mine === undefined ? undefined : mine === tag.slice(cut + 1) ? "taken" : "dimmed";
  };

  const list = [{ id: "trigger", kind: "trigger" }];
  const walk = (blocks, container) => blocks.forEach((b, i) => { const id = childId(container, i); list.push({ id, b }); if (b.type === "if") { walk(b.then || [], `${id}/then`); walk(b.else || [], `${id}/else`); } });
  walk(w.do, "");

  const nearest = (x, y, id) => {
    let best = null;
    let bd = SNAP;
    g.slots.forEach((s) => {
      if (id === "trigger" || !canMoveTo(w.do, id, s.container, s.index)) return;
      const d = Math.hypot(s.x - x, s.y - y);
      if (d < bd) { bd = d; best = s; }
    });
    return best;
  };

  const down = (e, id) => {
    if (e.button !== 0) return;
    const p = at(id);
    press.current = { id, px: e.clientX, py: e.clientY, x0: p.x, y0: p.y, moved: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e) => {
    const s = press.current;
    if (!s) return;
    const dx = e.clientX - s.px;
    const dy = e.clientY - s.py;
    if (!s.moved && Math.hypot(dx, dy) < 5) return;
    s.moved = true;
    const x = Math.max(0, s.x0 + dx);
    const y = Math.max(0, s.y0 + dy);
    setLive({ id: s.id, x, y });
    setNear(nearest(x + NODE.w / 2, y, s.id));
    const c = wrap.current; // near the edge of the canvas it scrolls, so there is always room to go on
    if (c) { const r = c.getBoundingClientRect(); if (e.clientY > r.bottom - 40) c.scrollTop += 16; else if (e.clientY < r.top + 40) c.scrollTop -= 16; if (e.clientX > r.right - 40) c.scrollLeft += 16; else if (e.clientX < r.left + 40) c.scrollLeft -= 16; }
  };
  const up = (e) => {
    const s = press.current;
    press.current = null;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
    if (!s) return;
    if (!s.moved) { onSelect(s.id); return; }
    const l = live || { x: s.x0, y: s.y0 };
    const hit = near;
    setLive(null); setNear(null);
    if (hit && s.id !== "trigger") onReorder(s.id, hit.container, hit.index);
    else onMove(s.id, { x: Math.round(l.x), y: Math.round(l.y) });
  };

  const depthOf = (container) => container.split("/").filter((x) => x === "then" || x === "else").length;
  const lengthOf = (container) => {
    if (!container) return w.do.length;
    const parts = container.split("/");
    const k = parts.pop();
    let node = w.do;
    for (let i = 0; i < parts.length; i += 2) { const b = node[Number(parts[i])]; node = i + 1 < parts.length ? b[parts[i + 1]] : b; }
    return (node[k] || []).length;
  };

  return (
    <div className="wb-canvas" ref={wrap} role="region" aria-label="The steps of this workflow">
      {banner}
      {hasOwnPlaces(w) ? <div className="wb-tidy"><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => { onTidy(); wrap.current?.scrollTo({ top: 0, left: 0 }); }} title="Put every card back in a neat column"><LayoutGrid size={13} aria-hidden="true" /> Tidy up</button></div> : null}
      <div className="wb-board" style={{ width: Math.max(g.width, vw - 2), height: Math.max(g.height, 520) }}>
        <svg className="wb-lines" width="100%" height="100%" aria-hidden="true">
          <defs><marker id="wb-arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path className="wb-arrow" d="M0 0 L8 4 L0 8 z" stroke="none" /></marker></defs>
          {g.edges.map((e, i) => {
            const d = Math.max(22, Math.abs(e.to.y - e.from.y) / 2);
            return <path key={i} data-lane={lane(e.tag)} d={`M${e.from.x} ${e.from.y} C${e.from.x} ${e.from.y + d} ${e.to.x} ${e.to.y - d} ${e.to.x} ${e.to.y}`} markerEnd="url(#wb-arr)" />;
          })}
        </svg>
        {g.edges.filter((e) => e.label).map((e, i) => <span key={i} className={`wb-elabel${e.label === "Yes" ? " wb-elabel--y" : ""}`} data-lane={lane(e.tag)} style={{ left: e.from.x + (e.to.x - e.from.x) * 0.3 + (e.to.x === e.from.x ? 0 : (e.to.x > e.from.x ? 22 : -22)), top: e.from.y + 10 }}>{e.label}</span>)}
        {list.map(({ id, b }) => {
          const p = at(id);
          const bad = issues.get(id);
          const s = sim(id);
          const Icon = b ? ICON[b.type] || Send : null;
          return (
            <div key={id} className="wb-n" data-live={live?.id === id ? "true" : undefined} style={{ left: p.x, top: p.y, width: NODE.w, height: NODE.h }}>
              <button type="button" className="wb-node" data-bad={bad ? "true" : undefined} data-sim={s?.state} aria-current={selected && sel === id ? "true" : undefined}
                onPointerDown={(e) => down(e, id)} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
                onClick={(e) => { if (e.detail === 0) onSelect(id); }}>
                {b ? <span className={`wb-ni${ICON_CLASS[b.type] ?? ""}`} aria-hidden="true"><Icon size={16} /></span> : <span className="wb-ni wb-ni--t" aria-hidden="true">{trigger.icon}</span>}
                <span className="wb-nb">
                  <span className="wb-nt"><span>{b ? nodeTitle(b, meta) : trigger.title}</span>{s?.badge ? <span className={`wb-sim wb-sim--${s.state}`}>{s.badge}</span> : bad ? <span className="wb-nbad">Needs setup</span> : null}</span>
                  <span className="wb-ns" style={{ display: "-webkit-box" }}>{b ? nodeSummary(b, meta) : trigger.summary}</span>
                </span>
              </button>
            </div>
          );
        })}
        {here ? (() => { const p = at(here.id); return <div className="wb-trav" aria-hidden="true" style={{ left: p.x + NODE.w / 2, top: p.y - 6 }}><i />{run.name} · Day {here.day}</div>; })() : null}
        {g.slots.map((s) => (
          <AddPoint key={`${s.container}#${s.index}`} slot={s} depth={depthOf(s.container)} last={s.index === lengthOf(s.container)} near={near && near.container === s.container && near.index === s.index} onPick={onInsert} noIf={!!meta.own} />
        ))}
      </div>
    </div>
  );
}
