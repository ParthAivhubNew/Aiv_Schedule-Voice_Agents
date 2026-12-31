import React from "react";
import { Check } from "lucide-react";
import { C, FONT_BODY } from "../tokens";
import { firstSteps } from "./homeNext";
import { openStep } from "./OnboardingChecklist";

const MORE = [
  ["Import your own contacts", "Bring in a CSV or Excel file.", "Import", "#/leadgen/lists"],
  ["Let people book you", "Share a link to your free times.", "Set times", "#/leadgen/meeting_hours"],
  ["Collect enquiries from your website", "Every answer becomes a lead.", "Create form", "#/leadgen/inbound_forms"],
];
const head = { fontSize: 15, fontWeight: 600, color: C.textInk, margin: 0, padding: "14px 18px" };

function Row({ mark, done, title, why, button, kind, onGo }) {
  return (
    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12, padding: "12px 18px", borderTop: `1px solid ${C.borderLight}` }}>
      <span role={done ? "img" : undefined} aria-label={done ? "Done" : undefined} style={{ width: 26, height: 26, flex: "none", borderRadius: 999, display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 12.5, fontWeight: 600, background: done ? C.cobaltSoft : C.paperSoft, color: done ? C.cobaltDeep : C.slate }}>
        {done ? <Check size={14} aria-hidden="true" /> : mark}
      </span>
      <div style={{ flex: "1 1 200px", minWidth: 0 }}>
        <div style={{ fontSize: 14, fontWeight: 500, color: C.textInk }}>{title}</div>
        <div style={{ fontSize: 13, color: C.slate }}>{why}</div>
      </div>
      <button type="button" className={`ui-btn ui-btn--${kind}`} aria-label={`${button}: ${title}`} onClick={onGo}>{button}</button>
    </div>
  );
}

// Home for a company that is still starting: every first step in order, with one green button.
export function HomeSteps({ data, onGo, onSkip }) {
  const s = firstSteps(data);
  const leads = data.steps.some((x) => x.key === "search");
  return (
    <div style={{ fontFamily: FONT_BODY, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16 }}>
      <div>
        <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <h1 style={{ fontSize: 26, lineHeight: 1.3, fontWeight: 600, letterSpacing: "-0.018em", color: C.ink, margin: 0 }}>{s.title}</h1>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={onSkip}>Skip to Today</button>
        </div>
        <p style={{ fontSize: 14, color: C.slate, margin: "2px 0 0" }}>{s.line}</p>
        <div role="img" aria-label={`${s.done} of ${s.total} steps done`} style={{ height: 6, borderRadius: 3, background: C.border, marginTop: 14, overflow: "hidden" }}>
          <div style={{ width: `${s.percent}%`, height: "100%", background: C.cobalt }} />
        </div>
      </div>
      {s.groups.map((g) => (
        <section key={g.title} className="ui-card" aria-label={g.title} style={{ overflow: "hidden" }}>
          <h2 style={head}>{g.title}</h2>
          {g.rows.map((r) => <Row key={r.key} mark={r.number} done={r.done} title={r.label} why={r.why} button={r.button} kind={r.done ? "ghost" : r.next ? "primary" : "secondary"} onGo={() => openStep(r, onGo)} />)}
        </section>
      ))}
      {leads ? (
        <details className="ui-card" style={{ overflow: "hidden" }}>
          <summary style={{ ...head, cursor: "pointer" }}>When you want more</summary>
          {MORE.map(([title, why, button, go]) => <Row key={title} mark="+" title={title} why={why} button={button} kind="secondary" onGo={() => onGo(go)} />)}
        </details>
      ) : null}
    </div>
  );
}
