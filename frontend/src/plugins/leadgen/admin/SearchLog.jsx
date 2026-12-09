import React, { useEffect, useState } from "react";
import { CardsSkeleton } from "../../../app/Loader";
import { C } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { PageHead, card, muted, text } from "./adminUi";
import { filterWords, resultWords } from "./searchLogLogic";

export function SearchLog() {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.getSearchLog().then((r) => setRows(r.searches || [])).catch((e) => { setError(e.message || "The search log could not be loaded."); setRows([]); });
  }, []);
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <PageHead title="Search log" sub="Who searched for what with the AI assistant, what was searched, and how many companies it found." />
      {error ? <div role="alert" style={{ ...muted, color: C.red }}>{error}</div> : null}
      {rows === null ? <CardsSkeleton count={2} label="Loading the search log" /> : null}
      {rows && !rows.length && !error ? <div style={muted}>No searches yet.</div> : null}
      {rows && rows.length ? (
        <div style={card}>
          {rows.map((r) => (
            <div key={r.id} style={{ display: "grid", gap: 2, padding: "8px 12px", borderTop: `1px solid ${C.borderLight}` }}>
              <span style={{ ...text, fontSize: 13.5, color: C.textInk, overflowWrap: "anywhere" }}>{r.target || "(no text)"}</span>
              <span style={{ ...muted, fontSize: 12 }}>{[r.actor_name || "Someone", r.at ? new Date(r.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "", resultWords(r.detail)].filter(Boolean).join(" · ")}</span>
              {filterWords(r.detail) ? <span style={{ ...muted, fontSize: 12 }}>{filterWords(r.detail)}</span> : null}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
