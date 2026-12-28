import React, { useEffect, useState } from "react";
import { api } from "../../api/apiClient";
import { C, FONT_DISPLAY } from "../../tokens";
import { priBtn, secBtn } from "./ScheduleWindow";

// After signing in to LinkedIn: tick which of the person's company pages to connect, and which one posts by default.
export function LinkedinPagePicker({ choice, onClose, onDone }) {
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState([]);
  const [main, setMain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api.getLinkedinPageChoice(choice).then((d) => {
      if (!live) return;
      setData(d);
      setPicked(d.pages.length === 1 ? [d.pages[0].id] : d.pages.filter((p) => p.connected).map((p) => p.id));
    }).catch((e) => { if (live) setError(e.message || "Could not load your pages."); });
    return () => { live = false; };
  }, [choice]);

  const current = data && data.currentDefault;
  const ticked = data ? data.pages.filter((p) => picked.includes(p.id)) : [];
  const keepable = current && !ticked.some((p) => p.id === current.accountId);
  const toggle = (id) => {
    setPicked((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
    if (main === id) setMain("");
  };
  const save = async () => {
    setBusy(true);
    setError("");
    try {
      onDone(await api.connectLinkedinPages(choice, { pages: picked, defaultPage: main === "keep" ? "" : main }));
    } catch (e) {
      setError(e.message || "Could not connect the pages.");
      setBusy(false);
    }
  };
  const row = { display: "flex", alignItems: "center", gap: 9, padding: "8px 10px", fontSize: 13, color: C.ink, cursor: "pointer" };
  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(18,20,28,0.45)", display: "grid", placeItems: "center", zIndex: 1000, padding: 16 }}>
      <div role="dialog" aria-modal="true" aria-label="Choose your LinkedIn pages" style={{ background: C.surface, borderRadius: 14, padding: 20, width: "100%", maxWidth: 440, maxHeight: "85vh", overflowY: "auto" }}>
        <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 17, color: C.ink }}>Choose your LinkedIn pages</div>
        <div style={{ fontSize: 12.5, color: C.slate, margin: "4px 0 12px" }}>Tick the pages you want to post to from here.</div>
        {data ? (
          <>
            <div style={{ border: `1px solid ${C.border}`, borderRadius: 10 }}>
              {data.pages.map((p) => (
                <label key={p.id} style={row}>
                  <input type="checkbox" style={{ accentColor: C.teal }} checked={picked.includes(p.id)} onChange={() => toggle(p.id)} />
                  <span style={{ flex: 1, minWidth: 0 }}>{p.name}</span>
                  {p.connected ? <span style={{ fontSize: 11, color: C.teal }}>Connected</span> : null}
                </label>
              ))}
            </div>
            {ticked.length ? (
              <label style={{ display: "grid", gap: 5, fontSize: 12.5, fontWeight: 600, color: C.ink, marginTop: 14 }}>
                Posts go out from
                <select aria-label="Posts go out from" value={main} onChange={(e) => setMain(e.target.value)}
                  style={{ height: 36, border: `1px solid ${C.border}`, borderRadius: 8, padding: "0 8px", fontSize: 13, color: C.ink, background: C.surface }}>
                  <option value="" disabled>Pick one</option>
                  {ticked.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  {keepable ? <option value="keep">{current.name} (as now)</option> : null}
                </select>
                <span style={{ fontWeight: 400, color: C.slate }}>You can pick another page on any post.</span>
              </label>
            ) : null}
          </>
        ) : error ? null : <div style={{ fontSize: 13, color: C.slate }}>Loading your pages…</div>}
        {error ? <div role="alert" style={{ fontSize: 12.5, color: C.red, marginTop: 10 }}>{error}</div> : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 16 }}>
          <button type="button" style={secBtn} disabled={busy} onClick={onClose}>Cancel</button>
          <button type="button" style={{ ...priBtn, background: C.teal, opacity: busy || !ticked.length || !main ? 0.5 : 1 }} disabled={busy || !ticked.length || !main} onClick={save}>{busy ? "Connecting…" : "Connect"}</button>
        </div>
      </div>
    </div>
  );
}
