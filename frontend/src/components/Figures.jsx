import React from "react";
import { Clock } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../tokens";

export function shortNumber(v) {
  if (v == null || v === "") return "–";
  const n = Number(String(v).replace(/,/g, ""));
  if (!Number.isFinite(n)) return String(v);
  if (n < 10000) return n.toLocaleString("en-GB");
  const [unit, s] = n < 999950 ? [1000, "k"] : [1000000, "M"];
  const x = n / unit;
  return `${x >= 100 ? Math.round(x) : Math.round(x * 10) / 10}${s}`;
}
const exact = (v) => (v == null ? "No number yet" : Number.isFinite(Number(v)) ? Number(v).toLocaleString("en-GB") : undefined);

export function Figure({ value, label, unit, alert, hint }) {
  return (
    <div style={{ minWidth: 0, fontFamily: FONT_BODY }} title={hint}>
      <div title={exact(value)} style={{ minWidth: 62, height: 26, fontFamily: FONT_DISPLAY, fontSize: 20, lineHeight: "26px", fontWeight: 700, color: C.ink, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>{shortNumber(value)}{unit}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 6, height: 18, fontSize: 12, lineHeight: "18px", color: C.slate }}>
        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{label}</span>
        {alert ? <span role="img" aria-label="Needs you" title="Needs you" style={{ width: 7, height: 7, borderRadius: 99, background: C.red, flexShrink: 0 }} /> : null}
      </div>
    </div>
  );
}

export function CountPill({ label, count, on, onClick }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} title={`${label}: ${exact(count)}`}
      style={{ width: 112, height: 34, padding: "0 12px", borderRadius: 999, border: `1px solid ${on ? C.ink : C.border}`, background: on ? C.ink : C.surface, color: on ? C.onAccent : C.slate, fontFamily: FONT_BODY, fontWeight: 600, fontSize: 12, cursor: "pointer", display: "inline-flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
      <span style={{ whiteSpace: "nowrap" }}>{label}</span>
      <span style={{ minWidth: 24, textAlign: "right", fontVariantNumeric: "tabular-nums", color: on ? C.onAccent : C.ink }}>{shortNumber(count)}</span>
    </button>
  );
}

export function UpdatedAt({ at, busy }) {
  const d = at ? new Date(at) : null;
  const text = busy ? "Updating…" : d ? `Updated ${d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : "Not updated yet";
  return <span style={{ display: "inline-flex", alignItems: "center", gap: 6, width: 166, height: 20, fontSize: 12, lineHeight: "20px", color: C.slate, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}><Clock size={13} aria-hidden="true" />{text}</span>;
}
