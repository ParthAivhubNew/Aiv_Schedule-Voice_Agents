import React, { useEffect, useState } from "react";
import { Ban, Check, Footprints, Mail, Phone, StickyNote } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { BACKDATE_DAYS, FOLLOW_UPS, KIND_WORDS_LOG, NEEDS_OUTCOME, NOTE_MAX, actionsFor, activityBody, canTakeEmailYes, editBody, errorText, localInput,
  newClientId, outcomeChoices, sheetProblem, sheetStart, statusChip, wasLogged } from "./territoryLogic";

// Plan 17, C2: the four buttons on every row and in the side panel (Call, Visit, Letter, Note), and the one-screen outcome sheet. Built for a
// phone: every button is at least 44px high, and the sheet rises from the bottom.

const muted = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const label = { fontFamily: FONT_BODY, fontSize: 13, fontWeight: 700, color: C.textInk };
const tap = { minHeight: 44, minWidth: 44 };

const ICONS = { call: Phone, visit: Footprints, letter: Mail, note: StickyNote };
const WORDS = { call: "Call", visit: "Visit", letter: "Letter", note: "Note" };
const DONE = { call: "a call", visit: "a visit", letter: "a letter", note: "a note" };
const LIT_CSS = `
.tr-lit.ui-btn { background: var(--ui-accent-soft); border-color: var(--ui-accent); color: var(--ui-accent-ink); font-weight: 700; }
.tr-lit.ui-btn--primary { background: var(--ui-accent); color: #fff; }
.tr-dnc.ui-btn { color: ${C.dangerInk}; border-color: ${C.dangerInk}; }
.tr-dnc.ui-btn:hover:not(:disabled) { background: ${C.dangerBg}; }
.tr-dnc-on { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 12px; border-radius: 10px; font-family: ${FONT_BODY}; font-size: 13px;
  font-weight: 700; color: #fff; background: ${C.dangerInk}; border: 1px solid ${C.dangerInk}; white-space: nowrap; }
`;

// onDnc: the panel's "Do not contact" button, red, after Note. A business already marked gets a lit red label instead (rows and panel).
export function ActionButtons({ row, canEdit = true, liveNumber = "", busy = false, onAction, extra = null, onDnc = null }) {
  const kinds = actionsFor(row, { canEdit, liveNumber });
  const dnc = row && row.dnc;
  if (!kinds.length && !extra && !dnc) return null;
  return (
    <span className="tr-actions" role="group" aria-label={`Log for ${row.name || "this business"}`} style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
      <style>{LIT_CSS}</style>
      {extra}
      {kinds.map((k) => {
        const Icon = ICONS[k];
        const lit = wasLogged(row, k);
        const base = k === "call" ? "ui-btn ui-btn--primary ui-btn--sm" : "ui-btn ui-btn--secondary ui-btn--sm";
        const tip = k === "letter" ? "One tap logs a letter sent" : k === "call" ? "Opens your phone's dialler; log what happened when you come back" : `Log a ${KIND_WORDS_LOG[k]}`;
        return (
          <button key={k} type="button" data-action={k} data-lit={lit ? "true" : undefined} className={lit ? `${base} tr-lit` : base}
            style={tap} disabled={busy} onClick={(e) => { e.stopPropagation(); onAction(k); }}
            title={lit ? `${tip}. ${DONE[k][0].toUpperCase()}${DONE[k].slice(1)} is already logged here.` : tip}
            aria-label={lit ? `${WORDS[k]}, ${DONE[k]} is already logged` : undefined}>
            {lit ? <Check size={15} aria-hidden="true" /> : <Icon size={15} aria-hidden="true" />} {WORDS[k]}
          </button>
        );
      })}
      {dnc ? <span className="tr-dnc-on" title="Marked do not contact: every channel is closed"><Ban size={15} aria-hidden="true" /> Do not contact</span>
        : onDnc && canEdit ? (
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm tr-dnc" style={tap} disabled={busy} onClick={(e) => { e.stopPropagation(); onDnc(); }}
            title="Mark this business do not contact"><Ban size={15} aria-hidden="true" /> Do not contact</button>
        ) : null}
    </span>
  );
}

export function StatusChip({ status }) {
  const s = statusChip(status);
  const tones = { slate: [C.slate, C.surfaceCool], info: [C.info, C.cobaltSoft], success: [C.success, C.greenSoft], amber: [C.amber, C.amberSoft] };
  const [fg, bg] = tones[s.tone] || tones.slate;
  return (
    <span style={{ display: "inline-block", padding: "1px 8px", borderRadius: 999, fontFamily: FONT_BODY, fontSize: 11.5, fontWeight: 700, color: fg, background: bg, whiteSpace: "nowrap" }}>
      {s.label}
    </span>
  );
}

function Choice({ name, value, current, onPick, children }) {
  const on = value === current;
  return (
    <label style={{ ...tap, display: "inline-flex", alignItems: "center", gap: 6, padding: "0 12px", borderRadius: 10, cursor: "pointer", fontFamily: FONT_BODY,
      fontSize: 13.5, color: C.textInk, border: `1px solid ${on ? "var(--ui-accent)" : C.border}`, background: on ? C.cobaltSoft : C.surface }}>
      <input type="radio" name={name} value={value} checked={on} onChange={() => onPick(value)} style={{ accentColor: "var(--ui-accent)" }} />
      {children}
    </label>
  );
}

// target: {id, name, kind, channels, dnc}; kind: visit | call | note (a letter is logged in one tap, with no sheet); startedAt: when the call began, for the time.
// editing: an entry of the person's own, saved less than 24 hours ago, to change (plan 17, C7).
export function OutcomeSheet({ target, kind, startedAt, choices, forQ = "", editing = null, onSaved, onClose }) {
  const now = Date.now();
  const [start] = useState(() => sheetStart(editing, startedAt || now));
  const [when, setWhen] = useState(start.when);
  const [spokeTo, setSpokeTo] = useState(start.spokeTo);
  const [outcome, setOutcome] = useState(start.outcome);
  const [note, setNote] = useState(start.note);
  const [followUp, setFollowUp] = useState(start.followUp);
  const [followDate, setFollowDate] = useState(start.followDate);
  const [emailYes, setEmailYes] = useState(false);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [clientId] = useState(newClientId);
  const [asked, setAsked] = useState(null); // the choices, read from the business when none came with the page
  const have = choices?.outcomes ? choices : asked;
  useEffect(() => {
    if (choices?.outcomes) return undefined;
    let live = true;
    api.getTerritoryBusiness(target.id, forQ).then((d) => { if (live) setAsked(d); }).catch(() => {});
    return () => { live = false; };
  }, [choices, target.id, forQ]);
  const outcomes = outcomeChoices(kind, have?.outcomes);
  const spoke = have?.spoke_to_options || [];
  const needs = NEEDS_OUTCOME.includes(kind);
  const today = localInput(now).slice(0, 10);
  const offerEmail = !editing && NEEDS_OUTCOME.includes(kind) && canTakeEmailYes(target) && !["do_not_contact", "ceased_trading", "wrong_number"].includes(outcome);
  const wording = (have?.wording && have.wording.email) || "";

  const save = async (e) => {
    e.preventDefault();
    const yes = offerEmail && emailYes;
    const problem = sheetProblem({ kind, outcome, note, when, now: Date.now(), followUp, followDate, emailYes: yes, email });
    if (problem) { setErr(problem); return; }
    setBusy(true); setErr("");
    try {
      const r = editing
        ? await api.territoryEditActivity(editing.id, editBody({ kind, outcome, spokeTo, note, when, followUp, followDate }))
        : await api.territoryActivity(target.id, activityBody({ kind, outcome, spokeTo, note, when, followUp, followDate, clientId, emailYes: yes, email, wording }), forQ);
      onSaved?.(r);
    } catch (ex) {
      setErr(errorText(ex, "Couldn't save. Try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div onClick={busy ? undefined : onClose} aria-hidden="true" style={{ position: "fixed", inset: 0, background: "rgba(16,20,32,.32)", zIndex: 500 }} />
      <form role="dialog" aria-label={`Log a ${KIND_WORDS_LOG[kind]} for ${target.name}`} onSubmit={save}
        style={{ position: "fixed", left: 0, right: 0, bottom: 0, margin: "0 auto", width: "min(560px, 100vw)", maxHeight: "92vh", overflowY: "auto", zIndex: 501,
          background: C.surface, borderRadius: "14px 14px 0 0", boxShadow: "0 -12px 32px rgba(20,24,40,.2)", padding: 16, display: "grid", gap: 12, fontFamily: FONT_BODY }}>
        <div>
          <div style={{ ...label, fontSize: 16 }}>{editing ? `Change this ${KIND_WORDS_LOG[kind]}` : `Log a ${KIND_WORDS_LOG[kind]}`}</div>
          <div style={muted}>{target.name}</div>
        </div>

        <label style={{ display: "grid", gap: 4 }}>
          <span style={label}>When</span>
          <input className="ui-input" type="datetime-local" style={tap} value={when} max={localInput(now)} min={localInput(now - BACKDATE_DAYS * 86400000)}
            onChange={(e) => setWhen(e.target.value)} />
        </label>

        {needs && spoke.length ? (
          <fieldset style={{ border: 0, padding: 0, margin: 0, display: "grid", gap: 6 }}>
            <legend style={{ ...label, marginBottom: 6 }}>Who did you speak to?</legend>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {spoke.map((o) => <Choice key={o.code} name="spoke" value={o.code} current={spokeTo} onPick={setSpokeTo}>{o.label}</Choice>)}
            </div>
          </fieldset>
        ) : null}

        {needs ? (
          <fieldset style={{ border: 0, padding: 0, margin: 0, display: "grid", gap: 6 }}>
            <legend style={{ ...label, marginBottom: 6 }}>What happened? <span style={{ color: C.dangerInk }} aria-hidden="true">*</span></legend>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 6 }}>
              {outcomes.map((o) => <Choice key={o.code} name="outcome" value={o.code} current={outcome} onPick={setOutcome}>{o.label}</Choice>)}
            </div>
            {outcome === "do_not_contact" ? <div style={muted}>Every channel is blocked for everyone in your organisation as soon as you save.</div> : null}
            {outcome === "wrong_number" ? <div style={muted}>The number won't be offered for calls again.</div> : null}
            {outcome === "ceased_trading" ? <div style={muted}>The business is marked Ended and kept out of call lists and campaigns.</div> : null}
          </fieldset>
        ) : null}

        {offerEmail ? (
          <div style={{ display: "grid", gap: 6, border: `1px solid ${C.border}`, borderRadius: 10, padding: 10 }}>
            <label style={{ ...label, ...tap, display: "flex", alignItems: "center", gap: 8, minHeight: 44 }}>
              <input type="checkbox" checked={emailYes} onChange={(e) => setEmailYes(e.target.checked)} style={{ width: 20, height: 20, accentColor: "var(--ui-accent)" }} />
              They said yes to email
            </label>
            {emailYes ? (
              <>
                <input className="ui-input" type="email" inputMode="email" autoComplete="off" aria-label="The email address they gave" placeholder="Their email address"
                  style={tap} value={email} maxLength={254} onChange={(e) => setEmail(e.target.value)} />
                {wording ? <div style={muted}>Saved with these words: “{wording}”, how they said it, your name and the time.</div> : null}
              </>
            ) : null}
          </div>
        ) : null}

        <label style={{ display: "grid", gap: 4 }}>
          <span style={label}>Note {kind === "note" ? "" : "(optional)"}</span>
          <textarea className="ui-input" rows={3} value={note} maxLength={NOTE_MAX} onChange={(e) => setNote(e.target.value)} style={{ height: "auto", padding: 8 }}
            placeholder={kind === "note" ? "What you want to remember" : "What happened"} />
        </label>

        <fieldset style={{ border: 0, padding: 0, margin: 0, display: "grid", gap: 6 }}>
          <legend style={{ ...label, marginBottom: 6 }}>Follow up</legend>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {FOLLOW_UPS.map((f) => <Choice key={f.id} name="follow" value={f.id} current={followUp} onPick={setFollowUp}>{f.label}</Choice>)}
          </div>
          {followUp === "date" ? (
            <input className="ui-input" type="date" aria-label="Follow-up date" style={tap} min={today} value={followDate} onChange={(e) => setFollowDate(e.target.value)} />
          ) : null}
        </fieldset>

        {err ? <div role="alert" style={{ ...muted, color: C.dangerInk }}>{err}</div> : null}
        <div style={{ display: "flex", gap: 8, position: "sticky", bottom: 0, background: C.surface, paddingTop: 4 }}>
          <button type="submit" className="ui-btn ui-btn--primary" style={{ ...tap, flex: 1 }} disabled={busy || (needs && !outcome) || (kind === "note" && !note.trim() && followUp === "none")}>
            {busy ? "Saving…" : "Save"}
          </button>
          <button type="button" className="ui-btn ui-btn--ghost" style={tap} onClick={onClose} disabled={busy}>Cancel</button>
        </div>
      </form>
    </>
  );
}

// The Letter button: one tap logs "Letter sent", no sheet.
// A retry after a slow answer reuses the same id, so the server returns the letter already saved instead of logging a second one.
const LETTER_ID_MS = 10 * 60 * 1000;
const letterIds = new Map();
export function letterClientId(businessId, now = Date.now()) {
  const kept = letterIds.get(businessId);
  if (kept && now - kept.at < LETTER_ID_MS) return kept.id;
  const id = newClientId();
  letterIds.set(businessId, { id, at: now });
  return id;
}

export async function logLetter(businessId, forQ = "") {
  return api.territoryActivity(businessId, { kind: "letter", client_id: letterClientId(businessId) }, forQ);
}
