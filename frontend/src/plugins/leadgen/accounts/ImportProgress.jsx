import React, { useEffect, useState } from "react";
import { Spinner } from "../../../app/Loader";
import { C } from "../../../tokens";
import { muted, text } from "./accountParts";

const STEPS = ["Reading your file", "Saving companies", "Done"];

export function clock(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${String(s % 60).padStart(2, "0")}s`;
}

// Time left, worked out from how fast the rows have gone in so far. Nothing is said until there is enough to go on.
export function timeLeft(done, total, elapsedSeconds) {
  if (!done || done >= total || elapsedSeconds < 4) return "";
  return `about ${clock((elapsedSeconds / done) * (total - done))} left`;
}

// One card for the whole wait: which step it is on, a bar with the real count while saving, how long it has taken, and a reminder not to leave.
// stage "reading" has no count (the browser is opening the file), so its bar just moves; stage "saving" shows done of total.
export function ImportProgress({ stage, fileName, done = 0, total = 0 }) {
  const [now, setNow] = useState(Date.now());
  const [startedAt] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const elapsed = (now - startedAt) / 1000;
  const saving = stage === "saving";
  const pct = saving && total ? Math.min(100, Math.round((done / total) * 100)) : 0;
  const step = saving ? 1 : 0;
  const left = saving ? timeLeft(done, total, elapsed) : "";
  return (
    <div className="ui-card" role="status" aria-live="polite" style={{ padding: 18, display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <Spinner size={18} />
        <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink, marginRight: "auto", minWidth: 0, overflowWrap: "anywhere" }}>
          {saving ? `Saving ${total.toLocaleString()} companies` : "Reading your file"}{fileName ? ` · ${fileName}` : ""}
        </div>
        <div style={{ ...muted, fontVariantNumeric: "tabular-nums" }}>{clock(elapsed)}{left ? ` · ${left}` : ""}</div>
      </div>
      <ol style={{ display: "flex", gap: 16, flexWrap: "wrap", margin: 0, padding: 0, listStyle: "none", fontSize: 13 }}>
        {STEPS.map((label, i) => (
          <li key={label} aria-current={i === step ? "step" : undefined}
            style={{ color: i < step ? C.cobaltDeep : i === step ? C.ink : C.slate, fontWeight: i === step ? 700 : 500 }}>
            {i < step ? "✓ " : `${i + 1}. `}{label}
          </li>
        ))}
      </ol>
      <div role="progressbar" aria-label={saving ? "Saving progress" : "Reading the file"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={saving ? pct : undefined}
        style={{ height: 8, borderRadius: 4, background: C.paperSoft, overflow: "hidden", position: "relative" }}>
        {saving
          ? <div style={{ width: `${pct}%`, height: "100%", background: "var(--ui-accent)", transition: "width .3s" }} />
          : <div className="imp-bar-move" style={{ position: "absolute", top: 0, bottom: 0, width: "35%", background: "var(--ui-accent)", borderRadius: 4 }} />}
      </div>
      <div style={{ ...muted, fontSize: 12.5 }}>
        {saving
          ? `${done.toLocaleString()} of ${total.toLocaleString()} saved (${pct}%). Keep this page open until it says done. What is saved so far stays in your list even if it stops.`
          : "A big file can take a minute to open. Keep this page open."}
      </div>
    </div>
  );
}
