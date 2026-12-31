import React, { useCallback, useEffect, useRef, useState } from "react";
import { statusOf } from "./campaignListLogic";
import { CountTabs } from "../../components/FilterPopover";
import { notice } from "../../utils/notice";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { Loader, Spinner } from "../../app/Loader";
import { Pill, Note, btn as baseBtn, card, input, useAction, when } from "../../app/ui";
import { askConfirm, askText } from "./Dialogs";
import { useConnection, openPlans } from "../../hooks/useConnections";
import { Drawer } from "./FindLeadsParts";
import { BrandDialog, DesignBox, DesignPreview, PreviewButton, PreviewDialog, useEmailDesign } from "./EmailDesign";
import { Chips, Field, Note as InfoNote, Row as FieldRow, input as timeInput, priBtn, secBtn } from "../scheduler/ScheduleWindow";
import { parseLeads } from "./OutreachViews";
import { ConsentDeclaration } from "./ConsentDeclaration";
import { niceName } from "./companyLogic";
import { openPhone } from "../../utils/humanCall";
import { CampaignsPage, useBox } from "./CampaignsPage";
import { NextLine, StatStrip } from "./StatStrip";
import { AlertCircle, ArrowDown, ArrowUp, Bot, Check, CheckSquare, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, FileText, Info, Mail, MoreHorizontal, Pause, PenLine, Phone, Play, Plus, Search, Share2, SlidersHorizontal, Sparkles, Trash2, Users, X } from "lucide-react";
import {
  CALL_OUTCOMES, CONNECT_NOTE_LIMIT, FINISH_WORDS, LINKEDIN_ACTIONS, PERSON_WORDS, STAGES, STEP_TYPES, WEEKDAYS, addedText, blankStep, blockers, dayLabels, headline, moveStep, opensNote, rateText, resultsBar, sortTasks, stepLine, taskGroups,
  ORANGE, SOURCE_EXAMPLES, builderChecks, filterPeople, personRow, routeIssues, placeAfterGreeting, safetyLines, sendDays, sourceState, sourceTagEnd, stepStats, stepTable, stepsForSave, typeOf, waitConnector, withSourceLine, weekStrip,
} from "./journeyLogic";

const btn = (primary, disabled) => ({ ...baseBtn(primary, disabled), ...(primary ? { background: "var(--ui-accent)" } : {}), minHeight: 36 });
const small = { fontSize: 12, color: C.slate };
const row = { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" };
// Must fix is orange on this page (it blocks Start; ORANGE lives in journeyLogic); should fix is amber (it never blocks).
const TONES = { red: { bg: ORANGE.bg, ink: ORANGE.ink }, amber: { bg: C.warningBg, ink: C.warningInk }, green: { bg: C.successBg, ink: C.successInk } };
const label = { display: "grid", gap: 4, fontSize: 12, fontWeight: 600, color: C.slate };
const ICONS = { email: Mail, call: Phone, manual_email: PenLine, call_task: Phone, task: CheckSquare, social_task: Share2, linkedin_task: Users, letter_task: FileText };
const ACCENT = { email: [C.cobalt, C.cobaltSoft], manual_email: [C.cobalt, C.cobaltSoft], call: [C.teal, C.tealSoft], call_task: [C.teal, C.tealSoft], social_task: [C.amber, C.amberSoft], task: [C.slate, C.paperSoft], linkedin_task: [C.slate, C.paperSoft], letter_task: [C.slate, C.paperSoft] };

// ── A list that scrolls like a wheel: no scroll bar, arrows where there is more, the edges fade ─────────────────
const WHEEL_CSS = `
.jw-scroll{scrollbar-width:none;-ms-overflow-style:none;scroll-behavior:smooth;overscroll-behavior:contain}
.jw-scroll::-webkit-scrollbar{display:none}
.jw-scroll[data-up="true"][data-down="true"]{-webkit-mask-image:linear-gradient(to bottom,transparent 0,#000 34px,#000 calc(100% - 34px),transparent 100%);mask-image:linear-gradient(to bottom,transparent 0,#000 34px,#000 calc(100% - 34px),transparent 100%)}
.jw-scroll[data-up="true"][data-down="false"]{-webkit-mask-image:linear-gradient(to bottom,transparent 0,#000 34px);mask-image:linear-gradient(to bottom,transparent 0,#000 34px)}
.jw-scroll[data-up="false"][data-down="true"]{-webkit-mask-image:linear-gradient(to bottom,#000 calc(100% - 34px),transparent 100%);mask-image:linear-gradient(to bottom,#000 calc(100% - 34px),transparent 100%)}
.jw-arrow{all:unset;cursor:pointer;position:absolute;left:50%;transform:translateX(-50%);width:30px;height:24px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:${C.surface};border:1px solid ${C.lineStrong};color:${C.neutralInk};box-shadow:0 2px 8px rgba(20,24,40,.12);z-index:2}
.jw-arrow:hover{background:${C.surfaceCool}}.jw-arrow:focus-visible{outline:2px solid var(--ui-accent,${C.cobalt});outline-offset:2px}
.jw-arrow[data-dir="down"]{bottom:2px;animation:jw-nudge 1.8s ease-in-out infinite}
.jw-arrow[data-dir="up"]{top:2px}
.jw-quiet{scrollbar-width:none;-ms-overflow-style:none}.jw-quiet::-webkit-scrollbar{display:none}
@keyframes jw-nudge{0%,100%{transform:translate(-50%,0)}50%{transform:translate(-50%,3px)}}
@media (prefers-reduced-motion:reduce){.jw-scroll{scroll-behavior:auto}.jw-arrow[data-dir="down"]{animation:none}}
.jv-steprow{display:grid;grid-template-columns:56px 30px minmax(0,1fr);gap:10px}
[data-xs="true"] .jv-steprow{grid-template-columns:40px 26px minmax(0,1fr);gap:6px}
`;

function Wheel({ label, children }) {
  const ref = useRef(null);
  const [edge, setEdge] = useState({ up: false, down: false });
  const measure = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const next = { up: el.scrollTop > 4, down: el.scrollTop + el.clientHeight < el.scrollHeight - 4 };
    setEdge((e) => (e.up === next.up && e.down === next.down ? e : next));
  }, []);
  useEffect(() => {
    measure();
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure, children]);
  const by = (dir) => { const el = ref.current; if (el) el.scrollBy({ top: dir * Math.max(120, el.clientHeight * 0.75) }); };
  return (
    <div style={{ position: "relative", flex: 1, minHeight: 0 }}>
      <style>{WHEEL_CSS}</style>
      <div ref={ref} className="jw-scroll" role="region" aria-label={label} tabIndex={0} data-up={edge.up} data-down={edge.down} onScroll={measure}
        title={edge.up || edge.down ? "Scroll with your mouse wheel, your finger or the arrows to see more" : undefined}
        style={{ height: "100%", overflowY: "auto", display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8, alignContent: "start", padding: "2px 2px 6px", scrollSnapType: "y proximity" }}>
        {children}
      </div>
      {edge.up ? <button type="button" className="jw-arrow" data-dir="up" aria-label="Scroll up for more" title="More above" onClick={() => by(-1)}><ChevronUp size={16} /></button> : null}
      {edge.down ? <button type="button" className="jw-arrow" data-dir="down" aria-label="Scroll down for more" title="More below: scroll or press" onClick={() => by(1)}><ChevronDown size={16} /></button> : null}
    </div>
  );
}

// ── One step: a row you can open and change where it is ─────────────────────
// Puts a link to one of the person's published forms into the email text. Each recipient gets their own link when it is sent.
function FormPicker({ onPick }) {
  const [forms, setForms] = useState(null);
  useEffect(() => {
    let alive = true;
    api.listInboundForms().then((r) => { if (alive) setForms((r.forms || r || []).filter((f) => f.status === "published")); }).catch(() => { if (alive) setForms([]); });
    return () => { alive = false; };
  }, []);
  if (!forms) return null;
  if (!forms.length) return <div style={small}>To send a form in this email, publish one under Inbound, Forms first.</div>;
  return (
    <label style={{ ...small, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>Send a form in this email
      <select aria-label="Insert form link" style={{ ...input, width: "auto", maxWidth: 260 }} value="" onChange={(e) => { if (e.target.value) onPick(e.target.value); }}>
        <option value="">Insert form link…</option>
        {forms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
      </select>
    </label>
  );
}

function ResultsBar({ results, onOpen, finished = false }) {
  if (!results || (!results.sent && !finished)) return null; // a finished journey always shows its results, even when they are all zero
  return <StatStrip label="Open results by step" items={resultsBar(results)} onClick={onOpen} note={opensNote(results)} />;
}

function StepTable({ results }) {
  const rows = stepTable(results);
  if (!rows.length) return null;
  const cell = { padding: "6px 8px", textAlign: "right", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" };
  return (
    <div style={{ display: "grid", gap: 6 }}>
      <strong style={{ fontSize: 13.5 }}>Each step</strong>
      <div style={{ overflowX: "auto" }}>
        <table style={{ borderCollapse: "collapse", fontSize: 12.5, minWidth: 420, width: "100%" }}>
          <thead><tr style={{ color: C.slate }}>{["Step", "Sent", "Delivered", "Opened", "Replied", "Booked", "Bounced", "Opted out"].map((h, i) => <th key={h} style={{ ...cell, textAlign: i ? "right" : "left", fontWeight: 600 }}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.step_key} style={{ borderTop: `1px solid ${C.borderLight}` }}>
              <td style={{ ...cell, textAlign: "left" }}>{r.step}</td><td style={cell}>{r.sent}</td><td style={cell}>{r.delivered}</td><td style={cell}>{r.opened} ({rateText(r.open_rate)})</td>
              <td style={cell}>{r.replied} ({rateText(r.reply_rate)})</td><td style={cell}>{r.booked}</td><td style={cell}>{r.bounced}</td><td style={cell}>{r.opted_out}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}

function PreviewBox({ journeyId, people, steps }) {
  const [who, setWho] = useState(() => people[0]?.id || ""); // a real email shows straight away
  const [stepKey, setStepKey] = useState("");
  const [shown, setShown] = useState(null);
  const [err, setErr] = useState("");
  const emails = steps.filter((s) => s.channel === "email" && s.key);
  useEffect(() => {
    if (!who) { setShown(null); setErr(""); return undefined; }
    let live = true;
    api.journeyPreview(journeyId, who, stepKey).then((r) => { if (live) { setShown(r); setErr(""); } }).catch((e) => { if (live) { setShown(null); setErr(e.message || "That preview didn't load."); } });
    return () => { live = false; };
  }, [journeyId, who, stepKey]);
  if (!people.length || !emails.length) return null;
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <div style={{ ...row, alignItems: "flex-end" }}>
        <label style={{ ...label, flex: "1 1 220px" }}>Preview as
          <select style={input} value={who} onChange={(e) => setWho(e.target.value)}>
                        {people.map((p) => <option key={p.id} value={p.id}>{p.name || p.company || p.email}{p.company && p.name ? ` (${p.company})` : ""}</option>)}
          </select>
        </label>
        {emails.length > 1 ? (
          <label style={{ ...label, flex: "0 1 160px" }}>Email
            <select style={input} value={stepKey} onChange={(e) => setStepKey(e.target.value)}>
              <option value="">First email</option>
              {emails.map((s) => <option key={s.key} value={s.key}>Step {s.step}</option>)}
            </select>
          </label>
        ) : null}
      </div>
      {err ? <div role="status" style={small}>{err}</div> : null}
      {shown ? (
        <div style={{ border: `1px solid ${C.borderLight}`, borderRadius: 12, background: C.surface, padding: 12, display: "grid", gap: 8, overflowWrap: "anywhere" }}>
          <div style={small}>To {shown.to || "(no email address)"}</div>
          <strong style={{ fontSize: 14 }}>{shown.subject || "(same thread)"}</strong>
          <div style={{ fontSize: 13.5, lineHeight: 1.55, whiteSpace: "pre-wrap" }}>{shown.body_text}</div>
          <div style={{ ...small, whiteSpace: "pre-wrap", borderTop: `1px solid ${C.borderLight}`, paddingTop: 8 }}>{shown.footer_text}</div>
          {shown.approval_note ? <div style={small}>{shown.approval_note}. Approve it to send it.</div> : null}
        </div>
      ) : null}
    </div>
  );
}

// "Say where you got their details": the law (UK GDPR Article 14) asks for it, so this box says what it is, whether the email has it yet, and gives
// the two ways to add it. Both go straight after the greeting.
function SourcePanel({ body, onAuto, onExample, open, setOpen, boxRef }) {
  const state = sourceState(body);
  const tone = TONES.green;
  const status = state === "written" ? "Added: your own wording, and the footer line" : "Always in the footer of every email";
  return (
    <div style={{ border: `1px solid ${tone.ink}`, background: tone.bg, borderRadius: 12, padding: "10px 12px", display: "grid", gap: 8 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
        <strong style={{ fontSize: 13, color: C.textInk }}>Say where you got their details</strong>
        <span role="status" style={{ fontSize: 12, fontWeight: 700, color: tone.ink, display: "inline-flex", alignItems: "center", gap: 5 }}>
          <Check size={13} /> {status}
        </span>
      </div>
      <div style={{ ...small, color: C.textInk }}>UK GDPR says people must be told where you found them. Every email you send already carries this line in its footer, below your text, and you cannot switch it off. You only need to do something for a list you bought or imported, because we did not find those people.</div>
      <div style={{ display: "grid", gap: 8, gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))" }}>
        <div style={{ background: C.surface, borderRadius: 10, padding: "8px 10px", display: "grid", gap: 6, alignContent: "start" }}>
          <strong style={{ fontSize: 12.5 }}>Automatic, in the footer</strong>
          <span style={small}>For companies found in Outreach. It is added for you, so there is nothing to fill in. Each email names where we got that person's email address, for example: "We found the email address for Acme Ltd on the Companies House register on 3 Dec 2026." or "…in a business contacts database…" or "…on the company's own website (acme.co.uk)…".</span>
          <button type="button" style={{ ...btn(false), minHeight: 40, justifySelf: "start" }} onClick={onAuto}>{state === "auto" ? "Go to the source line" : "Also put it in the text"}</button>
        </div>
        <div style={{ background: C.surface, borderRadius: 10, padding: "8px 10px", display: "grid", gap: 6, alignContent: "start", position: "relative" }}>
          <strong style={{ fontSize: 12.5 }}>Write your own</strong>
          <span style={small}>For a list you bought or imported (the automatic line stays empty there). Pick an example, then fill in the real source.</span>
          <div style={{ position: "relative", justifySelf: "start" }}>
            <button type="button" style={{ ...btn(false), minHeight: 40 }} aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(!open)}>
              Pick an example <ChevronDown size={13} />
            </button>
            {open ? (
              <ul role="listbox" aria-label="Examples of where the details came from" style={{ position: "absolute", zIndex: 5, top: "calc(100% + 4px)", left: 0, margin: 0, padding: 4, listStyle: "none", width: 320, maxWidth: "80vw", background: C.surface, border: `1px solid ${C.border}`, borderRadius: 10, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" }}
                onKeyDown={(e) => { if (e.key === "Escape") { setOpen(false); boxRef.current?.focus(); } }}>
                {SOURCE_EXAMPLES.map((f, i) => (
                  <li key={f.label} role="option" aria-selected="false">
                    <button type="button" autoFocus={i === 0} style={{ all: "unset", boxSizing: "border-box", width: "100%", padding: "8px 10px", borderRadius: 8, cursor: "pointer", display: "grid", gap: 2 }}
                      onMouseEnter={(e) => { e.currentTarget.style.background = C.paperSoft; }} onMouseLeave={(e) => { e.currentTarget.style.background = ""; }}
                      onFocus={(e) => { e.currentTarget.style.background = C.paperSoft; }} onBlur={(e) => { e.currentTarget.style.background = ""; }}
                      onClick={() => onExample(f)}
                      onKeyDown={(e) => {
                        const items = e.currentTarget.closest("ul").querySelectorAll("button");
                        if (e.key === "ArrowDown") { e.preventDefault(); items[Math.min(i + 1, items.length - 1)].focus(); }
                        if (e.key === "ArrowUp") { e.preventDefault(); items[Math.max(i - 1, 0)].focus(); }
                      }}>
                      <span style={{ fontSize: 13, fontWeight: 600, color: C.textInk }}>{f.label}</span>
                      <span style={{ ...small, overflowWrap: "anywhere" }}>{f.text}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

// One setup check, shown where the problem is. Must fix (orange) blocks Start; should fix (amber) never does and can be set aside.
function IssueRow({ p, onFix, onSkip, busy, id, lead = "" }) {
  if (p.level === "info") return <div id={id} style={{ ...small, color: C.successInk }}>{p.text}</div>;
  const must = p.level === "must";
  const tone = must ? { bg: ORANGE.bg, line: ORANGE.line, ink: ORANGE.ink } : { bg: C.warningBg, line: C.pillWarnLine, ink: C.warningInk };
  return (
    <div id={id} style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", justifyContent: "space-between", fontSize: 13.5, lineHeight: 1.5, color: tone.ink, background: tone.bg, border: `1px solid ${tone.line}`, borderRadius: 10, padding: "8px 12px" }}>
      <span style={{ flex: "1 1 240px" }}><strong>{lead || (must ? "Must fix: " : "Should fix: ")}</strong>{p.text}{must ? "" : " You can still start."}</span>
      <span style={{ display: "flex", gap: 6 }}>
        {onFix ? <button type="button" onClick={onFix} style={must ? { background: ORANGE.solid, color: C.onAccent, border: 0, borderRadius: 8, padding: "6px 12px", fontSize: 13, fontWeight: 600, cursor: "pointer", whiteSpace: "nowrap" } : { ...btn(false), minHeight: 0, padding: "5px 10px", fontSize: 12.5, borderColor: C.pillWarnLine, color: tone.ink }}>{must ? "Fix" : "How to fix"}</button> : null}
        {p.skip && onSkip ? <button type="button" disabled={busy} title="Hide this heads-up for good. It does not stop the email campaign" onClick={onSkip} style={{ background: "transparent", border: 0, fontSize: 12.5, cursor: "pointer", color: tone.ink, whiteSpace: "nowrap" }}>Not now</button> : null}
      </span>
    </div>
  );
}

const CHIP_WORDS = { people: "Add people", quick_choice: "Choose who to email", step1: "Step 1: add where you found them", steps: "Add a step", mailboxes: "Connect a mailbox", credits: "Add credits", business: "Add business details", voice: "Add Voice", settings: "Check the rules" };
const lowerFirst = (t) => t.charAt(0).toLowerCase() + t.slice(1);
const issueLabel = (p) => CHIP_WORDS[p.fix] || (p.text.length > 48 ? `${p.text.slice(0, 46)}…` : p.text);

const Num = ({ n }) => <span aria-hidden="true" style={{ width: 26, height: 26, borderRadius: 13, background: C.cobaltSoft, color: C.cobalt, fontSize: 13, fontWeight: 700, display: "grid", placeItems: "center", flexShrink: 0 }}>{n}</span>;

function StepRow({ step, index, count, open, onOpen, onChange, onMove, onRemove, callOk, day, last, issues = [], fixes = {}, onSkip, busy, stats = null, quietIssues = false }) {
  const Icon = ICONS[step.channel] || Mail;
  const [fg, bg] = ACCENT[step.channel] || ACCENT.task;
  const set = (k) => (e) => onChange({ ...step, [k]: e.target.value });
  const isEmail = step.channel === "email" || step.channel === "manual_email";
  const isCall = step.channel === "call";
  const second = Boolean(step.body_b || step.subject_b);
  // The email box. A source statement goes right after the greeting, where a mail needs it, and the cursor is left after it for typing.
  const bodyBox = useRef(null);
  const cursorNext = useRef(null);
  const [examplesOpen, setExamplesOpen] = useState(false);
  useEffect(() => {
    const at = cursorNext.current;
    if (!at || !bodyBox.current) return;
    cursorNext.current = null;
    bodyBox.current.focus();
    bodyBox.current.setSelectionRange(at.from, at.to);
  }, [step.body]);
  // The fill-in words go where the person last had the cursor: subject or email, either version.
  const lastField = useRef({ key: "body", el: null });
  const [lastKey, setLastKey] = useState("body");
  const caretNext = useRef(null);
  const remember = (key) => (e) => {
    lastField.current = { key, el: e.target };
    setLastKey(key);
  };
  useEffect(() => {
    const at = caretNext.current;
    if (!at) return;
    caretNext.current = null;
    at.el.focus();
    at.el.setSelectionRange(at.pos, at.pos);
  }, [step.subject, step.body, step.subject_b, step.body_b]);
  const insertTag = (tag) => {
    const live = lastField.current.el?.isConnected;
    const key = live ? lastField.current.key : "body";
    const el = live ? lastField.current.el : bodyBox.current;
    const value = String(step[key] || "");
    const from = el && el.selectionStart != null ? el.selectionStart : value.length;
    const to = el && el.selectionEnd != null ? el.selectionEnd : from;
    const text = "{{" + tag + "}}";
    if (el) caretNext.current = { el, pos: from + text.length };
    onChange({ ...step, [key]: value.slice(0, from) + text + value.slice(to) });
  };
  const FIELD_NAMES = { subject: "Subject", body: "Email", subject_b: "Second version subject", body_b: "Second version email" };
  const shownKey = lastKey.endsWith("_b") && !second ? "body" : lastKey;
  const putAfterGreeting = (text, pick = "") => {
    const r = placeAfterGreeting(step.body, text, pick);
    cursorNext.current = { from: r.from, to: r.to };
    onChange({ ...step, body: r.body });
    setExamplesOpen(false);
  };
  const addSourceLine = () => {
    const end = sourceTagEnd(step.body);
    if (end >= 0) { // already in the email: take the person to it, ready to write after it
      cursorNext.current = null;
      bodyBox.current?.focus();
      bodyBox.current?.setSelectionRange(end, end);
      return;
    }
    putAfterGreeting("{{source_line}}");
  };
  const must = issues.filter((x) => x.level === "must").length;
  const open_issues = issues.filter((x) => x.level === "must" || x.level === "should").length; // a should-fix is still an open issue: the badge never says Ready over it
  const pill = (bgc, ink, text) => <span style={{ fontSize: 12, fontWeight: 600, padding: "3px 10px", borderRadius: 99, background: bgc, color: ink, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>{text}</span>;
  const connector = waitConnector(step, index);
  return (
    <li>
      {connector ? (
        <div className="jv-steprow" aria-label={connector}>
          <span />
          <span aria-hidden="true" style={{ justifySelf: "center", width: 2, background: C.borderLight }} />
          <span style={{ padding: "2px 0 8px" }}><span style={{ display: "inline-block", fontSize: 12, fontWeight: 600, color: C.neutralInk, background: C.neutralSoft, borderRadius: 99, padding: "3px 10px" }}>{connector}</span></span>
        </div>
      ) : null}
      <div className="jv-steprow">
      <span style={{ ...small, fontWeight: 600, textAlign: "right", paddingTop: 16 }}>{day}</span>
      <span aria-hidden="true" style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
        <span style={{ width: 30, height: 30, borderRadius: 15, marginTop: 8, display: "grid", placeItems: "center", background: bg, color: fg }}><Icon size={14} /></span>
        <span style={{ flex: 1, width: 2, marginTop: 4, background: last ? "transparent" : C.borderLight }} />
      </span>
      <div style={{ border: `1px solid ${must ? ORANGE.line : open ? C.cobalt : C.borderLight}`, borderRadius: 12, background: C.surface, overflow: "hidden", marginBottom: last ? 0 : 8, minWidth: 0 }}>
      <button type="button" onClick={onOpen} aria-expanded={open} style={{ all: "unset", boxSizing: "border-box", width: "100%", cursor: "pointer", display: "grid", gap: 8, padding: "10px 12px" }}>
        <span style={{ display: "flex", gap: "6px 10px", alignItems: "center", flexWrap: "wrap" }}>
        <span style={{ minWidth: 0, flex: "1 1 160px" }}>
          <span style={{ display: "block", fontSize: 14, fontWeight: 600, overflowWrap: "anywhere" }}>{index === 0 && step.channel === "email" && !String(step.subject || "").trim() ? "First email (no subject yet)" : stepLine(step)}</span>
          <span style={small}>{index === 0 ? "First step · " : ""}{typeOf(step.channel).label}{isCall && step.condition === "no_reply" ? ", if no reply" : isCall && step.condition === "opened_no_reply" ? ", if opened but no reply" : ""}{stats ? ` · ${stats.sent.toLocaleString("en-GB")} reached${stats.replied ? `, ${stats.replied} replied` : ""}` : ""}</span>
        </span>
        {stats ? (stats.openRate != null && stats.sent ? pill(C.cobaltSoft, C.cobaltDeep, `${stats.openRate}% opened`) : pill(C.neutralSoft, C.neutralInk, stats.sent ? `${stats.sent} sent` : "Not reached yet"))
          : open_issues ? pill(must ? ORANGE.bg : C.warningBg, must ? ORANGE.ink : C.warningInk, `${open_issues} to fix`) : pill(C.successBg, C.successInk, "Ready")}
        </span>
        {stats ? <span aria-hidden="true" style={{ display: "block", height: 6, borderRadius: 3, background: C.paperSoft, overflow: "hidden" }}><span style={{ display: "block", height: "100%", width: `${stats.share}%`, background: "var(--ui-accent)", borderRadius: 3 }} /></span> : null}
      </button>
      {issues.length && !quietIssues ? (
        <div style={{ display: "grid", gap: 6, margin: "0 12px 10px" }}>
          {issues.map((p) => <IssueRow key={p.id} p={p} id={`issue-${p.id}`} onFix={p.fix && fixes[p.fix] ? fixes[p.fix] : null} onSkip={p.skip && onSkip ? () => onSkip(p) : null} busy={busy} />)}
        </div>
      ) : null}
      {open ? (
        <div style={{ display: "grid", gap: 10, padding: "4px 12px 12px", borderTop: `1px solid ${C.borderLight}` }}>
          {index > 0 ? (
            <div style={row}>
              <label style={{ ...label, gridAutoFlow: "column", alignItems: "center", gap: 6 }}>Wait
                <input aria-label="Days to wait" type="number" min="0" max="365" style={{ ...input, width: 70 }} value={step.delay_days} onChange={set("delay_days")} /> days
                <input aria-label="Hours to wait" type="number" min="0" max="23" style={{ ...input, width: 70 }} value={step.delay_hours} onChange={set("delay_hours")} /> hours
              </label>
            </div>
          ) : null}
          {isEmail ? (
            <>
              <label style={label}>Subject{index > 0 && step.channel === "email" ? " (leave empty to reply in the same thread)" : ""}
                <input style={input} value={step.subject} onChange={set("subject")} onFocus={remember("subject")} maxLength={300} placeholder="Quick idea for {{company}}" />
              </label>
              <label style={label}>{step.channel === "manual_email" ? "The email you will send" : "Email"}
                <textarea ref={bodyBox} onFocus={(e) => { setExamplesOpen(false); remember("body")(e); }} style={{ ...input, minHeight: 110, resize: "vertical" }} value={step.body} onChange={set("body")} placeholder={"Hi {{first_name}},\n\n"} />
              </label>
              <div style={{ ...small, display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                <span>Fills in for each person, click to add it to <b>{FIELD_NAMES[shownKey]}</b> where your cursor is:</span>
                {["first_name", "last_name", "company", "personal_line"].map((t) => (
                  <button key={t} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => insertTag(t)} title={`Add {{${t}}} to ${FIELD_NAMES[shownKey]}`}
                    style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", background: C.paperSoft, border: `1px solid ${C.borderLight}`, borderRadius: 6, padding: "1px 6px", fontSize: 11.5, cursor: "pointer", color: "inherit" }}>
                    {"{{" + t + "}}"}
                  </button>
                ))}
              </div>
              <SourcePanel body={step.body} onAuto={addSourceLine} onExample={(f) => putAfterGreeting(f.text, f.pick)} open={examplesOpen} setOpen={setExamplesOpen} boxRef={bodyBox} />
              <FormPicker onPick={(id) => onChange({ ...step, body: [(step.body || "").trimEnd(), "{{form_link:" + id + "}}"].filter(Boolean).join(String.fromCharCode(10, 10)) })} />
              {step.channel === "email" ? (
                second ? (
                  <div style={{ display: "grid", gap: 8, padding: 10, background: C.paperSoft, borderRadius: 10 }}>
                    <strong style={{ fontSize: 12.5 }}>Second version (half the people get this one)</strong>
                    <input aria-label="Second version subject" style={input} value={step.subject_b} onChange={set("subject_b")} onFocus={remember("subject_b")} placeholder="Another subject" />
                    <textarea aria-label="Second version email" style={{ ...input, minHeight: 90, resize: "vertical" }} value={step.body_b} onChange={set("body_b")} onFocus={remember("body_b")} />
                    <button type="button" style={{ ...btn(false), justifySelf: "start" }} onClick={() => onChange({ ...step, subject_b: "", body_b: "" })}>Remove the second version</button>
                  </div>
                ) : <button type="button" style={{ ...btn(false), justifySelf: "start" }} onClick={() => onChange({ ...step, subject_b: step.subject, body_b: step.body || " " })}>Test a second version</button>
              ) : null}
            </>
          ) : null}
          {isCall ? (
            <>
              {!callOk ? <div role="status" style={{ ...small, color: TONES.amber.ink }}>Calls need the Voice plan. <button type="button" style={{ all: "unset", color: C.cobalt, cursor: "pointer", fontWeight: 600 }} onClick={() => openPlans("voice")}>See plans</button></div> : null}
              <label style={label}>What is this call for?
                <input style={input} value={step.goal} onChange={set("goal")} maxLength={600} placeholder="Ask if they'd like a 15 minute intro" />
              </label>
              <label style={label}>Talking points (optional)
                <textarea style={{ ...input, minHeight: 70, resize: "vertical" }} value={step.notes} onChange={set("notes")} placeholder="Mention the case study. Ask who handles this." />
              </label>
              <div style={row}>
                <label style={label}>Call when
                  <select style={input} value={step.condition} onChange={set("condition")}>
                    <option value="always">Always</option><option value="no_reply">They have not replied</option><option value="opened_no_reply">They opened but did not reply</option>
                  </select>
                </label>
                <label style={label}>Voicemail
                  <select style={input} value={step.voicemail} onChange={set("voicemail")}>
                    <option value="hang_up">Hang up</option><option value="leave_message">Leave a short message</option>
                  </select>
                </label>
                <label style={label}>If nobody answers
                  <select style={input} value={step.retries} onChange={set("retries")}>
                    <option value={0}>Move on</option><option value={1}>Try once more</option><option value={2}>Try twice more</option><option value={3}>Try three more times</option>
                  </select>
                </label>
              </div>
            </>
          ) : null}
          {!isEmail && !isCall ? (
            <>
              <label style={label}>Task
                <input style={input} value={step.title} onChange={set("title")} maxLength={120} placeholder={typeOf(step.channel).label} />
              </label>
              {step.channel === "linkedin_task" ? (
                <>
                  <label style={label}>What to do on LinkedIn
                    <select style={input} value={step.linkedin_action || "view"} onChange={set("linkedin_action")}>
                      {LINKEDIN_ACTIONS.map(([v, w]) => <option key={v} value={v}>{w}</option>)}
                    </select>
                  </label>
                  {step.linkedin_action === "connect" || step.linkedin_action === "message" ? (
                    <label style={label}>{step.linkedin_action === "connect" ? `Connection note (up to ${CONNECT_NOTE_LIMIT} characters)` : "Message"}
                      <textarea style={{ ...input, minHeight: 70, resize: "vertical" }} value={step.body} onChange={set("body")} maxLength={step.linkedin_action === "connect" ? CONNECT_NOTE_LIMIT : 1200}
                        placeholder="Hi {{first_name}}, ... Leave it empty and write one per person from the task." />
                    </label>
                  ) : null}
                  <div style={small}>You do it yourself on LinkedIn. Our extension shows the task, with the text to copy, when you open their profile.</div>
                </>
              ) : null}
              <label style={label}>What to do
                <textarea style={{ ...input, minHeight: 70, resize: "vertical" }} value={step.notes} onChange={set("notes")} placeholder="Instructions for whoever does it" />
              </label>
            </>
          ) : null}
          <div style={row}>
            <button type="button" aria-label="Move this step up" disabled={index === 0} style={btn(false, index === 0)} onClick={() => onMove(-1)}><ArrowUp size={14} /></button>
            <button type="button" aria-label="Move this step down" disabled={index === count - 1} style={btn(false, index === count - 1)} onClick={() => onMove(1)}><ArrowDown size={14} /></button>
            <button type="button" aria-label="Remove this step" disabled={count <= 1} style={{ ...btn(false, count <= 1), marginLeft: "auto", color: C.red }} onClick={onRemove}><Trash2 size={14} /> Remove step</button>
          </div>
        </div>
      ) : null}
      </div>
      </div>
    </li>
  );
}

// ── What needs the person today, on the same page ───────────────────────────
function NeedsYou({ tasks, replied, choices = 0, where = "above", onDone, onSkip, onMail, onDraft, busy, title = "Needs you today", onOpenCampaign = null }) {
  const [outcome, setOutcome] = useState({});
  const voiceOk = useConnection("call_step").available;
  const list = sortTasks(tasks);
  if (!list.length && !replied) return choices ? <div style={{ ...small, padding: "2px 2px" }}>{`${choices} ${choices === 1 ? "person is" : "people are"} waiting for your quick choice ${where}.`}</div> : null;
  return (
    <div style={{ ...(title ? card : {}), display: "grid", gap: 10, padding: 12 }}>
      {title ? <strong style={{ fontSize: 14 }}>{title}</strong> : null}
      {replied ? (
        <div style={{ ...row, justifyContent: "space-between" }}>
          <span style={{ fontSize: 13 }}>{replied} {replied === 1 ? "person has" : "people have"} replied.</span>
          <button type="button" style={btn(false)} onClick={onMail}>Read replies</button>
        </div>
      ) : null}
      {taskGroups(list).map(([gk, gw, rows]) => (
        <div key={gk} style={{ display: "grid", gap: 0 }}>
          <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: ".02em", color: gk === "overdue" ? C.red : C.slate }}>{gw} · {rows.length}</div>
      {rows.map((t) => {
        const call = t.kind === "call_task";
        const finder = t.kind === "task" && t.instead_of_email; // "find another way": three ways to do it
        return (
          <div key={t.id} style={{ display: "grid", gap: 6, padding: "9px 0", borderTop: `1px solid ${C.borderLight}` }}>
            <div style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontSize: 13.5, fontWeight: 600, overflowWrap: "anywhere" }}>{t.title}{t.needs_screening ? <> <Pill tone="amber">Check TPS first</Pill></> : null}</div>
                {t.instead_of_email ? <div style={small}>In place of an email, so the email campaign carries on.</div> : null}
                <div style={small}>{[t.contact, t.company, t.phone, t.email].filter(Boolean).join(" · ")}{t.due_at ? ` · due ${when(t.due_at)}` : ""}</div>
                {onOpenCampaign && t.campaign_id ? <button type="button" className="ui-link" title="Open this email campaign" onClick={() => onOpenCampaign(t.campaign_id)}>{t.journey || "Open its campaign"}</button> : null}
                {t.notes ? <div style={{ fontSize: 12.5, whiteSpace: "pre-wrap", marginTop: 4, color: C.textInk, overflowWrap: "anywhere" }}>{t.notes}</div> : null}
                {t.kind === "linkedin_task" ? (
                  <div style={{ ...row, marginTop: 6 }}>
                    {t.linkedin_url ? <a href={t.linkedin_url} target="_blank" rel="noreferrer" style={{ ...btn(false, busy), textDecoration: "none", display: "inline-flex", alignItems: "center" }}>Open profile</a> : null}
                    {t.linkedin_action && t.linkedin_action !== "view" && onDraft ? <button type="button" style={btn(false, busy)} disabled={busy} onClick={() => onDraft(t.id)}><Sparkles size={14} /> Write it for me</button> : null}
                    {t.notes ? <button type="button" style={btn(false, busy)} disabled={busy} onClick={() => navigator.clipboard?.writeText(t.notes.split("\n\n")[0]).then(() => notice("Copied."))}>Copy text</button> : null}
                  </div>
                ) : null}
              </div>
              {!call ? <button type="button" style={btn(true, busy)} disabled={busy} onClick={() => onDone(t.id, "")}>Done</button> : null}
              <button type="button" style={btn(false, busy)} disabled={busy} onClick={() => onSkip(t.id)}>Skip</button>
            </div>
            {finder ? (
              <div role="group" aria-label="Ways to reach them" style={row}>
                <button type="button" style={btn(false, busy)} disabled={busy || !t.phone} title={t.phone ? "Open the phone here and call. Check the number against the TPS register first" : "No phone number on file"}
                  onClick={() => { openPhone({ number: t.phone, name: t.contact || t.company }); onDone(t.id, "called"); }}>Call</button>
                <button type="button" style={btn(false, busy)} disabled={busy} title="Record that a letter is being sent" onClick={() => onDone(t.id, "letter")}>Send a letter</button>
                {!voiceOk ? <span style={{ ...small, color: TONES.amber.ink }}>Calling from here needs the Voice plan. <button type="button" style={{ all: "unset", color: C.cobalt, cursor: "pointer", fontWeight: 600 }} onClick={() => openPlans("voice")}>See plans</button></span> : null}
                <a href={`https://www.linkedin.com/search/results/all/?keywords=${encodeURIComponent([t.contact, t.company].filter(Boolean).join(" "))}`} target="_blank" rel="noreferrer"
                  style={{ ...btn(false, busy), textDecoration: "none", display: "inline-flex", alignItems: "center" }} onClick={() => onDone(t.id, "linkedin")}>Find on LinkedIn</a>
              </div>
            ) : null}
            {call ? (
              <div role="group" aria-label="How did the call go?" style={row}>
                {CALL_OUTCOMES.map(([v, w]) => (
                  <button key={v} type="button" disabled={busy} aria-pressed={outcome[t.id] === v} style={{ ...btn(outcome[t.id] === v, busy), padding: "5px 10px" }}
                    onClick={() => (outcome[t.id] === v ? onDone(t.id, v) : setOutcome((o) => ({ ...o, [t.id]: v })))}>{w}</button>
                ))}
                {outcome[t.id] ? <span style={small}>Press {CALL_OUTCOMES.find(([v]) => v === outcome[t.id])?.[1]} again to save.</span> : <span style={small}>Choose how it went.</span>}
              </div>
            ) : null}
          </div>
        );
      })}
        </div>
      ))}
    </div>
  );
}

// The "Tasks for you" tab on the campaigns page: what every campaign asks of the person, with the same buttons as on the campaign itself.
function TasksPanel({ onOpen, onChanged }) {
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setTasks((await api.journeyTasks()).tasks || []); setError(""); } catch (e) { setTasks((t) => t || []); setError(e.message || "Couldn't load your tasks."); } }, []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn, ok) => {
    setBusy(true);
    try { await fn(); notice(ok); await load(); onChanged?.(); } catch (e) { notice(e.message || "That didn't work. Try again."); } finally { setBusy(false); }
  };
  if (tasks === null) return <div style={{ padding: 16 }}><Loader compact label="Loading your tasks" /></div>;
  if (error) return <div style={{ padding: 16 }}><Note error>{error}</Note></div>;
  if (!tasks.length) return <div style={{ ...small, fontSize: 13.5, padding: "28px 16px", textAlign: "center" }}>No tasks for you. When a campaign needs you to call or write to someone, it shows here.</div>;
  return (
    <NeedsYou title="" tasks={tasks} busy={busy} onOpenCampaign={onOpen}
      onDone={(id, outcome) => act(() => api.journeyTaskDone(id, outcome), "Task done.")} onSkip={(id) => act(() => api.journeyTaskSkip(id), "Task skipped.")}
      onDraft={(id) => act(async () => { const r = await api.journeyTaskDraft(id); if (!r.text) throw new Error(r.reason || "No text could be written for them."); }, "Text written. Check it before you send it.")} />
  );
}

// "Search the register": for when none of the suggested companies is right. Type a name or a company number, pick the match.
function RegisterSearch({ busy, onPick }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  const [looking, setLooking] = useState(false);
  const go = async () => {
    if (q.trim().length < 3) return;
    setLooking(true);
    try { setRows((await api.registerSearch(q.trim())).results || []); } catch (_) { setRows([]); } finally { setLooking(false); }
  };
  if (!open) return <button type="button" style={btn(false, busy)} disabled={busy} title="Look the company up on the register by name or company number" onClick={() => setOpen(true)}>Search the register</button>;
  return (
    <div style={{ display: "grid", gap: 6, flexBasis: "100%" }}>
      <div style={row}>
        <input style={{ ...input, maxWidth: 320 }} autoFocus aria-label="Company name or number" placeholder="Company name or number" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} />
        <button type="button" style={btn(true, looking)} disabled={looking || q.trim().length < 3} onClick={go}>{looking ? "Searching…" : "Search"}</button>
        <button type="button" style={btn(false)} onClick={() => { setOpen(false); setRows(null); setQ(""); }}>Close</button>
      </div>
      {rows && !rows.length ? <div style={small}>Nothing on the register matches that. Try fewer words, or the company number.</div> : null}
      {(rows || []).map((x) => (
        <div key={x.id}><button type="button" style={btn(false, busy)} disabled={busy} onClick={() => onPick(x)}>
          Is this {niceName(x.name)}{x.number ? ` (${x.number})` : ""}{x.place ? `, ${niceName(x.place)}` : ""}?
        </button></div>
      ))}
    </div>
  );
}

// ── Who gets email, and the one-click choices that are left ─────────────────
function AudienceCard({ audience, busy, onChoose, onDeclared }) {
  const a = audience || {};
  const [consentFor, setConsentFor] = useState(null);
  const [soleFor, setSoleFor] = useState(""); // the contact whose "how do we reach them instead?" choice is open
  if (!a.text) return null;
  const choices = a.choices || [];
  return (
    <div style={{ ...card, display: "grid", gap: 10, padding: 12 }} aria-label="Who gets what">
      <strong style={{ fontSize: 14 }}>{a.text}</strong>
      {a.reach_other_way ? <div style={small}>Sole traders and individuals need their consent before a marketing email, so the email campaign makes a call, letter or LinkedIn task for them instead and carries on.</div> : null}
      {choices.map((c) => (
        <div key={c.lead_id} style={{ display: "grid", gap: 6, padding: "9px 0", borderTop: `1px solid ${C.borderLight}` }}>
          <div style={{ fontSize: 13.5, fontWeight: 600, overflowWrap: "anywhere" }}>{niceName(c.name)} <span style={{ ...small, fontWeight: 400 }}>{c.email}</span></div>
          <div style={row}>
            {(c.candidates || []).map((x) => (
              <button key={x.id} type="button" style={btn(false, busy)} disabled={busy} onClick={() => onChoose(c.lead_id, { business_record_id: x.id }, `Matched to ${niceName(x.name)}.`)}>
                Is this {niceName(x.name)}{x.number ? ` (${x.number})` : ""}?
              </button>
            ))}
            <RegisterSearch busy={busy} onPick={(x) => onChoose(c.lead_id, { business_record_id: x.id }, `Matched to ${niceName(x.name)}.`)} />
            <button type="button" style={btn(soleFor === c.lead_id, busy)} disabled={busy} aria-expanded={soleFor === c.lead_id} onClick={() => setSoleFor(soleFor === c.lead_id ? "" : c.lead_id)}>It's a sole trader</button>
            <button type="button" style={btn(false, busy)} disabled={busy} title="Opened by you or already a customer. You say how and when they agreed, and they can be emailed" onClick={() => setConsentFor(c)}>They've opted in / existing contact</button>
          </div>
          {!(c.candidates || []).length ? <div style={small}>No close match in the company register.</div> : null}
          {soleFor === c.lead_id ? (
            <div role="group" aria-label="How to reach them instead of email" style={{ display: "grid", gap: 6 }}>
              <div style={small}>Sole traders aren't emailed without consent. Their email steps are skipped and the journey carries on. How should we reach {c.name} instead?</div>
              <div style={row}>
                {[["call_task", "Call them", "After you check the number against the TPS register"], ["letter_task", "Send a letter", "A task with their address"], ["linkedin_task", "Reach them on LinkedIn", "A task with their profile"], ["", "Let the email campaign decide", "A call if there is a number, else a letter, else LinkedIn"]].map(([ch, label, tip]) => (
                  <button key={ch || "auto"} type="button" style={btn(false, busy)} disabled={busy} title={tip}
                    onClick={() => { setSoleFor(""); onChoose(c.lead_id, { sole_trader: true, ...(ch ? { channel: ch } : {}) }, `${c.name} will be reached another way${ch ? `: ${label.toLowerCase()}` : ""}.`); }}>{label}</button>
                ))}
              </div>
            </div>
          ) : null}
          {consentFor && consentFor.lead_id === c.lead_id ? (
            <div ref={(el) => { if (el && !el.dataset.seen) { el.dataset.seen = "1"; el.scrollIntoView({ block: "center", behavior: "smooth" }); } }} style={{ marginTop: 4 }}>
              <ConsentDeclaration key={c.lead_id} leadIds={[c.lead_id]} scope="account" count={1} onClose={() => setConsentFor(null)} onDone={(_, msg) => { setConsentFor(null); onDeclared?.(msg); }} />
            </div>
          ) : null}
        </div>
      ))}
      {a.quick_choice > choices.length ? <div style={small}>Showing {choices.length} of {a.quick_choice}. More show here as you answer these.</div> : null}
    </div>
  );
}

// A card that starts closed. The title opens it; `action` (a button) stays visible beside the title, `hint` explains the card on hover.
function Fold({ title, count, note, hint, action, defaultOpen = false, openSignal = 0, onClose, label: aria, children }) {
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => { if (openSignal) setOpen(true); }, [openSignal]); // asked to open (a Fix button); the title still closes it afterwards
  return (
    <div style={{ ...card, display: "grid", gap: open ? 10 : 0, padding: 12 }} aria-label={aria}>
      <div style={{ ...row, justifyContent: "space-between", flexWrap: "nowrap" }}>
        <button type="button" aria-expanded={open} title={hint ? `${hint} ${open ? "Click to close." : "Click to open."}` : open ? "Close" : "Open"} onClick={() => { if (open && onClose) onClose(); setOpen((o) => !o); }}
          style={{ all: "unset", cursor: "pointer", display: "flex", alignItems: "center", gap: 6, minWidth: 0, flex: 1, minHeight: 36, fontSize: 14, fontWeight: 700 }}>
          {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
          <span style={{ overflowWrap: "anywhere" }}>{title}</span>
          {count != null ? <span style={{ ...small, fontWeight: 500 }}>{count}</span> : null}
          {note ? <span style={{ fontSize: 12.5, fontWeight: 600, color: ORANGE.ink }}>{note}</span> : null}
        </button>
        {action}
      </div>
      {open ? children : null}
    </div>
  );
}

// ── Emails waiting for the person to read and approve ───────────────────────
function ApprovalQueue({ items, reason, busy, onSave, onApprove, onApproveAll }) {
  const [open, setOpen] = useState("");
  const [draft, setDraft] = useState({ subject: "", body: "" });
  if (!items.length) return null; // the warnings above already say emails are checked first; no second line when none are waiting
  const edit = (a) => { setOpen(a.id); setDraft({ subject: a.subject, body: a.body }); };
  return (
    <Fold label="Emails waiting for you" title={`${items.length} ${items.length === 1 ? "email is" : "emails are"} waiting for you`}
      hint="Emails written for this email campaign that wait for your OK before they are sent. Open to read, edit or approve each one."
      action={<button type="button" style={btn(true, busy)} disabled={busy} title="Approve every email in this list. They go out in the next sending window" onClick={onApproveAll}>Approve all {items.length}</button>}>
      {reason ? <div style={small}>{reason}.</div> : null}
      {items.map((a) => (
        <div key={a.id} style={{ display: "grid", gap: 6, padding: "9px 0", borderTop: `1px solid ${C.borderLight}` }}>
          {open === a.id ? (
            <>
              <input aria-label="Subject" style={input} value={draft.subject} maxLength={300} onChange={(e) => setDraft((d) => ({ ...d, subject: e.target.value }))} />
              <textarea aria-label="Email" style={{ ...input, minHeight: 120, resize: "vertical" }} value={draft.body} onChange={(e) => setDraft((d) => ({ ...d, body: e.target.value }))} />
              <div style={row}>
                <button type="button" style={btn(true, busy || !draft.body.trim())} disabled={busy || !draft.body.trim()} onClick={async () => { await onSave(a.id, draft); setOpen(""); }}>Save</button>
                <button type="button" style={btn(false)} onClick={() => setOpen("")}>Cancel</button>
              </div>
            </>
          ) : (
            <div style={{ display: "flex", gap: 8, alignItems: "flex-start", flexWrap: "wrap" }}>
              <div style={{ minWidth: 0, flex: "1 1 220px" }}>
                <div style={{ fontSize: 13.5, fontWeight: 600, overflowWrap: "anywhere" }}>{a.subject || "(reply in the same thread)"}{a.edited ? <span style={{ ...small, fontWeight: 400 }}> · edited</span> : null}</div>
                <div style={small}>To {[a.email, a.company].filter(Boolean).join(" · ")}</div>
                <div style={{ fontSize: 12.5, whiteSpace: "pre-wrap", marginTop: 4, color: C.textInk, overflowWrap: "anywhere", maxHeight: 96, overflow: "hidden" }}>{a.body}</div>
              </div>
              <button type="button" style={btn(false, busy)} disabled={busy} title="Change the subject or the wording before it goes" onClick={() => edit(a)}>Edit</button>
              <button type="button" style={btn(true, busy)} disabled={busy} title="Send this one in the next sending window" onClick={() => onApprove(a.id)}>Approve</button>
            </div>
          )}
        </div>
      ))}
    </Fold>
  );
}

// ── Rules: the same fields and look as the Voice and Social schedulers (days, times, a daily limit), then when to stop ──
const DAY_OPTIONS = WEEKDAYS.map(([n, w]) => ({ id: n, label: w }));
const ALWAYS_STOP = ["reply", "booking", "optout"];

function RulesPanel({ j, mailboxes, onSave, saving }) {
  const s = j.settings;
  const [draft, setDraft] = useState(() => ({
    mailbox_ids: s.mailbox_ids || [], days_of_week: s.days_of_week || [], sending_window_start: s.sending_window_start, sending_window_end: s.sending_window_end,
    daily_cap: s.daily_cap || 0, one_at_a_time: s.one_at_a_time !== false, on_not_interested: s.rules.on_not_interested !== false, on_form: s.rules.on_form !== false, unresponsive_days: s.rules.unresponsive_days,
    skip_stages: s.rules.skip_stages || [], approval_required: Boolean(s.approval_required),
  }));
  const [more, setMore] = useState(false);
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const toggleBox = (id) => set({ mailbox_ids: draft.mailbox_ids.includes(id) ? draft.mailbox_ids.filter((x) => x !== id) : [...draft.mailbox_ids, id] });
  const days = DAY_OPTIONS.filter((d) => draft.days_of_week.includes(d.id)).map((d) => d.label).join(", ");
  const from = mailboxes.filter((m) => draft.mailbox_ids.includes(m.id)).map((m) => m.email);
  const sentence = days
    ? `Emails go out ${days}, between ${draft.sending_window_start} and ${draft.sending_window_end}${draft.daily_cap ? `, at most ${draft.daily_cap} a day` : ""}${from.length ? `, from ${from.join(", ")}` : ""}.`
    : "Pick the days emails may go out.";
  const stopValue = [...ALWAYS_STOP, ...(draft.on_not_interested ? ["not_interested"] : []), ...(draft.on_form ? ["form"] : [])];
  return (
    <div>
      <InfoNote tone={days && from.length ? undefined : "warn"}>{from.length ? sentence : `${sentence} Choose an email account to send from.`}</InfoNote>
      <Field label="Send emails as" hint={mailboxes.length ? "Pick one or more. The email campaign spreads its emails across them." : ""}>
        {mailboxes.length ? (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <Chips options={mailboxes.map((m) => ({ id: m.id, label: m.email }))} value={draft.mailbox_ids} onChange={(v) => set({ mailbox_ids: v })} />
          </div>
        ) : <div style={small}>No email account is connected yet. Connect one under Email accounts.</div>}
      </Field>
      <Field label="Send on">
        <Chips options={DAY_OPTIONS} value={draft.days_of_week} onChange={(v) => set({ days_of_week: v })} />
      </Field>
      <FieldRow>
        <Field label="From"><input type="time" aria-label="Send from" style={timeInput} value={draft.sending_window_start} onChange={(e) => set({ sending_window_start: e.target.value })} /></Field>
        <Field label="Until"><input type="time" aria-label="Send until" style={timeInput} value={draft.sending_window_end} onChange={(e) => set({ sending_window_end: e.target.value })} /></Field>
        <Field label="Most emails a day" hint="0 means no extra limit."><input type="number" min="0" aria-label="Most emails a day" style={timeInput} value={draft.daily_cap} onChange={(e) => set({ daily_cap: Number(e.target.value) || 0 })} /></Field>
      </FieldRow>
      <Field label="Stop for a person when they" hint="Replying, booking a meeting and opting out always stop it, so nobody who answers is written to again.">
        <Chips options={[{ id: "reply", label: "Reply" }, { id: "booking", label: "Book a meeting" }, { id: "optout", label: "Opt out" }, { id: "not_interested", label: "Say they are not interested" }, { id: "form", label: "Send back a form" }]}
          value={stopValue} onChange={(v) => set({ on_not_interested: v.includes("not_interested"), on_form: v.includes("form") })} />
      </Field>
      <Field label="Before each email goes" hint="Always on while a mailbox is still warming up.">
        <Chips options={[{ id: "approve", label: "Let me read and approve it" }]} value={draft.approval_required ? ["approve"] : []} onChange={(v) => set({ approval_required: v.includes("approve") })} />
      </Field>
      <div style={{ marginBottom: 14 }}>
        <button type="button" aria-expanded={more} style={secBtn} onClick={() => setMore((m) => !m)}>{more ? "Fewer options" : "More options"}</button>
      </div>
      {more ? (
        <>
          <Field label="Mark as no answer after" hint="Days of silence after the last step. 0 means never.">
            <input type="number" min="0" max="60" aria-label="Days of silence before no answer" style={{ ...timeInput, width: 140 }} value={draft.unresponsive_days} onChange={(e) => set({ unresponsive_days: Number(e.target.value) || 0 })} />
          </Field>
          <Field label="Leave out anyone whose stage is">
            <Chips options={STAGES.map(([v, w]) => ({ id: v, label: w }))} value={draft.skip_stages} onChange={(v) => set({ skip_stages: v })} />
          </Field>
          <Field label="Other email campaigns">
            <Chips options={[{ id: "one", label: "Skip people already in another running email campaign" }]} value={draft.one_at_a_time ? ["one"] : []} onChange={(v) => set({ one_at_a_time: v.includes("one") })} />
          </Field>
        </>
      ) : null}
      <button type="button" style={{ ...priBtn, opacity: saving ? 0.6 : 1 }} disabled={saving} onClick={() => onSave({
        mailbox_ids: draft.mailbox_ids, days_of_week: draft.days_of_week, sending_window_start: draft.sending_window_start, sending_window_end: draft.sending_window_end,
        daily_cap: draft.daily_cap, one_at_a_time: draft.one_at_a_time, approval_required: draft.approval_required, rules: { on_not_interested: draft.on_not_interested, on_form: draft.on_form, unresponsive_days: draft.unresponsive_days, skip_stages: draft.skip_stages },
      })}>{saving ? <><Spinner size={13} /> Saving</> : "Save"}</button>
    </div>
  );
}

// ── One journey, all on one page ────────────────────────────────────────────
// A draft shows the numbered setup (1 Who gets it, 2 What happens, 3 How it sends) with each must-fix in orange where it belongs.
// Once it has run (running, paused, finished) the same parts sit under three tabs: Sequence, People and results, Schedule and rules.
const JP_CSS = `
.jp-split{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,5fr);gap:16px;align-items:start}
.jp-side{display:grid;gap:12px;align-content:start}
.jp-tabs{display:inline-flex;background:var(--ui-sunken);border-radius:9px;padding:3px;gap:3px;max-width:100%;overflow-x:auto;justify-self:start}
.jp-tab{border:none;cursor:pointer;border-radius:7px;padding:7px 14px;font-size:13px;font-weight:600;font-family:inherit;background:transparent;color:var(--ui-muted);white-space:nowrap;min-height:34px}
.jp-tab[aria-selected="true"]{background:${C.surface};color:var(--ui-ink);box-shadow:0 1px 2px rgba(0,0,0,.1)}
.jp-tab:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
.jp-week{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}
.jp-day{all:unset;box-sizing:border-box;cursor:pointer;display:grid;gap:8px;justify-items:center;padding:10px 6px;border-radius:10px;border:1px solid ${C.border};background:${C.surface};min-height:44px}
.jp-day[data-on="true"]{border-color:var(--ui-accent);background:var(--ui-accent-soft,${C.cobaltSoft})}
.jp-day:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
.jp-ptable{width:100%;border-collapse:collapse;font-size:13px}
.jp-ptable th{font-size:11px;font-weight:700;color:${C.slate};text-transform:uppercase;letter-spacing:.03em;text-align:left;padding:8px 12px;background:${C.neutralBg};border-bottom:1px solid ${C.borderLight}}
.jp-ptable td{padding:10px 12px;border-bottom:1px solid ${C.borderLight};vertical-align:middle}
.jp-ptable tr:last-child td{border-bottom:0}
.jp-search{position:relative;display:flex;align-items:center;flex:1 1 200px;max-width:280px}
.jp-search svg{position:absolute;left:10px;color:${C.slate};pointer-events:none}
.jp-search input{width:100%;box-sizing:border-box;height:36px;padding:0 10px 0 32px;border:1px solid ${C.border};border-radius:8px;font-size:13px;font-family:inherit;background:${C.surface}}
.jp-search input:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
.jp-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
[data-mid="true"] .jp-split{grid-template-columns:minmax(0,1fr)}
[data-sm="true"] .jp-week{grid-template-columns:repeat(4,minmax(0,1fr))}
[data-sm="true"] .jp-ptable thead{display:none}
[data-sm="true"] .jp-ptable tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px;padding:10px 12px;border-bottom:1px solid ${C.borderLight}}
[data-sm="true"] .jp-ptable td{padding:0;border:0}
[data-sm="true"] .jp-ptable td[data-c="contact"]{grid-column:1/2}
[data-sm="true"] .jp-ptable td[data-c="status"]{grid-column:2/3;grid-row:1;justify-self:end}
[data-sm="true"] .jp-ptable td[data-c="step"],[data-sm="true"] .jp-ptable td[data-c="next"]{grid-column:1/3;font-size:12px;color:${C.slate}}
[data-sm="true"] .jp-ptable td[data-c="action"]{grid-column:1/3;justify-self:start;text-align:left}
[data-sm="true"] .jp-search{max-width:none}
`;

const initials = (p) => (String(p.name || p.company || p.email || "?").split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("") || "?").toUpperCase();
const SideCard = ({ title, action, children, label: aria }) => (
  <section style={{ ...card, display: "grid", gap: 10, padding: 14 }} aria-label={aria || title}>
    <div style={{ ...row, justifyContent: "space-between", flexWrap: "nowrap" }}><strong style={{ fontSize: 14.5 }}>{title}</strong>{action}</div>
    {children}
  </section>
);
const linkBtn = { all: "unset", cursor: "pointer", color: C.cobalt, fontSize: 13, fontWeight: 600 };
const MAILBOX_WORDS = { active: "Ready to send", graduated: "Ready to send", warming: "Warming up: sends a few a day" };
const ANSWERED = ["replied", "booked", "form_returned"];

function JourneyPage({ id, outreach, lists, onGo, onAskAssistant, onChanged, onGone }) {
  const [j, setJ] = useState(null);
  const [err, setErr] = useState("");
  const [steps, setSteps] = useState([]);
  const [dirty, setDirty] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [openStep, setOpenStep] = useState(-1);
  const [menu, setMenu] = useState(false);
  const [addMenu, setAddMenu] = useState(false);
  const addRef = useRef(null);
  const [menuBox, setMenuBox] = useState(null); // where the open Add a step menu sits, kept inside the window (never clipped by a scrolling parent)
  useEffect(() => {
    if (!addMenu) { setMenuBox(null); return; }
    const r = addRef.current?.getBoundingClientRect();
    if (!r) return;
    const width = Math.min(300, window.innerWidth - 16), gap = 8;
    const below = window.innerHeight - r.bottom - gap - 4, above = r.top - gap - 4;
    const up = below < 280 && above > below;
    setMenuBox({ left: Math.max(gap, Math.min(r.left, window.innerWidth - width - gap)), width,
      ...(up ? { bottom: window.innerHeight - r.top + 4, maxHeight: above } : { top: r.bottom + 4, maxHeight: below }) });
  }, [addMenu]);
  const [adding, setAdding] = useState(false);
  const [peopleSignal, setPeopleSignal] = useState(0); // bumped to open the People card
  const [rules, setRules] = useState(false);
  const [looks, setLooks] = useState(false); // the "Look of the emails" drawer
  const [brandOpen, setBrandOpen] = useState(false);
  const emailDesign = useEmailDesign();
  const [details, setDetails] = useState(false);
  const [advice, setAdvice] = useState(null);
  const [listId, setListId] = useState("");
  const [paste, setPaste] = useState("");
  const [count, setCount] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("sequence"); // kept across the 20-second refresh
  const [pShow, setPShow] = useState("all");
  const [pq, setPq] = useState("");
  const [boxRef, size] = useBox();
  const callOk = useConnection("call_step").available;
  const stepsRef = useRef(false);

  const load = useCallback(async (keepSteps) => {
    try {
      const r = await api.journey(id);
      setJ(r.journey);
      setErr("");
      if (!keepSteps || !stepsRef.current) setSteps(r.journey.steps);
    } catch (e) {
      setErr(e.message || "Couldn't load this email campaign.");
    }
  }, [id]);
  const [msg, run] = useAction(() => { load(false); onChanged?.(); });
  useEffect(() => { stepsRef.current = false; setDirty(false); setOpenStep(-1); setJ(null); load(false); }, [id, load]);
  useEffect(() => { stepsRef.current = dirty; }, [dirty]);
  useEffect(() => {
    if (!j || j.status !== "running") return undefined;
    const t = setInterval(() => load(true), 20000);
    return () => clearInterval(t);
  }, [j && j.status, load]); // eslint-disable-line react-hooks/exhaustive-deps
  const sentSoFar = j ? Number(j.results?.sent) || 0 : 0;
  useEffect(() => { // the People tab's advice card reads the same advice as the Results drawer
    if (tab !== "people" || !j || j.status === "draft" || !sentSoFar || advice !== null) return;
    api.journeySuggestions(j.id).then((r) => setAdvice(r.suggestions || [])).catch(() => setAdvice([]));
  }, [tab, j && j.id, j && j.status, sentSoFar, advice]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!j) return err ? <Note error>{err}</Note> : <Loader fill label="Opening the campaign" />;
  const red = blockers(j.preflight);
  const route = routeIssues(j.preflight, j.audience?.text ? `${j.audience.text}.` : ""); // the who-gets-what line is already in its own card
  const live = j.status === "running";
  const draft = j.status === "draft";
  const settings = j.settings || {};
  const edit = (next) => { setSteps(next); setDirty(true); };
  // Fix for "Step 1 does not say where you found them": puts {{source_line}} after the greeting, opens the step to show it. Each person's email
  // gets the real sentence ("We found Acme Ltd on ... on 3 Dec 2026.") in its place; nobody ever sees the tag.
  const addSourceLine = () => {
    if (!steps.length) return;
    edit(steps.map((x, k) => (k === 0 ? { ...x, body: withSourceLine(x.body) } : x)));
    setOpenStep(0);
  };
  const toTab = (t, then) => { if (!draft) setTab(t); setTimeout(then, draft ? 0 : 80); }; // a fix whose place sits under another tab opens that tab first
  const fix = { people: () => { // open the People card, bring it into view and put the cursor on its first field, so the click visibly does something
      setAdding(true);
      setPeopleSignal((n) => n + 1);
      toTab("people", () => setTimeout(() => {
        const box = document.getElementById(`ppl-${j.id}`);
        box?.scrollIntoView({ behavior: "smooth", block: "center" });
        box?.querySelector("select")?.focus({ preventScroll: true });
      }, 80));
    }, step1: () => toTab("sequence", addSourceLine), settings: () => setRules(true), mailboxes: () => onGo("mailboxes"), business: () => onGo("business"), credits: () => onGo("subscription"), voice: () => openPlans("voice"),
    steps: () => toTab("sequence", () => setAddMenu(true)), quick_choice: () => toTab("people", () => document.getElementById(`aud-${j.id}`)?.scrollIntoView({ behavior: "smooth", block: "center" })) };
  const days = dayLabels(steps);
  const skipHeadsUp = (p) => task(() => api.emailSkipWarning(p.skip.mailbox_id, p.skip.kind), "Skipped. It won't show again.");
  const people = j.people || [];
  const shown = showAll ? people : people.slice(0, 5);
  const mailList = parseLeads(paste);
  const preview = async (lid) => { setListId(lid); setCount(null); if (lid) { try { setCount(await api.journeyPeople(j.id, { list_id: lid, how_many: 200, dry_run: true })); } catch (e) { setCount({ error: e.message }); } } };
  const task = async (fn, ok) => {
    setBusy(true);
    try { await fn(); notice(ok); await load(true); onChanged?.(); } catch (e) { notice(e.message || "That didn't work. Try again."); } finally { setBusy(false); }
  };
  const showIssue = (p) => (document.getElementById(`issue-${p.id}`) || document.getElementById(`ppl-${j.id}`))?.scrollIntoView({ behavior: "smooth", block: "center" });
  const toFirstFix = () => { const p = route.must[0]; if (p) showIssue(p); };
  const openResults = () => { setDetails(true); setAdvice(null); api.journeySuggestions(j.id).then((r) => setAdvice(r.suggestions)).catch(() => setAdvice([])); };
  const removePerson = (p) => run(() => api.journeyRemovePerson(j.id, p.id), `Removed ${p.name || p.email || "them"} from this email campaign.`);
  const fixAddress = async (p) => {
    const fixed = await askText({ title: "Fix this email address", label: `${p.name || p.company || "This person"}: what is the right address?`, initial: String(p.email || "").replace(/[.\s]+$/, ""), confirm: "Save" });
    const addr = String(fixed || "").trim();
    if (!addr || addr === p.email) return;
    const [first = "", ...rest] = String(p.name || "").split(" ");
    run(async () => { await api.journeyRemovePerson(j.id, p.id); return api.journeyPeople(j.id, { people: [{ email: addr, first_name: first, last_name: rest.join(" "), company: p.company || "" }] }); }, `Address fixed for ${p.name || p.company || addr}.`);
  };
  const boxes = (outreach.mailboxes || []).filter((m) => (settings.mailbox_ids || []).includes(m.id));
  const lastDay = days.length ? Number(days[days.length - 1].replace(/^Day (\d+).*$/, "$1")) || 0 : 0;

  const noOne = !people.length && j.status !== "completed"; // nobody yet: the way to add people is open straight away, with no button to press first
  const addPeopleForm = adding || noOne ? (
    <div style={{ display: "grid", gap: 8 }}>
      <label style={label}>From one of your lists
        <select style={input} value={listId} onChange={(e) => preview(e.target.value)}>
          <option value="">Choose a list</option>
          {lists.map((l) => <option key={l.id} value={l.id}>{l.name} ({(l.ids || []).length})</option>)}
        </select>
      </label>
      {count ? <div style={{ fontSize: 12.5 }}>{count.error ? count.error : addedText(count)}</div> : null}
      {listId && count && !count.error && count.added ? (
        <button type="button" style={{ ...btn(true), justifySelf: "start" }} onClick={() => run(async () => { const out = await api.journeyPeople(j.id, { list_id: listId, how_many: 200 }); setListId(""); setCount(null); setAdding(false); return out; }, `Added ${count.added}. ${live ? "They start in the next sending window." : "Nothing is sent until the email campaign is running."}`)}>Add {count.added}</button>
      ) : null}
      <label style={label}>Or paste people (email, first name, last name, company; one per line)
        <textarea style={{ ...input, minHeight: 70, fontFamily: "monospace" }} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder="ann@client.com, Ann, Lee, Client Ltd" />
      </label>
      {mailList.length ? <button type="button" style={{ ...btn(true), justifySelf: "start" }} onClick={() => run(async () => { const out = await api.journeyPeople(j.id, { people: mailList }); setPaste(""); setAdding(false); return out; }, `Added ${mailList.length} (those already in or on the do-not-email list are skipped).`)}>Add {mailList.length}</button> : null}
    </div>
  ) : null;

  // The steps: the same editable timeline in a draft and once running (running adds each step's numbers).
  const canPreview = Boolean(people.length && steps.some((x) => x.channel === "email" && x.key)); // a real person and a saved email to show them
  const stepsEditor = (
    <div style={{ ...card, display: "grid", gap: 10, padding: 12 }} aria-label="Steps">
      <div style={{ ...row, justifyContent: "space-between" }}>
        {draft ? <span style={{ ...row, flexWrap: "nowrap" }} title="What happens, in order: each step is an email, a call or a task, and how long to wait before it. Click a step to change it"><Num n={2} /><strong style={{ fontSize: 16 }}>What happens, and when</strong></span>
          : <span style={{ ...row }}><strong style={{ fontSize: 15 }}>{steps.length} {steps.length === 1 ? "step" : "steps"}</strong><span style={small}>Click a step to read or change it</span></span>}
        <div style={row}>
        {canPreview ? <PreviewButton onClick={() => setPreviewOpen(true)} title="See each email as one of the people in this campaign will get it" /> : null}
        {dirty ? (
          <div style={row}>
            <button type="button" style={btn(false)} title="Throw away the changes you haven't saved" onClick={() => { setSteps(j.steps); setDirty(false); notice("Changes undone."); }}>Undo</button>
            <button type="button" style={btn(true)} title="Keep your changes to the steps" onClick={() => run(async () => { await api.journeySteps(j.id, stepsForSave(steps)); setDirty(false); }, live ? "Saved. People part-way through keep their place." : "Saved.")}>Save changes</button>
          </div>
        ) : null}
        </div>
      </div>
      {previewOpen && canPreview ? <PreviewDialog onClose={() => setPreviewOpen(false)}><PreviewBox journeyId={j.id} people={people} steps={steps} /></PreviewDialog> : null}
      {draft ? route.steps.map((p) => <IssueRow key={p.id} p={p} id={`issue-${p.id}`} onFix={p.fix && fix[p.fix] ? fix[p.fix] : null} />) : null}
      <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 0 }}>
        {steps.map((s, i) => (
          <StepRow key={s.key || i} step={s} index={i} count={steps.length} open={openStep === i} callOk={callOk}
            day={days[i]} last={i === steps.length - 1} issues={draft && i === 0 ? route.step1 : []} fixes={fix} busy={busy} onSkip={skipHeadsUp}
            stats={draft ? null : stepStats(j.results, s, i)}
            onOpen={() => setOpenStep(openStep === i ? -1 : i)} onChange={(n) => edit(steps.map((x, k) => (k === i ? n : x)))}
            onMove={(by) => { edit(moveStep(steps, i, by)); setOpenStep(i + by); }}
            onRemove={() => { edit(steps.filter((_, k) => k !== i).map((x, k) => (k === 0 ? { ...x, delay_days: 0, delay_hours: 0 } : x))); setOpenStep(-1); }} />
        ))}
      </ol>
      <div ref={addRef} style={{ position: "relative", justifySelf: "start", zIndex: 90 }}>
        <button type="button" aria-expanded={addMenu} style={btn(false)} title="Add an email, a call or a task to the end of the email campaign" onClick={() => setAddMenu((m) => !m)}><Plus size={14} /> Add a step</button>
        {addMenu ? (
          <>
            <div onClick={() => setAddMenu(false)} style={{ position: "fixed", inset: 0, zIndex: 95 }} />
            <div className="ui-menu ui-menu--left" role="menu" style={{ zIndex: 100, minWidth: 0, position: "fixed", right: "auto", overflowY: "auto", visibility: menuBox ? "visible" : "hidden", ...menuBox }}>
              {STEP_TYPES.map((t) => {
                const Icon = ICONS[t.channel];
                const locked = t.needs === "call_step" && !callOk;
                return (
                  <button key={t.channel} type="button" role="menuitem" className="ui-menu-item"
                    onClick={() => { setAddMenu(false); if (locked) { openPlans("voice"); return; } const next = [...steps, blankStep(t.channel, steps.length)]; edit(next); setOpenStep(next.length - 1); }}>
                    <Icon size={14} /> <span style={{ display: "grid", textAlign: "left" }}><span>{t.label}{locked ? " (needs Voice)" : ""}</span><span style={small}>{t.hint}</span></span>
                  </button>
                );
              })}
            </div>
          </>
        ) : null}
      </div>
    </div>
  );

  // Approval is a setting, so it is a plain line here and not a warning: the reason comes from the server, the change is under Rules.
  const approvalFact = j.approval?.reason && steps.some((x) => x.channel === "email") ? { label: "Approval", text: `${j.approval.reason}. Open Rules to change it.` } : null;
  const scheduleFacts = j.schedule?.facts?.length ? (
    <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "minmax(0, 150px) minmax(0, 1fr)", gap: "6px 12px", fontSize: 13, lineHeight: 1.45 }}>
      {[...j.schedule.facts, { label: "Daily limit", text: settings.daily_cap ? `${settings.daily_cap} emails a day` : "No extra limit" }, ...(approvalFact ? [approvalFact] : [])].map((f) => (
        <React.Fragment key={f.label}>
          <dt style={{ color: C.slate, fontWeight: 600 }}>{f.label}</dt>
          <dd style={{ margin: 0 }}>{f.text}</dd>
        </React.Fragment>
      ))}
    </dl>
  ) : j.schedule?.lines?.length ? j.schedule.lines.map((line, i) => <div key={i} style={{ fontSize: 13, lineHeight: 1.45 }}>{line}</div>) : null;

  const nextSend = j.schedule ? (j.schedule.open_now ? "Sending is open now" : j.schedule.next_opens ? `Window opens ${j.schedule.next_opens}` : "No sending day is on") : "";
  const facts = [
    ["Days", sendDays(settings.days_of_week)],
    ["Hours", `${settings.sending_window_start || "09:00"} to ${settings.sending_window_end || "17:00"}${j.schedule?.timezone ? ` (${j.schedule.timezone})` : ""}`],
    ["Daily limit", settings.daily_cap ? `${settings.daily_cap} emails a day` : "No extra limit"],
    ...(nextSend && j.status !== "completed" ? [["Next send", nextSend]] : []),
  ];
  const factList = (
    <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "auto minmax(0, 1fr)", gap: "7px 14px", fontSize: 13 }}>
      {facts.map(([k, v]) => <React.Fragment key={k}><dt style={{ color: C.slate }}>{k}</dt><dd style={{ margin: 0, textAlign: "right", overflowWrap: "anywhere", fontVariantNumeric: "tabular-nums" }}>{v}</dd></React.Fragment>)}
    </dl>
  );

  const pRows = filterPeople(people, pShow, pq);
  const answered = people.filter((p) => ANSWERED.includes(p.status)).length;
  const peopleTab = (
    <div style={{ display: "grid", gap: 12 }}>
      <div id={`aud-${j.id}`}>
        <AudienceCard audience={j.audience} busy={busy} onChoose={(lid, body, ok) => task(() => api.leadEligibilityChoose(lid, body), ok)} onDeclared={(m) => task(async () => {}, m || "Saved. They can now be emailed.")} />
      </div>
      <section id={`ppl-${j.id}`} style={{ ...card, padding: 0, overflow: "hidden" }} aria-label="People">
        <div style={{ ...row, justifyContent: "space-between", padding: "12px 14px", borderBottom: `1px solid ${C.borderLight}` }}>
          <div role="group" aria-label="Show people" className="jp-tabs">
            {[["all", `All ${people.length}`], ["active", "In progress"], ["replied", `Replied ${answered}`]].map(([k, w]) => (
              <button key={k} type="button" className="jp-tab" style={{ padding: "5px 12px", minHeight: 30 }} aria-selected={pShow === k} aria-pressed={pShow === k} onClick={() => setPShow(k)}>{w}</button>
            ))}
          </div>
          <div style={{ ...row, flex: "1 1 280px", justifyContent: "flex-end" }}>
            <label className="jp-search"><Search size={15} aria-hidden="true" /><input type="search" aria-label="Search people" placeholder="Search people" value={pq} onChange={(e) => setPq(e.target.value)} /></label>
            {j.status !== "completed" && !noOne ? <button type="button" aria-expanded={adding} style={btn(false)} title="Add people from one of your lists, or paste their emails" onClick={() => setAdding((a) => !a)}><Plus size={14} /> Add people</button> : null}
          </div>
        </div>
        {addPeopleForm ? <div style={{ padding: "12px 14px", borderBottom: `1px solid ${C.borderLight}` }}>{addPeopleForm}</div> : null}
        {pRows.length ? (
          <table className="jp-ptable">
            <thead><tr><th>Contact</th><th>Step</th><th>Next send</th><th>Status</th><th><span className="jp-sr">Action</span></th></tr></thead>
            <tbody>
              {pRows.map((p) => {
                const pr = personRow(p, j, when);
                return (
                  <tr key={p.id}>
                    <td data-c="contact">
                      <span style={{ display: "flex", gap: 10, alignItems: "center", minWidth: 0 }}>
                        <span aria-hidden="true" style={{ width: 30, height: 30, borderRadius: 15, flexShrink: 0, background: C.paperSoft, color: C.textInk, fontSize: 11.5, fontWeight: 700, display: "grid", placeItems: "center" }}>{initials(p)}</span>
                        <span style={{ minWidth: 0 }}>
                          <span style={{ display: "block", fontWeight: 600, overflowWrap: "anywhere" }}>{p.name || p.company || p.email}</span>
                          <span style={{ ...small, overflowWrap: "anywhere" }}>{[p.name ? p.company : "", p.email].filter(Boolean).join(" · ")}</span>
                        </span>
                      </span>
                    </td>
                    <td data-c="step" style={{ fontVariantNumeric: "tabular-nums" }}>{pr.step || "—"}</td>
                    <td data-c="next">{pr.next || "—"}</td>
                    <td data-c="status"><Pill tone={pr.tone}>{pr.word}</Pill></td>
                    <td data-c="action" style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      {ANSWERED.includes(p.status) ? <button type="button" style={linkBtn} title="Open the Email Center to read and answer" onClick={() => onGo("mail")}>Read reply</button>
                        : p.status === "active" && p.bad_address ? <button type="button" style={linkBtn} onClick={() => fixAddress(p)}>Fix the address</button>
                        : <button type="button" style={{ ...linkBtn, color: C.slate, fontWeight: 500 }} title="Take this person out of the email campaign. They get nothing more from it" onClick={() => removePerson(p)}>Remove</button>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : <div style={{ ...small, padding: 16 }}>{people.length ? "Nobody here matches." : "Nobody in it yet."}</div>}
        {Number(j.results.people) > people.length ? <div style={{ ...small, padding: "8px 14px", borderTop: `1px solid ${C.borderLight}` }}>Showing the newest {people.length} of {j.results.people}.</div> : null}
      </section>
      {advice && advice.length ? (
        <section style={{ ...card, display: "flex", gap: 12, alignItems: "flex-start", flexWrap: "wrap", padding: 14 }} aria-label="Advice from the numbers">
          <span aria-hidden="true" style={{ width: 32, height: 32, borderRadius: 16, background: C.cobaltSoft, color: C.cobalt, display: "grid", placeItems: "center", flexShrink: 0 }}><Sparkles size={15} /></span>
          <div style={{ flex: "1 1 260px", minWidth: 0, display: "grid", gap: 4 }}>
            <strong style={{ fontSize: 14.5 }}>Advice from the numbers</strong>
            {advice.slice(0, 2).map((a, i) => <div key={i} style={{ fontSize: 13, lineHeight: 1.5, color: C.textInk }}>{a}</div>)}
          </div>
          <button type="button" style={btn(false)} onClick={openResults}>Results by step</button>
        </section>
      ) : null}
    </div>
  );

  const sequenceTab = stepsEditor; // the preview opens from the Preview button in the steps' heading

  const scheduleTab = (
    <div className="jp-split">
      <section style={{ ...card, display: "grid", gap: 14, padding: 16 }} aria-label="Sending schedule">
        <div style={{ ...row, justifyContent: "space-between" }}>
          <div style={{ minWidth: 0 }}>
            <strong style={{ fontSize: 16 }}>Sending schedule and rules</strong>
            <div style={small}>Emails only go out on the shaded days, between these hours.</div>
          </div>
          <button type="button" style={btn(false)} onClick={() => setRules(true)}><SlidersHorizontal size={14} /> Change</button>
        </div>
        <div className="jp-week">
          {weekStrip(settings).map((d) => (
            <button key={d.n} type="button" className="jp-day" data-on={d.on} title={`${d.label}: ${d.on ? `sends ${d.hours}` : "no sending"}. Click to change`} onClick={() => setRules(true)}>
              <span style={{ fontSize: 13, fontWeight: 600, color: d.on ? C.ink : C.slate }}>{d.label}</span>
              <span style={{ fontSize: 11.5, fontWeight: 600, fontVariantNumeric: "tabular-nums", borderRadius: 6, padding: "3px 6px", background: d.on ? "var(--ui-accent)" : C.paperSoft, color: d.on ? C.onAccent : C.slate, textAlign: "center" }}>{d.on ? d.hours.replace("–", "– ") : "Off"}</span>
            </button>
          ))}
        </div>
        {scheduleFacts || factList}
        <div style={{ display: "grid", gap: 4, paddingTop: 10, borderTop: `1px solid ${C.borderLight}` }}>
          <strong style={{ fontSize: 13.5 }}>When it stops for a person</strong>
          {safetyLines(settings).map((l) => <div key={l} style={{ fontSize: 13, lineHeight: 1.5 }}>{l}</div>)}
        </div>
      </section>
      <div className="jp-side">
        <SideCard title="Sending from" action={<button type="button" style={linkBtn} onClick={() => setRules(true)}>Change</button>}>
          {boxes.length ? boxes.map((m) => (
            <div key={m.id} style={{ display: "flex", gap: 10, alignItems: "center", justifyContent: "space-between", padding: "8px 10px", borderRadius: 10, border: `1px solid ${C.borderLight}` }}>
              <span style={{ minWidth: 0 }}><span style={{ display: "block", fontSize: 13.5, fontWeight: 600, overflowWrap: "anywhere" }}>{m.email}</span><span style={{ ...small, color: MAILBOX_WORDS[m.status] ? C.successInk : ORANGE.ink }}>{MAILBOX_WORDS[m.status] || "Can't send yet"}</span></span>
              {MAILBOX_WORDS[m.status] ? <Check size={16} aria-hidden="true" color={C.green} /> : <AlertCircle size={16} aria-hidden="true" color={ORANGE.solid} />}
            </div>
          )) : <div style={{ fontSize: 13, color: ORANGE.ink }}>No email account is chosen. <button type="button" style={linkBtn} onClick={() => setRules(true)}>Choose one</button></div>}
        </SideCard>
      </div>
    </div>
  );

  return (
    <div ref={boxRef} {...size} className="jp-root" style={{ display: "grid", gap: 14, minWidth: 0 }}>
      <style>{JP_CSS}</style>
      <div style={{ display: "grid", gap: 8 }}>
        <div style={{ ...row, justifyContent: "space-between", alignItems: "flex-start" }}>
          <div style={{ minWidth: 0 }}>
            <div style={row}>
              <button type="button" title="Rename" onClick={async () => { const n = await askText({ title: "Rename this email campaign", initial: j.name, confirm: "Save" }); if (n && n.trim()) run(() => api.journeySettings(j.id, { name: n.trim() }), "Renamed."); }}
                style={{ all: "unset", cursor: "pointer", fontSize: 20, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{j.name} <PenLine size={14} color={C.slate} aria-hidden="true" /></button>
              <Pill tone={statusOf(j).tone}>{statusOf(j).word}</Pill>
            </div>
            <div style={small}>{headline(j.results, j.tasks_open, j.status)}{steps.length > 1 ? ` · ${steps.length} steps over ${lastDay} ${lastDay === 1 ? "day" : "days"}` : ""}</div>
            {(j.brief || j.goal) ? <div title={j.brief || j.goal} style={{ ...small, overflowWrap: "anywhere" }}><strong style={{ fontWeight: 700 }}>Brief:</strong> {j.brief || j.goal}</div> : null}
          </div>
          <div style={row}>
            <button type="button" className="ui-btn ui-btn--ghost" title="Sending days and hours, daily limits, which mailbox sends, and when to stop" onClick={() => setRules(true)}><SlidersHorizontal size={14} /> Rules</button>
            <button type="button" className="ui-btn ui-btn--ghost" title="Send these emails with your logo, colours and buttons" onClick={() => setLooks(true)}><PenLine size={14} /> Design</button>
            <button type="button" className="ui-btn ui-btn--secondary" title="Ask the AI to explain, improve or change this email campaign" onClick={() => onAskAssistant?.()}><Bot size={14} /> Ask AI</button>
            {live ? <button type="button" className="ui-btn ui-btn--secondary" title="Stop sending for now. Nobody loses their place, and you can resume later" onClick={() => run(() => api.journeyStatus(j.id, "paused"), "Paused. Nobody loses their place.")}><Pause size={14} /> Pause</button>
              : j.status === "completed" ? null
              : red.length ? <button type="button" className="ui-btn ui-btn--secondary" title={`${red[0].text} Click to see what to fix`} onClick={toFirstFix}><Play size={14} /> {j.status === "paused" ? "Resume" : "Start"} · {red.length} to fix</button>
              : <button type="button" className="ui-btn ui-btn--primary" title={j.status === "paused" ? "Carry on sending" : "Start it"} onClick={async () => { const n = j.results?.in_progress || 0; if (j.status !== "paused" && n && !(await askConfirm({ title: `Start sending to ${n} ${n === 1 ? "person" : "people"}?`, body: `${j.schedule?.lines?.slice(0, 2).join(" ") || "The first step goes out in the next sending window."}${j.schedule?.finish ? ` The first email to everyone should be out by ${j.schedule.finish}.` : ""} You can pause it at any time.`, confirm: "Start" }))) return; run(() => api.journeyStatus(j.id, "running"), j.status === "paused" ? "Running again." : "Running. The first step goes out in the next sending window."); }}><Play size={14} /> {j.status === "paused" ? "Resume" : "Start"}</button>}
            <span style={{ position: "relative" }}>
              <button type="button" aria-label="More" title="More: copy, results and advice, stop, delete" aria-haspopup="menu" aria-expanded={menu} style={{ ...btn(false), padding: "0 9px" }} onClick={() => setMenu((m) => !m)}><MoreHorizontal size={16} /></button>
              {menu ? (
                <>
                  <div onClick={() => setMenu(false)} style={{ position: "fixed", inset: 0, zIndex: 95 }} />
                  <div className="ui-menu" role="menu" style={{ zIndex: 100 }}>
                    <button type="button" role="menuitem" className="ui-menu-item" title="Make a draft copy with the same steps and rules, with nobody in it" onClick={() => { setMenu(false); run(async () => { const r = await api.journeyClone(j.id); onChanged?.(r.journey.id); }, "Copied as a draft."); }}>Make a copy</button>
                    <button type="button" role="menuitem" className="ui-menu-item" title="Sent, opened, replied and bounced counts for each step, with tips to improve them" onClick={() => { setMenu(false); openResults(); }}>Results and advice</button>
                    {j.status === "completed" ? (
                      <button type="button" role="menuitem" className="ui-menu-item" title={j.archived ? "Show it in the Finished list again" : "Tidy it out of the list. Its results are kept and you can bring it back"} onClick={() => { setMenu(false); run(() => api.journeyStatus(j.id, j.archived ? "unarchived" : "archived"), j.archived ? "Brought back." : "Archived. Find it under Archived."); }}>{j.archived ? "Unarchive" : "Archive"}</button>
                    ) : null}
                    {j.status !== "completed" && j.status !== "draft" ? (
                      <button type="button" role="menuitem" className="ui-menu-item" style={{ color: C.red }} title="End it for everyone still in it. It can't be started again" onClick={async () => { setMenu(false); if (await askConfirm({ title: `Stop ${j.name}?`, body: "This ends it for everyone still in it. It can't be started again.", confirm: "Stop it", danger: true })) run(() => api.journeyStatus(j.id, "stopped"), "Stopped. Nobody else gets a step from it."); }}>Stop it</button>
                    ) : null}
                    <button type="button" role="menuitem" className="ui-menu-item" style={{ color: C.red }} title="Remove the email campaign and its tasks. Your saved companies and contacts stay" onClick={async () => { setMenu(false); if (await askConfirm({ title: `Delete ${j.name}?`, body: "This removes the email campaign, its tasks and everyone's place in it. Your saved companies and contacts are not deleted.", confirm: "Delete", danger: true })) { try { await api.journeyDelete(j.id); notice(`Deleted ${j.name}.`); onGone?.(); } catch (e) { notice(e.message || "Couldn't delete it. Try again."); } } }}><Trash2 size={14} /> Delete</button>
                  </div>
                </>
              ) : null}
            </span>
          </div>
        </div>
        <Note error={msg.error}>{msg.text}</Note>
      </div>

      {draft ? ( // setup checks lead a draft; each one also shows where it belongs below
        <NextLine what={route.must.length ? `Next: ${lowerFirst(issueLabel(route.must[0])).replace(/^(step \d+): (.*)$/, "in $1, $2")}.` : "Next: press Start."}
          why={route.must.length ? (route.must.length > 1 ? "Then:" : "After that you can press Start.") : `Everything is ready.${route.should.length ? " You can also look at:" : ""}`}
          button={route.must.length ? "Fix" : ""} onGo={() => { const p = route.must[0]; if (p.fix && fix[p.fix]) fix[p.fix](); else showIssue(p); }}>
          {(route.must.length ? route.must.slice(1) : route.should).map((p) => <React.Fragment key={p.id}>{" "}<button type="button" className="ui-link" onClick={() => showIssue(p)}>{issueLabel(p)}</button></React.Fragment>)}
        </NextLine>
      ) : j.status === "paused" && route.must.length ? ( // a paused campaign can't resume past these, so say why beside the Resume button
        <div style={{ display: "grid", gap: 6 }}>
          {route.must.map((p, i) => <IssueRow key={p.id} lead={i ? "Then: " : "Fix first: "} p={p} id={`issue-${p.id}`} onFix={p.fix && fix[p.fix] ? fix[p.fix] : null} />)}
        </div>
      ) : j.status === "paused" ? <NextLine what="It is paused." why="Nothing goes out. Press Resume when you are ready; nobody has lost their place." />
        : (j.results.waiting_on_a_task ? <div style={small}>{j.results.waiting_on_a_task} waiting on a task.</div> : null)}

      <ResultsBar results={j.results} finished={j.status === "completed"} onOpen={openResults} />

      <ApprovalQueue items={j.approvals || []} reason={j.approval?.reason} busy={busy}
        onSave={(aid, body) => task(() => api.journeyApprovalEdit(aid, body), "Saved. Approve it and it goes out as it reads now.")}
        onApprove={(aid) => task(() => api.journeyApprove(aid), "Approved. It goes out in the next sending window.")}
        onApproveAll={() => task(() => api.journeyApproveAll(j.id), "All approved. They go out in the next sending windows.")} />

      <NeedsYou tasks={j.tasks} choices={j.audience?.quick_choice || 0} where={draft ? "above" : "under People and results"} replied={j.results.by_status.replied} busy={busy} onMail={() => onGo("mail")}
        onDone={(tid, outcome) => task(() => api.journeyTaskDone(tid, outcome), "Task done.")} onSkip={(tid) => task(() => api.journeyTaskSkip(tid), "Task skipped.")}
        onDraft={(tid) => task(async () => { const r = await api.journeyTaskDraft(tid); if (!r.text) throw new Error(r.reason || "No text could be written for them."); },"Text written. Check it before you send it.")} />

      {draft ? (
        <>
          <div style={{ display: "grid", gap: 10 }}>
            <div style={{ ...row, justifyContent: "space-between" }}>
              <span style={{ ...row, flexWrap: "nowrap" }}><Num n={1} /><strong style={{ fontSize: 16 }}>Who gets it</strong><span style={small}>{j.results.people} {j.results.people === 1 ? "person" : "people"}</span></span>
            </div>
            <div id={`aud-${j.id}`}>
              <AudienceCard audience={j.audience} busy={busy} onChoose={(lid, body, ok) => task(() => api.leadEligibilityChoose(lid, body), ok)} onDeclared={(m) => task(async () => {}, m || "Saved. They can now be emailed.")} />
            </div>
            <div id={`ppl-${j.id}`} style={{ display: "grid", gap: 10 }}>
              {!noOne ? route.people.map((p) => <IssueRow key={p.id} p={p} id={`issue-${p.id}`} onFix={p.fix && fix[p.fix] ? fix[p.fix] : null} />) : null}
              <Fold label="People" title="People" count={j.results.people} note={noOne && route.people.length ? "Must fix: nobody added yet" : null} openSignal={peopleSignal} onClose={() => setAdding(false)}
                hint="Everyone in this email campaign, with where they are and what happens next. Open to see them, add more or remove someone."
                action={noOne ? null : <button type="button" aria-expanded={adding} style={btn(false)} title="Add people from one of your lists, or paste their emails" onClick={() => { if (!adding) setPeopleSignal((n) => n + 1); setAdding((a) => !a); }}><Plus size={14} /> Add people</button>}>
                {addPeopleForm}
                {shown.map((p) => (
                  <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 0", borderTop: `1px solid ${C.borderLight}` }}>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{ fontSize: 13.5, fontWeight: 600, overflowWrap: "anywhere" }}>{p.name || p.email || p.company}</div>
                      <div style={small}>{[p.company, p.email].filter(Boolean).join(" · ")}</div>
                      {p.timeline && p.timeline.length ? <div style={small}>{p.timeline[p.timeline.length - 1].text}</div> : null}
                      {p.status === "active" && p.bad_address ? (
                        <div style={{ ...small, color: ORANGE.ink }}>Won't be emailed: invalid address.{" "}
                          <button type="button" style={{ all: "unset", cursor: "pointer", textDecoration: "underline", color: C.cobalt }} onClick={() => fixAddress(p)}>Fix the address</button></div>
                      ) : null}
                      <div style={small}>{p.status === "active" && p.bad_address ? "" : p.status === "active" && p.on_hold ? "Waiting for your choice; their emails are on hold" : p.status === "active" ? "Queued" : (PERSON_WORDS[p.status] || p.status)}{p.status === "active" && (p.on_hold || p.bad_address) ? "" : p.status === "active" ? ` · starts when you press Start${j.schedule?.next_opens ? `, first window opens ${j.schedule.next_opens}` : ""}` : p.finish_reason ? ` · ${FINISH_WORDS[p.finish_reason] || p.finish_reason}` : ""}</div>
                    </div>
                    <button type="button" aria-label={`Remove ${p.email || p.name}`} title="Take this person out of the email campaign. They get nothing more from it" style={{ ...btn(false), padding: "0 9px" }} onClick={() => removePerson(p)}><X size={14} /></button>
                  </div>
                ))}
                {people.length > 5 ? <button type="button" style={{ ...btn(false), justifySelf: "start" }} onClick={() => setShowAll((s) => !s)}>{showAll ? "Show fewer" : `Show all ${people.length}`}</button> : null}
                {!people.length && !adding && !noOne ? <div style={small}>Nobody yet. Add a list, then start the email campaign.</div> : null}
              </Fold>
            </div>
          </div>

          {stepsEditor}

          <div style={{ ...card, display: "grid", gap: 10, padding: 12 }} aria-label="How it sends">
            <span style={{ ...row, flexWrap: "nowrap" }} title="The sending days, hours and speed set under Rules, and what they mean for this email campaign"><Num n={3} /><strong style={{ fontSize: 16 }}>How it sends</strong></span>
            {route.sending.map((p) => <IssueRow key={p.id} p={p} id={`issue-${p.id}`} onFix={p.fix && fix[p.fix] ? fix[p.fix] : null} onSkip={p.skip ? () => skipHeadsUp(p) : null} busy={busy} />)}
            {scheduleFacts || factList}
            {j.schedule?.facts?.length || j.schedule?.lines?.length ? <div style={small}>This is an estimate. Each person's exact next send shows under People once the email campaign is running.</div> : null}
          </div>
        </>
      ) : (
        <>
          <div role="tablist" aria-label="Campaign sections" className="jp-tabs">
            {[["sequence", `Steps (${steps.length})`], ["people", `People and results (${j.results.people})`], ["schedule", "Schedule and rules"]].map(([k, w]) => (
              <button key={k} type="button" role="tab" id={`jt-${k}`} aria-controls={`jp-${k}`} aria-selected={tab === k} className="jp-tab" onClick={() => setTab(k)}>{w}</button>
            ))}
          </div>
          <div role="tabpanel" id={`jp-${tab}`} aria-labelledby={`jt-${tab}`}>
            {tab === "sequence" ? sequenceTab : tab === "people" ? peopleTab : scheduleTab}
          </div>
        </>
      )}

      <Drawer open={rules} onClose={() => setRules(false)} title="Rules" sub={j.name} avatar={<span aria-hidden="true" style={{ width: 40, height: 40, borderRadius: 10, background: C.surfaceCool, display: "grid", placeItems: "center", color: C.slate }}><SlidersHorizontal size={18} /></span>}>
        <RulesPanel key={j.id + String(rules)} j={j} mailboxes={outreach.mailboxes} saving={busy} onSave={(body) => run(async () => { await api.journeySettings(j.id, body); setRules(false); }, "Saved.")} />
      </Drawer>
      <Drawer open={looks} onClose={() => setLooks(false)} title="Look of the emails" sub={j.name}>
        <div style={{ display: "grid", gap: 14 }}>
          <DesignBox design={emailDesign.design} designed={Boolean(emailDesign.design?.campaigns?.[j.id])}
            setDesigned={(on) => run(() => api.setEmailCampaignDesign(j.id, on).then(emailDesign.setDesign), on ? "Emails will go out with your brand design." : "Emails will go out as plain messages.")}
            onSetup={() => setBrandOpen(true)} />
          {(() => {
            const first = steps.find((x) => x.channel === "email" || x.channel === "manual_email");
            if (!first || !emailDesign.design) return null;
            return <><div style={small}>{emailDesign.design?.campaigns?.[j.id] ? "This is how the emails arrive." : "This is how they would look. The design is off, so emails go out as plain messages."}</div><DesignPreview subject={first.subject} body={first.body} brand={emailDesign.design.brand} mailboxId={(j.mailbox_ids || [])[0] || ""} height={420} /></>;
          })()}
          <div style={small}>Only emails are designed. Calls and tasks are not changed. Buttons: write a line like [Book a call](https://your-link) on its own.</div>
        </div>
      </Drawer>
      {brandOpen ? <BrandDialog design={emailDesign.design} mailboxes={outreach.mailboxes} subject={(steps.find((x) => x.channel === "email") || {}).subject || ""}
        body={(steps.find((x) => x.channel === "email") || {}).body || ""} onClose={() => setBrandOpen(false)} onSaved={(r) => emailDesign.setDesign(r)} /> : null}
      <Drawer open={details} onClose={() => setDetails(false)} title="Results and advice" sub={j.name}>
        <div style={{ display: "grid", gap: 14 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: 10 }}>
            {[["People", j.results.people], ["Sent", j.results.sent], ["Opened", j.results.opened], ["Replied", j.results.replied, `${j.results.reply_rate}%`], ["Bounced", j.results.bounced, `${j.results.bounce_rate}%`], ["Waiting on you", j.results.waiting_on_a_task]].map(([k, v, x]) => (
              <div key={k}><div style={{ fontSize: 20, fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>{v}{x ? <span style={{ fontSize: 12, color: C.slate }}> {x}</span> : null}</div><div style={small}>{k}</div></div>
            ))}
          </div>
          <StepTable results={j.results} />
          {Object.keys(j.results.variants || {}).length ? (
            <div style={{ display: "grid", gap: 4 }}>
              <strong style={{ fontSize: 13.5 }}>Second version test</strong>
              {Object.entries(j.results.variants).map(([k, v]) => <div key={k} style={{ fontSize: 13 }}>Version {k.toUpperCase()}: {v.sent} sent, {v.replied} replied ({v.reply_rate}%)</div>)}
            </div>
          ) : null}
          <div style={{ display: "grid", gap: 6 }}>
            <strong style={{ fontSize: 13.5, display: "flex", gap: 6, alignItems: "center" }}><Sparkles size={14} /> Advice from the numbers</strong>
            {advice === null ? <Spinner size={14} /> : advice.map((a, i) => <div key={i} style={{ fontSize: 13, lineHeight: 1.5 }}>{a}</div>)}
          </div>
        </div>
      </Drawer>
    </div>
  );
}

// ── Making a new journey: who it is for, a quick start (write it for me, or a ready-made one), or write the steps here ─
const NB_CSS = `
.nb-split{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,5fr);gap:16px;align-items:start}
.nb-chip{border:1px solid ${C.border};background:${C.surface};color:${C.textInk};border-radius:99px;padding:6px 12px;font-size:13px;font-weight:600;font-family:inherit;cursor:pointer;min-height:32px;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nb-chip[aria-pressed="true"]{background:var(--ui-accent);border-color:var(--ui-accent);color:${C.onAccent}}
.nb-chip:hover:not([aria-pressed="true"]){border-color:var(--ui-accent)}
.nb-chip:focus-visible,.nb-seg button:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
.nb-seg{display:inline-flex;background:var(--ui-sunken);border-radius:8px;padding:2px;gap:2px}
.nb-seg button{border:0;background:transparent;border-radius:6px;padding:4px 10px;font-size:12.5px;font-weight:600;font-family:inherit;color:var(--ui-muted);cursor:pointer}
.nb-seg button[aria-pressed="true"]{background:${C.surface};color:var(--ui-ink);box-shadow:0 1px 2px rgba(0,0,0,.1)}
.nb-name{all:unset;box-sizing:border-box;font-size:20px;font-weight:700;color:${C.ink};border-bottom:1px solid transparent;padding:2px 0;min-width:0;flex:1 1 260px}
.nb-name:focus{border-bottom:1px solid var(--ui-accent)}
.nb-name::placeholder{color:${C.slateLight}}
[data-mid="true"] .nb-split{grid-template-columns:minmax(0,1fr)}
`;
const FILL_TAG = /\{\{\s*([a-z_]+)(?::[^}]*)?\s*\}\}/gi;
const TAG_WORDS = { first_name: "first name", last_name: "last name", company: "company", personal_line: "personal opening line", source_line: "where we found them", form_link: "form link" };
// The plain email as it reads, with each fill-in shown as a marked word: there are no people yet, so nothing is filled in.
function MarkedText({ text }) {
  const parts = [];
  let at = 0;
  String(text || "").replace(FILL_TAG, (m, k, i) => {
    if (i > at) parts.push(String(text).slice(at, i));
    parts.push(<mark key={i} style={{ background: C.cobaltSoft, color: C.cobaltDeep, borderRadius: 4, padding: "0 3px" }}>{TAG_WORDS[k.toLowerCase()] || k}</mark>);
    at = i + m.length;
    return m;
  });
  if (at < String(text || "").length) parts.push(String(text).slice(at));
  return <>{parts}</>;
}

function NewJourney({ lists, outreach, onGo, onCreated, onCancel, onGuided, initialListId }) {
  const [at, setAt] = useState(initialListId ? 2 : 1); // 1 who, 2 what, 3 check. A list chosen on another page answers the first
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [listId, setListId] = useState(initialListId || "");
  const [calls, setCalls] = useState(false);
  const [tasks, setTasks] = useState(false);
  const [templates, setTemplates] = useState([]);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [moreStarts, setMoreStarts] = useState(false);
  const [steps, setSteps] = useState(() => [{ ...blankStep("email", 0), body: "Hi {{first_name}},\n\n" }]);
  const [openStep, setOpenStep] = useState(0);
  const [phone, setPhone] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [branded, setBranded] = useState(false);
  const emailDesign = useEmailDesign();
  const callOk = useConnection("call_step").available;
  const [tpage, setTpage] = useState(0);
  const [boxRef, size] = useBox();
  useEffect(() => { api.journeyTemplates().then((r) => setTemplates(r.templates || [])).catch(() => {}); }, []);
  const mailboxes = (outreach && outreach.mailboxes) || [];
  const list = lists.find((l) => l.id === listId);
  const checks = builderChecks({ steps, listName: list ? list.name : "", listCount: list ? (list.ids || []).length : 0, mailboxes });
  const brandProblem = (emailDesign.design?.problems || [])[0] || "";
  const canBrand = Boolean(emailDesign.design) && !brandProblem;
  const first = steps.find((x) => x.channel === "email" || x.channel === "manual_email");
  const sender = mailboxes.find((m) => ["warming", "active", "graduated"].includes(m.status)) || mailboxes[0];

  const finish = async (made) => {
    let note = "Email campaign made as a draft. Nothing is sent until you start it.";
    if (listId) {
      try { await api.journeyPeople(made.id, { list_id: listId, how_many: 200 }); } catch (e) { note = `Email campaign made, but the people weren't added: ${e.message || "try Add people on its page."}`; }
    }
    if (branded && canBrand) {
      try { await api.setEmailCampaignDesign(made.id, true); } catch (e) { note = `${note} The brand design wasn't switched on: ${e.message || "turn it on under Design."}`; }
    }
    notice(note);
    onCreated(made.id);
  };
  const go = (key, fn) => async () => {
    setBusy(key);
    setErr("");
    try { await finish((await fn()).journey); } catch (e) { setErr(e.message || "That didn't work."); setBusy(""); }
  };
  const saveDraft = go("save", () => api.journeyCreate({ name: name.trim() || "New email campaign", goal: "", steps: stepsForSave(steps) }));
  const add = (channel) => {
    if (channel === "call" && !callOk) { openPlans("voice"); return; }
    const next = [...steps, blankStep(channel, steps.length)];
    setSteps(next);
    setOpenStep(next.length - 1);
  };
  const days = dayLabels(steps);
  const checkFix = { step1: () => { setAt(2); setOpenStep(0); }, steps: () => { setAt(2); add("email"); }, mailbox: () => onGo?.("mailboxes"), source: () => { setSteps((ss) => ss.map((x, k) => (k === 0 ? { ...x, body: withSourceLine(x.body) } : x))); setAt(2); setOpenStep(0); } };
  const fixWord = { step1: "Write it", steps: "Add one", mailbox: "Connect", source: "Add it" };
  const badge = checks.must ? [ORANGE.bg, ORANGE.ink] : checks.ready === checks.total ? [C.successBg, C.successInk] : [C.warningBg, C.warningInk];
  const quick = templates.slice(0, 3);
  const titleRef = useRef(null);
  const move = (n) => { setAt(n); setTimeout(() => { titleRef.current?.scrollIntoView({ block: "center" }); titleRef.current?.focus({ preventScroll: true }); }, 0); };
  const lastDay = days.length ? Number(days[days.length - 1].replace(/^Day (\d+).*$/, "$1")) || 0 : 0;

  return (
    <div ref={boxRef} {...size} className="nb-root" style={{ display: "grid", gap: 14, minWidth: 0 }}>
      <style>{NB_CSS}</style>
      <div style={{ ...row, justifyContent: "space-between", paddingBottom: 10, borderBottom: `1px solid ${C.borderLight}` }}>
        <input className="nb-name" aria-label="Campaign name" placeholder="Name your email campaign" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        {onCancel ? <button type="button" className="ui-btn ui-btn--ghost" onClick={onCancel}>Cancel</button> : null}
      </div>
      <div style={{ ...row, justifyContent: "space-between" }}>
        <h2 ref={titleRef} tabIndex={-1} style={{ margin: 0, fontSize: 17, fontWeight: 600, color: C.ink, outline: "none" }}>{["", "Who is it for?", "What will you say?", "Ready to save?"][at]}</h2>
        <span style={{ ...small, fontSize: 13 }}>Step {at} of 3</span>
      </div>
      <Note error>{err}</Note>

      {at === 1 ? (
        <section style={{ ...card, display: "grid", gap: 10, padding: 14, alignContent: "start" }} aria-label="Who is it for">
          <div style={{ ...row, justifyContent: "space-between" }}>
            <strong style={{ fontSize: 14 }}>Choose a list</strong>
            <span style={small}>{list ? `${(list.ids || []).length} in ${list.name}` : "Optional: add people later"}</span>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="nb-chip" aria-pressed={!listId} onClick={() => setListId("")}>Add people later</button>
            {lists.slice(0, 5).map((l) => <button key={l.id} type="button" className="nb-chip" aria-pressed={listId === l.id} title={l.name} onClick={() => setListId(l.id)}>{l.name} ({(l.ids || []).length})</button>)}
          </div>
          {lists.length > 5 ? (
            <select aria-label="Another list" style={{ ...input, maxWidth: 280 }} value={lists.slice(0, 5).some((l) => l.id === listId) ? "" : listId} onChange={(e) => setListId(e.target.value)}>
              <option value="">Another list…</option>
              {lists.slice(5).map((l) => <option key={l.id} value={l.id}>{l.name} ({(l.ids || []).length})</option>)}
            </select>
          ) : null}
          <div style={small}>They are added to the draft. Nothing is sent until you press Start.</div>
        </section>
      ) : null}

      {at === 2 ? (
        <section style={{ ...card, display: "grid", gap: 10, padding: 14, alignContent: "start" }} aria-label="Write it for me">
          <div style={{ ...row, justifyContent: "space-between" }}>
            <strong style={{ fontSize: 14 }}>Say what it is for, or pick a starting point</strong>
            <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {quick.map((t) => <button key={t.key} type="button" className="nb-chip" disabled={Boolean(busy)} title={`${t.best_for || ""} ${t.steps} steps. Makes the draft now`.trim()} onClick={go(t.key, () => api.journeyFromTemplate(t.key, name.trim()))}>{busy === t.key ? <Spinner size={12} /> : t.name}</button>)}
              {templates.length > quick.length ? <button type="button" className="nb-chip" aria-expanded={moreStarts} onClick={() => setMoreStarts((m) => !m)}>{moreStarts ? "Fewer" : `All ${templates.length}`}</button> : null}
            </span>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input aria-label="What the email campaign is for" style={{ ...input, flex: "1 1 260px", minHeight: 38 }} value={goal} maxLength={600} onChange={(e) => setGoal(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && goal.trim() && !busy) go("draft", () => api.journeyDraft({ goal: goal.trim(), channels: [...(calls && callOk ? ["call"] : []), ...(tasks ? ["task"] : [])], count: 3 }))(); }}
              placeholder="Introduce us to dental practices in Leeds, then ring them if they have not replied" />
            <button type="button" style={{ ...btn(false, !goal.trim() || Boolean(busy)), background: C.ink, color: C.onAccent, borderColor: C.ink }} disabled={!goal.trim() || Boolean(busy)}
              onClick={go("draft", () => api.journeyDraft({ goal: goal.trim(), channels: [...(calls && callOk ? ["call"] : []), ...(tasks ? ["task"] : [])], count: 3 }))}>
              {busy === "draft" ? <><Spinner size={13} /> Writing it</> : <><Sparkles size={14} /> Write it for me</>}
            </button>
          </div>
          <div style={row}>
            <label title={callOk ? "Tick to add a step where the AI phones the person if they have not replied to your emails. Calls use your calling credits, and you review the email campaign before anything starts." : "Needs the Voice app and a plan. It would add a step where the AI phones people who have not replied to your emails."}
              style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 13, opacity: callOk ? 1 : 0.6, cursor: callOk ? "pointer" : "not-allowed" }}>
              <input type="checkbox" disabled={!callOk} checked={calls && callOk} onChange={(e) => setCalls(e.target.checked)} /> Add a call{callOk ? "" : " (needs Voice)"}
            </label>
            <label title="Tick to add a step that becomes a to-do for you when someone has not replied, such as ringing them yourself, a LinkedIn message or a personal email. That person waits until you mark it done."
              style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 13, cursor: "pointer" }}>
              <input type="checkbox" checked={tasks} onChange={(e) => setTasks(e.target.checked)} /> Add a task for me
            </label>
          </div>
          <div style={small}>Both make the draft straight away and open it. The writer uses what you wrote in About your business and never invents facts.</div>
        </section>
      ) : null}

      {at === 2 && moreStarts ? (
        <div style={{ ...card, display: "grid", gap: 8, padding: 12 }}>
          <strong style={{ fontSize: 14 }}>Ready-made email campaigns</strong>
          {templates.slice(tpage * 4, tpage * 4 + 4).map((t) => (
            <div key={t.key} style={{ display: "flex", gap: 10, alignItems: "center", padding: "8px 0", borderTop: `1px solid ${C.borderLight}` }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontSize: 13.5, fontWeight: 600 }}>{t.name} <span style={small}>· {t.steps} steps</span></div>
                <div style={small}>{t.best_for}</div>
              </div>
              <button type="button" style={btn(false, Boolean(busy))} disabled={Boolean(busy)} onClick={go(t.key, () => api.journeyFromTemplate(t.key, name.trim()))}>{busy === t.key ? <Spinner size={13} /> : "Use"}</button>
            </div>
          ))}
          {templates.length > 4 ? (
            <div role="navigation" aria-label="More ready-made email campaigns" style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 10, paddingTop: 8, borderTop: `1px solid ${C.borderLight}`, ...small }}>
              <button type="button" style={{ ...btn(false), padding: "0 9px" }} aria-label="Previous ready-made email campaigns" title="Previous" disabled={tpage === 0} onClick={() => setTpage(tpage - 1)}><ChevronLeft size={14} /></button>
              <span>{tpage * 4 + 1}–{Math.min(templates.length, tpage * 4 + 4)} of {templates.length}</span>
              <button type="button" style={{ ...btn(false), padding: "0 9px" }} aria-label="Next ready-made email campaigns" title="Next" disabled={(tpage + 1) * 4 >= templates.length} onClick={() => setTpage(tpage + 1)}><ChevronRight size={14} /></button>
            </div>
          ) : null}
        </div>
      ) : null}

      {at === 2 ? <div style={{ display: "grid", gap: 16 }}>
        <section style={{ ...card, display: "grid", gap: 10, padding: 12 }} aria-label="Steps">
          <div style={{ ...row, justifyContent: "space-between" }}>
            <strong style={{ fontSize: 15 }}>Or write the steps yourself</strong>
            <span style={row}><span style={small}>{steps.length} {steps.length === 1 ? "step" : "steps"}</span><PreviewButton onClick={() => setPreviewOpen(true)} title="See the first email as it will look in an inbox" /></span>
          </div>
          <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 0 }}>
            {steps.map((s, i) => {
              const issue = checks.items.find((x) => x.level === "must" && ((x.id === "step1" && i === 0) || x.step === i));
              return (
                <StepRow key={i} step={s} index={i} count={steps.length} open={openStep === i} callOk={callOk} day={days[i]} last={i === steps.length - 1}
                  issues={issue ? [{ ...issue, id: `nb-${i}` }] : []} quietIssues={openStep === i}
                  onOpen={() => setOpenStep(openStep === i ? -1 : i)} onChange={(n) => setSteps(steps.map((x, k) => (k === i ? n : x)))}
                  onMove={(by) => { setSteps(moveStep(steps, i, by)); setOpenStep(i + by); }}
                  onRemove={() => { setSteps(steps.filter((_, k) => k !== i).map((x, k) => (k === 0 ? { ...x, delay_days: 0, delay_hours: 0 } : x))); setOpenStep(-1); }} />
              );
            })}
          </ol>
          <div style={{ ...row, justifyContent: "center", paddingTop: 4 }}>
            <button type="button" style={btn(false)} onClick={() => add("email")}><Mail size={14} /> Add email</button>
            <button type="button" style={btn(false)} title={callOk ? "Your AI caller rings them" : "Calls need the Voice plan"} onClick={() => add("call")}><Phone size={14} /> Add call{callOk ? "" : " (needs Voice)"}</button>
            <button type="button" style={btn(false)} onClick={() => add("task")}><CheckSquare size={14} /> Add task</button>
            <select aria-label="Add another kind of step" style={{ ...input, width: "auto", minHeight: 36 }} value="" onChange={(e) => { if (e.target.value) add(e.target.value); }}>
              <option value="">Other step…</option>
              {STEP_TYPES.filter((t) => !["email", "call", "task"].includes(t.channel)).map((t) => <option key={t.channel} value={t.channel}>{t.label}</option>)}
            </select>
          </div>
        </section>

          <section style={{ ...card, display: "grid", gap: 10, padding: 14 }} aria-label="Look of the email">
            <div style={{ ...row, justifyContent: "space-between", padding: "6px 10px", borderRadius: 8, background: C.neutralBg, border: `1px solid ${C.borderLight}` }}>
              <span style={{ fontSize: 13, color: C.textInk }}>Look of the email: <strong>{branded && canBrand ? "Brand design" : "Plain message"}</strong></span>
              <button type="button" role="switch" aria-checked={branded && canBrand} disabled={!canBrand} title={brandProblem || (canBrand ? "Send with your logo, colours and a footer with your address" : "Loading your brand design")}
                onClick={() => setBranded((b) => !b)} style={{ border: 0, borderRadius: 99, padding: "3px 12px", fontSize: 12.5, fontWeight: 600, fontFamily: "inherit", cursor: canBrand ? "pointer" : "not-allowed", background: branded && canBrand ? "var(--ui-accent)" : C.paperSoft, color: branded && canBrand ? C.onAccent : C.slate }}>{branded && canBrand ? "On" : "Off"}</button>
            </div>
            {brandProblem ? <div style={small}>Brand design is off until it is set up: {brandProblem}</div> : null}
          </section>
          {previewOpen ? <PreviewDialog onClose={() => setPreviewOpen(false)} width={phone ? 420 : 760}>
            <div style={{ ...row, justifyContent: "flex-end" }}>
              <span className="nb-seg" role="group" aria-label="Preview size">
                <button type="button" aria-pressed={!phone} onClick={() => setPhone(false)}>Desktop</button>
                <button type="button" aria-pressed={phone} onClick={() => setPhone(true)}>Phone</button>
              </span>
            </div>
            {!first || (!String(first.subject || "").trim() && !String(first.body || "").replace(/^\s*hi\s*\{\{\s*first_name\s*\}\},?\s*$/i, "").trim()) ? (
              <div style={{ padding: 20, borderRadius: 10, border: `1px dashed ${C.border}`, textAlign: "center", display: "grid", justifyItems: "center", gap: 6 }}>
                <Mail size={20} color={C.slate} aria-hidden="true" />
                <span style={{ fontSize: 13, color: C.slate }}>Write a subject and a message to see how it looks in an inbox.</span>
              </div>
            ) : branded && canBrand ? (
              <DesignPreview bare phoneView={phone} subject={first.subject} body={first.body} brand={emailDesign.design.brand} mailboxId={sender ? sender.id : ""} height={360} />
            ) : (
              <div style={{ border: `1px solid ${C.border}`, borderRadius: 10, background: C.surface, padding: 14, display: "grid", gap: 10, width: "100%", maxWidth: phone ? 330 : "none", justifySelf: "center", boxSizing: "border-box", overflowWrap: "anywhere" }}>
                <div style={{ display: "flex", gap: 10, alignItems: "center", paddingBottom: 10, borderBottom: `1px solid ${C.borderLight}` }}>
                  <span aria-hidden="true" style={{ width: 30, height: 30, borderRadius: 15, background: C.cobaltSoft, color: C.cobalt, display: "grid", placeItems: "center", flexShrink: 0 }}><Mail size={14} /></span>
                  <span style={{ minWidth: 0 }}><span style={{ display: "block", fontSize: 13, fontWeight: 600 }}>{sender ? sender.email : "Your mailbox"}</span><span style={small}>To each person in the campaign</span></span>
                </div>
                <strong style={{ fontSize: 14.5 }}><MarkedText text={first.subject || "(no subject)"} /></strong>
                <div style={{ fontSize: 13.5, lineHeight: 1.55, whiteSpace: "pre-wrap" }}><MarkedText text={first.body} /></div>
                <div style={{ ...small, borderTop: `1px solid ${C.borderLight}`, paddingTop: 8 }}>Every email ends with an unsubscribe link and why they got it.</div>
              </div>
            )}
            <div style={small}>Marked words fill in for each person. Once people are in it, preview with a real person on its page.</div>
          </PreviewDialog> : null}
      </div> : null}

      {at === 3 ? <div className="nb-split">
          <section style={{ ...card, display: "grid", gap: 10, padding: 14 }} aria-label="Your campaign">
            <strong style={{ fontSize: 14.5 }}>Your campaign</strong>
            <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "auto minmax(0, 1fr)", gap: "8px 16px", fontSize: 13.5 }}>
              {[["Who", list ? `${list.name}, ${(list.ids || []).length} saved` : "Nobody yet: add people on the next page"], ["Steps", `${steps.length} ${steps.length === 1 ? "step" : "steps"}${steps.length > 1 ? ` over ${lastDay} ${lastDay === 1 ? "day" : "days"}` : ""}`],
                ["From", sender ? sender.email : "No mailbox connected yet"], ["Look", branded && canBrand ? "Brand design" : "Plain message"], ["When", "Set the days and hours under Rules on the next page"]].map(([k, v]) => <React.Fragment key={k}><dt style={{ color: C.slate }}>{k}</dt><dd style={{ margin: 0, overflowWrap: "anywhere" }}>{v}</dd></React.Fragment>)}
            </dl>
          </section>
          <section style={{ ...card, display: "grid", gap: 10, padding: 14 }} aria-label="Launch checklist">
            <div style={{ ...row, justifyContent: "space-between" }}>
              <strong style={{ fontSize: 14.5 }}>Launch checklist</strong>
              <span style={{ fontSize: 12.5, fontWeight: 600, padding: "3px 10px", borderRadius: 99, background: badge[0], color: badge[1], fontVariantNumeric: "tabular-nums" }}>{checks.ready} / {checks.total} ready</span>
            </div>
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 8 }}>
              {checks.items.map((c) => {
                const tone = c.level === "must" ? ORANGE.ink : c.level === "should" ? C.warningInk : C.textInk;
                const Icon = c.level === "ok" ? Check : c.level === "must" ? AlertCircle : Info;
                return (
                  <li key={c.id} style={{ display: "flex", gap: 8, alignItems: "center", justifyContent: "space-between", fontSize: 13 }}>
                    <span style={{ display: "flex", gap: 8, alignItems: "center", color: tone, minWidth: 0 }}>
                      <Icon size={16} aria-hidden="true" color={c.level === "ok" ? C.green : c.level === "must" ? ORANGE.solid : C.warning} style={{ flexShrink: 0 }} />
                      <span style={{ overflowWrap: "anywhere" }}>{c.level === "must" ? <strong style={{ fontWeight: 600 }}>Must fix: </strong> : c.level === "should" ? <strong style={{ fontWeight: 600 }}>Should fix: </strong> : null}{c.text}</span>
                    </span>
                    {c.level !== "ok" && checkFix[c.id] ? (
                      <button type="button" onClick={checkFix[c.id]} style={c.level === "must" ? { background: ORANGE.solid, color: C.onAccent, border: 0, borderRadius: 8, padding: "5px 10px", fontSize: 12.5, fontWeight: 600, cursor: "pointer", whiteSpace: "nowrap", fontFamily: "inherit" } : { ...linkBtn, color: C.warningInk, fontSize: 12.5, whiteSpace: "nowrap" }}>{fixWord[c.id]}</button>
                    ) : c.id === "empty" ? <button type="button" onClick={() => { setAt(2); setOpenStep(c.step); }} style={{ background: ORANGE.solid, color: C.onAccent, border: 0, borderRadius: 8, padding: "5px 10px", fontSize: 12.5, fontWeight: 600, cursor: "pointer", whiteSpace: "nowrap", fontFamily: "inherit" }}>Write it</button> : null}
                  </li>
                );
              })}
            </ul>
            <div style={small}>{checks.must ? "You can save the draft now. Fix the orange items before you start." : "Save it, then press Start on its page. Nothing is sent before that."}</div>
          </section>
      </div> : null}

      <div style={row}>
        {at < 3 ? <button type="button" className="ui-btn ui-btn--primary" onClick={() => move(at + 1)}>{at === 1 ? "Next: write the emails" : "Next: review"}</button>
          : <button type="button" className="ui-btn ui-btn--primary" disabled={Boolean(busy)} title="Save it as a draft. You press Start on the next page; nothing is sent before that" onClick={saveDraft}>{busy === "save" ? <><Spinner size={13} /> Saving</> : "Save as draft"}</button>}
        {at > 1 ? <button type="button" className="ui-btn ui-btn--ghost" onClick={() => move(at - 1)}>Back</button> : null}
        {at === 1 ? <button type="button" className="ui-link" style={{ marginLeft: "auto" }} onClick={onGuided}>Guided setup with a personal opening line for each person</button> : null}
      </div>
    </div>
  );
}

// True when there is only phone-sized room: a phone-sized window, or a wider window where the app's own menu leaves the page less than
// 720px (the list beside a journey needs about that). The list of journeys then becomes a dropdown so the journey itself stays in view.
// Returns [narrow, measure]: pass `measure` as the ref of the page's outer element.
function useNarrow() {
  const query = "(max-width: 700px)";
  const [small, setSmall] = useState(() => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(query).matches : false));
  const [box, setBox] = useState(null);
  const [cramped, setCramped] = useState(false);
  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const m = window.matchMedia(query);
    const on = () => setSmall(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  useEffect(() => {
    if (!box || typeof ResizeObserver !== "function") return undefined;
    const ro = new ResizeObserver((entries) => setCramped(entries[0].contentRect.width < 720));
    ro.observe(box);
    return () => ro.disconnect();
  }, [box]);
  return [small || cramped, setBox];
}

// ── The page ────────────────────────────────────────────────────────────────
export function JourneysView({ outreach, listsStore, onGo, onAskAssistant, onGuided, onConsumed, initialId = "", initialListId = "" }) {
  const [prefill, setPrefill] = useState(initialListId); // a list chosen on another page: used once, here
  const [journeys, setJourneys] = useState(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(initialId);
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState("all"); // running (with paused) | draft | completed | archived
  const lists = (listsStore && listsStore.lists) || [];
  const [narrow, measure] = useNarrow();

  const load = useCallback(async () => {
    try { const r = await api.journeys(); setJourneys(r.journeys || []); setError(""); } catch (e) { setError(e.message || "Couldn't load your email campaigns."); setJourneys((j) => j || []); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (initialId) { setSelected(initialId); setCreating(false); } }, [initialId]);
  useEffect(() => { if (initialListId) { setPrefill(initialListId); setCreating(true); onConsumed?.(); } }, [initialListId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (journeys === null) return <Loader fill label="Loading your email campaigns" />;
  const open = (id) => { setCreating(false); setSelected(id); load(); };
  const empty = !journeys.length;

  const page = creating || empty ? (
    <NewJourney lists={lists} outreach={outreach} onGo={onGo} initialListId={prefill} onGuided={onGuided} onCancel={empty ? null : () => { setCreating(false); }} onCreated={(id) => { open(id); }} />
  ) : selected ? (
    <JourneyPage key={selected} id={selected} outreach={outreach} lists={lists} onGo={onGo} onAskAssistant={onAskAssistant}
      onChanged={(newId) => { load(); if (typeof newId === "string") open(newId); }} onGone={() => { setSelected(""); load(); }} />
  ) : null;

  return (
    <div ref={measure} className="jw-quiet" style={{ display: "flex", flexDirection: "column", gap: 12, height: "100%", minHeight: 0, overflowY: "auto", paddingBottom: 12, fontFamily: FONT_BODY }}>
      <style>{WHEEL_CSS}</style>
      <Note error>{error}</Note>
      {page ? (
        <>
          {!empty ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ justifySelf: "start", alignSelf: "flex-start" }} onClick={() => { setCreating(false); setSelected(""); load(); }}><ChevronLeft size={14} /> Email campaigns</button> : null}
          {page}
        </>
      ) : <CampaignsPage journeys={journeys} filter={filter} setFilter={setFilter} onOpen={open} onNew={() => setCreating(true)} onChanged={load} tasksPanel={<TasksPanel onOpen={open} onChanged={load} />} />}
    </div>
  );
}
