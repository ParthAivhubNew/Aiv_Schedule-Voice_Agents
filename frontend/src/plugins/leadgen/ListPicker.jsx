import React, { useEffect, useRef, useState } from "react";
import { Check, List } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { Pager } from "../../components/Pager";
import { listWhen, orderedLists } from "./listPickerLogic";

const PER_PAGE = 5;
const small = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const count = (l) => (l.ids || []).length;

// The one chosen list as a card, with a searchable list of the others behind Change. `from` says where the choice came from.
export function ListPicker({ lists, value, onChange, from = "", emptyNote = "", removeLabel = "Remove" }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const opener = useRef(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) opener.current?.focus();
    wasOpen.current = open;
  }, [open]);
  const chosen = lists.find((l) => l.id === value);
  const found = orderedLists(lists, value, query);
  const shown = found.slice((page - 1) * PER_PAGE, page * PER_PAGE);
  const show = () => { setQuery(""); setPage(1); setOpen(true); };
  const choose = (id) => { onChange(id); setOpen(false); };
  return (
    <div style={{ display: "grid", gap: 10, minWidth: 0 }} onKeyDown={(e) => { if (open && e.key === "Escape") { e.stopPropagation(); setOpen(false); } }}>
      {chosen ? (
        <div data-chosen-list style={{ display: "flex", alignItems: "center", gap: 12, padding: "11px 13px", borderRadius: 10, border: "1.5px solid var(--ui-accent)", background: "var(--ui-accent-soft)" }}>
          <span aria-hidden="true" style={{ flex: "none", width: 26, height: 26, borderRadius: 99, background: "var(--ui-accent)", color: C.onAccent, display: "grid", placeItems: "center" }}><Check size={15} /></span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontFamily: FONT_BODY, fontSize: 14.5, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{chosen.name}</div>
            <div style={small}>{count(chosen).toLocaleString()} saved{from ? ` · ${from}` : ""}</div>
          </div>
          {open ? null : <button ref={opener} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Choose a different list" onClick={show}>Change</button>}
        </div>
      ) : value ? <div role="status" style={small}>Loading the list…</div> : open ? null : (
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <button ref={opener} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!lists.length} onClick={show}><List size={14} /> Choose a list</button>
          <span style={small}>{lists.length ? emptyNote : "You have no lists yet."}</span>
        </div>
      )}
      {open ? (
        <div style={{ border: `1px solid ${C.border}`, borderRadius: 10, overflow: "hidden", background: C.surface }}>
          <div style={{ padding: 8, borderBottom: `1px solid ${C.borderLight}` }}>
            <input autoFocus aria-label="Search your lists" placeholder="Search your lists" value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }}
              style={{ boxSizing: "border-box", width: "100%", height: 36, padding: "0 10px", border: `1px solid ${C.border}`, borderRadius: 8, fontFamily: FONT_BODY, fontSize: 13.5, color: C.ink, background: C.surface }} />
          </div>
          <div role="group" aria-label="Your lists">
            {shown.map((l) => (
              <button key={l.id} type="button" aria-pressed={l.id === value} onClick={() => choose(l.id)}
                style={{ display: "flex", gap: 10, alignItems: "center", width: "100%", padding: "9px 12px", border: 0, borderBottom: `1px solid ${C.borderLight}`, textAlign: "left", cursor: "pointer", fontFamily: FONT_BODY, fontSize: 13.5, color: C.ink, background: l.id === value ? "var(--ui-accent-soft)" : "transparent" }}>
                <span title={l.name} style={{ flex: 1, minWidth: 0, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{l.name}</span>
                <span style={{ ...small, whiteSpace: "nowrap" }}>{l.id === value ? "Selected" : listWhen(l)}</span>
                <span style={{ minWidth: 34, textAlign: "right" }}>{count(l).toLocaleString()}</span>
              </button>
            ))}
            {shown.length ? null : <div style={{ ...small, padding: 12 }}>No list has that name.</div>}
          </div>
          {found.length > PER_PAGE ? <Pager page={page} size={PER_PAGE} total={found.length} shown={shown.length} onPage={setPage} unit="Lists" /> : null}
          <div style={{ padding: 6 }}><button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setOpen(false)}>Close</button></div>
        </div>
      ) : null}
      {chosen && !open ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ justifySelf: "start" }} onClick={() => onChange("")}>{removeLabel}</button> : null}
    </div>
  );
}
