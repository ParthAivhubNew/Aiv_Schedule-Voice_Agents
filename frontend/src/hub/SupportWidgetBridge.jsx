import React, { useCallback, useEffect, useRef, useState } from "react";
import { Headset } from "lucide-react";
import { hasSession } from "../api/authStore";
import { SUPPORT_OPEN_EVENT, openSupport } from "./openSupport";
import { SupportPanel, warmSupport } from "./SupportPanel";
import { C } from "../tokens";

const POS_KEY = "aivhub_support_pos"; // the same key the old widget's launcher used, so a spot people chose is kept
const SIZE = 54;

export function clampPos(x, y, w, h) {
  return { x: Math.min(Math.max(8, x), Math.max(8, w - SIZE - 8)), y: Math.min(Math.max(8, y), Math.max(8, h - SIZE - 8)) };
}

function savedPos() {
  try {
    const p = JSON.parse(localStorage.getItem(POS_KEY) || "null");
    return p && Number.isFinite(p.x) && Number.isFinite(p.y) ? clampPos(p.x, p.y, window.innerWidth, window.innerHeight) : null;
  } catch (_) {
    return null;
  }
}

// Press and move to drag it out of the way; a plain click opens Support.
function SupportLauncher() {
  const [pos, setPos] = useState(savedPos);
  const drag = useRef(null);

  useEffect(() => {
    const fit = () => setPos((p) => (p ? clampPos(p.x, p.y, window.innerWidth, window.innerHeight) : p));
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  const down = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    drag.current = { px: e.clientX, py: e.clientY, x: r.left, y: r.top, moved: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.px;
    const dy = e.clientY - d.py;
    if (!d.moved && Math.hypot(dx, dy) < 5) return;
    d.moved = true;
    setPos(clampPos(d.x + dx, d.y + dy, window.innerWidth, window.innerHeight));
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (!d.moved) { openSupport(); return; }
    setPos((p) => { try { localStorage.setItem(POS_KEY, JSON.stringify(p)); } catch (_) { /* not saved */ } return p; });
  };

  const place = pos ? { left: pos.x, top: pos.y } : { right: 24, bottom: 24 };
  return (
    <button type="button" aria-label="Support" title="Support: report an issue or ask a question"
      onPointerEnter={warmSupport} onFocus={warmSupport}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; }}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openSupport(); } }}
      style={{ position: "fixed", ...place, zIndex: 900, width: SIZE, height: SIZE, borderRadius: 999, border: "none", padding: 0,
        background: C.cobalt, color: "#fff", display: "grid", placeItems: "center", cursor: "pointer", touchAction: "none",
        boxShadow: "0 6px 18px rgba(18,20,28,0.22)" }}>
      <Headset size={24} aria-hidden="true" />
    </button>
  );
}

// Hosts the Support panel and its floating button; openSupport() anywhere in the app opens it.
// `operator` is passed by the app; a page outside the app (the help pages) checks the saved sign-in instead.
export function SupportWidgetBridge({ operator }) {
  const [state, setState] = useState({ open: false, ticket: "", where: "" });
  const signedIn = operator === undefined ? hasSession() : Boolean(operator);

  useEffect(() => {
    const show = (e) => {
      const d = (e && e.detail) || {};
      setState({ open: true, ticket: d.ticket || "", where: [d.plugin, window.location.hash].filter(Boolean).join(" ") });
    };
    window.addEventListener(SUPPORT_OPEN_EVENT, show);
    return () => window.removeEventListener(SUPPORT_OPEN_EVENT, show);
  }, []);

  const close = useCallback(() => setState((s) => ({ ...s, open: false })), []);
  return (
    <>
      {signedIn && !state.open ? <SupportLauncher /> : null}
      <SupportPanel open={state.open} ticket={state.ticket} where={state.where} onClose={close} />
    </>
  );
}
