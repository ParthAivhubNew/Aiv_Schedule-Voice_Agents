import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

// A button that opens a short menu: where a screen keeps the actions people need less often. `items` holds
// { label, icon, onClick, title, disabled, danger, checked } or "line" for a divider; empty entries are skipped.
// It is drawn on the page body, so a table that scrolls never cuts it off.
const WIDTH = 220;

export function menuPlace(rect, count, view) {
  const height = count * 36 + 10;
  const below = rect.bottom + 4;
  const top = below + height > view.height - 8 && rect.top - height - 4 > 8 ? rect.top - height - 4 : below;
  return { top, left: Math.min(Math.max(8, rect.right - WIDTH), Math.max(8, view.width - WIDTH - 8)) };
}

export function ActionMenu({ label, icon: Icon, items, title, ariaLabel, className = "ui-btn ui-btn--ghost ui-btn--sm", bare = false }) {
  const [spot, setSpot] = useState(null);
  const button = useRef(null);
  const menu = useRef(null);
  const list = items.filter(Boolean);
  useEffect(() => {
    if (!spot) return undefined;
    menu.current?.querySelector("button:not(:disabled)")?.focus({ preventScroll: true });
    const away = (e) => { if (!menu.current?.contains(e.target) && !button.current?.contains(e.target)) setSpot(null); };
    const keys = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); setSpot(null); button.current?.focus(); return; }
      if (e.key === "Tab") { setSpot(null); return; }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      const all = [...(menu.current?.querySelectorAll("button:not(:disabled)") || [])];
      if (all.length) all[(all.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length].focus();
    };
    const shut = (e) => { if (!(e.target instanceof Node && menu.current?.contains(e.target))) setSpot(null); }; // a resize comes from the window, which is not a Node
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", keys);
    window.addEventListener("resize", shut);
    window.addEventListener("scroll", shut, true);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", keys);
      window.removeEventListener("resize", shut);
      window.removeEventListener("scroll", shut, true);
    };
  }, [spot]);
  if (!list.length) return null;
  const toggle = () => setSpot((s) => (s ? null : menuPlace(button.current.getBoundingClientRect(), list.length, { width: window.innerWidth, height: window.innerHeight })));
  return (
    <>
      <button ref={button} type="button" className={className} title={title} aria-label={ariaLabel} aria-haspopup="menu" aria-expanded={Boolean(spot)} onClick={toggle}>
        {Icon ? <Icon size={15} aria-hidden="true" /> : null}{label}{bare ? null : <ChevronDown size={14} aria-hidden="true" />}
      </button>
      {spot ? createPortal(
        <div ref={menu} role="menu" aria-label={ariaLabel || label} className="ui-menu" style={{ position: "fixed", right: "auto", zIndex: 1100, width: WIDTH, ...spot }} onClick={(e) => e.stopPropagation()}>
          {list.map((it, i) => (it === "line" ? <hr key={`line-${i}`} className="ui-menu-sep" /> : (
            <button key={it.label} type="button" role={it.checked === undefined ? "menuitem" : "menuitemradio"} aria-checked={it.checked} disabled={it.disabled} title={it.title}
              className={`ui-menu-item${it.danger ? " ui-menu-item--danger" : ""}`} style={{ minHeight: 36, flexShrink: 0 }} onClick={() => { setSpot(null); it.onClick(); }}>
              {it.icon ? <it.icon size={15} aria-hidden="true" /> : null}{it.label}{it.checked ? <Check size={14} aria-hidden="true" style={{ marginLeft: "auto" }} /> : null}
            </button>
          )))}
        </div>, document.body) : null}
    </>
  );
}
