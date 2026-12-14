import React, { useState } from "react";
import { Plus } from "lucide-react";
import { C } from "../../../tokens";
import { TpsChip } from "../ListFilterBar";
import { muted, text } from "./accountParts";

const SHARED_INBOX = /^(info|hello|contact|enquiries|enquiry|office|admin|sales|support|accounts|mail|team|reception|bookings|help|general)@/i;
const shared = (email) => SHARED_INBOX.test(String(email || ""));
const dateWord = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const label = { ...text, fontSize: 12, fontWeight: 600, color: C.slate, marginBottom: 4 };
const body = { ...text, fontSize: 13.5, color: C.textInk, lineHeight: 1.55 };
const NAMED_NOTE = "Named people's email addresses found on websites are not shown. Use Find email on a person to look for theirs.";

function sourceOf(s) {
  const url = typeof s === "string" ? s : s?.url;
  if (!url) return null;
  let host = url;
  try { host = new URL(url).hostname.replace(/^www\./, ""); } catch (_) { /* keep the address as given */ }
  return { url, title: (typeof s === "object" && s.title) || host };
}

// What research found that no other tab shows: the summary, what the company's own website says, its other offices, its people's own
// lines and the pages it read. The register, officers, owners and contact details live on the Overview tab.
export function ResearchFindings({ research, researchedAt, signals = [], history = [], onGoOverview }) {
  const r = research || {};
  const team = (r.team || []).map((p) => ({ ...p, email: shared(p.email) ? p.email : "" }));
  const sources = (r.sources || []).map(sourceOf).filter(Boolean).slice(0, 5);
  const any = r.overview || signals.length || (r.other_offices || []).length || team.length || sources.length;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {!any ? <div style={muted}>The last research found nothing beyond the register and the contact details on the Overview tab.</div> : null}
      {r.overview ? <section><div style={label}>About the business</div><div style={body}>{r.overview}</div></section> : null}
      {signals.length ? (
        <section>
          <div style={label}>What their website says</div>
          <ul style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 2 }}>
            {signals.map((s) => <li key={s.key} style={body}>{s.label}{s.detail ? <span style={{ color: C.slate }}> · {s.detail}</span> : null}</li>)}
          </ul>
        </section>
      ) : null}
      {(r.other_offices || []).length ? (
        <section>
          <div style={label}>Other offices</div>
          {r.other_offices.map((o) => (
            <div key={`${o.town}-${o.phone || o.email}`} style={{ ...body, fontVariantNumeric: "tabular-nums" }}>
              <span style={{ color: C.slate }}>{o.town}:</span> {o.phone || (shared(o.email) ? o.email : "")}{o.phone ? <TpsChip screening={o.phone_screening} /> : null}
            </div>
          ))}
        </section>
      ) : null}
      {team.length ? (
        <section>
          <div style={label}>People, with their own details</div>
          {team.map((p) => (
            <div key={p.name} style={body}>
              <span style={{ fontWeight: 600 }}>{p.name}</span>{p.title ? <span style={{ color: C.slate }}> · {p.title}</span> : null}
              {p.phone || p.email ? <span style={{ color: C.slate, fontVariantNumeric: "tabular-nums" }}> · {[p.phone, p.email].filter(Boolean).join(" · ")}</span> : null}
              {p.phone ? <TpsChip screening={p.phone_screening} /> : null}
            </div>
          ))}
          <div style={{ ...muted, fontSize: 12, marginTop: 4 }}>{NAMED_NOTE}</div>
        </section>
      ) : null}
      {sources.length ? (
        <section>
          <div style={label}>Pages we read</div>
          {sources.map((s) => (
            <a key={s.url} href={s.url} target="_blank" rel="noreferrer" style={{ ...text, display: "block", fontSize: 12.5, color: C.cobalt, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.title}</a>
          ))}
        </section>
      ) : null}
      <div style={{ ...muted, fontSize: 12 }}>
        {researchedAt ? `Researched ${dateWord(researchedAt)}. ` : ""}Register details and contact details are on the{" "}
        {onGoOverview ? <button type="button" onClick={onGoOverview} style={{ all: "unset", cursor: "pointer", color: C.cobalt, textDecoration: "underline" }}>Overview tab</button> : "Overview tab"}.
      </div>
      {history.length ? (
        <section style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={label}>Previous research ({history.length})</div>
          {history.map((entry, i) => <HistorySnapshot key={entry.researched_at || i} entry={entry} />)}
        </section>
      ) : null}
    </div>
  );
}

// A past research run, folded to its date, so re-researching never quietly throws away an earlier result.
function HistorySnapshot({ entry }) {
  const [open, setOpen] = useState(false);
  const r = entry.research || {};
  return (
    <div style={{ borderTop: `1px solid ${C.border}`, paddingTop: 8 }}>
      <button title="Show or hide what that research found" type="button" onClick={() => setOpen((v) => !v)}
        style={{ ...text, fontSize: 12.5, color: C.slate, background: "none", border: "none", padding: 0, cursor: "pointer", textDecoration: "underline" }}>
        {open ? "Hide" : "Show"} research from {dateWord(entry.researched_at)}
      </button>
      {open ? <div style={{ marginTop: 8 }}><ResearchFindings research={r} /></div> : null}
    </div>
  );
}

const SAMPLE = [
  ["About the business", "A family-run firm offering bookkeeping, payroll and year-end accounts to local businesses, working mostly online."],
  ["What their website says", "Uses Xero and QuickBooks · Making Tax Digital ready · Hiring an accounts assistant"],
  ["Other offices", "Wokingham: 0118 000 0000 · Bracknell: 01344 000 000"],
  ["People, with their own details", "Partner · direct line 0118 000 0001"],
  ["Pages we read", "company website · about page · team page"],
];

// An unsaved company: a faded sample of what research gives, under a card that says why saving unlocks it. The sample is placeholder text,
// never this company's data.
export function ResearchLocked({ onSave, saving = false }) {
  return (
    <div style={{ position: "relative", borderRadius: 10, overflow: "hidden", minHeight: 380 }}>
      <div aria-hidden="true" style={{ display: "flex", flexDirection: "column", gap: 14, padding: "4px 2px", opacity: 0.35, filter: "blur(2.5px)", userSelect: "none", pointerEvents: "none" }}>
        {SAMPLE.map(([h, v]) => <section key={h}><div style={label}>{h}</div><div style={body}>{v}</div></section>)}
      </div>
      <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center", padding: 12, background: "linear-gradient(rgba(255,255,255,.35), rgba(255,255,255,.75))" }}>
        <div role="region" aria-label="Save to research this company" style={{ maxWidth: 330, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, padding: "16px 18px", boxShadow: "0 8px 24px rgba(16,24,40,.12)", display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ ...text, fontSize: 15, fontWeight: 700, color: C.ink }}>Save this company to research it</div>
          <div style={{ ...text, fontSize: 13, color: C.textInk }}>Research finds what the register doesn't hold:</div>
          <ul style={{ margin: 0, paddingLeft: 18, ...text, fontSize: 13, color: C.textInk, display: "flex", flexDirection: "column", gap: 2 }}>
            <li>what the business does, in plain words</li>
            <li>what its own website says (software, hiring)</li>
            <li>its other offices and their numbers</li>
            <li>direct lines for its people</li>
            <li>the pages we found it on</li>
          </ul>
          <div style={{ ...muted, fontSize: 12 }}>Saving is free. Research uses credits only when it finds something.</div>
          {onSave ? (
            <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={saving} onClick={onSave} style={{ alignSelf: "flex-start", marginTop: 4 }}>
              <Plus size={14} /> {saving ? "Saving…" : "Save company"}
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
