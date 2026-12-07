import React, { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, CircleSlash, Clock, Copy, GitBranch, GripVertical, Play, Plus, Redo2, Send, Trash2, Undo2, X, Zap } from "lucide-react";
import { api } from "../api/apiClient";
import { Spinner } from "../app/Loader";
import { C, FONT_BODY } from "../tokens";
import { LIST_ACTIONS, LIST_EVENTS, PLUGIN_NAME, blankAction, blockAt, blockText, canMoveTo, childId, conditionText, insertAt, moveAt, moveTo, opLabel, problem, removeAt, setupIssues, simulate, updateAt } from "./workflowModel";

// The builder is a canvas and an inspector. The canvas is the workflow as a column of steps with a + between them and the two paths of an if side by
// side; choosing a step opens its fields on the right. Anyone can build a whole workflow from nothing here: every event, filter and step the server
// knows is offered, and the test panel says in plain words what the workflow will do and what is still missing.

export const editorCss = `
.wb{display:grid;grid-template-columns:minmax(0,1fr) 380px;grid-template-rows:auto 1fr;gap:14px 20px;align-items:start;width:100%;margin:0;font-family:${FONT_BODY};color:var(--ui-ink,#111827)}
.wb-top{grid-column:1;grid-row:1;display:flex;align-items:center;gap:10px;min-width:0;flex-wrap:wrap}
.wb-acts{grid-column:2;grid-row:1;display:flex;gap:8px;align-items:center;justify-content:flex-end;flex-wrap:wrap}
.wb-name{flex:1 1 200px;min-width:0;max-width:360px;border:1px solid transparent;background:none;font:600 17px/1.3 ${FONT_BODY};letter-spacing:-.01em;color:var(--ui-ink,#111827);padding:5px 8px;border-radius:6px}
.wb-name:hover{border-color:var(--ui-line,#E3E6EB)}.wb-name:focus{outline:none;border-color:var(--ui-accent,#3457D5);background:var(--ui-surface,#fff)}
.wb-state{all:unset;box-sizing:border-box;font-size:12.5px;font-weight:600;border-radius:99px;padding:2px 10px;white-space:nowrap}
.wb-state--ok{background:#DDF5EA;color:#0F7B55}
.wb-state--todo{background:#FDE4E1;color:#B42318;cursor:pointer}
.wb-state--todo:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-ib{all:unset;box-sizing:border-box;cursor:pointer;width:32px;height:32px;border-radius:8px;display:grid;place-items:center;color:var(--ui-muted,#6B7280);border:1px solid var(--ui-line,#E3E6EB);background:var(--ui-surface,#fff)}
.wb-ib:hover{background:var(--ui-hover,#F0F2F5);color:var(--ui-ink,#111827)}.wb-ib:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-ib:disabled{opacity:.35;cursor:default}
.wb-canvas{grid-column:1;grid-row:2;min-width:0;min-height:520px;overflow:auto;padding:28px 20px 72px;background-color:var(--ui-sunken,#F8F9FB);background-image:radial-gradient(var(--ui-line,#D5DBE3) 1.2px,transparent 1.2px);background-size:20px 20px;border:1px solid var(--ui-line,#E3E6EB);border-radius:14px;display:flex;flex-direction:column;align-items:center}
.wb-insp{grid-column:2;grid-row:2;position:sticky;top:76px;max-height:calc(100vh - 100px);overflow:auto;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:14px;min-width:0}
.wb-ih{padding:14px 18px;border-bottom:1px solid var(--ui-line,#E3E6EB);display:flex;align-items:center;justify-content:space-between;gap:8px}
.wb-ih small{display:block;font-size:12px;font-weight:600;color:var(--ui-muted,#6B7280)}
.wb-ih strong{font-size:14.5px;font-weight:600;overflow-wrap:anywhere}
.wb-ibody{padding:18px;display:grid;gap:16px}
.wb-tools{display:flex;gap:4px;flex:none}
.wb-field{display:grid;gap:6px;min-width:0}
.wb-fl{font-size:12.5px;font-weight:600}
.wb-fh{font-size:12.5px;color:var(--ui-muted,#6B7280);line-height:1.4}
.wb-two{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.wb-rule{display:grid;gap:8px;padding:10px;border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;background:var(--ui-sunken,#F8F9FB)}
.wb-rule-h{display:flex;justify-content:space-between;align-items:center;font-size:12.5px;font-weight:600}
.wb-sep{border-top:1px solid var(--ui-line,#E3E6EB);padding-top:16px;display:grid;gap:12px}
.wb-msg{width:100%;border:1px solid var(--ui-line,#E3E6EB);background:var(--ui-surface,#fff);border-radius:8px;padding:9px 12px;min-height:84px;resize:vertical;font:14px/1.5 ${FONT_BODY};color:var(--ui-ink,#111827)}
.wb-msg:focus{outline:2px solid var(--ui-accent,#3457D5);outline-offset:1px}
.wb-warn{background:#FDE4E1;color:#B42318;padding:8px 10px;border-radius:8px;font-size:13px;font-weight:600}
.wb-col{display:flex;flex-direction:column;align-items:center;width:100%;min-width:0}
.wb-node{all:unset;box-sizing:border-box;width:min(310px,100%);background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;padding:12px 14px;box-shadow:0 1px 2px rgba(16,24,40,.05);cursor:pointer;display:flex;align-items:flex-start;gap:11px;transition:border-color .15s,box-shadow .15s}
.wb-node:hover{border-color:var(--ui-line-strong,#CBD1D9)}
.wb-node:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-node[aria-current="true"]{border-color:var(--ui-accent,#3457D5);box-shadow:0 0 0 2px var(--ui-accent,#3457D5)}
.wb-node[data-bad="true"]{border-color:var(--ui-bad,#B4390A)}
.wb-node[data-bad="true"][aria-current="true"]{box-shadow:0 0 0 2px var(--ui-bad,#B4390A)}
.wb-ni{width:32px;height:32px;border-radius:8px;background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent,#3457D5);display:grid;place-items:center;flex:none}
.wb-ni--t{background:#14262D;color:#8CF0D0}
.wb-ni--l{background:#FEF3C7;color:#B45309}
.wb-ni--s{background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151)}
.wb-nb{flex:1;min-width:0}
.wb-nt{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:13.5px;font-weight:600}
.wb-nbad{font-size:11px;font-weight:600;color:#B42318;background:#FDE4E1;padding:1px 7px;border-radius:99px;flex:none}
.wb-ns{font-size:12.5px;color:var(--ui-muted,#6B7280);margin-top:2px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
.wb-ins{display:flex;justify-content:center;align-items:center;height:40px;position:relative;width:100%}
.wb-ins::before{content:"";position:absolute;top:0;bottom:0;left:50%;width:1.5px;background:var(--ui-line-strong,#CBD1D9);transform:translateX(-50%)}
.wb-ins>button{all:unset;box-sizing:border-box;cursor:pointer;position:relative;z-index:2;width:24px;height:24px;border-radius:50%;border:1.5px solid var(--ui-line-strong,#CBD1D9);background:var(--ui-surface,#fff);display:grid;place-items:center;color:var(--ui-ink-2,#374151)}
.wb-ins>button:hover,.wb-ins>button[aria-expanded="true"]{border-color:var(--ui-accent,#3457D5);background:var(--ui-accent,#3457D5);color:#fff}
.wb-ins>button:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-menu{position:absolute;top:34px;left:50%;transform:translateX(-50%);z-index:6;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:12px;box-shadow:0 8px 24px rgba(16,24,40,.14);padding:6px;width:min(260px,86vw);display:grid;gap:1px}
.wb-opt{all:unset;box-sizing:border-box;cursor:pointer;display:flex;gap:10px;align-items:center;padding:9px 10px;border-radius:8px;font-size:14px;font-weight:500}
.wb-opt:hover,.wb-opt:focus-visible{background:var(--ui-hover,#F0F2F5)}
.wb-opt small{display:block;color:var(--ui-muted,#6B7280);font-size:12px;font-weight:400}
.wb-branch{display:flex;flex-direction:column;align-items:center;width:100%}
.wb-line{width:1.5px;height:18px;background:var(--ui-line-strong,#CBD1D9)}
.wb-lanes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px;position:relative;padding:18px 0;width:100%}
.wb-lanes::before,.wb-lanes::after{content:"";position:absolute;left:25%;right:25%;height:1.5px;background:var(--ui-line-strong,#CBD1D9)}
.wb-lanes::before{top:0}.wb-lanes::after{bottom:0}
.wb-lane{display:flex;flex-direction:column;align-items:center;position:relative;min-width:0;isolation:isolate}
.wb-lane::before{content:"";position:absolute;left:50%;top:-18px;bottom:-18px;width:1.5px;background:var(--ui-line-strong,#CBD1D9);transform:translateX(-50%);z-index:-1}
.wb-bl{font-size:12px;font-weight:700;padding:3px 10px;border-radius:99px;background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151)}
.wb-bl--y{background:#DDF5EA;color:#0F7B55}
.wb-none{font-size:12.5px;color:var(--ui-muted,#6B7280);background:var(--ui-surface,#fff);border:1px dashed var(--ui-line-strong,#CBD1D9);border-radius:8px;padding:8px 14px;margin-top:10px}
.wb-note{font-size:12.5px;color:var(--ui-muted,#6B7280);text-align:center;max-width:300px}
.wb-card{background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:12px;padding:14px;display:grid;gap:10px}
.wb-card h2{margin:0;font-size:13.5px;font-weight:700}
.wb-tl{display:grid;border-left:2px solid var(--ui-line,#E3E6EB);margin-left:6px;padding-left:14px}
.wb-tl>div{position:relative;padding:5px 0;font-size:13px;overflow-wrap:anywhere}
.wb-tl>div::before{content:"";position:absolute;left:-20px;top:11px;width:8px;height:8px;border-radius:50%;background:var(--ui-accent,#3457D5)}
.wb-tl i{font-style:normal;color:var(--ui-muted,#6B7280);font-size:12px;display:block}
.wb-result{background:var(--ui-accent-soft,#EEF2FE);border-radius:12px;padding:14px;display:grid;gap:8px}
.wb-dn{width:min(354px,100%);display:flex;align-items:flex-start;gap:2px}.wb-dn>.wb-node{flex:1;width:auto;min-width:0}.wb-dn::after{content:"";width:22px;flex:none}
.wb-node[data-dragging="true"]{opacity:.4}
.wb-grip{flex:none;width:22px;height:40px;display:grid;place-items:center;cursor:grab;color:var(--ui-muted,#9AA1AD);border-radius:6px;touch-action:none}
.wb-grip:hover{background:var(--ui-hover,#F0F2F5);color:var(--ui-ink,#111827)}.wb-grip:active{cursor:grabbing}
.wb-ins[data-drop="ok"]{height:52px}
.wb-ins[data-drop="ok"]::after{content:"Drop here";position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);z-index:3;font-size:12px;font-weight:600;color:var(--ui-accent,#3457D5);background:var(--ui-accent-soft,#EEF2FE);border:1.5px dashed var(--ui-accent,#3457D5);border-radius:8px;padding:4px 14px;white-space:nowrap}
.wb-ins[data-drop="ok"]>button{visibility:hidden}
.wb-ins[data-drop="over"]::after{background:var(--ui-accent,#3457D5);color:#fff;border-style:solid}
.wb-hint{font-size:13px;color:var(--ui-muted,#6B7280)}
.wb-node[data-sim="active"]{border-color:var(--ui-accent,#3457D5);box-shadow:0 0 0 3px var(--ui-accent-soft,#DCE4FC)}
.wb-node[data-sim="passed"]{border-color:#0F7B55}
.wb-node[data-sim="failed"]{border-color:var(--ui-bad,#B4390A)}
.wb-node[data-sim="skipped"]{opacity:.5;border-style:dashed}
.wb-node[data-sim="idle"]{opacity:.65}
.wb-sim{font-size:11px;font-weight:600;padding:1px 7px;border-radius:99px;flex:none;background:var(--ui-hover,#F0F2F5);color:var(--ui-ink-2,#374151);white-space:nowrap}
.wb-sim--active{background:var(--ui-accent-soft,#EEF2FE);color:var(--ui-accent,#3457D5)}
.wb-sim--passed{background:#DDF5EA;color:#0F7B55}
.wb-sim--failed{background:#FDE4E1;color:#B42318}
.wb-banner{position:sticky;top:0;z-index:4;align-self:stretch;margin:-10px 0 14px;padding:9px 12px;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E3E6EB);border-radius:10px;display:flex;gap:10px;align-items:center;justify-content:space-between;font-size:13px;box-shadow:0 2px 8px rgba(16,24,40,.06)}
.wb-banner div{min-width:0}.wb-banner strong{display:block}.wb-banner span{display:block;color:var(--ui-muted,#6B7280);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wb-day{font-size:12px;font-weight:700;color:var(--ui-muted,#6B7280);margin:6px 0 4px}
.wb-log{all:unset;box-sizing:border-box;display:block;width:100%;cursor:pointer;padding:9px 11px;border:1px solid var(--ui-line,#E3E6EB);border-radius:9px;background:var(--ui-surface,#fff);font-size:13px;line-height:1.4;margin-bottom:6px;overflow-wrap:anywhere}
.wb-log:hover{border-color:var(--ui-line-strong,#CBD1D9)}.wb-log:focus-visible{outline:2px solid var(--ui-accent,#3457D5);outline-offset:2px}
.wb-log[aria-current="true"]{border-color:var(--ui-accent,#3457D5);background:var(--ui-accent-soft,#EEF2FE)}
.wb-log[data-ok="false"]{border-color:var(--ui-bad,#B4390A)}
.wb-log small{display:block;color:var(--ui-muted,#6B7280);font-size:12.5px;margin-top:1px}
.wb-log--off{opacity:.45}
@media (max-width:1000px){
  .wb{grid-template-columns:minmax(0,1fr);grid-template-rows:none}
  .wb-top,.wb-canvas,.wb-insp,.wb-acts{grid-column:1;grid-row:auto}
  .wb-insp{position:static;max-height:none}
  .wb-acts{position:sticky;bottom:0;z-index:5;margin:0 -12px;padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:var(--ui-surface,#fff);border-top:1px solid var(--ui-line,#E3E6EB);box-shadow:0 -4px 12px rgba(16,24,40,.06);justify-content:flex-start}
  .wb-acts .ui-btn--primary{flex:1 1 auto}
  .wb-canvas{min-height:360px;padding:20px 12px 56px}
}
@media (max-width:640px){.wb-lanes{grid-template-columns:minmax(0,1fr);gap:30px}.wb-lanes::before,.wb-lanes::after{display:none}.wb-ib{width:40px;height:40px}}
@media (prefers-reduced-motion:reduce){.wb *{transition:none!important}}
`;

const muted = { fontFamily: FONT_BODY, fontSize: 13, color: C.slate };

export function Select({ value, onChange, children, label, style }) {
  return <select className="ui-input" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} style={{ minWidth: 0, ...style }}>{children}</select>;
}

function Field({ label, hint, children }) {
  return <label className="wb-field"><span className="wb-fl">{label}</span>{children}{hint ? <span className="wb-fh">{hint}</span> : null}</label>;
}

const newBlock = (type) => (type === "wait" ? { type: "wait", hours: 24 } : type === "stop" ? { type: "stop" }
  : type === "if" ? { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [blankAction()], else: [] } : blankAction());

const ADD = [
  ["action", "Do something", "Move a lead, add a note, send an email, plan a follow-up", Send],
  ["wait", "Wait a while", "Pause for hours or days, then carry on", Clock],
  ["if", "If / else", "Do different things depending on the company", GitBranch],
  ["stop", "Stop here", "Ends the whole workflow for this company", CircleSlash],
];
const ICON = { action: Send, wait: Clock, if: GitBranch, stop: CircleSlash };
const ICON_CLASS = { action: "", wait: " wb-ni--l", if: " wb-ni--l", stop: " wb-ni--s" };
const ACTIONS_WITH_TEXT = (a) => !["set_stage", "add_to_list", "webhook", "add_dnc", ...LIST_ACTIONS].includes(a);

function nodeTitle(b, meta) {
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
  if (b.action === "follow_up") return `in ${b.days ?? 1} ${(b.days ?? 1) === 1 ? "day" : "days"}${v ? `: ${v}` : ""}`;
  if (b.action === "send_email") return b.subject || v || "Not filled in yet";
  return v || "Not filled in yet";
}

// What a person picks for one filter or if: the thing to check, how to compare, and the value.
function ConditionFields({ cond, onChange, meta, label }) {
  const spec = meta.condition_fields[cond.field] || {};
  const setField = (field) => { const s = meta.condition_fields[field]; onChange({ field, op: s.ops[0], value: s.values ? s.values[0] : "" }); };
  return (
    <>
      <Field label="What to check">
        <Select label={`${label}: what to check`} value={cond.field} onChange={setField}>{Object.entries(meta.condition_fields).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Select>
      </Field>
      <div className="wb-two">
        <Field label="How">
          <Select label={`${label}: how to compare`} value={cond.op} onChange={(op) => onChange({ ...cond, op })}>{(spec.ops || []).map((o) => <option key={o} value={o}>{opLabel(o)}</option>)}</Select>
        </Field>
        <Field label="Value">
          {spec.values ? (
            <Select label={`${label}: value`} value={cond.value} onChange={(value) => onChange({ ...cond, value })}>{spec.values.map((v) => <option key={v} value={v}>{v.replace(/_/g, " ")}</option>)}</Select>
          ) : <input className="ui-input" aria-label={`${label}: value`} placeholder={cond.field === "in_list" ? "List name" : "Text to look for"} value={cond.value} onChange={(e) => onChange({ ...cond, value: e.target.value })} />}
        </Field>
      </div>
    </>
  );
}

// The fields of the step chosen on the canvas.
function StepFields({ block, onChange, meta }) {
  const set = (patch) => onChange({ ...block, ...patch });
  if (block.type === "stop") return <p className="wb-fh" style={{ margin: 0 }}>Ends the whole workflow here for this company, on every path: nothing else runs after it, and it does not start again by itself. Put it last in its path.</p>;
  if (block.type === "if") return <ConditionFields cond={block.cond} onChange={(cond) => set({ cond })} meta={meta} label="If" />;
  if (block.type === "wait") {
    const days = block.hours % 24 === 0;
    return (
      <>
        <div className="wb-two">
          <Field label="How long">
            <input className="ui-input" type="number" min={1} value={days ? block.hours / 24 : block.hours} onChange={(e) => set({ hours: Math.max(1, Number(e.target.value) || 1) * (days ? 24 : 1) })} />
          </Field>
          <Field label="Unit">
            <Select label="Unit" value={days ? "days" : "hours"} onChange={(u) => set({ hours: u === "days" ? Math.max(1, Math.round(block.hours / 24)) * 24 : Math.max(1, block.hours % 24 === 0 ? block.hours / 24 : block.hours) })}>
              <option value="hours">hours</option><option value="days">days</option>
            </Select>
          </Field>
        </div>
        <span className="wb-fh">Up to 30 days. Then it carries on with the next step.</span>
      </>
    );
  }
  const a = block.action;
  return (
    <>
      <Field label="What to do">
        <Select label="What to do" value={a} onChange={(action) => set({ action, value: action === "set_stage" ? "interested" : "", days: action === "follow_up" ? 1 : undefined, subject: "" })}>
          {Object.entries(meta.actions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
      </Field>
      {a === "set_stage" ? <Field label="New stage"><Select label="Stage" value={block.value} onChange={(value) => set({ value })}>{meta.stages.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}</Select></Field> : null}
      {a === "add_to_list" ? <Field label="List"><input className="ui-input" aria-label="List name" placeholder="List name (made if it is new)" value={block.value} onChange={(e) => set({ value: e.target.value })} /></Field> : null}
      {a === "webhook" ? <Field label="Web address" hint="Sends the company's details straight to your own system."><input className="ui-input" aria-label="Web address" placeholder="https://your-system.example.com/hook" value={block.value} onChange={(e) => set({ value: e.target.value })} /></Field> : null}
      {LIST_ACTIONS.includes(a) ? <Field label="List" hint={a === "ask_campaign" ? "Only tells you. You start the campaign yourself." : "Shows the price first and waits for your approval."}><input className="ui-input" aria-label="List name" placeholder="List name (empty: the event's list)" value={block.value} onChange={(e) => set({ value: e.target.value })} /></Field> : null}
      {a === "add_dnc" ? <p className="wb-fh" style={{ margin: 0 }}>Adds the company to your Do-Not-Contact list. Every app stops contacting it again.</p> : null}
      {a === "follow_up" ? <Field label="Due in (days)"><input className="ui-input" type="number" min={0} max={365} value={block.days ?? 1} onChange={(e) => set({ days: Math.max(0, Number(e.target.value) || 0) })} /></Field> : null}
      {a === "send_email" ? <Field label="Subject"><input className="ui-input" placeholder="Subject" value={block.subject || ""} onChange={(e) => set({ subject: e.target.value })} /></Field> : null}
      {ACTIONS_WITH_TEXT(a) ? (
        <Field label={a === "send_email" ? "Message" : a === "follow_up" ? "Task" : "Text"} hint="{{first_name}} and {{company}} fill in for each company.">
          <textarea className="wb-msg" rows={a === "send_email" ? 5 : 3} value={block.value} placeholder={a === "follow_up" ? "What to do, e.g. Call {{company}} back" : "Write it here."} onChange={(e) => set({ value: e.target.value })} />
        </Field>
      ) : null}
    </>
  );
}

// The + between two steps (and before the first): opens the list of things that can go there.
function Gap({ at, onPick, depth, drop, last }) {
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
    <div className="wb-ins" ref={box} data-drop={drop?.state}
      onDragOver={drop?.state ? (e) => { e.preventDefault(); drop.over(true); } : undefined}
      onDragLeave={drop?.state ? () => drop.over(false) : undefined}
      onDrop={drop?.state ? (e) => { e.preventDefault(); drop.over(false); drop.drop(); } : undefined}>
      <button type="button" aria-label="Add a step here" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen((v) => !v)}><Plus size={14} /></button>
      {open ? (
        <div className="wb-menu" role="menu">
          {ADD.filter(([k]) => (k !== "if" || depth < 2) && (k !== "stop" || last)).map(([k, label, hint, Ico]) => (
            <button key={k} type="button" role="menuitem" className="wb-opt" onClick={() => { setOpen(false); onPick(k, at); }}>
              <Ico size={15} aria-hidden="true" /><span>{label}<small>{hint}</small></span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// One list of steps ("" is the top list, "2/then" the yes path of step 2), drawn as nodes with a + before, between and after them.
function Flow({ blocks, container, ctx }) {
  const gap = (at) => {
    const ok = ctx.drag && canMoveTo(ctx.blocks, ctx.drag, container, at);
    return { state: !ok ? undefined : ctx.over === `${container}#${at}` ? "over" : "ok", over: (on) => ctx.setOver(on ? `${container}#${at}` : ""), drop: () => ctx.dropAt(container, at) };
  };
  const depth = container ? container.split("/").filter((s) => s === "then" || s === "else").length : 0;
  return (
    <div className="wb-col">
      <Gap at={0} depth={depth} last={!blocks.length} drop={gap(0)} onPick={(kind, i) => ctx.insert(container, kind, i)} />
      {blocks.map((b, i) => {
        const id = childId(container, i);
        const Icon = ICON[b.type] || Send;
        const bad = ctx.issues.get(id);
        const sim = ctx.sim(id);
        return (
          <React.Fragment key={i}>
            <div className="wb-dn" onDragOver={(e) => { if (ctx.drag) e.preventDefault(); }}>
            <span className="wb-grip" draggable role="img" aria-label="Drag to move this step" title="Drag to move this step"
              onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", id); const card = e.currentTarget.parentElement; e.dataTransfer.setDragImage(card, 24, 20); ctx.setDrag(id); }}
              onDragEnd={() => { ctx.setDrag(""); ctx.setOver(""); }}><GripVertical size={16} aria-hidden="true" /></span>
            <button type="button" className="wb-node" data-dragging={ctx.drag === id ? "true" : undefined} data-bad={bad ? "true" : undefined} data-sim={sim?.state} aria-current={ctx.sel === id ? "true" : undefined} onClick={() => ctx.select(id)}>
              <span className={`wb-ni${ICON_CLASS[b.type] ?? ""}`} aria-hidden="true"><Icon size={16} /></span>
              <span className="wb-nb">
                <span className="wb-nt"><span>{nodeTitle(b, ctx.meta)}</span>{sim?.badge ? <span className={`wb-sim wb-sim--${sim.state}`}>{sim.badge}</span> : bad ? <span className="wb-nbad">Needs setup</span> : null}</span>
                <span className="wb-ns" style={{ display: "-webkit-box" }}>{nodeSummary(b, ctx.meta)}</span>
              </span>
            </button>
            </div>
            {b.type === "if" ? (
              <div className="wb-branch">
                <div className="wb-line" />
                <div className="wb-lanes">
                  {[["then", "Yes", "wb-bl wb-bl--y"], ["else", "Otherwise", "wb-bl"]].map(([k, label, cls]) => (
                    <div key={k} className="wb-lane">
                      <span className={cls} style={{ marginBottom: 10 }}>{label}</span>
                      {!(b[k] || []).length ? <div className="wb-none">Does nothing</div> : null}
                      <Flow blocks={b[k] || []} container={`${id}/${k}`} ctx={ctx} />
                    </div>
                  ))}
                </div>
                <div className="wb-line" />
              </div>
            ) : null}
            {b.type === "stop" && i + 1 === blocks.length ? null : <Gap at={i + 1} depth={depth} last={i + 1 === blocks.length} drop={gap(i + 1)} onPick={(kind, at) => ctx.insert(container, kind, at)} />}
          </React.Fragment>
        );
      })}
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
  const [trial, setTrial] = useState(null); // {lead, sample, entries, skipped}: the last run of the steps
  const [cursor, setCursor] = useState(-1); // which line of the run the canvas is showing
  const [playing, setPlaying] = useState(false);
  const [people, setPeople] = useState([]);
  const [leadId, setLeadId] = useState("sample_1");
  const [samples, setSamples] = useState([]);
  const [drag, setDrag] = useState(""); // the step being dragged, by id
  const [over, setOver] = useState(""); // the drop point it is over
  const [sel, setSel] = useState("trigger");
  const [panel, setPanel] = useState("edit"); // edit | test
  const [past, setPast] = useState([]);
  const [future, setFuture] = useState([]);
  const lastPush = useRef(0);
  const resultRef = useRef(null);
  useEffect(() => { if (trial) resultRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [trial]);
  useEffect(() => { api.getWorkflowTestCompanies().then((r) => { setPeople(r.companies || []); setSamples(r.samples || []); }).catch(() => {}); }, []);
  // The run plays one line at a time so the canvas shows where the company is; "Show all" or reduced motion jumps to the end.
  useEffect(() => {
    if (!playing || !trial) return undefined;
    if (cursor >= trial.entries.length - 1) { setPlaying(false); return undefined; }
    const t = setTimeout(() => setCursor((c) => c + 1), 750);
    return () => clearTimeout(t);
  }, [playing, cursor, trial]);
  const info = meta.event_info[w.event];

  // Undo steps back through the workflow; typing in one box counts as one step, not one per letter.
  const change = (fn) => {
    const next = fn(w);
    const now = Date.now();
    if (now - lastPush.current > 800) setPast((p) => [...p.slice(-24), w]);
    lastPush.current = now;
    setFuture([]); setError(""); clearTrial();
    setW(next);
  };
  const clearTrial = () => { setTrial(null); setCursor(-1); setPlaying(false); };
  const set = (patch) => change((x) => ({ ...x, ...patch }));
  const keep = (x, id) => (id === "trigger" || blockAt(x.do, id) ? id : "trigger");
  const undo = () => { if (!past.length) return; const prev = past[past.length - 1]; setPast(past.slice(0, -1)); setFuture((f) => [w, ...f]); setW(prev); setSel((s) => keep(prev, s)); clearTrial(); lastPush.current = 0; };
  const redo = () => { if (!future.length) return; const nxt = future[0]; setFuture(future.slice(1)); setPast((p) => [...p, w]); setW(nxt); setSel((s) => keep(nxt, s)); clearTrial(); lastPush.current = 0; };

  // A blank name falls back to what starts the workflow, so saving never needs typing.
  const named = (x) => (x.name.trim() ? x : { ...x, name: info?.label || "" });
  const why = problem(named(w), meta);
  const issues = setupIssues(w, meta);
  const todo = issues.length || (why && !/^Give the workflow a name/.test(why) ? 1 : 0);
  const issueMap = new Map(issues);
  const firstIssue = () => { if (issues[0]) { setSel(issues[0][0]); setPanel("edit"); } };

  const tryIt = async () => {
    const run = named(w);
    setPanel("test"); setBusy("try"); setError(""); clearTrial();
    try {
      const r = await api.testWorkflow(run, leadId);
      const sim = simulate(run, r.log);
      const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      setTrial({ lead: r.lead, sample: !!r.sample, ...sim });
      setCursor(still ? sim.entries.length - 1 : -1);
      setPlaying(!still);
    } catch (err) { setError(err.message || "I could not try that."); }
    setBusy("");
  };
  const showAll = () => { setPlaying(false); if (trial) setCursor(trial.entries.length - 1); };

  // How a step looks while a run is on show: the line the company is at, the ones it has passed, and the paths it will not take.
  const sim = (id) => {
    if (!trial) return null;
    const at = trial.entries[cursor];
    const hits = trial.entries.slice(0, cursor + 1).filter((e) => e.id === id);
    if (at && at.id === id) return { state: at.ok ? "active" : "failed", badge: `Day ${at.day} · ${playing ? "Running" : at.ok ? "Ran" : "Problem"}` };
    if (hits.length) { const last = hits[hits.length - 1]; return { state: last.ok ? "passed" : "failed", badge: `Ran · Day ${last.day}` }; }
    if (id === "trigger") return cursor < 0 ? { state: "active", badge: "Starts" } : { state: "passed", badge: "Started" };
    if (trial.skipped.includes(id) && cursor >= trial.entries.length - 1) return { state: "skipped", badge: "Skipped" };
    return { state: "idle", badge: "" };
  };
  const save = async () => {
    if (why) { setError(why); firstIssue(); return; }
    setBusy("save"); setError("");
    try { await onSave(named(w)); } catch (err) { setError(err.message || "Could not save."); setBusy(""); }
  };

  const select = (id) => { setSel(id); setPanel("edit"); };
  const insert = (container, kind, i) => { const b = newBlock(kind); change((x) => ({ ...x, do: insertAt(x.do, container, i, b) })); setSel(childId(container, i)); setPanel("edit"); };
  const chosen = sel === "trigger" ? null : blockAt(w.do, sel);
  const slash = sel.lastIndexOf("/");
  const index = Number(sel.slice(slash + 1));
  const container = slash < 0 ? "" : sel.slice(0, slash);
  const sibs = chosen ? (container ? blockAt(w.do, container.slice(0, container.lastIndexOf("/")))?.[container.slice(container.lastIndexOf("/") + 1)] : w.do) || [] : [];
  const move = (dir) => { const r = moveAt(w.do, sel, dir); if (r.blocks !== w.do) { change((x) => ({ ...x, do: r.blocks })); setSel(r.id); } };
  const copy = () => { const dup = JSON.parse(JSON.stringify(chosen)); change((x) => ({ ...x, do: insertAt(x.do, container, index + 1, dup) })); setSel(childId(container, index + 1)); };
  const del = () => { change((x) => ({ ...x, do: removeAt(x.do, sel) })); setSel("trigger"); };

  const byPlugin = ["voice", "leads", "social"].map((p) => [p, Object.entries(meta.event_info).filter(([, v]) => v.plugin === p)]);
  const lim = w.limits;
  const steps = [];
  timeline(w.do, meta, 0, steps);
  const dropAt = (cont, at) => {
    const from = drag;
    setDrag(""); setOver("");
    const r = moveTo(w.do, from, cont, at);
    if (r.blocks !== w.do) { change((x) => ({ ...x, do: r.blocks })); setSel(r.id); setPanel("edit"); }
  };
  const ctx = { meta, sel, select, insert, issues: issueMap, sim, blocks: w.do, drag, setDrag, over, setOver, dropAt };
  const TriggerIcon = Zap;

  const inspector = panel === "test" ? (
    <>
      <div className="wb-ih">
        <div><small>Try it</small><strong>What will happen</strong></div>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setPanel("edit")}>Back to the step</button>
      </div>
      <div className="wb-ibody">
        {!trial ? <div className="wb-tl" aria-label="In order, for any company">
          <div><b>Day 0</b> {info ? info.hint : "It starts"}{w.when?.outcome ? `: ${w.when.outcome.replace(/_/g, " ")}` : ""}</div>
          {(w.conditions || []).map((c, i) => <div key={`c${i}`}>Only if {conditionText(c, meta).toLowerCase()}</div>)}
          {steps.map(([t, d], i) => <div key={i}>{t}<i>{d ? `Day ${d}` : "Same day"}</i></div>)}
        </div> : null}
        <span className="wb-fh">Nothing is sent or changed. Pick a company, and the canvas walks it through the steps.</span>
        {info && !info.lead ? (
          <span className="wb-fh">{LIST_EVENTS.includes(w.event) ? "This starts from a list, not one company. Steps on a list show what they would do; steps that need one company are skipped." : "No company is behind this event, so steps that need one are skipped."}</span>
        ) : (
          <Field label="Company to try it on" hint="Made-up companies are never saved. Pick different ones to see an if go either way.">
            <Select label="Company to try it on" value={leadId} onChange={(v) => { setLeadId(v); clearTrial(); }}>
              <optgroup label="Made-up companies">{samples.map((p) => <option key={p.id} value={p.id}>{p.name} ({String(p.stage).replace(/_/g, " ")})</option>)}</optgroup>
              {people.length ? <optgroup label="Your saved companies"><option value="">My latest saved company</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name} ({String(p.stage).replace(/_/g, " ")})</option>)}</optgroup> : null}
            </Select>
          </Field>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--primary" style={{ flex: 1 }} disabled={!!busy || !!why} title={why || ""} onClick={tryIt}>{busy === "try" ? <Spinner size={13} /> : <><Play size={13} aria-hidden="true" /> {trial ? "Run it again" : "Run the test"}</>}</button>
          {trial && cursor < trial.entries.length - 1 ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={showAll}>Show all</button> : null}
          {trial ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={clearTrial}>Clear</button> : null}
        </div>
        {why ? <span className="wb-fh" style={{ color: C.red }}>{why}</span> : null}
        {trial ? (
          <div ref={resultRef} role="status" aria-label="What would happen">
            <div style={{ fontWeight: 700, fontSize: 13.5, marginBottom: 6 }}>{trial.lead.name} <span style={{ ...muted, fontWeight: 400 }}>{trial.sample ? "(sample company, nothing saved)" : "(nothing was changed or sent)"}</span></div>
            {trial.entries.map((e, i) => (
              <React.Fragment key={i}>
                {i === 0 || trial.entries[i - 1].day !== e.day ? <div className="wb-day">{e.day ? `Day ${e.day}` : "Day 0, straight away"}</div> : null}
                <button type="button" className={`wb-log${i > cursor ? " wb-log--off" : ""}`} data-ok={e.ok ? "true" : "false"} aria-current={i === cursor ? "true" : undefined} onClick={() => { setPlaying(false); setCursor(i); }}>
                  <strong>{e.label}</strong>
                  <small>{e.result}</small>
                </button>
              </React.Fragment>
            ))}
            {trial.entries.length && trial.entries[trial.entries.length - 1].kind === "filter" && !trial.entries[trial.entries.length - 1].ok ? <span className="wb-fh">This company does not match the filter, so none of the steps would run for it. Pick another company to see the steps.</span> : null}
          </div>
        ) : null}
      </div>
    </>
  ) : sel === "trigger" || !chosen ? (
    <>
      <div className="wb-ih"><div><small>Trigger</small><strong>When this starts</strong></div></div>
      <div className="wb-ibody">
        {issueMap.get("trigger") ? <div className="wb-warn" role="status">To finish this: {issueMap.get("trigger").toLowerCase()}</div> : null}
        <Field label="Event">
          <select className="ui-input" aria-label="What starts it" value={w.event} onChange={(e) => { const event = e.target.value; change((x) => ({ ...x, event, when: {}, conditions: meta.event_info[event]?.lead ? x.conditions : [], do: meta.event_info[event]?.lead ? x.do : x.do.filter((b) => b.type !== "action" || !["set_stage", "add_to_list", "send_email", "follow_up", "add_note", "add_dnc"].includes(b.action)) })); setSel("trigger"); }}>
            {byPlugin.map(([p, list]) => <optgroup key={p} label={PLUGIN_NAME[p]}>{list.map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</optgroup>)}
          </select>
        </Field>
        {info?.outcomes?.length ? (
          <Field label="Only when the result is">
            <Select label="Only when the result is" value={w.when?.outcome || ""} onChange={(o) => set({ when: o ? { outcome: o } : {} })}>
              <option value="">any result</option>{info.outcomes.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
            </Select>
          </Field>
        ) : null}
        {!info?.lead ? <span className="wb-fh">{LIST_EVENTS.includes(w.event) ? "A list is behind this event: check, enrich and notify steps work on that list. Steps that need one company are left out." : "No company is behind this event, so only steps that do not need one will run (a notification or a web address)."}</span> : null}
        {info?.lead ? (
          <div className="wb-sep">
            <span className="wb-fl">Only for some companies (optional)</span>
            {(w.conditions || []).map((c, i) => (
              <div key={i} className="wb-rule">
                <div className="wb-rule-h"><span>{i === 0 ? "Only if" : "And"}</span><button type="button" className="wb-ib" aria-label={`Remove filter ${i + 1}`} style={{ width: 28, height: 28 }} onClick={() => set({ conditions: w.conditions.filter((_, j) => j !== i) })}><X size={14} /></button></div>
                <ConditionFields cond={c} meta={meta} label={`Filter ${i + 1}`} onChange={(nc) => set({ conditions: w.conditions.map((x, j) => (j === i ? nc : x)) })} />
              </div>
            ))}
            {(w.conditions || []).length < 6 ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ justifySelf: "start" }} onClick={() => set({ conditions: [...(w.conditions || []), { field: "stage", op: "is", value: meta.condition_fields.stage?.values?.[0] || "" }] })}><Plus size={13} aria-hidden="true" /> Add a filter</button>
            ) : null}
          </div>
        ) : null}
        <div className="wb-sep">
          <Field label="How often can it run for a company?">
            <Select label="Run for the same company" value={lim.reenroll} onChange={(reenroll) => set({ limits: { ...lim, reenroll } })}>
              <option value="every">Every time it happens</option><option value="once">Once per company</option><option value="days">Every few days</option>
            </Select>
          </Field>
          {lim.reenroll === "days" ? <Field label="Days between runs"><input className="ui-input" type="number" min={1} max={365} value={lim.days} onChange={(e) => set({ limits: { ...lim, days: Math.max(1, Number(e.target.value) || 1) } })} /></Field> : null}
          <Field label="Most runs a day" hint="It pauses for the day when this is reached.">
            <input className="ui-input" type="number" min={1} max={1000} value={lim.per_day} onChange={(e) => set({ limits: { ...lim, per_day: Math.max(1, Number(e.target.value) || 1) } })} />
          </Field>
        </div>
      </div>
    </>
  ) : (
    <>
      <div className="wb-ih">
        <div style={{ minWidth: 0 }}><small>Step {index + 1}</small><strong>{nodeTitle(chosen, meta)}</strong></div>
        <div className="wb-tools">
          <button type="button" className="wb-ib" aria-label="Move step up" title="Move up" disabled={index === 0} onClick={() => move(-1)}><ArrowUp size={14} /></button>
          <button type="button" className="wb-ib" aria-label="Move step down" title="Move down" disabled={index >= sibs.length - 1} onClick={() => move(1)}><ArrowDown size={14} /></button>
          <button type="button" className="wb-ib" aria-label="Duplicate step" title="Duplicate" onClick={copy}><Copy size={14} /></button>
          <button type="button" className="wb-ib" aria-label="Delete step" title="Delete" style={{ color: C.red }} onClick={del}><Trash2 size={14} /></button>
        </div>
      </div>
      <div className="wb-ibody">
        {issueMap.get(sel) ? <div className="wb-warn" role="status">To finish this step: {issueMap.get(sel).replace(/\.$/, "").replace(/^./, (c) => c.toLowerCase())}.</div> : null}
        <StepFields block={chosen} meta={meta} onChange={(nb) => change((x) => ({ ...x, do: updateAt(x.do, sel, () => nb) }))} />
      </div>
    </>
  );

  return (
    <div className="wb">
      <div className="wb-top">
        <input className="wb-name" aria-label="Workflow name" value={w.name} maxLength={80} placeholder={info?.label ? `Name this workflow (${info.label})` : "Name this workflow"} onChange={(e) => set({ name: e.target.value })} />
        {todo ? <button type="button" className="wb-state wb-state--todo" onClick={firstIssue}>{todo} to finish</button> : <span className="wb-state wb-state--ok">Ready</span>}
      </div>
      <div className="wb-canvas" role="region" aria-label="The steps of this workflow">
        {trial && trial.entries[cursor] ? (
          <div className="wb-banner" role="status" aria-live="polite">
            <div><strong>{trial.lead.name} · Day {trial.entries[cursor].day} ({cursor + 1}/{trial.entries.length})</strong><span>{trial.entries[cursor].label}: {trial.entries[cursor].result}</span></div>
            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={clearTrial}>Clear</button>
          </div>
        ) : null}
        <div className="wb-col">
          <button type="button" className="wb-node" data-bad={issueMap.get("trigger") ? "true" : undefined} data-sim={sim("trigger")?.state} aria-current={sel === "trigger" && panel === "edit" ? "true" : undefined} onClick={() => select("trigger")}>
            <span className="wb-ni wb-ni--t" aria-hidden="true"><TriggerIcon size={16} /></span>
            <span className="wb-nb">
              <span className="wb-nt"><span>{info?.label || "Choose what starts it"}</span>{sim("trigger")?.badge ? <span className={`wb-sim wb-sim--${sim("trigger").state}`}>{sim("trigger").badge}</span> : issueMap.get("trigger") ? <span className="wb-nbad">Needs setup</span> : null}</span>
              <span className="wb-ns" style={{ display: "-webkit-box" }}>{info ? `${info.hint.replace(/^when /i, "When ")}${w.when?.outcome ? `: ${w.when.outcome.replace(/_/g, " ")}` : ""}` : "Not chosen yet"}{(w.conditions || []).length ? ` · ${(w.conditions || []).length} ${(w.conditions || []).length === 1 ? "filter" : "filters"}` : ""}</span>
            </span>
          </button>
          <Flow blocks={w.do} container="" ctx={ctx} />
          {!w.do.length ? <span className="wb-note">Nothing happens yet. Press + to add the first step.</span> : null}
        </div>
      </div>
      <aside className="wb-insp" aria-label="Details">
        {error ? <div role="alert" className="wb-warn" style={{ margin: 12 }}>{error}</div> : null}
        {inspector}
      </aside>
      <div className="wb-acts">
        <button type="button" className="wb-ib" aria-label="Undo" title="Undo" disabled={!past.length} onClick={undo}><Undo2 size={15} /></button>
        <button type="button" className="wb-ib" aria-label="Redo" title="Redo" disabled={!future.length} onClick={redo}><Redo2 size={15} /></button>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!!busy || !!why} onClick={tryIt} title={why || "See what it would do for your latest saved company, without changing anything"}><Play size={13} aria-hidden="true" /> Try it</button>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onCancel}>Cancel</button>
        <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!!busy || !canEdit} onClick={save}>{busy === "save" ? <Spinner size={13} /> : "Save workflow"}</button>
        {!canEdit ? <span className="wb-hint">Only people who can edit company settings can save.</span> : null}
      </div>
    </div>
  );
}
