import React from "react";
import { Check, Plus, ShieldCheck } from "lucide-react";
import { Spinner } from "../../../app/Loader";
import { C } from "../../../tokens";
import { LookupCost, useLookupPrice } from "../CreditsChip";
import { muted, text } from "./findParts";

// The top of the side drawer when it was opened from a person: who they are, their email (found here, right now), the company's contact
// details, and the same Enrich contact and TPS/CTPS steps the company has. The company's full profile stays below it.
const row = { display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", padding: "6px 0", borderBottom: `1px solid ${C.borderLight}` };
const label = { ...text, fontSize: 12, fontWeight: 600, color: C.slate, width: 104, flex: "none" };

// The company's shared inbox, named as such so nobody takes it for the person's own address.
export const companyEmail = (c) => c?.email || c?.web_email || "";

export function PersonEmail({ state, onFind }) {
  const price = useLookupPrice();
  if (state?.email) return <span style={{ ...text, fontSize: 13, color: C.green }}>{state.email}{state.status ? ` (${state.status})` : ""}</span>;
  if (state?.none) return <span style={{ ...muted, fontSize: 12.5 }}>No email found for this person. Nothing charged.</span>;
  return (
    <>
      {state?.error ? <span style={{ ...muted, fontSize: 12.5, color: C.red }}>{state.error}</span> : null}
      <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={state?.busy} onClick={(e) => { e.stopPropagation(); onFind(); }}
        title={`Look for this person's work email. ${price || "Charged"} only if one is found`}>
        {state?.busy ? <Spinner size={13} /> : null} Find personal email · <LookupCost />
      </button>
    </>
  );
}

export function PersonPanel({ person, name, found, onFindEmail, onEnrich, onTps, saved, onSave, preparing }) {
  const c = person.company;
  const shared = companyEmail(c);
  return (
    <section aria-label={`Enrich ${name}`} style={{ margin: "0 0 14px", padding: 12, background: C.paper, borderRadius: 8, display: "grid", gap: 2 }}>
      <div style={{ ...text, fontSize: 12.5, fontWeight: 600, color: C.ink, marginBottom: 4 }}>Enrich this contact</div>
      <div style={row}><span style={label}>Role</span><span style={{ ...text, fontSize: 13 }}>{person.role || "Officer"}{person.appointed_on ? ` · on the register since ${person.appointed_on}` : ""}</span></div>
      <div style={row}><span style={label}>Personal email</span><PersonEmail state={found} onFind={onFindEmail} /></div>
      <div style={row}><span style={label}>Company email</span>{shared ? <span style={{ ...text, fontSize: 13, color: C.ink, overflowWrap: "anywhere" }}>{shared}{found?.email ? null : <span style={{ ...muted, display: "block", fontSize: 12 }}>This is the company's address, not {name}'s own. Find their personal email to write to them directly.</span>}</span> : <span style={{ ...text, fontSize: 13, color: C.slate }}>Not held yet</span>}</div>
      <div style={row}><span style={label}>Company</span><span style={{ ...text, fontSize: 13 }}>{c.name}</span></div>
      <div style={row}><span style={label}>Company phone</span><span style={{ ...text, fontSize: 13, color: c.phone ? C.ink : C.slate }}>{c.phone || "Not held yet"}</span></div>
      <div style={row}><span style={label}>Website</span><span style={{ ...text, fontSize: 13, color: c.website ? C.ink : C.slate }}>{c.website || "Not held yet"}</span></div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", paddingTop: 8 }}>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={preparing} onClick={onEnrich}
          title="Look for the company's website, phone and email. You see the most it can cost, and what you get, before anything is charged">
          <ShieldCheck size={14} /> {preparing ? "Getting ready…" : "Enrich contact"}
        </button>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={preparing || !c.phone} onClick={onTps}
          title="Check the company's phone number against the TPS and CTPS registers. You see the cost first.">
          <ShieldCheck size={14} /> Check TPS/CTPS
        </button>
        {saved ? <span style={{ ...text, fontSize: 13, color: C.green, display: "inline-flex", alignItems: "center", gap: 4 }}><Check size={14} /> Saved as a contact</span>
          : <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={onSave} title="Save this person as a contact, with their company's details"><Plus size={14} /> Save as contact</button>}
      </div>
    </section>
  );
}
