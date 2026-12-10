import React, { useState } from "react";
import { C } from "../../tokens";

export function digitsKey(v) {
  return String(v || "").replace(/\D/g, "").slice(-10);
}

// Phones or emails a company holds besides the one in the cell, without repeats and without the one already shown.
export function otherValues(values, shown, kind) {
  const key = (v) => (kind === "phone" ? digitsKey(v) : String(v || "").trim().toLowerCase());
  const seen = new Set([key(shown)]);
  const out = [];
  for (const v of values || []) {
    const t = String(v || "").trim();
    if (t && !seen.has(key(t))) { seen.add(key(t)); out.push(t); }
  }
  return out;
}

const line = { display: "block", marginTop: 3, color: C.textInk, fontSize: 12.5 };

// Under the main phone or email: the next one is shown, the rest sit behind "+N more" and open as a list.
export function MoreContacts({ values, kind }) {
  const [open, setOpen] = useState(false);
  if (!values || !values.length) return null;
  const item = (v) => (kind === "phone"
    ? <a key={v} href={`tel:${v.replace(/\s+/g, "")}`} onClick={(e) => e.stopPropagation()} style={{ ...line, fontVariantNumeric: "tabular-nums" }}>{v}</a>
    : <a key={v} href={`mailto:${v}`} onClick={(e) => e.stopPropagation()} style={line}>{v}</a>);
  const rest = values.slice(1);
  return (
    <span data-more={kind}>
      {item(values[0])}
      {rest.length ? (
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-expanded={open} style={{ marginTop: 2, padding: "0 4px", height: 22, fontSize: 11.5 }}
          title={open ? "Show fewer" : `Show the other ${kind === "phone" ? "numbers" : "emails"}`}
          onClick={(e) => { e.stopPropagation(); setOpen(!open); }}>{open ? "Show less" : `+${rest.length} more`}</button>
      ) : null}
      {open ? rest.map(item) : null}
    </span>
  );
}
