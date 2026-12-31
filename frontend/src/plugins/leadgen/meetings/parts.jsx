import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Bot, ChevronLeft, ChevronRight, ListChecks, Mail, Megaphone, PhoneIncoming, Reply, Send, Video, X } from "lucide-react";
import { C } from "../../../tokens";
import { initials } from "./meetingsLogic";

export const APPS = {
  meeting: { name: "Meetings", color: C.cobalt },
  voice: { name: "Voice calls", color: C.calVoice },
  leads: { name: "Leads", color: C.calLeads },
  social: { name: "Social", color: C.teal },
};
export const KIND_ICON = { meeting: Video, callback: PhoneIncoming, scheduled_call: Bot, campaign_emails: Mail, journey_task: ListChecks, emails_sent: Send, replies: Reply, post: Megaphone };
export const toneOf = (level) => (level === 2 ? C.redSolid : C.calWarn);
export const markOf = (level) => (level === 2 ? " is-bad" : level === 1 ? " is-warn" : "");

export function useSize() {
  const [node, setNode] = useState(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    if (!node) return undefined;
    const read = () => setSize((s) => { const width = node.clientWidth; const height = node.clientHeight; return s.width === width && s.height === height ? s : { width, height }; });
    read();
    if (typeof ResizeObserver !== "function") return undefined;
    const watch = new ResizeObserver(read);
    watch.observe(node);
    return () => watch.disconnect();
  }, [node]);
  return [setNode, size];
}

export function Pages({ from, size, total, onPage, noun, count = true }) {
  if (total <= size) return null;
  return (
    <>
      {count ? <span className="ma-mute">{from + 1}–{Math.min(total, from + size)} of {total}</span> : null}
      <button type="button" className="ma-icon" aria-label={`Previous ${noun}`} disabled={from <= 0} onClick={() => onPage(-1)}><ChevronLeft size={16} /></button>
      <button type="button" className="ma-icon" aria-label={`Next ${noun}`} disabled={from + size >= total} onClick={() => onPage(1)}><ChevronRight size={16} /></button>
    </>
  );
}

export function Face({ name, color = C.cobalt, solid = false, size = 36, mark = "" }) {
  return <span aria-hidden="true" className={`ma-av${solid ? " is-solid" : ""}${mark}`} style={{ "--p": color, width: size, height: size, fontSize: Math.round(size / 3) }}>{initials(name)}</span>;
}

export function SidePanel({ label, onClose, children }) {
  const ref = useRef(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement;
    ref.current?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") { close.current(); return; }
      if (e.key !== "Tab" || !ref.current) return;
      const all = [...ref.current.querySelectorAll("button:not(:disabled), a[href], input")];
      if (!all.length) return;
      const edge = e.shiftKey ? all[0] : all[all.length - 1];
      if (document.activeElement === edge || (e.shiftKey && document.activeElement === ref.current)) { e.preventDefault(); (e.shiftKey ? all[all.length - 1] : all[0]).focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); if (before?.focus && document.contains(before)) before.focus(); };
  }, []);
  return createPortal(
    <>
      <div className="ma-back" aria-hidden="true" onClick={onClose} />
      <aside ref={ref} tabIndex={-1} className="ma-panel" role="dialog" aria-modal="true" aria-label={label}>{children}</aside>
    </>, document.body);
}

export function CloseButton({ onClose, style }) {
  return <button type="button" className="ma-icon" aria-label="Close" title="Close" style={style} onClick={onClose}><X size={16} /></button>;
}
