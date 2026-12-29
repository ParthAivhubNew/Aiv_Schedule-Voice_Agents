import React, { useEffect, useRef, useState } from "react";
import { Check } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { setAskHost } from "../../utils/ask";
import { Pager } from "../../components/Pager";

// The window that shows the questions asked with utils/ask.js. Mounted once per page, beside the app.
export { askConfirm, askList, askText, askYes } from "../../utils/ask";

const text = { fontFamily: FONT_BODY };
const LISTS_PER_PAGE = 6;

export function DialogHost() {
  const [queue, setQueue] = useState([]);
  useEffect(() => {
    return setAskHost((d) => setQueue((q) => [...q, d]));
  }, []);
  const current = queue[0];
  if (!current) return null;
  const done = (value) => { current.resolve(value); setQueue((q) => q.slice(1)); };
  return <DialogBox key={queue.length + current.title} d={current} done={done} />;
}

// The colour of the app on screen: each app sets its own on its shell.
function appAccent() {
  if (typeof document === "undefined") return {};
  const shell = [...document.querySelectorAll(".app-shell")].find((el) => el.getClientRects().length);
  if (!shell) return {};
  const css = getComputedStyle(shell);
  return Object.fromEntries(["--ui-accent", "--ui-accent-hover", "--ui-accent-soft", "--ui-accent-ink", "--ui-ring"].map((k) => [k, css.getPropertyValue(k)]).filter(([, v]) => v));
}

// Its own styles, because the owner portal does not load the app's stylesheet.
const CSS = `
.ask-card { box-sizing: border-box; max-height: calc(100dvh - 32px); overflow-y: auto; background: ${C.paperCard}; border: 1px solid ${C.border}; border-radius: 12px; box-shadow: 0 18px 48px rgba(16, 24, 40, 0.22); }
.ask-btn { min-height: 36px; padding: 0 14px; border: 1px solid ${C.border}; border-radius: 8px; background: ${C.paperCard}; color: ${C.uiInk}; font: 600 13px/1.2 ${FONT_BODY}; cursor: pointer; }
.ask-btn:hover:not(:disabled) { background: ${C.paperSoft}; }
.ask-btn:focus-visible { outline: 2px solid var(--ui-accent, ${C.cobalt}); outline-offset: 2px; }
.ask-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ask-btn--go, .ask-btn--go:hover:not(:disabled) { border-color: transparent; background: var(--ui-accent, ${C.cobalt}); color: ${C.paperCard}; }
.ask-btn--red, .ask-btn--red:hover:not(:disabled) { border-color: transparent; background: ${C.red}; color: ${C.paperCard}; }
.ask-btn--go:hover:not(:disabled), .ask-btn--red:hover:not(:disabled) { filter: brightness(0.92); }
.ask-input { box-sizing: border-box; width: 100%; height: 36px; padding: 0 10px; border: 1px solid ${C.border}; border-radius: 8px; background: ${C.paperCard}; color: ${C.uiInk}; font: 13.5px ${FONT_BODY}; }
.ask-input:focus { outline: 0; border-color: var(--ui-accent, ${C.cobalt}); box-shadow: 0 0 0 3px var(--ui-ring, ${C.cobaltSoft}); }
@media (max-width: 480px) { .ask-btn { min-height: 44px; } .ask-input { font-size: 16px; } }
`;

function DialogBox({ d, done }) {
  const [value, setValue] = useState(d.initial || "");
  const [lists, setLists] = useState(null);
  const [query, setQuery] = useState(""); // what was typed: picking a list fills the box but keeps the page as it is
  const [page, setPage] = useState(1);
  const isText = d.kind === "text" || d.kind === "list";
  useEffect(() => {
    if (d.kind !== "list") return;
    api.listLeadLists().then((r) => setLists((r && r.lists) || [])).catch(() => setLists([]));
  }, [d.kind]);
  const okRef = useRef(null);
  const cardRef = useRef(null);
  const [accent] = useState(appAccent);
  useEffect(() => {
    const prev = typeof document !== "undefined" ? document.activeElement : null;
    if (!isText && okRef.current) okRef.current.focus();
    return () => { if (prev && prev.focus && document.contains(prev)) prev.focus(); };
  }, [isText]);
  const typed = value.trim();
  const same = (lists || []).find((l) => l.name.trim().toLowerCase() === typed.toLowerCase());
  const shown = (lists || []).filter((l) => !query || l.name.toLowerCase().includes(query.toLowerCase()));
  const pageRows = shown.slice((page - 1) * LISTS_PER_PAGE, page * LISTS_PER_PAGE);
  const cancel = () => done(isText ? null : false);
  const accept = () => {
    if (!isText) return done(true);
    const v = value.trim();
    if (v) done(same ? same.name : v);
  };
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Tab" && cardRef.current) {
        const stops = [...cardRef.current.querySelectorAll("button:not(:disabled), input, textarea")];
        const at = stops.indexOf(document.activeElement) + (e.shiftKey ? -1 : 1);
        e.preventDefault();
        stops[(at + stops.length) % stops.length].focus();
        return;
      }
      if (e.key !== "Escape" && e.key !== "Enter") return;
      e.stopPropagation(); // a panel under this one must not close too
      if (e.key === "Escape") { cancel(); return; }
      const on = document.activeElement;
      if (isText && d.multiline && !e.ctrlKey) return;
      if (on && on.tagName === "BUTTON" && on !== okRef.current) return;
      e.preventDefault();
      accept();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });
  return (
    <div onClick={cancel} onMouseDown={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()} style={{ ...accent, position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 100001, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <style>{CSS}</style>
      <div ref={cardRef} role="dialog" aria-modal="true" aria-label={d.title} onClick={(e) => e.stopPropagation()} className="ask-card"
        style={{ width: `min(100%, ${d.rows ? 480 : 420}px)`, padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{d.title}</div>
        {d.body ? <div style={{ ...text, fontSize: 13.5, color: C.slate, lineHeight: 1.5, whiteSpace: "pre-line", overflowWrap: "anywhere" }}>{d.body}</div> : null}
        {!isText && d.rows ? (
          <dl style={{ ...text, margin: 0, display: "grid", gridTemplateColumns: "max-content 1fr", columnGap: 16, rowGap: 8, fontSize: 13.5, padding: "10px 12px", borderRadius: 10, background: C.paperSoft }}>
            {d.rows.map(([k, v]) => (
              <React.Fragment key={k}>
                <dt style={{ color: C.slate, fontWeight: 500 }}>{k}</dt>
                <dd style={{ margin: 0, color: C.ink, fontWeight: 600, overflowWrap: "anywhere" }}>{v}</dd>
              </React.Fragment>
            ))}
          </dl>
        ) : null}
        {d.kind === "list" ? (
          <>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, ...text, fontSize: 12.5, color: C.slate }}>
              Pick a list below, or type a new name to start one
              <input className="ask-input" autoFocus value={value} maxLength={80} placeholder="Search your lists or name a new one" onChange={(e) => { setValue(e.target.value); setQuery(e.target.value.trim()); setPage(1); }} />
            </label>
            <div role="listbox" aria-label="Your lists" style={{ minHeight: shown.length > LISTS_PER_PAGE ? LISTS_PER_PAGE * 33 : undefined, overflow: "hidden", border: `1px solid ${C.border}`, borderRadius: 8 }}>
              {lists === null ? <div style={{ ...text, fontSize: 13, color: C.slate, padding: 10 }}>Loading your lists…</div> : null}
              {lists !== null && !shown.length ? <div style={{ ...text, fontSize: 13, color: C.slate, padding: 10 }}>{typed ? "No list has that name yet. It will be made." : "You have no lists yet."}</div> : null}
              {pageRows.map((l) => (
                <button key={l.id} type="button" role="option" aria-selected={same?.id === l.id} onClick={() => setValue(l.name)}
                  style={{ ...text, display: "flex", width: "100%", justifyContent: "space-between", gap: 8, textAlign: "left", padding: "8px 10px", border: 0, borderBottom: `1px solid ${C.border}`, cursor: "pointer", fontSize: 13.5, color: C.ink, background: same?.id === l.id ? C.cobaltSoft : "transparent" }}>
                  <span title={l.name} style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>{l.name}</span>
                  <span style={{ color: C.slate, flex: "none" }}>{(l.ids || []).length.toLocaleString()}</span>
                </button>
              ))}
            </div>
            {shown.length > LISTS_PER_PAGE ? <div style={{ margin: "-6px 0" }}><Pager page={page} size={LISTS_PER_PAGE} total={shown.length} shown={pageRows.length} onPage={setPage} unit="Lists" /></div> : null}
          </>
        ) : d.kind === "text" ? (
          <label style={{ display: "flex", flexDirection: "column", gap: 4, ...text, fontSize: 12.5, color: C.slate }}>
            {d.label}
            {d.multiline
              ? <textarea className="ask-input" autoFocus rows={4} value={value} maxLength={d.maxLength} placeholder={d.placeholder} onChange={(e) => setValue(e.target.value)} style={{ height: "auto", padding: "8px 10px", resize: "vertical" }} />
              : <input className="ask-input" autoFocus value={value} maxLength={d.maxLength} placeholder={d.placeholder} onChange={(e) => setValue(e.target.value)} onFocus={(e) => e.target.select()} />}
          </label>
        ) : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          {d.notice ? null : <button type="button" className="ask-btn" title="Close without doing it" onClick={cancel}>{d.cancel || "Cancel"}</button>}
          <button type="button" ref={okRef} className={`ask-btn ${d.danger ? "ask-btn--red" : "ask-btn--go"}`} disabled={isText && !value.trim()} title={isText ? "Save what you typed" : "Go ahead"} onClick={accept}>{d.tick ? <Check size={15} aria-hidden="true" style={{ marginRight: 6, verticalAlign: "-2px" }} /> : null}{d.kind === "list" && typed ? (same ? `${d.confirm} to ${same.name.length > 22 ? same.name.slice(0, 21) + "…" : same.name}` : `Make list and ${d.confirm.toLowerCase()}`) : d.confirm}</button>
        </div>
      </div>
    </div>
  );
}
