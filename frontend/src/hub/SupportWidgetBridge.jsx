import React, { useCallback, useEffect, useRef, useState } from "react";
import { Headset, Move, X } from "lucide-react";
import { hasSession } from "../api/authStore";
import { SUPPORT_OPEN_EVENT, openSupport, setLauncherHidden, useLauncherHidden } from "./openSupport";
import { SupportPanel, warmSupport } from "./SupportPanel";
import { C, FONT_BODY } from "../tokens";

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

export function pageIsLoading(doc = document) {
  if (doc.readyState !== "complete") return true;
  return Array.from(doc.querySelectorAll(".ld-block:not(.ld-block--compact)")).some((el) => el.offsetParent !== null || el.getClientRects().length > 0);
}

// The button arrives with the page: hidden while the page is still loading (a refresh, a plugin opening), shown once it has settled.
export function usePageReady(settleMs = 350) {
  const [ready, setReady] = useState(() => !pageIsLoading());
  useEffect(() => {
    let frame = 0;
    let timer = 0;
    const check = () => {
      frame = 0;
      if (pageIsLoading()) {
        window.clearTimeout(timer);
        timer = 0;
        setReady(false);
      } else if (!timer) {
        timer = window.setTimeout(() => { timer = 0; setReady(!pageIsLoading()); }, settleMs);
      }
    };
    const soon = () => { if (!frame) frame = window.requestAnimationFrame(check); };
    const watch = new MutationObserver(soon);
    watch.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "class"] });
    window.addEventListener("load", soon);
    check();
    return () => {
      watch.disconnect();
      window.removeEventListener("load", soon);
      window.cancelAnimationFrame(frame);
      window.clearTimeout(timer);
    };
  }, [settleMs]);
  return ready;
}

const TIP_KEY = "aivhub_support_tip_seen";
const seenTip = () => { try { return localStorage.getItem(TIP_KEY) === "1"; } catch (_) { return true; } };
const markTip = () => { try { localStorage.setItem(TIP_KEY, "1"); } catch (_) { /* not kept */ } };

// Which side of the button a note opens on, so it stays on screen wherever the button was dragged.
export function bubbleSide(left, top, w) {
  return { x: left + SIZE / 2 > w / 2 ? "left" : "right", y: top < 160 ? "top" : "bottom" };
}

function Bubble({ side, children, role = "tooltip", id }) {
  const style = {
    position: "absolute", width: 250, zIndex: 1, padding: "10px 12px", borderRadius: 12, background: "#fff", color: C.textInk, border: `1px solid ${C.border}`,
    fontFamily: FONT_BODY, fontSize: 12.5, lineHeight: 1.45, boxShadow: "0 10px 30px rgba(18,20,28,0.16)", pointerEvents: role === "tooltip" ? "none" : "auto",
    [side.x === "left" ? "right" : "left"]: SIZE + 10, [side.y === "top" ? "top" : "bottom"]: 0, cursor: "default", textAlign: "left",
  };
  return <div id={id} role={role} style={style}>{children}</div>;
}

const bubbleBtn = { all: "unset", cursor: "pointer", fontFamily: FONT_BODY, fontWeight: 600, fontSize: 12, padding: "4px 9px", borderRadius: 7 };

// Press and move to drag it out of the way; a plain click opens Support; the x hides it (Support stays in the profile menu).
function SupportLauncher({ onHide }) {
  const [pos, setPos] = useState(savedPos);
  const [hover, setHover] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [tip, setTip] = useState(() => !seenTip());
  const drag = useRef(null);
  const boxRef = useRef(null);
  const [side, setSide] = useState({ x: "left", y: "bottom" });

  useEffect(() => {
    const fit = () => setPos((p) => (p ? clampPos(p.x, p.y, window.innerWidth, window.innerHeight) : p));
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);
  useEffect(() => {
    const r = boxRef.current && boxRef.current.getBoundingClientRect();
    if (r) setSide(bubbleSide(r.left, r.top, window.innerWidth));
  }, [pos, hover, tip]);

  const closeTip = () => { markTip(); setTip(false); };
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
    if (!d.moved) { setDragging(true); if (tip) closeTip(); }
    d.moved = true;
    setPos(clampPos(d.x + dx, d.y + dy, window.innerWidth, window.innerHeight));
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    setDragging(false);
    if (!d) return;
    if (!d.moved) { if (tip) closeTip(); openSupport(); return; }
    setPos((p) => { try { localStorage.setItem(POS_KEY, JSON.stringify(p)); } catch (_) { /* not saved */ } return p; });
  };

  const place = pos ? { left: pos.x, top: pos.y } : { right: "calc(var(--as-w, 0px) + 24px)", bottom: "var(--sup-bottom, 24px)" };
  const showHint = hover && !dragging && !tip;
  return (
    <div ref={boxRef} className={pos ? undefined : "sup-free"} style={{ position: "fixed", ...place, zIndex: 900, width: SIZE, height: SIZE, animation: "sup-in .25s ease-out" }}
      onPointerEnter={() => { setHover(true); warmSupport(); }} onPointerLeave={() => setHover(false)}>
      <style>{"@media (max-width:820px){.sup-free{--sup-bottom:84px}html[data-chat-full] .sup-free{display:none}}@keyframes sup-in{from{opacity:0;transform:scale(.85)}to{opacity:1;transform:none}}@media (prefers-reduced-motion:reduce){@keyframes sup-in{from{opacity:1}}}.sup-x:focus-visible,.sup-btn:focus-visible{outline:2px solid #fff;box-shadow:0 0 0 4px " + C.cobalt + "}"}</style>
      <button type="button" className="sup-btn" aria-label="Support" aria-describedby={showHint ? "sup-hint" : undefined}
        onFocus={() => { setHover(true); warmSupport(); }} onBlur={() => setHover(false)}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; setDragging(false); }}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openSupport(); } }}
        style={{ width: SIZE, height: SIZE, borderRadius: 999, border: "none", padding: 0, background: C.cobalt, color: "#fff", display: "grid", placeItems: "center",
          cursor: dragging ? "grabbing" : "grab", touchAction: "none", boxShadow: dragging ? "0 12px 28px rgba(18,20,28,0.32)" : "0 6px 18px rgba(18,20,28,0.22)",
          transform: dragging ? "scale(1.06)" : "none", transition: "transform .12s, box-shadow .12s" }}>
        <Headset size={24} aria-hidden="true" />
      </button>
      {(hover || tip) && !dragging ? (
        <button type="button" className="sup-x" aria-label="Hide the Support button (Support stays in your profile menu)" title="Hide this button"
          onClick={(e) => { e.stopPropagation(); markTip(); onHide(); }}
          style={{ position: "absolute", top: -6, [side.x === "left" ? "left" : "right"]: -6, width: 22, height: 22, borderRadius: 999, border: `1px solid ${C.border}`,
            background: "#fff", color: C.slate, boxShadow: "0 2px 6px rgba(18,20,28,0.18)", display: "grid", placeItems: "center", cursor: "pointer", padding: 0 }}>
          <X size={12} aria-hidden="true" />
        </button>
      ) : null}
      {showHint ? (
        <Bubble side={side} id="sup-hint">
          <b>Support</b> · click to report an issue or ask a question.
          <div style={{ marginTop: 6, color: C.slate, display: "flex", alignItems: "center", gap: 6 }}><Move size={13} aria-hidden="true" /> Drag to move it anywhere on the screen.</div>
          <div style={{ marginTop: 4, color: C.slate }}>Use the × to hide it. Support is always in your profile menu at the top right.</div>
        </Bubble>
      ) : null}
      {tip && !dragging ? (
        <Bubble side={side} role="dialog">
          <b>Need help? Click here for Support.</b>
          <div style={{ marginTop: 6, color: C.slate }}>You can drag this button anywhere. Or hide it: Support is always under your profile picture at the top right → Support.</div>
          <div style={{ marginTop: 8, display: "flex", gap: 6, justifyContent: "flex-end" }}>
            <button type="button" style={{ ...bubbleBtn, color: C.slate }} onClick={() => { markTip(); onHide(); }}>Hide button</button>
            <button type="button" style={{ ...bubbleBtn, background: C.cobalt, color: "#fff" }} onClick={closeTip}>Got it</button>
          </div>
        </Bubble>
      ) : null}
    </div>
  );
}

// Shown once the button is hidden: where Support lives now, with a way back.
function HiddenNote({ onUndo, onClose }) {
  useEffect(() => {
    const t = window.setTimeout(onClose, 9000);
    return () => window.clearTimeout(t);
  }, [onClose]);
  return (
    <div role="status" style={{ position: "fixed", right: 24, bottom: 24, zIndex: 900, width: 300, padding: "12px 14px", borderRadius: 12, background: "#fff", color: C.textInk, border: `1px solid ${C.border}`,
      fontFamily: FONT_BODY, fontSize: 12.5, lineHeight: 1.45, boxShadow: "0 10px 30px rgba(18,20,28,0.16)", animation: "sup-in .2s ease-out" }}>
      <style>{"@keyframes sup-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}"}</style>
      <b>Support button hidden.</b>
      <div style={{ marginTop: 4, color: C.slate }}>Open Support any time from your profile picture at the top right → Support. You can bring the button back there too.</div>
      <div style={{ marginTop: 8, display: "flex", gap: 6, justifyContent: "flex-end" }}>
        <button type="button" style={{ ...bubbleBtn, color: C.slate }} onClick={onClose}>OK</button>
        <button type="button" style={{ ...bubbleBtn, background: C.cobalt, color: "#fff" }} onClick={onUndo}>Undo</button>
      </div>
    </div>
  );
}

// Hosts the Support panel and its floating button; openSupport() anywhere in the app opens it.
// `operator` is passed by the app; a page outside the app (the help pages) checks the saved sign-in instead.
export function SupportWidgetBridge({ operator }) {
  const [state, setState] = useState({ open: false, ticket: "", where: "" });
  const signedIn = operator === undefined ? hasSession() : Boolean(operator);
  const pageReady = usePageReady();
  const hidden = useLauncherHidden();
  const [note, setNote] = useState(false);
  const closeNote = useCallback(() => setNote(false), []);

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
      {signedIn && pageReady && !state.open && !hidden ? <SupportLauncher onHide={() => { setLauncherHidden(true); setNote(true); }} /> : null}
      {note && hidden && !state.open ? <HiddenNote onClose={closeNote} onUndo={() => { setLauncherHidden(false); setNote(false); }} /> : null}
      <SupportPanel open={state.open} ticket={state.ticket} where={state.where} onClose={close} />
    </>
  );
}
