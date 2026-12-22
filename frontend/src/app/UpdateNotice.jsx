import React, { useState } from "react";
import { RefreshCw, X } from "lucide-react";
import { C, FONT_BODY } from "../tokens";
import { useNewRelease } from "./updateCheck";

// What the person sees when a newer Outreach is live: one line at the top of the screen with Refresh. Closing it hides it
// until an even newer release goes live.
export function UpdateNoticeView({ onRefresh, onClose }) {
  return (
    <div role="status" aria-live="polite"
      style={{ position: "fixed", top: 12, left: "50%", transform: "translateX(-50%)", zIndex: 10000, display: "flex", alignItems: "center", gap: 10,
        padding: "8px 8px 8px 14px", borderRadius: 999, background: "#fff", color: C.textInk, border: `1px solid ${C.border}`, fontFamily: FONT_BODY, fontSize: 13,
        boxShadow: "0 8px 24px rgba(20,24,40,0.16)", maxWidth: "calc(100vw - 24px)" }}>
      <span>Outreach has been updated. Refresh to get the latest version.</span>
      <button type="button" onClick={onRefresh} title="Reload this page with the new version"
        style={{ display: "inline-flex", alignItems: "center", gap: 6, border: "none", borderRadius: 999, padding: "5px 12px", cursor: "pointer",
          background: C.cobalt, color: C.onAccent, fontFamily: FONT_BODY, fontSize: 12.5, fontWeight: 600 }}>
        <RefreshCw size={13} aria-hidden="true" /> Refresh
      </button>
      <button type="button" onClick={onClose} aria-label="Not now" title="Not now"
        style={{ display: "inline-flex", border: "none", background: "transparent", color: C.slate, cursor: "pointer", padding: 4 }}>
        <X size={14} />
      </button>
    </div>
  );
}

export function UpdateNotice() {
  const newer = useNewRelease();
  const [closed, setClosed] = useState("");
  if (!newer || closed === newer) return null;
  return <UpdateNoticeView onRefresh={() => window.location.reload()} onClose={() => setClosed(newer)} />;
}
