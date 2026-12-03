import React, { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, CircleSlash, Clock, GitBranch, Plus, Send, X, Zap } from "lucide-react";
import { api } from "../api/apiClient";
import { Spinner } from "../app/Loader";
import { C, FONT_BODY } from "../tokens";
import { PLUGIN_NAME, blankAction, blockText, conditionText, opLabel, problem } from "./workflowModel";

// The builder reads like a sentence: "When [a call ends] [no answer]", then each step as "Then [do this]", with a + between steps to put another in,
// and the two paths of an if side by side. Anyone can build a whole workflow from nothing here: every event, filter and step the server knows is
// offered, and the panel on the right says in plain words what the workflow will do and what is still missing.

export const editorCss = `
.wb{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:20px 32px;align-items:start;width:100%;max-width:1180px;margin:0 auto;font-family:${FONT_BODY};color:var(--ui-ink,#111827)}
.wb-main{min-width:0;max-width:700px;width:100%}
.wb-side{position:sticky;top:76px;display:grid;gap:14px;min-width:0}
.wb-name{width:100%;border:0;border-bottom:1px solid transparent;background:none;font:700 24px/1.3 ${FONT_BODY};letter-spacing:-.02em;color:var(--ui-ink,#111827);padding:4px 0;margin-bottom:6px;border-radius:0}
.wb-name:hover{border-bottom-color:var(--ui-line,#E3E6EB)}.wb-name:focus{outline:none;border-bottom-color:var(--ui-accent,#3457D5)}
.wb-block{display:flex;gap:12px;padding:14px 0 0}
.wb-ic{width:28px;height:28px;border-radius:8px;background:var(--ui-hover,#F0F2F5);display:grid;place-items:center;flex:none;margin-top:2px;color:var(--ui-ink-2,#374151)}
.wb-block--trigger .wb-ic{background:var(--ui-ink,#111827);color:#fff}
.wb-bd{flex:1;min-width:0;border-bottom:1px solid var(--ui-line,#E3E6EB);padding-bottom:14px;display:flex;gap:8px;align-items:flex-start}
.wb-bd>.wb-body{flex:1;min-width:0}
.wb-tools{display:flex;gap:2px;opacity:0;transition:opacity .1s}
.wb-block:hover .wb-tools,.wb-block:focus-within .wb-tools{opacity:1}
.wb-ib{all:unset;box-sizing:border-box;cursor:pointer;width:28px;height:28px;border-radius:6px;display:grid;place-items:center;color:var(--ui-muted,#6B7280)}
.wb-ib:hover{background:var(--ui-hover,#F0F2F5);color:var(--ui-ink,#111827)}.wb-ib:focus-visible{outline:2px solid var(--ui-accent,#3457D5)}
.wb-ib:disabled{opacity:.3;cursor:default}
.wb-sent{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;font-size:16px;line-height:1.9}
.wb-sent b{font-weight:600}
.wb-sent--s{font-size:14px;line-height:1.9;padding-top:2px}
.wb-tk{appearance:none;-webkit-appearance:none;border:0;background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent-ink,#26409E);font:600 14.5px ${FONT_BODY};border-radius:8px;padding:3px 26px 3px 10px;min-height:32px;max-width:100%;cursor:pointer;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6' fill='none' stroke='%2326409E' stroke-width='1.6'%3E%3Cpath d='m1 1 4 4 4-4'/%3E%3C/svg%3E");background-repeat:no-repeat;background-position:right 9px center}
input.wb-tk{background-image:none;padding:3px 10px;cursor:text;width:150px}
input.wb-tk[type=number]{width:70px}
.wb-tk:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-msg{width:100%;margin-top:6px;border:1px solid var(--ui-line,#E3E6EB);background:var(--ui-surface,#fff);border-radius:10px;padding:9px 12px;min-height:62px;resize:vertical;font:14px/1.5 ${FONT_BODY};color:var(--ui-ink,#111827)}
.wb-msg:focus{outline:2px solid var(--ui-accent,#3457D5);outline-offset:1px}
.wb-ins{display:flex;justify-content:center;height:8px;position:relative}
.wb-ins>button{all:unset;box-sizing:border-box;cursor:pointer;position:absolute;top:-8px;width:22px;height:22px;border-radius:50%;border:1px solid var(--ui-line-strong,#CBD1D9);background:var(--ui-surface,#fff);display:grid;place-items:center;opacity:.4;z-index:2;color:var(--ui-ink-2,#374151)}
.wb-ins:hover>button,.wb-ins>button:focus-visible,.wb-ins>button[aria-expanded="true"]{opacity:1}
.wb-ins>button:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-menu{position:absolute;top:18px;z-index:6;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:12px;box-shadow:0 8px 24px rgba(16,24,40,.14);padding:6px;width:250px;display:grid;gap:1px}
.wb-opt{all:unset;box-sizing:border-box;cursor:pointer;display:flex;gap:10px;align-items:center;padding:9px 10px;border-radius:8px;font-size:14px;font-weight:500}
.wb-opt:hover,.wb-opt:focus-visible{background:var(--ui-hover,#F0F2F5)}
.wb-opt small{display:block;color:var(--ui-muted,#6B7280);font-size:12px;font-weight:400}
.wb-br{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:10px}
.wb-br>div{background:var(--ui-sunken,#F8F9FB);border-radius:12px;padding:4px 12px 12px;min-width:0}
.wb-br h3{font-size:12px;color:var(--ui-muted,#6B7280);margin:10px 0 0;font-weight:600}
.wb-br .wb-block{padding-top:10px}.wb-br .wb-bd{border-bottom:0;padding-bottom:4px;position:relative}.wb-br .wb-sent{font-size:14px}
.wb-br .wb-ic{display:none}.wb-br .wb-block{gap:0}
.wb-br .wb-tools{position:absolute;top:-4px;right:0;background:var(--ui-sunken,#F8F9FB);border-radius:8px}
.wb-addrow{display:flex;gap:6px;flex-wrap:wrap;padding:14px 0 0 40px;align-items:center}
.wb-card{background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:14px;padding:16px;display:grid;gap:10px}
.wb-card h2{margin:0;font-size:14px;font-weight:700}
.wb-tl{display:grid;border-left:2px solid var(--ui-line,#E3E6EB);margin-left:6px;padding-left:14px}
.wb-tl>div{position:relative;padding:5px 0;font-size:13px}
.wb-tl>div::before{content:"";position:absolute;left:-20px;top:11px;width:8px;height:8px;border-radius:50%;background:var(--ui-accent,#3457D5)}
.wb-tl i{font-style:normal;color:var(--ui-muted,#6B7280);font-size:12px;display:block}
.wb-bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.wb-hint{font-size:13px;color:var(--ui-muted,#6B7280)}
.wb-result{background:var(--ui-accent-soft,#EEF2FE);border-radius:14px;padding:14px 16px;display:grid;gap:8px}
@media (max-width:1000px){
  .wb{grid-template-columns:minmax(0,1fr)}
  .wb-side{display:contents}
  .wb-main{order:-1}
  .wb-bar{order:3;position:sticky;bottom:0;z-index:2;margin:0 -12px;padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:var(--ui-surface,#fff);border-top:1px solid var(--ui-line,#E3E6EB);box-shadow:0 -4px 12px rgba(16,24,40,.06)}
  .wb-bar .wb-hint{flex:1 1 100%;order:-1}
  .wb-bar .ui-btn--primary{flex:1 1 auto}
  .wb-tools{opacity:1}
}
@media (max-width:640px){.wb-br{grid-template-columns:1fr}.wb-addrow{padding-left:0}.wb-ib{width:40px;height:40px}.wb-tk{min-height:40px}}
@media (prefers-reduced-motion:reduce){.wb *{transition:none!important}}
`;

const muted = { fontFamily: FONT_BODY, fontSize: 13, color: C.slate };

export function Select({ value, onChange, children, label, style }) {
  return <select className="ui-input" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} style={{ minWidth: 0, ...style }}>{children}</select>;
}

// A choice that reads as a word in the sentence.
function Pick({ value, onChange, label, children }) {
  return <select className="wb-tk" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>{children}</select>;
}

const newBlock = (type) => (type === "wait" ? { type: "wait", hours: 24 } : type === "stop" ? { type: "stop" }
  : type === "if" ? { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [blankAction()], else: [] } : blankAction());

const ADD = [
  ["action", "Do something", "Move a lead, add a note, send an email, plan a follow-up", Send],
  ["wait", "Wait a while", "Pause for hours or days, then carry on", Clock],
  ["if", "If / else", "Do different things depending on the company", GitBranch],
  ["stop", "Stop here", "Nothing after this runs for the company", CircleSlash],
];

function ConditionEditor({ cond, onChange, meta, label, lead = "" }) {
  const spec = meta.condition_fields[cond.field] || {};
  const setField = (field) => { const s = meta.condition_fields[field]; onChange({ field, op: s.ops[0], value: s.values ? s.values[0] : "" }); };
  return (
    <>
      {lead ? <b>{lead}</b> : null}
      <Pick label={`${label}: what to check`} value={cond.field} onChange={setField}>{Object.entries(meta.condition_fields).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Pick>
      <Pick label={`${label}: how to compare`} value={cond.op} onChange={(op) => onChange({ ...cond, op })}>{(spec.ops || []).map((o) => <option key={o} value={o}>{opLabel(o)}</option>)}</Pick>
      {spec.values ? (
        <Pick label={`${label}: value`} value={cond.value} onChange={(value) => onChange({ ...cond, value })}>{spec.values.map((v) => <option key={v} value={v}>{v.replace(/_/g, " ")}</option>)}</Pick>
      ) : <input className="wb-tk" aria-label={`${label}: value`} placeholder={cond.field === "in_list" ? "List name" : "Text to look for"} value={cond.value} onChange={(e) => onChange({ ...cond, value: e.target.value })} />}
    </>
  );
}

const ICON = { action: Send, wait: Clock, if: GitBranch, stop: CircleSlash };

function Step({ block, onChange, onRemove, onMove, first, last, meta, depth, index }) {
  const set = (patch) => onChange({ ...block, ...patch });
  const Icon = ICON[block.type] || Send;
  const tools = (
    <span className="wb-tools">
      <button type="button" className="wb-ib" aria-label={`Move step ${index + 1} up`} disabled={first} onClick={() => onMove(-1)}><ArrowUp size={14} /></button>
      <button type="button" className="wb-ib" aria-label={`Move step ${index + 1} down`} disabled={last} onClick={() => onMove(1)}><ArrowDown size={14} /></button>
      <button type="button" className="wb-ib" aria-label={`Remove step ${index + 1}`} onClick={onRemove}><X size={14} /></button>
    </span>
  );
  let body;
  if (block.type === "stop") {
    body = <div className="wb-sent"><b>Stop here</b><span style={muted}>Nothing after this runs for this company.</span></div>;
  } else if (block.type === "wait") {
    const days = block.hours % 24 === 0;
    body = (
      <div className="wb-sent">
        <b>Wait</b>
        <input className="wb-tk" type="number" min={1} aria-label="How long to wait" value={days ? block.hours / 24 : block.hours} onChange={(e) => set({ hours: Math.max(1, Number(e.target.value) || 1) * (days ? 24 : 1) })} />
        <Pick label="Unit" value={days ? "days" : "hours"} onChange={(u) => set({ hours: u === "days" ? Math.max(1, Math.round(block.hours / 24)) * 24 : Math.max(1, block.hours % 24 === 0 ? block.hours / 24 : block.hours) })}>
          <option value="hours">hours</option><option value="days">days</option>
        </Pick>
        <span style={muted}>then carry on (up to 30 days)</span>
      </div>
    );
  } else if (block.type === "if") {
    body = (
      <>
        <div className="wb-sent"><ConditionEditor lead="If" cond={block.cond} onChange={(cond) => set({ cond })} meta={meta} label={`Step ${index + 1}`} /></div>
        <div className="wb-br">
          <div><h3>If yes</h3><Flow blocks={block.then} onChange={(then) => set({ then })} meta={meta} depth={depth + 1} /></div>
          <div><h3>If no <span style={{ fontWeight: 400 }}>(empty does nothing)</span></h3><Flow blocks={block.else} onChange={(other) => set({ else: other })} meta={meta} depth={depth + 1} /></div>
        </div>
      </>
    );
  } else {
    const a = block.action;
    body = (
      <>
        <div className="wb-sent">
          <b>Then</b>
          <Pick label={`Step ${index + 1} action`} value={a} onChange={(action) => set({ action, value: action === "set_stage" ? "interested" : "", days: action === "follow_up" ? 1 : undefined, subject: "" })}>
            {Object.entries(meta.actions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Pick>
          {a === "set_stage" ? <><b>to</b><Pick label="Stage" value={block.value} onChange={(value) => set({ value })}>{meta.stages.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}</Pick></> : null}
          {a === "add_to_list" ? <input className="wb-tk" style={{ width: 220 }} aria-label="List name" placeholder="List name (made if it is new)" value={block.value} onChange={(e) => set({ value: e.target.value })} /> : null}
          {a === "webhook" ? <input className="wb-tk" style={{ width: 280 }} aria-label="Web address" placeholder="https://your-system.example.com/hook" value={block.value} onChange={(e) => set({ value: e.target.value })} /> : null}
          {a === "add_dnc" ? <span style={muted}>Stops every app from contacting this company again.</span> : null}
          {a === "follow_up" ? <><b>in</b><input className="wb-tk" type="number" min={0} max={365} aria-label="Days until the follow-up" value={block.days ?? 1} onChange={(e) => set({ days: Math.max(0, Number(e.target.value) || 0) })} /><span style={muted}>days</span></> : null}
        </div>
        {a === "send_email" ? <input className="wb-msg" style={{ minHeight: 0, height: 38 }} aria-label="Subject" placeholder="Subject" value={block.subject || ""} onChange={(e) => set({ subject: e.target.value })} /> : null}
        {!["set_stage", "add_to_list", "webhook", "add_dnc"].includes(a) ? (
          <textarea className="wb-msg" rows={2} aria-label={a === "send_email" ? "Message" : "Text"} value={block.value}
            placeholder={a === "follow_up" ? "What to do, e.g. Call {{company}} back" : "Write it. {{first_name}} and {{company}} work here."} onChange={(e) => set({ value: e.target.value })} />
        ) : null}
      </>
    );
  }
  return (
    <div className="wb-block">
      <span className="wb-ic" aria-hidden="true"><Icon size={14} /></span>
      <div className="wb-bd"><div className="wb-body">{body}</div>{tools}</div>
    </div>
  );
}

// The + between two steps (and before the first): opens the list of things that can go there.
function Gap({ at, onPick, depth }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="wb-ins" ref={box}>
      <button type="button" aria-label="Add a step here" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen((v) => !v)}><Plus size={13} /></button>
      {open ? (
        <div className="wb-menu" role="menu">
          {ADD.filter(([k]) => k !== "if" || depth < 2).map(([k, label, hint, Ico]) => (
            <button key={k} type="button" role="menuitem" className="wb-opt" onClick={() => { setOpen(false); onPick(k, at); }}>
              <Ico size={15} aria-hidden="true" /><span>{label}<small>{hint}</small></span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function Flow({ blocks, onChange, meta, depth = 0 }) {
  const ended = blocks.some((b) => b.type === "stop");
  const insert = (kind, i) => { const to = [...blocks]; to.splice(i, 0, newBlock(kind)); onChange(to); };
  return (
    <div>
      <Gap at={0} depth={depth} onPick={insert} />
      {blocks.map((b, i) => (
        <React.Fragment key={i}>
          <Step block={b} index={i} depth={depth} meta={meta} first={i === 0} last={i === blocks.length - 1}
            onMove={(d) => { const to = [...blocks]; [to[i], to[i + d]] = [to[i + d], to[i]]; onChange(to); }}
            onChange={(nb) => onChange(blocks.map((x, j) => (j === i ? nb : x)))}
            onRemove={() => onChange(blocks.filter((_, j) => j !== i))} />
          <Gap at={i + 1} depth={depth} onPick={insert} />
        </React.Fragment>
      ))}
      {ended ? <div style={{ ...muted, padding: "6px 0 0 40px" }}>Steps after a Stop never run.</div> : null}
      <div className="wb-addrow" role="group" aria-label="Add a step">
        {!blocks.length ? <span style={muted}>Nothing happens yet. Press + to add the first step.</span> : null}
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => insert("action", blocks.length)}><Plus size={13} /> Do something</button>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => insert("wait", blocks.length)}><Plus size={13} /> Wait</button>
        {depth < 2 ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => insert("if", blocks.length)}><Plus size={13} /> If / else</button> : null}
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => insert("stop", blocks.length)}>Stop</button>
      </div>
    </div>
  );
}

// What the workflow will do, in order, with the day each step lands on (waits move the day on).
function timeline(blocks, meta, day, out) {
  for (const b of blocks) {
    if (b.type === "wait") { day += Math.round((Number(b.hours) || 0) / 24); out.push([blockText(b, meta), day]); continue; }
    if (b.type === "if") { out.push([`Checks if ${conditionText(b.cond, meta).toLowerCase()}`, day]); day = timeline(b.then, meta, day, out); continue; }
    if (b.type === "stop") { out.push(["Ends for this company", day]); return day; }
    out.push([blockText(b, meta), day]);
  }
  return day;
}

export function WorkflowEditor({ meta, initial, onSave, onCancel, canEdit }) {
  const [w, setW] = useState(initial);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [trial, setTrial] = useState(null);
  const resultRef = useRef(null);
  useEffect(() => { if (trial) resultRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [trial]);
  const info = meta.event_info[w.event];
  const set = (patch) => { setError(""); setTrial(null); setW((x) => ({ ...x, ...patch })); };
  // A blank name falls back to what starts the workflow, so saving never needs typing.
  const named = (x) => (x.name.trim() ? x : { ...x, name: info?.label || "" });
  const why = problem(named(w), meta);
  const tryIt = async () => {
    setBusy("try"); setError(""); setTrial(null);
    try { setTrial(await api.testWorkflow(named(w))); } catch (err) { setError(err.message || "I could not try that."); }
    setBusy("");
  };
  const save = async () => {
    if (why) { setError(why); return; }
    setBusy("save"); setError("");
    try { await onSave(named(w)); } catch (err) { setError(err.message || "Could not save."); setBusy(""); }
  };
  const byPlugin = ["voice", "leads", "social"].map((p) => [p, Object.entries(meta.event_info).filter(([, v]) => v.plugin === p)]);
  const lim = w.limits;
  const steps = [];
  timeline(w.do, meta, 0, steps);
  return (
    <div className="wb">
      <div className="wb-main">
        <input className="wb-name" aria-label="Workflow name" value={w.name} maxLength={80} placeholder={info?.label ? `Name this workflow (${info.label})` : "Name this workflow"} onChange={(e) => set({ name: e.target.value })} />
        <div className="wb-block wb-block--trigger" role="group" aria-label="When this happens">
          <span className="wb-ic" aria-hidden="true"><Zap size={14} /></span>
          <div className="wb-bd"><div className="wb-body">
            <div className="wb-sent">
              <b>When</b>
              <Pick label="What starts it" value={w.event} onChange={(event) => set({ event, when: {}, conditions: meta.event_info[event]?.lead ? w.conditions : [], do: meta.event_info[event]?.lead ? w.do : w.do.filter((b) => b.type !== "action" || !["set_stage", "add_to_list", "send_email", "follow_up", "add_note", "add_dnc"].includes(b.action)) })}>
                {byPlugin.map(([p, list]) => <optgroup key={p} label={PLUGIN_NAME[p]}>{list.map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</optgroup>)}
              </Pick>
              {info?.outcomes?.length ? (
                <Pick label="Only when the result is" value={w.when?.outcome || ""} onChange={(o) => set({ when: o ? { outcome: o } : {} })}>
                  <option value="">any result</option>{info.outcomes.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
                </Pick>
              ) : null}
            </div>
            {!info?.lead ? <div style={muted}>No company is behind this event, so only steps that do not need one will run (a notification or a web address).</div> : null}
            {(w.conditions || []).map((c, i) => (
              <div key={i} className="wb-sent wb-sent--s">
                <ConditionEditor lead={i === 0 ? "only if" : "and"} cond={c} meta={meta} label={`Filter ${i + 1}`} onChange={(nc) => set({ conditions: w.conditions.map((x, j) => (j === i ? nc : x)) })} />
                <button type="button" className="wb-ib" aria-label={`Remove filter ${i + 1}`} onClick={() => set({ conditions: w.conditions.filter((_, j) => j !== i) })}><X size={14} /></button>
              </div>
            ))}
            {(w.conditions || []).length < 6 && info?.lead ? (
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ marginTop: 6 }} onClick={() => set({ conditions: [...(w.conditions || []), { field: "stage", op: "is", value: meta.condition_fields.stage?.values?.[0] || "" }] })}><Plus size={13} /> Only for some companies</button>
            ) : null}
          </div></div>
        </div>
        <Flow blocks={w.do} onChange={(d) => set({ do: d })} meta={meta} />
      </div>

      <aside className="wb-side" aria-label="Details">
        <section className="wb-card" aria-label="What will happen">
          <h2>What will happen</h2>
          <span style={muted}>In order, for any company. Nothing is sent from here.</span>
          <div className="wb-tl">
            <div><b>Day 0</b> {info ? info.hint : "It starts"}{w.when?.outcome ? `: ${w.when.outcome.replace(/_/g, " ")}` : ""}</div>
            {(w.conditions || []).map((c, i) => <div key={`c${i}`}>Only if {conditionText(c, meta).toLowerCase()}</div>)}
            {steps.map(([t, d], i) => <div key={i}>{t}<i>{d ? `Day ${d}` : "Same day"}</i></div>)}
          </div>
        </section>
        <section className="wb-card" aria-label="Is it ready">
          <h2>{why && !/^Give the workflow a name/.test(why) ? "1 thing to fix" : "Ready"}</h2>
          {why && !/^Give the workflow a name/.test(why) ? <span role="status" style={{ ...muted, color: C.red }}>{why}</span> : <span style={{ ...muted, color: C.green }}>Every step is filled in.</span>}
        </section>
        <section className="wb-card" aria-label="How often it can run">
          <h2>How often</h2>
          <div className="wb-sent wb-sent--s">
            <Pick label="Run for the same company" value={lim.reenroll} onChange={(reenroll) => set({ limits: { ...lim, reenroll } })}>
              <option value="every">every time it happens</option><option value="once">once per company</option><option value="days">every few days</option>
            </Pick>
            {lim.reenroll === "days" ? <><span style={muted}>every</span><input className="wb-tk" type="number" min={1} max={365} aria-label="Days between runs" value={lim.days} onChange={(e) => set({ limits: { ...lim, days: Math.max(1, Number(e.target.value) || 1) } })} /><span style={muted}>days</span></> : null}
            <span style={muted}>Up to</span>
            <input className="wb-tk" type="number" min={1} max={1000} aria-label="Most runs a day" value={lim.per_day} onChange={(e) => set({ limits: { ...lim, per_day: Math.max(1, Number(e.target.value) || 1) } })} />
            <span style={muted}>runs a day</span>
          </div>
        </section>
        {trial ? (
          <div ref={resultRef} className="wb-result" role="status" aria-label="What would happen">
            <div style={{ fontWeight: 700, fontSize: 13.5 }}>What would happen for {trial.lead.name} <span style={{ ...muted, fontWeight: 400 }}>(nothing was changed or sent)</span></div>
            <ol style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 3, fontSize: 12.5 }}>{trial.log.map((l, i) => <li key={i}><strong>{l.label}:</strong> {l.result}</li>)}</ol>
          </div>
        ) : null}
        {error ? <div role="alert" style={{ ...muted, color: C.red }}>{error}</div> : null}
        <div className="wb-bar">
          <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!!busy || !canEdit} onClick={save}>{busy === "save" ? <Spinner size={13} /> : "Save workflow"}</button>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!!busy || !!why} onClick={tryIt} title={why || "See what it would do for your latest saved company, without changing anything"}>{busy === "try" ? <Spinner size={13} /> : "Try it on a company"}</button>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onCancel}>Cancel</button>
          {!canEdit ? <span className="wb-hint">Only people who can edit company settings can save.</span> : null}
        </div>
      </aside>
    </div>
  );
}
