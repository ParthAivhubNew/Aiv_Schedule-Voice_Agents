import React from "react";
import { BadgeCheck, BookOpen, Code2, Database, FileText, FileUp, Globe, Landmark, MapPin, Phone, Search, ShieldCheck, ShieldQuestion, User } from "lucide-react";
import { C } from "../../tokens";
import { Tooltip } from "../../app/ui";
import { describeSources } from "./sourceBadgeLogic";
import { GoogleG } from "./SourceMark";
import { ApolloLogo } from "./ConnectorLogos";

const ICONS = { register: Landmark, website: Globe, user: User, import: FileUp, web: Search, check: Phone, google_places: MapPin, apollo: Database, research: BookOpen, licensed: BadgeCheck, scrape: Code2, record: FileText };

// One plain sentence per source: what it is and what it gave us.
const ABOUT = {
  google_places: "Taken from this business's Google listing, so it is usually current. You can see and use it in Outreach, but it can't be downloaded.",
  website: "Read from the company's own website, so it is what they publish themselves.",
  register: "From the official company register, the legal record for this company.",
  user: "Added or changed by you or someone on your team.",
  import: "Came from a file you uploaded.",
  web: "Found by searching the web for this company.",
  check: "Confirmed by a phone number check.",
  apollo: "From our enrichment data. You can see and use it in Outreach, but it can't be downloaded.",
  research: "Found by our research on this company, not copied from a single listing.",
  licensed: "From licensed business data.",
  scrape: "Collected from the company's public web pages.",
  record: "Already in your company records.",
};

const head = { fontSize: 11, fontWeight: 700, letterSpacing: ".04em", textTransform: "uppercase", color: C.slate, margin: "8px 0 3px" };

const chip = { minWidth: 24, minHeight: 24, borderRadius: 7, border: `1px solid ${C.border}`, background: C.surface, color: C.slate };

// A shield and one separate chip per source under a company name. Each one opens its own note on hover, focus or tap.
// The shield opens what each detail came from and what was checked. `defaultOpen` is for tests and screenshots only.
export function SourceBadge({ account, defaultOpen = false }) {
  const d = describeSources(account);
  const name = account?.name || "this company";
  const Shield = d.checked || d.fields.length ? ShieldCheck : ShieldQuestion;
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
      <Tooltip trigger={<Shield size={14} aria-hidden="true" />} label={`Where ${name}'s details come from and what was checked. ${d.summary}`} defaultOpen={defaultOpen} width={300}
        triggerStyle={{ ...chip, color: d.checked ? C.green : C.slate }}>
        <div style={{ ...head, marginTop: 0 }}>Details from</div>
        {d.fields.length
          ? <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", columnGap: 12, rowGap: 5, alignItems: "center" }}>
              {d.fields.map((f) => (
                <React.Fragment key={f.field}>
                  <span style={{ color: C.slate }}>{f.field}</span>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 500 }}>{f.key === "google_places" ? <GoogleG size={12} /> : f.key === "apollo" ? <ApolloLogo size={13} /> : null}{f.label}</span>
                </React.Fragment>
              ))}
            </div>
          : <div style={{ color: C.slate }}>No source is recorded for this company's details yet.</div>}
        <div style={{ ...head, marginTop: 12, paddingTop: 10, borderTop: `1px solid ${C.border}` }}>Checked against</div>
        {d.checked
          ? d.checks.map((c) => <div key={c.name} style={{ marginBottom: 3 }}><b style={{ fontWeight: 600 }}>{c.name}:</b> {c.result}{c.when ? <span style={{ color: C.slate }}>, {c.when}</span> : null}</div>)
          : <div style={{ color: C.slate }}>Not checked yet. Run Check companies to confirm these details.</div>}
        {d.notes.length ? <div style={{ marginTop: 12, padding: "8px 10px", borderRadius: 8, background: C.paperSoft, color: C.slate, fontSize: 12 }}>{d.notes.map((n) => <div key={n}>{n}</div>)}</div> : null}
      </Tooltip>
      {d.sources.map((s) => {
        const Icon = ICONS[s.key] || Globe;
        const gave = d.fields.filter((f) => f.label === s.label).map((f) => f.field.toLowerCase());
        return (
          <Tooltip key={s.label} width={250} label={`${s.label}: ${gave.join(", ")}`} triggerStyle={chip}
            trigger={s.key === "google_places" ? <GoogleG size={13} title="" /> : s.key === "apollo" ? <ApolloLogo size={14} /> : <Icon size={12} aria-hidden="true" />}>
            <div style={{ fontWeight: 600, marginBottom: 2 }}>{s.label}</div>
            <div style={{ color: C.slate, marginBottom: 4 }}>Gave us the {gave.join(" and ")}.</div>
            <div>{ABOUT[s.key] || "Recorded as the source for this detail."}</div>
          </Tooltip>
        );
      })}
    </span>
  );
}
