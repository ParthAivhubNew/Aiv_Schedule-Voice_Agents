import React, { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { MarkerClusterGroup } from "leaflet.markercluster";
import "leaflet.markercluster/dist/MarkerCluster.Default.css";
import { Eraser, Eye, MapPin, Minus, Pencil, Phone, Globe, Plus, X } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { shapeFromPath } from "./drawShape";
import { NO_MAP_FILTER, directionsUrl, legendFor, mapFilterOn, mapFiltered, pinHtml, pinKind } from "./mapPins";
import { regNumberLabel } from "./regNumber";

const text = { fontFamily: FONT_BODY };
const BRAND = "#111111"; // pins and the drawn line are black so they stand out on the map
const UK_CENTRE = [54.0, -2.5];
// The UK and the land around it (Ireland, the Channel Islands, the nearby coast of France, Belgium and
// the Netherlands): the map can be moved around this, but our company data is the UK's.
const REGION = [[47.0, -14.0], [62.0, 6.5]];
// Free OpenStreetMap tiles by default; a paid tile service can be swapped in without a code change.
const TILE_URL = import.meta.env.VITE_MAP_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION = import.meta.env.VITE_MAP_TILE_ATTRIBUTION || "&copy; OpenStreetMap contributors";
const PENCIL_CURSOR = `url("data:image/svg+xml;utf8,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#111111" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/></svg>')}") 2 22, crosshair`;

const MILES = [0.25, 0.5, 1, 2, 3, 5, 10, 15, 25];
const KM_PER_MILE = 1.609344;

// A ring of corners around a centre: the same kind of area the pencil draws, so the search treats them alike.
export function circleArea(lat, lng, miles, corners = 36) {
  const km = miles * KM_PER_MILE;
  const dLat = km / 111.32;
  const dLng = km / (111.32 * Math.max(0.2, Math.cos((lat * Math.PI) / 180)));
  return Array.from({ length: corners }, (_, i) => {
    const a = (2 * Math.PI * i) / corners;
    return [lat + dLat * Math.sin(a), lng + dLng * Math.cos(a)];
  });
}

// Map of the companies in the results, with a pencil to draw an area. Plain Leaflet (no wrapper library).
// `points` is {companyId: [lat, lng]}; `area` is the drawn polygon [[lat, lng], ...] or null.
// Each pin shows the kind of business (see mapPins.js); clicking one opens a card with the company's details
// and what can be done with it. `statusOf(c)` says whether it is saved or a favourite, and `actions` are
// {onSave, onFavourite, onAddToList, onRemove}; `hint` is what the user searched for. `more` ({total, running, done, noPostcode, capped, onAll, onStop}) is
// set when the search has more matches than the companies given: the box then says so and offers to map them all.
// Drawing: press and drag to draw around the area, let go to finish (the end joins back to the start),
// Esc cancels. Works with a mouse, a finger or a stylus.
export function LeadsMap({ onClose, companies, points, area, busy, onArea, onClear, height = 460, statusOf, actions, hint = "", filter, onFilter, more = null }) {
  const el = useRef(null);
  const map = useRef(null);
  const markers = useRef(null);
  const shape = useRef(null);
  const draft = useRef({ pts: [], line: null });
  const [drawing, setDrawing] = useState(false);
  // Search around one postcode: the postcode is the middle, the radius grows or shrinks the ring around it.
  const [pc, setPc] = useState("");
  const [radius, setRadius] = useState(1);
  const [centre, setCentre] = useState(null); // {lat, lng, postcode}
  const [pcBusy, setPcBusy] = useState(false);
  const [pcError, setPcError] = useState("");
  const dots = useRef([]);
  const cbs = useRef({ onArea });
  cbs.current = { onArea, statusOf, actions, hint };
  // What the user has narrowed the map to: kinds switched off in the legend, and "has a phone / website".
  // Find Leads holds it (`filter`, `onFilter`) so the table under the map follows it; without those the map keeps its own.
  const [ownFilter, setOwnFilter] = useState(NO_MAP_FILTER);
  const f = filter || ownFilter;
  const setF = onFilter || setOwnFilter;
  const hidden = useMemo(() => new Set(f.hidden), [f.hidden]);
  const { needPhone, needSite } = f;
  const [legendOpen, setLegendOpen] = useState(true);
  const placed = useMemo(() => companies.filter((c) => points[c.id]), [companies, points]);
  const legend = useMemo(() => legendFor(placed, hint), [placed, hint]);
  const visible = useMemo(() => mapFiltered(placed, f, hint), [placed, f, hint]);
  const narrowed = mapFilterOn(f);
  const showAll = () => setF(NO_MAP_FILTER);
  // Click a kind to see only that kind; click it again (when it is the only one) to bring the rest back.
  const soloKind = (kind) => {
    const others = legend.map((k) => k.kind).filter((k) => k !== kind);
    const alreadySolo = others.every((k) => hidden.has(k)) && !hidden.has(kind);
    setF({ ...f, hidden: alreadySolo ? [] : others });
  };
  const toggleKind = (kind) => setF({ ...f, hidden: hidden.has(kind) ? f.hidden.filter((k) => k !== kind) : [...f.hidden, kind] });
  useEffect(() => { if (!area) setCentre(null); }, [area]);
  useEffect(() => { setOwnFilter(NO_MAP_FILTER); }, [area]); // a new area starts from everything (Find Leads resets its own copy)
  const statusKey = companies.map((c) => { const s = statusOf?.(c) || {}; return `${c.id}${s.saved ? "s" : ""}${s.favourite ? "f" : ""}`; }).join("|");

  useEffect(() => {
    const m = L.map(el.current, {
      center: UK_CENTRE, zoom: 6, minZoom: 5, zoomControl: true, doubleClickZoom: false,
      maxBounds: REGION, maxBoundsViscosity: 0.9,
    });
    L.tileLayer(TILE_URL, { maxZoom: 19, attribution: TILE_ATTRIBUTION }).addTo(m);
    markers.current = new MarkerClusterGroup({ maxClusterRadius: 45, showCoverageOnHover: false, spiderfyOnMaxZoom: true, chunkedLoading: true }).addTo(m); // close pins gather into a numbered circle
    map.current = m;
    setTimeout(() => m.invalidateSize(), 0);
    // The screen can be hidden while the user visits another tab and shown again: the map redraws itself
    // whenever its box changes size, so it never comes back as grey squares.
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(() => { if (map.current) map.current.invalidateSize(); }) : null;
    if (watch) watch.observe(el.current);
    return () => { if (watch) watch.disconnect(); m.remove(); map.current = null; };
  }, []);

  // The card that opens when a pin is clicked. Built fresh each time so it shows the current saved / favourite state.
  const card = (c, pin) => {
    const { statusOf: status, actions: act, hint: searched } = cbs.current;
    const s = status?.(c) || {};
    const kind = pinKind(c, searched);
    const box = document.createElement("div");
    box.style.cssText = "min-width:230px;max-width:280px;font:13px/1.45 system-ui,sans-serif";
    const line = (html, css = "") => { const d = document.createElement("div"); d.style.cssText = css; d.textContent = html; return d; };
    box.append(line(`${kind.icon} ${c.name}`, "font-weight:700;font-size:14px;margin-bottom:2px"));
    const where = [c.industry, [c.region, c.postcode].filter(Boolean).join(" ")].filter(Boolean).join(" · ");
    if (where) box.append(line(where, "color:#555;font-size:12px"));
    const facts = [c.status, c.company_category, c.registration_number && regNumberLabel(c.registration_number)].filter(Boolean).join(" · ");
    if (facts) box.append(line(facts, "color:#777;font-size:12px"));
    if (c.phone) box.append(line(c.phone, "margin-top:4px"));
    if (c.website) {
      const a = document.createElement("a");
      a.href = /^https?:/.test(c.website) ? c.website : `https://${c.website}`;
      a.target = "_blank"; a.rel = "noreferrer"; a.textContent = c.website.replace(/^https?:\/\/(www\.)?/, "");
      a.style.cssText = "display:block;margin-top:2px;color:#2563EB;overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
      box.append(a);
    }
    const row = document.createElement("div");
    row.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;margin-top:8px";
    const button = (label, fn, opts = {}) => {
      const b = document.createElement("button");
      b.type = "button"; b.textContent = label; b.title = opts.title || ""; b.disabled = Boolean(opts.disabled);
      b.style.cssText = `padding:4px 9px;border-radius:6px;border:1px solid ${opts.primary ? "#111" : "#d4d4d8"};background:${opts.primary ? "#111" : "#fff"};color:${opts.primary ? "#fff" : "#111"};font:600 12px system-ui,sans-serif;cursor:${opts.disabled ? "default" : "pointer"};opacity:${opts.disabled ? 0.6 : 1}`;
      b.onclick = () => { if (!opts.disabled) { fn(); pin.closePopup(); } };
      return b;
    };
    row.append(button(s.favourite ? "★ Favourite" : "☆ Favourite", () => act?.onFavourite?.(c), { primary: !s.favourite, disabled: s.favourite, title: "Keep it in your Favourites list" }));
    row.append(button(s.saved ? "✓ Saved" : "Save", () => act?.onSave?.(c), { disabled: s.saved, title: "Save it to your Unsorted list" }));
    row.append(button("Add to list…", () => act?.onAddToList?.(c), { title: "Save it into a list you name" }));
    row.append(button("Note…", () => act?.onNote?.(c), { title: "Write a note on this company" }));
    if (c.phone && act?.onCall) {
      row.append(button(act.callLocked ? "Call · add Voice" : "Save & call", () => act.onCall(c), { title: act.callLocked ? "Phoning leads comes with the Voice plan" : "Save it, then have your AI caller phone them" }));
    }
    row.append(button("Not interested", () => act?.onRemove?.(c), { title: "Take it out of these results" }));
    box.append(row);
    const links = document.createElement("div");
    links.style.cssText = "display:flex;gap:12px;margin-top:8px;font-size:12px";
    const dir = document.createElement("a");
    dir.href = directionsUrl(c); dir.target = "_blank"; dir.rel = "noreferrer"; dir.textContent = "Directions"; dir.style.color = "#2563EB";
    const copy = document.createElement("a");
    copy.href = "#"; copy.textContent = "Copy details"; copy.style.color = "#2563EB";
    copy.onclick = (e) => {
      e.preventDefault();
      const textual = [c.name, where, c.phone, c.website].filter(Boolean).join("\n");
      try { navigator.clipboard.writeText(textual); copy.textContent = "Copied"; } catch { copy.textContent = "Couldn't copy"; }
    };
    links.append(dir, copy);
    box.append(links);
    return box;
  };

  // Company pins: an icon for the kind of business, a star for a favourite, a tick for one already saved.
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    markers.current.clearLayers();
    visible.forEach((c) => {
      const p = points[c.id];
      if (!p) return;
      const s = cbs.current.statusOf?.(c) || {};
      const icon = L.divIcon({ html: pinHtml(pinKind(c, cbs.current.hint), s), className: "lead-pin", iconSize: [30, 30], iconAnchor: [15, 15], popupAnchor: [0, -14] });
      const pin = L.marker(p, { icon, title: c.name, riseOnHover: true });
      pin.bindPopup(() => card(c, pin), { minWidth: 230 });
      markers.current.addLayer(pin);
    });
  }, [visible, points, statusKey]);

  // Move the map to the results only when they change, never because a company was saved.
  useEffect(() => {
    const m = map.current;
    if (!m || area) return;
    const bounds = visible.map((c) => points[c.id]).filter(Boolean);
    if (bounds.length) m.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
  }, [visible, points, area]);

  // The finished area.
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    if (shape.current) { shape.current.remove(); shape.current = null; }
    dots.current.forEach((d) => d.remove());
    dots.current = [];
    if (area && area.length >= 3) {
      shape.current = L.polygon(area, { color: BRAND, weight: 2, fillOpacity: 0.08 }).addTo(m);
      m.fitBounds(shape.current.getBounds(), { padding: [30, 30] });
      // A dot on every corner of the border. Drag one to reshape the area; the search runs again when you let go.
      const dotIcon = L.divIcon({ className: "area-dot", html: '<span style="display:block;width:12px;height:12px;border-radius:50%;background:#fff;border:2.5px solid #111;box-shadow:0 0 0 1px rgba(255,255,255,.9),0 1px 3px rgba(0,0,0,.35);cursor:grab"></span>', iconSize: [12, 12], iconAnchor: [6, 6] });
      const corners = area.map((pt) => [...pt]);
      area.forEach((pt, i) => {
        const dot = L.marker(pt, { icon: dotIcon, draggable: true, keyboard: false, zIndexOffset: 1000, title: "Drag to reshape the area" }).addTo(m);
        dot.on("drag", () => { const ll = dot.getLatLng(); corners[i] = [ll.lat, ll.lng]; if (shape.current) shape.current.setLatLngs(corners); });
        dot.on("dragend", () => cbs.current.onArea(corners.map((c) => [...c])));
        dots.current.push(dot);
      });
    }
  }, [area]);

  const resetDraft = () => {
    if (draft.current.line) draft.current.line.remove();
    if (draft.current.start) draft.current.start.remove();
    draft.current = { pts: [], line: null, start: null };
  };

  // The pencil: press, drag, let go.
  useEffect(() => {
    const m = map.current;
    if (!m || !drawing) return undefined;
    const container = m.getContainer();
    const prev = { cursor: container.style.cursor, touch: container.style.touchAction };
    container.style.cursor = PENCIL_CURSOR;
    container.style.touchAction = "none"; // a finger draws instead of scrolling the page
    m.dragging.disable();
    let down = false;
    const at = (e) => { const ll = m.mouseEventToLatLng(e); return [ll.lat, ll.lng]; };
    const onDown = (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      down = true;
      container.setPointerCapture?.(e.pointerId);
      resetDraft();
      draft.current.pts = [at(e)];
      draft.current.line = L.polyline(draft.current.pts, { color: BRAND, weight: 3 }).addTo(m);
      draft.current.start = L.circleMarker(draft.current.pts[0], { radius: 6, color: BRAND, weight: 2.5, fillColor: C.surface, fillOpacity: 1 }).addTo(m);
      e.preventDefault();
    };
    const onMove = (e) => {
      if (!down) return;
      const d = draft.current;
      const last = m.latLngToContainerPoint(d.pts[d.pts.length - 1]);
      const here = m.mouseEventToContainerPoint(e);
      if (last.distanceTo(here) < 3) return; // a point every few pixels is plenty
      d.pts.push(at(e));
      d.line.setLatLngs(d.pts);
    };
    const onUp = () => {
      if (!down) return;
      down = false;
      const done = shapeFromPath(draft.current.pts);
      resetDraft();
      setDrawing(false);
      if (done) { setCentre(null); cbs.current.onArea(done); } // a shape drawn by hand has no postcode ring behind it
    };
    const onKey = (e) => { if (e.key === "Escape") { down = false; resetDraft(); setDrawing(false); } };
    container.addEventListener("pointerdown", onDown);
    container.addEventListener("pointermove", onMove);
    container.addEventListener("pointerup", onUp);
    container.addEventListener("pointercancel", onUp);
    window.addEventListener("keydown", onKey);
    return () => {
      container.style.cursor = prev.cursor;
      container.style.touchAction = prev.touch;
      container.removeEventListener("pointerdown", onDown);
      container.removeEventListener("pointermove", onMove);
      container.removeEventListener("pointerup", onUp);
      container.removeEventListener("pointercancel", onUp);
      window.removeEventListener("keydown", onKey);
      if (map.current) map.current.dragging.enable();
      resetDraft();
    };
  }, [drawing]);

  const btn = { display: "inline-flex", alignItems: "center", gap: 6 };
  const around = (c, miles) => { cbs.current.onArea(circleArea(c.lat, c.lng, miles)); };
  const goPostcode = async (e, miles = radius) => {
    if (e) e.preventDefault();
    const code = pc.trim();
    if (!code || pcBusy) return;
    setPcBusy(true);
    setPcError("");
    try {
      const r = await api.geocodePostcode(code);
      const c = { lat: r.lat, lng: r.lng, postcode: r.postcode };
      setCentre(c);
      setPc(r.postcode);
      around(c, miles);
    } catch (err) {
      setPcError(err.message || "That postcode wasn't found.");
    } finally {
      setPcBusy(false);
    }
  };
  // A bigger or smaller ring around the same postcode.
  const resize = (miles) => {
    setRadius(miles);
    if (centre) around(centre, miles);
    else if (pc.trim()) goPostcode(null, miles); // a postcode is typed but not gone to yet: the new size is used for it
  };
  const step = (dir) => {
    const i = MILES.indexOf(radius);
    const next = MILES[Math.max(0, Math.min(MILES.length - 1, (i < 0 ? 2 : i) + dir))];
    resize(next);
  };
  return (
    <div className="lm-wrap" style={{ position: "relative", zIndex: 0, isolation: "isolate" }}>
      <div ref={el} style={{ height, width: "100%", borderRadius: 8, overflow: "hidden", border: `1px solid ${C.border}`, zIndex: 0 }} aria-label="Map of the companies found" />
      <div className="lm-bar" style={{ position: "absolute", top: 10, right: 10, zIndex: 500, display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end", maxWidth: "calc(100% - 20px)" }}>
        {!drawing && (!area || centre) ? ( // the postcode ring and its miles show only for a ring, never beside a shape drawn by hand
          <form onSubmit={goPostcode} style={{ display: "inline-flex", alignItems: "center", gap: 4, background: "rgba(255,255,255,.96)", borderRadius: 8, padding: 3, boxShadow: "0 1px 4px rgba(0,0,0,.18)" }}>
            <MapPin size={14} color={C.slate} style={{ marginLeft: 6 }} />
            <input value={pc} onChange={(e) => { setPc(e.target.value); setPcError(""); }} aria-label="Search around a postcode" placeholder="Postcode, like LS1 4AP" className="ui-input"
              title={pcError || "Type a postcode to search around it"} style={{ height: 28, width: 150, border: "none", boxShadow: "none", background: "transparent", fontSize: 13, color: pcError ? C.red : undefined }} />
            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label="Smaller radius" title="Smaller radius" onClick={() => step(-1)} disabled={busy || radius <= MILES[0]} style={{ ...btn, padding: "0 6px", height: 28 }}><Minus size={13} /></button>
            <select className="ui-input" aria-label="Radius around the postcode" value={radius} onChange={(e) => resize(Number(e.target.value))} disabled={busy}
              style={{ height: 28, width: "auto", padding: "0 4px", fontSize: 12.5 }}>
              {MILES.map((m) => <option key={m} value={m}>{m} {m === 1 ? "mile" : "miles"}</option>)}
            </select>
            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label="Bigger radius" title="Bigger radius" onClick={() => step(1)} disabled={busy || radius >= MILES[MILES.length - 1]} style={{ ...btn, padding: "0 6px", height: 28 }}><Plus size={13} /></button>
            <button type="submit" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy || pcBusy || !pc.trim()} style={{ ...btn, height: 28 }} title="Search inside this ring around the postcode">{pcBusy ? "…" : "Go"}</button>
          </form>
        ) : null}
        {drawing ? (
          <button title="Close without saving" type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={btn} onClick={() => { resetDraft(); setDrawing(false); }}><X size={14} /> Cancel</button>
        ) : (
          <button type="button" title="Draw a shape on the map and search only inside it" className="ui-btn ui-btn--primary ui-btn--sm" style={btn} disabled={busy} onClick={() => setDrawing(true)}><Pencil size={14} /> {area ? "Redraw area" : "Draw area"}</button>
        )}
        {onClose && !drawing ? <button title="Close the map and go through the companies it found as a list" type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={btn} onClick={onClose}><X size={14} /> Close map</button> : null}
        {area && !drawing ? <button title="Remove the drawn shape" type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={btn} onClick={() => { setCentre(null); onClear(); }}><Eraser size={14} /> Clear area</button> : null}
      </div>
      {placed.length ? (
        <div style={{ position: "absolute", left: 10, top: 10, zIndex: 500, background: "rgba(255,255,255,.96)", padding: "6px 8px", borderRadius: 8, ...text, fontSize: 12, color: C.ink, maxHeight: height - 60, maxWidth: 230, overflowY: "auto", boxShadow: "0 1px 4px rgba(0,0,0,.15)" }}>
          <button type="button" onClick={() => setLegendOpen((o) => !o)} aria-expanded={legendOpen}
            style={{ all: "unset", cursor: "pointer", display: "flex", alignItems: "center", gap: 6, width: "100%", fontWeight: 600, padding: "2px 2px 4px" }}>
            <Eye size={13} /> Showing {visible.length.toLocaleString()} of {placed.length.toLocaleString()}
            <span style={{ marginLeft: "auto", color: C.slate, fontWeight: 400 }}>{legendOpen ? "Hide" : "Filter"}</span>
          </button>
          {more ? (
            <div style={{ padding: "0 2px 6px", color: C.slate, display: "grid", gap: 4 }}>
              {more.running ? (
                <>
                  <span>Mapping {more.done.toLocaleString()} of {more.target.toLocaleString()}…</span>
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ ...btn, height: 24, fontSize: 11.5, padding: "0 8px", justifySelf: "start" }} onClick={more.onStop}>Stop</button>
                </>
              ) : more.all ? (
                <span>
                  All {more.shown.toLocaleString()} matches are on the map{more.noPostcode ? ` (${more.noPostcode.toLocaleString()} have no usable postcode)` : ""}.
                  {more.capped ? ` The search has ${more.total.toLocaleString()}: narrow it to see the rest.` : ""}
                </span>
              ) : (
                <>
                  <span>This page only. The search has {more.total.toLocaleString()} matches.</span>
                  <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" style={{ ...btn, height: 26, fontSize: 12, padding: "0 8px", justifySelf: "start" }} onClick={more.onAll}
                    title="Put the matches from every page on the map (up to 1,000)">Map all {Math.min(more.total, more.limit).toLocaleString()}</button>
                </>
              )}
            </div>
          ) : null}
          {legendOpen ? (
            <>
              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", padding: "0 2px 6px" }}>
                <button type="button" aria-pressed={needPhone} onClick={() => setF({ ...f, needPhone: !needPhone })} title="Only companies with a phone number"
                  className={`ui-btn ui-btn--sm ${needPhone ? "ui-btn--primary" : "ui-btn--secondary"}`} style={{ ...btn, height: 24, fontSize: 11.5, padding: "0 8px" }}><Phone size={11} /> Has phone</button>
                <button type="button" aria-pressed={needSite} onClick={() => setF({ ...f, needSite: !needSite })} title="Only companies with a website"
                  className={`ui-btn ui-btn--sm ${needSite ? "ui-btn--primary" : "ui-btn--secondary"}`} style={{ ...btn, height: 24, fontSize: 11.5, padding: "0 8px" }}><Globe size={11} /> Has website</button>
              </div>
              {legend.map((k) => {
                const off = hidden.has(k.kind);
                return (
                  <div key={k.kind} style={{ display: "flex", alignItems: "center", gap: 4, opacity: off ? 0.4 : 1 }}>
                    <button type="button" onClick={() => soloKind(k.kind)} title={`Show only ${k.label.toLowerCase()}`}
                      style={{ all: "unset", cursor: "pointer", flex: 1, display: "flex", alignItems: "center", gap: 6, lineHeight: 1.6, padding: "1px 2px", borderRadius: 4, minWidth: 0 }}>
                      <span style={{ display: "inline-flex", width: 18, height: 18, borderRadius: "50%", background: k.color, alignItems: "center", justifyContent: "center", fontSize: 10, flexShrink: 0 }}>{k.icon}</span>
                      <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{k.label}</span>
                      <span style={{ color: C.slate }}>{k.count}</span>
                    </button>
                    <button type="button" onClick={() => toggleKind(k.kind)} aria-pressed={!off} aria-label={off ? `Show ${k.label}` : `Hide ${k.label}`} title={off ? "Show these again" : "Hide these"}
                      style={{ all: "unset", cursor: "pointer", display: "inline-flex", padding: 3, color: C.slate }}><Eye size={13} /></button>
                  </div>
                );
              })}
              {visible.length >= 10 ? (
                <div style={{ marginTop: 6, paddingTop: 6, borderTop: `1px solid ${C.borderLight}`, color: C.slate, lineHeight: 1.45 }}>
                  <div style={{ color: C.ink, fontWeight: 600, marginBottom: 2 }}>Numbered circles</div>
                  <div>The number is how many companies are in that group. Click a circle or zoom in to split it.</div>
                  <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 4 }}>
                    {[["#B5E28C", "under 10"], ["#F1D357", "10 to 99"], ["#FD9C73", "100+"]].map(([c, w]) => (
                      <span key={w} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}><span style={{ width: 11, height: 11, borderRadius: "50%", background: c, border: "1px solid rgba(0,0,0,.2)" }} />{w}</span>
                    ))}
                  </div>
                </div>
              ) : null}
              {narrowed ? <button type="button" onClick={showAll} style={{ all: "unset", cursor: "pointer", marginTop: 4, padding: "2px", color: C.cobalt, fontWeight: 600 }}>Show everything</button> : null}
            </>
          ) : null}
        </div>
      ) : null}
      {pcError && !drawing ? (
        <div role="alert" style={{ position: "absolute", right: 10, top: 52, zIndex: 500, background: C.surface, color: C.red, padding: "4px 10px", borderRadius: 6, ...text, fontSize: 12.5, boxShadow: "0 1px 4px rgba(0,0,0,.18)" }}>{pcError}</div>
      ) : null}
      {drawing ? (
        <div style={{ position: "absolute", left: 10, bottom: 28, zIndex: 500, background: "rgba(255,255,255,.95)", padding: "6px 10px", borderRadius: 6, ...text, fontSize: 12.5, color: C.ink }}>
          Press and drag to draw around the area. Let go to finish. Esc cancels.
        </div>
      ) : null}
    </div>
  );
}
