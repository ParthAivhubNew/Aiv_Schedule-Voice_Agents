import React, { useEffect, useRef, useState } from "react";
import { Move } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { OPACITY_RANGE, SIZE_RANGE, logoBox, movePlace } from "./logoPlace";

const pct = (v) => `${v * 100}%`;

export function LogoMover({ postId, network, custom, onSavePost, onSaveNetwork, onReset, onClose }) {
  const [shape, setShape] = useState(null);
  const [place, setPlace] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const boxRef = useRef(null);
  const last = useRef(null);

  useEffect(() => {
    let alive = true;
    api.postBrandLayout(postId)
      .then((r) => { if (alive) { setShape(r); setPlace(r.place); } })
      .catch((e) => { if (alive) setError(e.message || "The picture could not be opened."); });
    return () => { alive = false; };
  }, [postId]);

  const run = async (job) => {
    setBusy(true);
    setError("");
    try {
      if ((await job()) !== false) { onClose(); return; }
    } catch (e) {
      setError(e.message || "Could not save the logo.");
    }
    setBusy(false);
  };
  const drag = (e) => {
    if (!last.current) return;
    const r = boxRef.current.getBoundingClientRect();
    const dx = (e.clientX - last.current.x) / r.width;
    const dy = (e.clientY - last.current.y) / r.height;
    setPlace(movePlace(last.current.place, shape, dx, dy));
  };
  const nudge = (e) => {
    const step = { ArrowLeft: [-0.01, 0], ArrowRight: [0.01, 0], ArrowUp: [0, -0.01], ArrowDown: [0, 0.01] }[e.key];
    if (!step) return;
    e.preventDefault();
    e.stopPropagation();
    setPlace((p) => movePlace(p, shape, step[0], step[1]));
  };
  const box = place && shape ? logoBox(place, shape) : null;
  const slider = (label, key, [min, max]) => (
    <label className="lm-slide">
      <span>{label}</span>
      <input type="range" min={min} max={max} value={Math.round(place[key])} onChange={(e) => setPlace((p) => ({ ...p, [key]: Number(e.target.value) }))} />
      <b>{Math.round(place[key])}%</b>
    </label>
  );

  return (
    <div className="lm" role="group" aria-label="Move your logo">
      <style>{CSS}</style>
      {error ? <div role="alert" style={{ color: C.red, fontSize: 12.5, fontWeight: 600 }}>{error}</div> : null}
      {box ? (
        <>
          <div style={{ fontSize: 12, color: C.slate, display: "flex", alignItems: "center", gap: 6 }}><Move size={13} aria-hidden="true" /> Drag your logo where you want it.</div>
          <div ref={boxRef} className="lm-pic" style={{ aspectRatio: `${shape.width} / ${shape.height}` }}>
            <img src={shape.base} alt="" draggable={false} />
            <div className="lm-logo" tabIndex={0} role="button" aria-label="Your logo. Drag it, or use the arrow keys."
              style={{ left: pct(box.left), top: pct(box.top), width: pct(box.w), padding: pct(box.pad), background: place.backed ? shape.surface : "transparent" }}
              onPointerDown={(e) => { e.preventDefault(); e.currentTarget.focus(); e.currentTarget.setPointerCapture(e.pointerId); last.current = { x: e.clientX, y: e.clientY, place }; }}
              onPointerMove={drag}
              onPointerUp={() => { last.current = null; }}
              onPointerCancel={() => { last.current = null; }}
              onKeyDown={nudge}>
              <img src={shape.logo} alt="" draggable={false} style={{ opacity: place.opacity / 100 }} />
            </div>
          </div>
          {slider("Size", "size", SIZE_RANGE)}
          {slider("Opacity", "opacity", OPACITY_RANGE)}
          <label className="lm-slide" style={{ cursor: "pointer" }}>
            <input type="checkbox" checked={place.backed} onChange={(e) => setPlace((p) => ({ ...p, backed: e.target.checked }))} style={{ flex: "none" }} />
            <span style={{ width: "auto" }}>Plain backing behind the logo</span>
          </label>
          <div className="lm-row">
            <button type="button" className="sd-btn sd-btn--primary" disabled={busy} onClick={() => run(() => onSavePost(place))}>{busy ? "Saving…" : "Save for this post"}</button>
            <button type="button" className="sd-btn" disabled={busy} onClick={() => run(() => onSaveNetwork(place))}>Save for all {network} posts</button>
            {custom ? <button type="button" className="sd-btn" disabled={busy} onClick={() => run(onReset)}>{custom === "post" ? "Undo for this post" : `Undo for all ${network} posts`}</button> : null}
            <button type="button" className="sd-btn" disabled={busy} onClick={onClose}>Cancel</button>
          </div>
          <div style={{ fontSize: 11.5, color: C.slate, lineHeight: 1.45 }}>
            "All {network} posts" covers every {network} post that has not gone out yet and every new one. A post with its own saved spot keeps it.
          </div>
        </>
      ) : error ? <button type="button" className="sd-btn" style={{ alignSelf: "flex-start" }} onClick={onClose}>Close</button>
        : <div role="status" style={{ fontSize: 12.5, color: C.slate }}>Opening your picture…</div>}
    </div>
  );
}

const CSS = `
.lm{max-width:500px;width:100%;align-self:center;box-sizing:border-box;display:flex;flex-direction:column;gap:10px;padding:12px;border:1px solid ${C.teal};border-radius:12px;background:${C.surface};font-family:${FONT_BODY}}
.lm-pic{position:relative;overflow:hidden;border-radius:8px;background:${C.ink};user-select:none}
.lm-pic>img{width:100%;height:100%;display:block}
.lm-logo{position:absolute;box-sizing:border-box;cursor:grab;touch-action:none;border-radius:6px;outline:1.5px dashed ${C.teal};outline-offset:2px}
.lm-logo:active{cursor:grabbing}
.lm-logo:focus-visible{outline:2px solid ${C.teal}}
.lm-logo img{width:100%;display:block;pointer-events:none}
.lm-slide{display:flex;align-items:center;gap:10px;font-size:12.5px;color:${C.ink}}
.lm-slide span{width:54px;flex:none}
.lm-slide input[type=range]{flex:1;min-width:0;accent-color:${C.teal}}
.lm-slide b{width:40px;text-align:right;font-weight:600}
.lm-row{display:flex;gap:8px;flex-wrap:wrap}
`;
