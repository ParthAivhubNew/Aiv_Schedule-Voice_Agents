import React from "react";
import { Check, X } from "lucide-react";
import { C } from "../../tokens";

const muted = { fontSize: 12.5, color: C.slate };

export function TimeAnswer({ answer, onPick }) {
  if (!answer) return null;
  if (answer.ok) {
    return <div role="status" style={{ display: "flex", gap: 6, alignItems: "center", color: C.green, fontSize: 13, fontWeight: 600 }}><Check size={15} /> That time is free.</div>;
  }
  return (
    <div role="alert" style={{ display: "grid", gap: 6 }}>
      <div style={{ display: "flex", gap: 6, alignItems: "flex-start", color: C.red, fontSize: 13, fontWeight: 600 }}><X size={15} style={{ flexShrink: 0, marginTop: 2 }} /> {answer.reason}</div>
      {answer.fix ? <div style={muted}>{answer.fix}</div> : null}
      {answer.nearest?.length ? (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <span style={muted}>Free that day:</span>
          {answer.nearest.map((t) => <button key={t} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => onPick?.(answer.date, t)}>{t}</button>)}
        </div>
      ) : null}
      {answer.nextDay ? (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <span style={muted}>Nothing free that day. Next free: {answer.nextDay.label}</span>
          {answer.nextDay.times.map((t) => <button key={t} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => onPick?.(answer.nextDay.date, t)}>{t}</button>)}
        </div>
      ) : null}
    </div>
  );
}
