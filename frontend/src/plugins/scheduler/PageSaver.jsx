import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { C, FONT_BODY } from "../../tokens";
import { guardLeaving, leaveNow, stay } from "../../utils/leaveGuard";

// One Save for a whole page. Each section reports { label, dirty, save, undo }; save throws when it could not save.
export function usePageSaver() {
  const parts = useRef({});
  const [labels, setLabels] = useState([]);
  const put = useCallback((id, part) => {
    if (part) parts.current[id] = part;
    else delete parts.current[id];
    const next = Object.values(parts.current).filter((p) => p.dirty).map((p) => p.label);
    setLabels((now) => (now.join("|") === next.join("|") ? now : next));
  }, []);
  const changed = useCallback(() => Object.values(parts.current).filter((p) => p.dirty), []);
  return { put, labels, changed };
}

export function useSaveSection(saver, id, part) {
  const { put } = saver;
  useEffect(() => { put(id, part); });
  useEffect(() => () => put(id, null), [put, id]);
}

const css = `
.ps-bar{position:sticky;bottom:12px;z-index:20;display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 14px;background:${C.surface};border:1px solid ${C.amber};border-left-width:4px;border-radius:12px;box-shadow:0 12px 32px rgba(15,23,42,.18);font:13px/1.4 ${FONT_BODY};color:${C.ink}}
.ps-bar>span{flex:1 1 220px;min-width:0}
.ps-err{display:block;color:${C.red}}
.ps-back{position:fixed;inset:0;z-index:2000;display:flex;align-items:center;justify-content:center;padding:16px;background:rgba(15,18,28,.45);--ui-accent:${C.teal};--ui-accent-hover:${C.teal}}
.ps-box{width:min(100%,440px);box-sizing:border-box;padding:20px;display:grid;gap:12px;font:13.5px/1.5 ${FONT_BODY};color:${C.slate}}
.ps-box h2{margin:0;font-size:16px;font-weight:600;color:${C.ink}}
.ps-row{display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap}
@media (max-width:820px){.ps-bar{bottom:72px}}
`;

export function SaveBar({ saver, showToast }) {
  const { labels, changed } = saver;
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState([]);
  const [asking, setAsking] = useState(false);
  const saveRef = useRef(null);
  const dirty = labels.length > 0;

  useEffect(() => {
    if (!dirty) { setErrors([]); return undefined; }
    return guardLeaving(() => setAsking(true));
  }, [dirty]);

  const save = async () => {
    setBusy(true);
    const failed = [];
    for (const part of changed()) {
      try { await part.save(); } catch (e) { failed.push(`${part.label}: ${e.message || "could not be saved."}`); }
    }
    setBusy(false);
    setErrors(failed);
    if (!failed.length) showToast("Changes saved.");
    return !failed.length;
  };
  const undo = () => { changed().forEach((p) => p.undo()); setErrors([]); };
  const close = () => { stay(); setAsking(false); };
  const leave = () => { setAsking(false); leaveNow(); undo(); };
  const saveAndLeave = async () => {
    const moves = stay();
    const ok = await save();
    setAsking(false);
    if (ok) leaveNow(moves);
  };

  useEffect(() => {
    if (!asking) return undefined;
    const before = document.activeElement;
    if (saveRef.current) saveRef.current.focus();
    const onKey = (e) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); if (before && before.focus && document.contains(before)) before.focus(); };
  }, [asking]);

  const what = labels.join(", ");
  return (
    <>
      <style>{css}</style>
      {dirty ? (
        <div className="ps-bar" role="status">
          <span>
            <b>You have changes that are not saved.</b> {what}. They are lost if you leave this page.
            {errors.map((t) => <span key={t} className="ps-err">{t}</span>)}
          </span>
          <button type="button" className="ui-btn ui-btn--secondary" disabled={busy} onClick={undo}>Undo changes</button>
          <button type="button" className="ui-btn ui-btn--primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save changes"}</button>
        </div>
      ) : null}
      {asking ? createPortal(
        <div className="ps-back" onClick={busy ? undefined : close}>
          <div className="ui-card ps-box" role="dialog" aria-modal="true" aria-labelledby="ps-h" onClick={(e) => e.stopPropagation()}>
            <h2 id="ps-h">Save your changes before you leave?</h2>
            <div>You changed: {what}. If you leave without saving, these changes are lost.</div>
            <div className="ps-row">
              <button type="button" className="ui-btn ui-btn--ghost" disabled={busy} onClick={close}>Stay here</button>
              <button type="button" className="ui-btn ui-btn--secondary" disabled={busy} onClick={leave}>Leave without saving</button>
              <button type="button" ref={saveRef} className="ui-btn ui-btn--primary" disabled={busy} onClick={saveAndLeave}>{busy ? "Saving…" : "Save and leave"}</button>
            </div>
          </div>
        </div>, document.body) : null}
    </>
  );
}
