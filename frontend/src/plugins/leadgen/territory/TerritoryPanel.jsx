import React, { useEffect, useState } from "react";
import { Ban, ClipboardCheck, Mail, Phone, ShieldCheck } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { Drawer } from "../FindLeadsParts";
import { GoogleG } from "../SourceMark";
import { announceCreditsChanged } from "../CreditsChip";
import { CHANNELS, DNC_STATUS, PERMISSION_WORDS, SOFT_BASES, methodsFor, errorText, forParam, historyLine, permissionLine, pillOf, recentLine } from "./territoryLogic";
import { ActionButtons, StatusChip } from "./OutcomeSheet";
import { CopyName } from "./CopyName";

// The side panel of one business: the four channels with their reasons, the phone or email only when that channel is allowed (the server
// leaves them out otherwise), Google's number read live, and the actions an advisor takes at the door.

const text = { fontFamily: FONT_BODY, color: C.textInk };
const muted = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const h = { ...text, fontSize: 12, fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase", color: C.slate, margin: "18px 0 8px" };
const box = { border: `1px solid ${C.border}`, borderRadius: 10, padding: 12, background: C.surface, display: "grid", gap: 8 };

export function Pill({ channel, answer, big = false }) {
  const p = pillOf(channel, answer);
  return (
    <span title={p.title} aria-label={p.title}
      style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: big ? "3px 10px" : "1px 8px", borderRadius: 999, fontFamily: FONT_BODY,
        fontSize: big ? 13 : 12, fontWeight: 600, color: p.tone, background: p.bg, border: `1px solid ${p.struck ? C.border : p.tone}`,
        textDecoration: p.struck ? "line-through" : "none", whiteSpace: "nowrap" }}>
      {p.state === "google" ? <GoogleG size={big ? 14 : 12} title="From Google" /> : p.mark ? <span aria-hidden="true">{p.mark}</span> : null}{p.label}
    </span>
  );
}

function GoogleMark() {
  return <span style={{ fontFamily: FONT_BODY, fontWeight: 700, fontSize: 12.5, color: C.cobalt }}>Google</span>;
}

function PermissionForm({ channel, granted, wording, busy, onSave, onCancel }) {
  const [method, setMethod] = useState("visit");
  const [person, setPerson] = useState("");
  const [words, setWords] = useState(granted ? wording || "" : "");
  const [email, setEmail] = useState("");
  const [basis, setBasis] = useState("existing_customer");
  const [basisOn, setBasisOn] = useState("");
  const needEmail = channel === "email" && granted;
  const soft = method === "soft_opt_in";
  const what = PERMISSION_WORDS[channel] || channel;
  return (
    <form style={{ ...box, background: C.surfaceCool }} onSubmit={(e) => { e.preventDefault(); onSave({ channel, granted, method, person_name: person, wording: soft ? "" : words, ...(needEmail ? { email: email.trim() } : {}),
      ...(soft ? { basis, basis_on: basisOn } : {}) }); }}>
      <div style={{ ...text, fontWeight: 700, fontSize: 13.5 }}>{granted ? `They said yes to ${what}` : `They withdrew ${what}`}</div>
      <label style={muted} htmlFor={`perm-method-${channel}`}>How they said it</label>
      <select id={`perm-method-${channel}`} className="ui-input" value={method} onChange={(e) => setMethod(e.target.value)}>
        {methodsFor(channel, granted).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
      </select>
      {soft ? (
        <>
          <label style={muted} htmlFor="perm-basis">Why it applies</label>
          <select id="perm-basis" className="ui-input" value={basis} onChange={(e) => setBasis(e.target.value)}>
            {SOFT_BASES.map((b) => <option key={b.id} value={b.id}>{b.label}</option>)}
          </select>
          <label style={muted} htmlFor="perm-basis-on">Since when</label>
          <input id="perm-basis-on" className="ui-input" type="date" value={basisOn} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setBasisOn(e.target.value)} />
          <div style={muted}>A sole trader who is, or was, a customer, or who asked about a similar service, may be emailed without asking first. Every email offers an opt-out.</div>
        </>
      ) : null}
      {needEmail ? (
        <>
          <label style={muted} htmlFor="perm-email">The email address they said yes for</label>
          <input id="perm-email" className="ui-input" type="email" inputMode="email" value={email} maxLength={254} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.co.uk" />
        </>
      ) : null}
      <label style={muted} htmlFor={`perm-person-${channel}`}>Who said it (optional)</label>
      <input id={`perm-person-${channel}`} className="ui-input" value={person} maxLength={200} onChange={(e) => setPerson(e.target.value)} placeholder="Their name" />
      <label style={muted} htmlFor={`perm-words-${channel}`}>{granted ? "The words they agreed to" : "What they said (optional)"}</label>
      <textarea id={`perm-words-${channel}`} className="ui-input" rows={3} value={words} maxLength={1000} onChange={(e) => setWords(e.target.value)} style={{ height: "auto", padding: 8 }} />
      {granted ? <div style={muted}>Saved with the words, how they said it, your name and the time. It can't be edited; a withdrawal is a new record.</div> : null}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="submit" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy || (granted && !soft && !words.trim()) || (soft && !basisOn) || (needEmail && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()))}>{granted ? "Record permission" : "Record withdrawal"}</button>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}

export function TerritoryPanel({ businessId, forId, canEdit, onClose, onChanged, toast, fresh, onAction, onEdit, acting = false }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(null); // {type: "permission", channel, granted} | {type: "dnc"}
  const [google, setGoogle] = useState(null);
  const [reason, setReason] = useState("");
  const [deleting, setDeleting] = useState(""); // the entry whose "Delete" was pressed once
  const forQ = forParam(forId);

  useEffect(() => {
    let live = true;
    setD(null); setErr(""); setForm(null); setGoogle(null);
    if (!businessId) return undefined;
    api.getTerritoryBusiness(businessId, forQ).then((r) => { if (live) setD(r); }).catch((e) => { if (live) setErr(errorText(e, "Couldn't open this business. Try again.")); });
    return () => { live = false; };
  }, [businessId, forQ]);

  // A save made from the outcome sheet returns this business as it now stands.
  useEffect(() => { if (fresh && fresh.id === businessId) setD(fresh); }, [fresh, businessId]);

  const act = async (fn, done) => {
    setBusy(true); setErr("");
    try {
      const r = await fn();
      if (r && r.id) setD(r);
      if (r && r.business) setD(r.business);
      setForm(null);
      if (done) toast?.(done);
      onChanged?.();
      return r;
    } catch (e) {
      setErr(errorText(e));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const showGoogle = async () => {
    const r = await act(() => api.territoryGoogle(businessId, forQ));
    if (r) { setGoogle(r); if (r.credits_charged) announceCreditsChanged?.(); }
  };
  const checkTps = async (onGoogle) => {
    const r = await act(() => api.territoryCheckTps(businessId, { google: Boolean(onGoogle) }, forQ));
    if (r) {
      if (r.google) setGoogle((g) => ({ ...(g || {}), ...r.google }));
      if (r.credits_charged) announceCreditsChanged?.();
      if (r.note) toast?.(r.note);
    }
  };

  const latest = (ch) => (d?.permissions || []).find((p) => p.channel === ch);
  const ch = d?.channels || {};
  const personRules = d && d.kind !== "company" && d.kind !== "llp";
  const liveNumber = google && google.number && google.call?.state === "yes" ? google.number : "";

  return (
    <Drawer open={Boolean(businessId)} title={d?.name || "Business"} sub={d ? [d.type, d.postcode, d.area].filter(Boolean).join(" · ") : ""} onClose={onClose}
      actions={d?.name ? <CopyName name={d.name} toast={toast} label /> : null}>
      {err ? <div role="alert" style={{ ...muted, color: C.dangerInk, marginTop: 10 }}>{err}</div> : null}
      {!d && !err ? <div style={{ ...muted, marginTop: 14 }} role="status">Opening…</div> : null}
      {d ? (
        <div style={{ display: "grid", gap: 4 }}>
          {d.dnc ? (
            <div style={{ ...box, marginTop: 12, borderColor: C.slateLight, background: C.surfaceCool }}>
              <div style={{ ...text, fontWeight: 700, display: "flex", gap: 6, alignItems: "center" }}><Ban size={15} aria-hidden="true" /> Do not contact</div>
              <div style={muted}>{d.dnc_entry?.reason || "Asked not to be contacted"}. Kept here, greyed out, so nobody contacts it again.</div>
            </div>
          ) : null}

          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12 }}><span style={muted}>Status</span><StatusChip status={d.dnc ? DNC_STATUS : d.status} /></div>
          {d.recent_other ? <div role="note" style={{ ...muted, color: C.amber, fontWeight: 600 }}>{recentLine(d.recent_other)}</div> : null}
          {canEdit && onAction ? (
            <div style={{ marginTop: 10 }}>
              <ActionButtons row={d} canEdit={canEdit} liveNumber={liveNumber} busy={busy || acting} onDnc={() => { setReason(""); setForm({ type: "dnc" }); }}
                onAction={(k) => onAction(k, { id: d.id, name: d.name, kind: d.kind, channels: d.channels, dnc: d.dnc }, k === "call" ? (d.phone && ch.call?.state === "yes" ? d.phone : liveNumber) : "")} />
            </div>
          ) : null}

          {canEdit && !d.dnc && form?.type === "dnc" ? (
            <form style={{ ...box, background: C.surfaceCool, marginTop: 10, borderColor: C.dangerInk }} onSubmit={(e) => { e.preventDefault(); act(() => api.territoryDoNotContact(businessId, { reason }, forQ), "Marked do not contact."); }}>
              <div style={{ ...text, fontWeight: 700, fontSize: 13.5 }}>Mark {d.name} do not contact?</div>
              <div style={muted}>Every channel is blocked for everyone in your organisation, and its phone and email go on the do-not-contact list. The business stays in the list, greyed out. Only an administrator can undo it.</div>
              <label style={muted} htmlFor="dnc-reason">Reason (optional)</label>
              <input id="dnc-reason" className="ui-input" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} placeholder="Asked on the doorstep" autoFocus />
              <div style={{ display: "flex", gap: 8 }}>
                <button type="submit" className="ui-btn ui-btn--primary ui-btn--sm" style={{ background: C.dangerInk, borderColor: C.dangerInk }} disabled={busy}>Mark do not contact</button>
                <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setForm(null)} disabled={busy}>Cancel</button>
              </div>
            </form>
          ) : null}

          <h3 style={h}>Who can I contact?</h3>
          <div style={{ display: "grid", gap: 8 }}>
            {CHANNELS.map((c) => (
              <div key={c.id} style={{ display: "flex", gap: 10, alignItems: "flex-start", flexWrap: "wrap" }}>
                <div style={{ width: 82, flexShrink: 0 }}><Pill channel={c.id} answer={ch[c.id]} big /></div>
                <div style={{ ...muted, color: C.textInk, flex: 1, minWidth: 160 }}>
                  {ch[c.id]?.reason}
                  {c.id === "call" && ch.call?.state === "yes" && d.phone ? (
                    <div style={{ marginTop: 2 }}><Phone size={13} aria-hidden="true" /> <span style={{ fontWeight: 700, userSelect: "all" }}>{d.phone}</span>{d.phone_source ? <span style={muted}> · {d.phone_source}</span> : null}</div>
                  ) : null}
                  {c.id === "email" && ch.email?.state === "yes" && d.email ? (
                    <div style={{ marginTop: 2, overflowWrap: "anywhere" }}><Mail size={13} aria-hidden="true" /> <span style={{ fontWeight: 700, userSelect: "all" }}>{d.email}</span>{d.email_source ? <span style={muted}> · {d.email_source}</span> : null}</div>
                  ) : null}
                  {c.id === "call" && ch.call?.action === "check_tps" && canEdit ? (
                    <div style={{ marginTop: 6 }}><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={() => checkTps(false)}>Check TPS/CTPS</button> <span style={muted}>Uses credits, like every TPS check.</span></div>
                  ) : null}
                  {c.id === "call" && ch.call?.state === "google" ? (
                    <div style={{ marginTop: 6 }}>
                      {!google && canEdit ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={showGoogle}>Show Google's number</button> : null}
                      {google ? (
                        <div style={{ ...box, marginTop: 4 }}>
                          <div style={{ display: "flex", gap: 6, alignItems: "center" }}><GoogleMark /><span style={muted}>Shown live from Google. Not stored, and can't be downloaded.</span></div>
                          {google.number ? <div style={{ ...text, fontWeight: 700, userSelect: "all" }}><Phone size={13} aria-hidden="true" /> {google.number}</div> : null}
                          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><Pill channel="call" answer={google.call} /><span style={muted}>{google.call?.reason}</span></div>
                          {google.call?.action === "check_tps" && canEdit ? <div><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={() => checkTps(true)}>Check TPS/CTPS</button></div> : null}
                        </div>
                      ) : <div style={muted}>Uses a credit the first time each day.</div>}
                    </div>
                  ) : null}
                </div>
              </div>
            ))}
          </div>

          {canEdit && !d.dnc && (ch.email?.action === "record_permission" || (personRules && ch.call?.reason === "Number is on TPS") || ["email", "call"].some((c) => latest(c)?.granted)) ? (
            <>
              <h3 style={h}>At the door</h3>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {ch.email?.action === "record_permission" ? (
                  <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={() => setForm({ type: "permission", channel: "email", granted: true })}><ShieldCheck size={14} /> They said yes to email: record it</button>
                ) : null}
                {personRules && ch.call?.reason === "Number is on TPS" ? (
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setForm({ type: "permission", channel: "call", granted: true })}><ShieldCheck size={14} /> They said yes to calls: record it</button>
                ) : null}
                {["email", "call"].map((c) => (latest(c)?.granted ? (
                  <button key={c} type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setForm({ type: "permission", channel: c, granted: false })}>They withdrew {PERMISSION_WORDS[c]}</button>
                ) : null))}
              </div>
              {ch.email?.state === "ask" ? <div style={{ ...muted, marginTop: 6 }}>Ask in person or on a call. Don't email to ask: that email is itself marketing.</div> : null}
              <div style={{ marginTop: 10 }}>
                {form?.type === "permission" ? (
                  <PermissionForm key={`${form.channel}-${form.granted}`} channel={form.channel} granted={form.granted} wording={d.wording?.[form.channel]} busy={busy}
                    onCancel={() => setForm(null)} onSave={(body) => act(() => api.territoryPermission(businessId, body, forQ), body.granted ? "Permission recorded." : "Withdrawal recorded.")} />
                ) : null}
              </div>
            </>
          ) : null}

          {d.permissions?.length ? (
            <>
              <h3 style={h}>Permissions on record</h3>
              <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
                {d.permissions.map((p) => (
                  <li key={p.id} style={{ ...muted, color: C.textInk }}>
                    {permissionLine(p)}
                    {p.wording ? <div style={muted}>“{p.wording}”{p.wording_version ? ` · wording ${p.wording_version}` : ""}</div> : null}
                  </li>
                ))}
              </ul>
            </>
          ) : null}

          {d.activities?.length ? (
            <>
              <h3 style={h}>Visits, calls, letters and notes</h3>
              <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
                {d.activities.map((a) => (
                  <li key={a.id} style={{ ...muted, color: C.textInk }}>
                    {historyLine(a)}{a.edited ? <span style={muted}> · changed</span> : null}
                    {a.note ? <div style={muted}>{a.note}</div> : null}
                    {a.can_edit && onEdit ? (
                      <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
                        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44 }} disabled={busy}
                          onClick={() => onEdit(a, { id: d.id, name: d.name, kind: d.kind, channels: d.channels, dnc: d.dnc })}>Change</button>
                        {deleting === a.id ? (
                          <>
                            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ minHeight: 44, color: C.dangerInk }} disabled={busy}
                              onClick={async () => { setDeleting(""); await act(() => api.territoryDeleteActivity(a.id), "Deleted."); }}>Delete it</button>
                            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44 }} onClick={() => setDeleting("")}>Keep it</button>
                          </>
                        ) : (
                          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44 }} disabled={busy} onClick={() => setDeleting(a.id)}>Delete</button>
                        )}
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </>
          ) : null}

          <h3 style={h}><ClipboardCheck size={13} aria-hidden="true" /> Where this came from</h3>
          <div style={{ display: "grid", gap: 4 }}>
            {(d.where_from || []).map((w, i) => (
              <div key={`${w.what}-${i}`} style={{ display: "flex", gap: 10, ...muted }}>
                <span style={{ width: 120, flexShrink: 0 }}>{w.what}</span><span style={{ color: C.textInk, minWidth: 0, overflowWrap: "anywhere" }}>{w.from}</span>
              </div>
            ))}
            <div style={muted}>Business type: {d.type}{d.registration_number ? ` (${d.registration_number})` : ""}. The contact rules follow the type; an unknown type follows the sole-trader rules.</div>
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}
