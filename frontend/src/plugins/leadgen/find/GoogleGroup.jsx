import React, { useEffect, useRef, useState } from "react";
import { MapPin, X } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { getOrgPolicy } from "../../../brand/brandApi";
import { announceCreditsChanged, useRatePrice } from "../CreditsChip";
import { accessFlags } from "../accessLogic";
import { googleAllowed, googleError } from "../GoogleView";

const text = { fontFamily: FONT_BODY, fontSize: 13, color: C.textInk };
const muted = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const link = { color: C.cobalt, overflowWrap: "anywhere" };
const safeLink = (u) => (/^https?:\/\//i.test(String(u || "")) ? u : "");

// Google is asked about one named place, and never for a search that wants registered companies only.
export function googleGroupPlace(filters) {
  const f = filters || {};
  const named = (f.areas || []).length ? f.areas : f.towns || [];
  return named.length === 1 && f.legal_form !== "company" ? named[0] : "";
}

// What opening the list cost, said once it is on screen. Nothing is charged for a search already opened today.
export function creditsUsedLine(charged) {
  const n = Number(charged) || 0;
  return n > 0 ? `${n} ${n === 1 ? "credit" : "credits"} used for this list.` : "No credits used this time.";
}

export function GoogleGroupBody({ place, special, price, phase, result, error, onShow, onClose }) {
  const rows = (result && result.rows) || [];
  return (
    <section aria-label="Businesses from Google" className="ui-card" style={{ border: `1px solid ${C.border}`, borderRadius: 12, background: C.surface, padding: 14, display: "grid", gap: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <MapPin size={15} aria-hidden="true" color={C.slate} />
        <strong style={{ ...text, fontSize: 13.5, color: C.ink, flex: 1, minWidth: 180 }}>{phase === "done" ? `From Google: ${result.looked_for} in ${result.place}` : special ? `Looking for ${special} ones in ${place}?` : `Looking for smaller businesses in ${place}?`}</strong>
        {phase === "done"
          ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onClose} aria-label="Close the Google list"><X size={15} aria-hidden="true" /></button>
          : <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={phase === "loading"} onClick={onShow}>{phase === "loading" ? "Asking Google…" : <>See what Google lists{price ? <span style={{ fontWeight: 400, color: C.slate }}> · {price}</span> : null}</>}</button>}
      </div>
      {phase !== "done" ? <div style={muted}>{special ? `No register records "${special}", so the list above is every match for the trade. Google is asked for it by name. ` : ""}Some sole traders are on no register. Google may list them, to view only. Uses {price || "a credit"} the first time you open this search each day, only if there is something to show.</div> : null}
      <div role="status" aria-live="polite">{error ? <span style={{ ...text, color: C.red }}>{error}</span> : null}</div>
      {phase === "done" ? (
        <>
          {rows.length ? (
            <ul style={{ margin: 0, padding: 0, listStyle: "none" }}>
              {rows.map((r) => (
                <li key={`${r.name}|${r.address}`} style={{ ...text, padding: "8px 0", borderTop: `1px solid ${C.borderLight}`, display: "grid", gap: 2 }}>
                  <span style={{ fontWeight: 600, color: C.ink }}>{r.name}{r.on_register ? <span style={{ ...muted, fontWeight: 400 }}> · also in the results above</span> : null}</span>
                  <span style={muted}>{r.address}</span>
                  <span style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
                    {r.phone ? <span>{r.phone}</span> : null}
                    {safeLink(r.website) ? <a href={r.website} target="_blank" rel="noreferrer" style={link}>Website</a> : null}
                    {safeLink(r.maps_url) ? <a href={r.maps_url} target="_blank" rel="noreferrer" style={link}>Open in Google Maps</a> : null}
                  </span>
                </li>
              ))}
            </ul>
          ) : <div style={text}>Google has nothing more to show for this search.</div>}
          {rows.length && result.no_staff_figures ? <div style={muted}>Google gives no staff numbers, so these are not filtered by size.</div> : null}
          <div role="status" style={{ ...muted, color: C.ink }}>{creditsUsedLine(result.credits_charged)}</div>
          <div style={muted}>{result.note}</div>
          <div style={{ ...muted, fontSize: 12 }}>{result.attribution || "Google"}</div>
        </>
      ) : null}
    </section>
  );
}

// The list is held in this component only: a new search, closing it or leaving the page drops it.
export function GoogleGroup({ filters }) {
  const price = useRatePrice("google_view");
  const [policy, setPolicy] = useState(null);
  const [state, setState] = useState({ phase: "idle", result: null, error: "" });
  const run = useRef(0);
  const key = JSON.stringify(filters || {});
  useEffect(() => {
    let live = true;
    getOrgPolicy().then((p) => { if (live) setPolicy(p || {}); }).catch(() => {});
    return () => { live = false; };
  }, []);
  useEffect(() => { run.current += 1; setState({ phase: "idle", result: null, error: "" }); }, [key]);
  const place = googleGroupPlace(filters);
  if (!place || !googleAllowed(policy) || accessFlags(null, policy).googleOff) return null;

  const show = async () => {
    const mine = ++run.current;
    setState({ phase: "loading", result: null, error: "" });
    try {
      const result = await api.searchGoogleGroup(filters);
      if (result.credits_charged > 0) announceCreditsChanged();
      if (mine === run.current) setState({ phase: "done", result, error: "" });
    } catch (e) {
      if (mine === run.current) setState({ phase: "idle", result: null, error: googleError(e) });
    }
  };
  return <GoogleGroupBody place={place} special={String(filters?.speciality || "")} price={price} {...state} onShow={show} onClose={() => setState({ phase: "idle", result: null, error: "" })} />;
}
