import React, { useId, useState } from "react";
import { ChevronRight } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
export const sectionCard = { background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, minWidth: 0 };

// A titled card of the full company page. flush: the content draws its own rows edge to edge.
export function Section({ title, sub = "", right = null, flush = false, children, ...rest }) {
  return (
    <section aria-label={title} style={sectionCard} {...rest}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", minHeight: 52, boxSizing: "border-box", padding: "8px 18px", borderBottom: `1px solid ${C.borderLight}` }}>
        <h3 style={{ ...text, margin: 0, fontSize: 14.5, fontWeight: 600, color: C.ink }}>{title}</h3>
        <span style={{ ...muted, flex: 1, minWidth: 0 }}>{sub}</span>
        {right}
      </div>
      <div style={flush ? { minWidth: 0 } : { padding: "16px 18px", display: "flex", flexDirection: "column", gap: 12, minWidth: 0 }}>{children}</div>
    </section>
  );
}

// A card folded to its title until it is opened.
export function FoldSection({ title, sub = "", children }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <section aria-label={title} style={sectionCard}>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}
        style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", width: "100%", display: "flex", alignItems: "center", gap: 10, padding: "14px 18px", outlineOffset: -2 }}>
        <ChevronRight size={16} aria-hidden="true" style={{ flex: "none", color: C.slate, transform: open ? "rotate(90deg)" : "none", transition: "transform .15s" }} />
        <span style={{ ...text, flex: 1, fontSize: 14, fontWeight: 600, color: C.ink }}>{title}</span>
        <span style={muted}>{sub}</span>
      </button>
      <div id={id} hidden={!open} style={{ padding: "0 18px 16px" }}>{open ? children : null}</div>
    </section>
  );
}

export function FactList({ rows }) {
  const shown = rows.filter(([, v]) => v != null && v !== "" && v !== false);
  if (!shown.length) return null;
  return (
    <dl style={{ ...text, margin: 0, display: "grid", gridTemplateColumns: "minmax(80px, 112px) minmax(0, 1fr)", gap: "9px 12px", fontSize: 13, lineHeight: 1.45 }}>
      {shown.map(([k, v, warn], i) => (
        <React.Fragment key={`${k}-${i}`}>
          <dt style={{ color: C.slate, overflowWrap: "anywhere" }}>{k}</dt>
          <dd style={{ margin: 0, color: warn ? C.dangerInk : C.textInk, overflowWrap: "anywhere", minWidth: 0 }}>{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}
