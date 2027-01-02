import React, { useEffect, useRef, useState } from "react";
import { Check, ImagePlus, Upload, X } from "lucide-react";
import { api } from "../../api/apiClient";
import { Spinner } from "../../app/Loader";
import { C } from "../../tokens";

export const MAX_CHAT_PICTURES = 10;

export const chatPicturesCss = `
.cp-wrap{position:relative;flex:none;display:flex}
.as-box:has(.cp-wrap){padding-left:8px}
.cp-pop{position:absolute;bottom:38px;left:-8px;z-index:30;width:300px;max-width:calc(100vw - 32px);background:${C.surface};border:1px solid var(--ui-line,#E3E6EF);border-radius:12px;box-shadow:0 12px 32px rgba(20,24,40,.14);padding:12px}
.cp-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;max-height:210px;overflow-y:auto;margin-top:8px}
.cp-tile{all:unset;cursor:pointer;position:relative;aspect-ratio:1;border-radius:8px;overflow:hidden;border:2px solid transparent;background:var(--ui-line,#E3E6EF)}
.cp-tile img{width:100%;height:100%;object-fit:cover;display:block}
.cp-tile[aria-pressed="true"]{border-color:var(--ui-accent,#3457D5)}
.cp-tick{position:absolute;top:3px;right:3px;width:16px;height:16px;border-radius:50%;background:var(--ui-accent,#3457D5);color:#fff;display:inline-flex;align-items:center;justify-content:center}
.cp-strip{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}
.cp-thumb{position:relative;width:44px;height:44px;border-radius:8px;overflow:hidden;border:1px solid var(--ui-line,#E3E6EF)}
.cp-thumb img{width:100%;height:100%;object-fit:cover;display:block}
.cp-x{all:unset;cursor:pointer;position:absolute;top:2px;right:2px;width:16px;height:16px;border-radius:50%;background:${C.surface};color:${C.ink};display:inline-flex;align-items:center;justify-content:center;box-shadow:0 1px 3px rgba(0,0,0,.2)}
.cp-btn{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:6px;font:600 12.5px/1 Inter,sans-serif;color:var(--ui-ink,#111827);border:1px solid var(--ui-line,#E3E6EF);border-radius:8px;padding:7px 10px}
.cp-btn:hover{background:var(--ui-accent-soft,#EEF2FE)}
`;

const picOf = (m) => ({ id: m.id, url: m.url, name: m.name || "" });

export function PictureStrip({ pics, onRemove }) {
  if (!pics.length) return null;
  return (
    <div className="cp-strip" aria-label="Pictures for this message">
      {pics.map((p) => (
        <div key={p.id} className="cp-thumb" title={p.name}>
          <img src={p.url} alt={p.name || "Attached picture"} />
          <button type="button" className="cp-x" aria-label={`Remove ${p.name || "picture"}`} onClick={() => onRemove(p.id)}><X size={11} /></button>
        </div>
      ))}
    </div>
  );
}

export function PicturesButton({ pics, setPics, disabled }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fileRef = useRef(null);
  const wrapRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    setError("");
    api.getMediaLibrary({ kind: "image" }).then((r) => setItems(r?.items || [])).catch((e) => { setItems([]); setError(e.message || "Could not open the library."); });
    const away = (e) => { if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  const chosen = new Set(pics.map((p) => p.id));
  const toggle = (m) => {
    if (chosen.has(m.id)) { setPics(pics.filter((p) => p.id !== m.id)); return; }
    if (pics.length >= MAX_CHAT_PICTURES) { setError(`Up to ${MAX_CHAT_PICTURES} pictures per message.`); return; }
    setPics([...pics, picOf(m)]);
  };

  const upload = async (files) => {
    const list = Array.from(files || []).slice(0, Math.max(0, MAX_CHAT_PICTURES - pics.length));
    if (!list.length) return;
    setBusy(true);
    setError("");
    try {
      const r = await api.uploadMedia(list);
      const added = (r?.items || []).filter((m) => m.kind === "image");
      setItems((cur) => [...added, ...(cur || [])]);
      setPics([...pics, ...added.map(picOf)].slice(0, MAX_CHAT_PICTURES));
      if (r?.errors?.length) setError(`${r.errors[0].name}: ${r.errors[0].error}`);
    } catch (e) {
      setError(e.message || "The upload did not work.");
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  return (
    <div className="cp-wrap" ref={wrapRef}>
      <button type="button" className="as-mic" aria-label="Add your own pictures" title={open ? "" : "Add your own pictures"} aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)}>
        <ImagePlus size={15} />
      </button>
      {open ? (
        <div className="cp-pop" role="dialog" aria-label="Add your own pictures">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <strong style={{ fontSize: 13, color: C.ink }}>Your pictures</strong>
            <button type="button" className="cp-btn" disabled={busy} onClick={() => fileRef.current?.click()}>
              {busy ? <Spinner size={12} /> : <Upload size={13} aria-hidden="true" />} Upload
            </button>
            <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={(e) => upload(e.target.files)} />
          </div>
          <div style={{ fontSize: 11.5, color: C.slate, marginTop: 4 }}>Pick from your library or upload. Say if each one is the whole picture or goes inside a designed one.</div>
          {items === null ? <div style={{ padding: 16, textAlign: "center" }}><Spinner size={14} /></div>
            : items.length ? (
              <div className="cp-grid">
                {items.map((m) => (
                  <button key={m.id} type="button" className="cp-tile" aria-pressed={chosen.has(m.id)} title={m.name} onClick={() => toggle(m)}>
                    <img src={m.url} alt={m.name || "Library picture"} loading="lazy" />
                    {chosen.has(m.id) ? <span className="cp-tick"><Check size={11} /></span> : null}
                  </button>
                ))}
              </div>
            ) : <div style={{ fontSize: 12, color: C.slate, padding: "12px 0" }}>Your library has no pictures yet. Upload some.</div>}
          {error ? <div role="alert" style={{ fontSize: 12, color: C.red, marginTop: 8 }}>{error}</div> : null}
          <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 10 }}>
            <button type="button" className="cp-btn" onClick={() => setOpen(false)}>Done{pics.length ? ` (${pics.length})` : ""}</button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
