import React from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { C, FONT_BODY } from "../tokens";

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

// Pages of 25 (or the size chosen), like Apollo's footer.
// Only the first 10,000 results can be paged through; filters narrow the rest.
const PAGEABLE = 10000;

// sizes / onSize: the rows-per-page choice beside the page buttons (it is also in the View menu).
export function Pager({ page, size, total, capped, shown, onPage, busy, unit, sizes, onSize }) {
  const pages = Math.max(1, Math.ceil(Math.min(total, PAGEABLE) / size));
  const from = total ? (page - 1) * size + 1 : 0;
  const to = (page - 1) * size + shown;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 14px", borderTop: `1px solid ${C.border}`, flexWrap: "wrap" }}>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label="Previous page" title="Previous page" disabled={busy || page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft size={15} /></button>
      <span style={{ ...text, fontSize: 13, color: C.textInk }}>{page} of {pages.toLocaleString()}</span>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label="Next page" title="Next page" disabled={busy || page >= pages} onClick={() => onPage(page + 1)}><ChevronRight size={15} /></button>
      {sizes?.length && onSize ? (
        <label style={{ ...muted, fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6 }}>
          <select className="ui-input" aria-label="Rows per page" value={size} disabled={busy} onChange={(e) => onSize(Number(e.target.value))}
            style={{ height: 30, width: "auto", padding: "0 6px", fontSize: 12.5 }}>
            {sizes.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
          per page
        </label>
      ) : null}
      <span style={{ ...muted, fontSize: 12.5 }}>{total > PAGEABLE ? "First 10,000 can be paged. Add filters to narrow. " : ""}{unit ? `${unit} ` : ""}{from.toLocaleString()} to {to.toLocaleString()} of {total.toLocaleString()}{capped ? "+" : ""}</span>
    </div>
  );
}

