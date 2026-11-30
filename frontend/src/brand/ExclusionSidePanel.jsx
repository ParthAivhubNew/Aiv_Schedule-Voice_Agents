import React, { useEffect, useState } from "react";
import { X } from "lucide-react";
import { C } from "../tokens";
import { api } from "../api/apiClient";
import { groupRules, ruleName, summaryLine } from "../plugins/leadgen/admin/exclusionLogic";

const CSS = `
.exs{position:fixed;top:0;bottom:0;left:min(380px,92vw);width:min(480px,calc(100vw - 380px - 40px));min-width:320px;max-width:92vw;z-index:300;background:${C.surface};border-right:1px solid ${C.border};box-shadow:0 24px 70px rgba(15,23,42,.22);display:flex;flex-direction:column}
@media (max-width:820px){.exs{left:0;width:100%;max-width:100%;z-index:301}}
.exs-head{display:flex;align-items:center;gap:8px;padding:12px 14px 8px;border-bottom:1px solid ${C.border}}
.exs-body{overflow-y:auto;padding:10px 14px 16px}
.exs-table{width:100%;border-collapse:collapse;font:12.5px/1.4 'Inter',sans-serif;color:${C.textInk}}
.exs-table th{text-align:left;font:600 10.5px 'Inter',sans-serif;text-transform:uppercase;letter-spacing:.05em;color:${C.slate};padding:6px 6px;border-bottom:1px solid ${C.border};position:sticky;top:-10px;background:${C.surface}}
.exs-table td{padding:6px;border-bottom:1px solid ${C.borderLight};vertical-align:top;overflow-wrap:anywhere}
.exs-table td:first-child{width:34%}
.exs-group td{background:${C.paperSoft};font:600 10.5px 'Inter',sans-serif;text-transform:uppercase;letter-spacing:.05em;color:${C.slate}}
.exs-code{display:inline-block;font:600 11.5px/1.3 'Inter',sans-serif;padding:1px 6px;border-radius:6px;background:${C.paperSoft}}
.exs-off{opacity:.55}
`;

// The exclusion list as a second, narrower column beside the Find Leads filters: the rule on the left, what it leaves out on the right. Read-only.
export function ExclusionSidePanel({ onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api.getExclusions().then((d) => live && setData(d)).catch((e) => live && setError(e.message || "Couldn't load the exclusion list. Try again."));
    return () => { live = false; };
  }, []);
  const groups = data ? groupRules(data.rules) : [];
  return (
    <aside className="exs" aria-label="Exclusion list">
      <style>{CSS}</style>
      <div className="exs-head">
        <strong style={{ flex: 1, fontSize: 13.5, color: C.ink }}>Left out of every search</strong>
        <button type="button" aria-label="Close the exclusion list" title="Close the exclusion list" onClick={onClose} style={{ border: "none", background: "none", cursor: "pointer", minWidth: 28, height: 28 }}><X size={15} /></button>
      </div>
      <div className="exs-body">
        {error ? <div role="alert" style={{ color: C.red, fontSize: 12.5 }}>{error}</div> : null}
        {!data && !error ? <div style={{ color: C.slate, fontSize: 12.5 }}>Loading…</div> : null}
        {data ? (
          <>
            <div style={{ color: C.slate, fontSize: 11.5, margin: "0 0 8px" }}>{summaryLine(data)} An administrator changes these in Administration, under Exclusions.</div>
            {groups.length === 0 ? <div style={{ color: C.slate, fontSize: 12.5 }}>Nothing is left out yet.</div> : (
              <table className="exs-table">
                <thead><tr><th scope="col">Rule</th><th scope="col">What it leaves out</th></tr></thead>
                <tbody>
                  {groups.map((g) => (
                    <React.Fragment key={g.title}>
                      <tr className="exs-group"><td colSpan={2}>{g.title} · {g.rules.length}</td></tr>
                      {g.rules.map((r) => (
                        <tr key={r.id} className={r.enabled ? "" : "exs-off"}>
                          <td>{r.value ? <span className="exs-code">{r.value}</span> : ruleName(r)}</td>
                          <td>{r.meaning}{r.enabled ? "" : " (switched off)"}</td>
                        </tr>
                      ))}
                    </React.Fragment>
                  ))}
                </tbody>
              </table>
            )}
          </>
        ) : null}
      </div>
    </aside>
  );
}
