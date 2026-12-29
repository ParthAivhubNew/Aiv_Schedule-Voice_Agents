import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { C, FONT_BODY } from "../../tokens";
import { guardLeaving, leaveNow, stay } from "../../utils/leaveGuard";

// One Save for a whole page. Each section reports { label, dirty, save, undo, changes: [{ name, from, to, undo }] }; save throws when it could not save.
export function usePageSaver() {
  const parts = useRef({});
  const [shown, setShown] = useState({ labels: [], changes: [] });
  const changed = useCallback(() => Object.values(parts.current).filter((p) => p.dirty), []);
  const put = useCallback((id, part) => {
    if (part) parts.current[id] = part;
    else delete parts.current[id];
    const dirty = changed();
    const next = { labels: dirty.map((p) => p.label), changes: dirty.flatMap((p) => p.changes || []) };
    setShown((now) => (JSON.stringify(now) === JSON.stringify(next) ? now : next));
  }, [changed]);
  return { put, labels: shown.labels, changes: shown.changes, changed };
}

// A saved value in a few plain words, for the list of what changed.
export function sayValue(v) {
  if (typeof v === "boolean") return v ? "on" : "off";
  if (Array.isArray(v)) return `${v.length} ${v.length === 1 ? "item" : "items"}`;
  const t = String(v ?? "").trim();
  return !t ? "empty" : t.length > 40 ? `${t.slice(0, 39)}…` : t;
}

// Old and new side by side. Long texts that start the same are shown from just before the first difference, so the two never read alike.
export function sayChange(from, to) {
  const a = sayValue(from), b = sayValue(to);
  if (a !== b || typeof from !== "string" || typeof to !== "string") return { from: a, to: b };
  let i = 0;
  while (i < from.length && from[i] === to[i]) i += 1;
  const at = Math.max(i - 12, 0);
  const show = (t) => `${at ? "…" : ""}${sayValue(t.slice(at))}`;
  const c = show(from), d = show(to);
  return { from: c, to: c === d ? "spaces changed" : d };
}

export function useSaveSection(saver, id, part) {
  const { put } = saver;
  useEffect(() => { put(id, part); });
  useEffect(() => () => put(id, null), [put, id]);
}

const css = `
.ps-bar{position:sticky;bottom:12px;z-index:20;display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 14px;background:${C.surface};border:1px solid ${C.amber};border-left-width:4px;border-radius:12px;box-shadow:0 12px 32px rgba(15,23,42,.18);font:13px/1.4 ${FONT_BODY};color:${C.ink}}
.ps-bar{max-height:60vh;overflow:auto}.ps-bar>span{flex:1 1 220px;min-width:0}.ps-bar.bad{border-color:${C.red}}.ps-bar.good{border-color:${C.teal};background:${C.tealSoft}}
.ps-err{display:block;color:${C.red};font-weight:600}
.ps-list{flex:1 1 100%;list-style:none;margin:0;padding:4px 0 0;border-top:1px solid ${C.border}}.ps-list li{display:flex;gap:10px;align-items:center;padding:5px 0}.ps-list li+li{border-top:1px solid ${C.border}}.ps-list li>span{flex:1;min-width:0;overflow-wrap:anywhere;color:${C.slate}}.ps-list b{color:${C.ink}}
.ps-list i{display:inline-block;width:12px;height:12px;border-radius:3px;vertical-align:-2px;margin-right:4px;border:1px solid ${C.border}}.ps-list img{height:22px;max-width:70px;object-fit:contain;vertical-align:middle}
.ps-back{position:fixed;inset:0;z-index:2000;display:flex;align-items:center;justify-content:center;padding:16px;background:rgba(15,18,28,.45);--ui-accent:${C.teal};--ui-accent-hover:${C.teal}}
.ps-box{width:min(100%,440px);box-sizing:border-box;padding:20px;display:grid;gap:12px;font:13.5px/1.5 ${FONT_BODY};color:${C.slate}}
.ps-box h2{margin:0;font-size:16px;font-weight:600;color:${C.ink}}
.ps-row{display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap}
@media (max-width:820px){.ps-bar{bottom:72px}}
`;

const Side = ({ value, colour, picture }) => (picture ? <img src={picture} alt={value} /> : <>{colour ? <i style={{ background: colour }} aria-hidden="true" /> : null}{value}</>);

export function SaveBar({ saver, showToast, savedText = "" }) {
  const { labels, changes, changed } = saver;
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState([]);
  const [asking, setAsking] = useState(false);
  const [seeAll, setSeeAll] = useState(false);
  const [done, setDone] = useState(false);
  const saveRef = useRef(null);
  const seeRef = useRef(null);
  const dirty = labels.length > 0;

  useEffect(() => {
    if (!dirty) { setErrors([]); setSeeAll(false); return undefined; }
    setDone(false);
    return guardLeaving(() => setAsking(true));
  }, [dirty]);

  useEffect(() => {
    if (!done) return undefined;
    const t = window.setTimeout(() => setDone(false), 3500);
    return () => window.clearTimeout(t);
  }, [done]);

  const save = async () => {
    setBusy(true);
    const failed = [];
    const parts = changed();
    for (const part of parts) {
      try { await part.save(); } catch (e) {
        const why = String(e.message || "Something went wrong").replace(/[.\s]*$/, ".");
        failed.push(parts.length > 1 ? `${part.label}: ${why}` : why[0].toUpperCase() + why.slice(1));
      }
    }
    setBusy(false);
    setErrors(failed);
    setDone(!failed.length);
    return !failed.length;
  };
  const undo = () => { changed().forEach((p) => p.undo()); setErrors([]); };
  const undoOne = (c) => { c.undo(); if (seeRef.current) seeRef.current.focus(); };
  const close = () => { stay(); setAsking(false); };
  const leave = () => { setAsking(false); leaveNow(); undo(); };
  const saveAndLeave = async () => {
    const moves = stay();
    const ok = await save();
    setAsking(false);
    if (ok) { showToast("Changes saved."); leaveNow(moves); }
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
        <div className={`ps-bar${errors.length ? " bad" : ""}`}>
          <span role="status">
            <b>{changes.length} {changes.length === 1 ? "change" : "changes"} not saved.</b> {what}
            {errors.length ? <span className="ps-err">Could not save. {errors.join(" ")} Your changes are still here.</span> : null}
          </span>
          <button type="button" ref={seeRef} className="ui-btn ui-btn--ghost" aria-expanded={seeAll} onClick={() => setSeeAll(!seeAll)}>{seeAll ? "Hide" : "See what changed"}</button>
          <button type="button" className="ui-btn ui-btn--secondary" disabled={busy} onClick={undo}>Undo all</button>
          <button type="button" className="ui-btn ui-btn--primary" disabled={busy} onClick={save}>{busy ? "Saving…" : errors.length ? "Try again" : "Save changes"}</button>
          {seeAll ? (
            <ul className="ps-list" aria-label="What changed">
              {changes.map((c) => (
                <li key={c.name}>
                  <span><b>{c.name}</b> {c.from ? <><Side value={c.from} colour={c.fromColour} picture={c.fromPicture} /> → </> : null}<Side value={c.to} colour={c.toColour} picture={c.toPicture} /></span>
                  <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} aria-label={`Undo ${c.name}`} onClick={() => undoOne(c)}>Undo</button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : done ? (
        <div className="ps-bar good" role="status"><span><b>✓ Everything is saved.</b> {savedText}</span></div>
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
