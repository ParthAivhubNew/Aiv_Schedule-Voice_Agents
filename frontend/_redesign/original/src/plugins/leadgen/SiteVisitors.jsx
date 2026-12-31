import React, { useCallback, useEffect, useState } from "react";
import { Copy } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { card, input, btn, when } from "../../app/ui";
import { notice } from "../../utils/notice";

const small = { fontSize: 12.5, color: C.slate };
const head = { fontSize: 15, fontWeight: 700, margin: "0 0 8px" };

export function SiteVisitorsView({ onOpenLead }) {
  const [tracker, setTracker] = useState(null);
  const [domains, setDomains] = useState("");
  const [visits, setVisits] = useState(null);
  const [asked, setAsked] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [t, v, q] = await Promise.all([api.siteTracker(), api.siteVisitors(30), api.callQuestions(90)]);
      setTracker(t); setDomains((t.domains || []).join(", ")); setVisits(v); setAsked(q);
    } catch (e) { notice(e.message || "Couldn't load visitors. Try again."); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const save = async () => {
    setBusy(true);
    try {
      const t = await api.siteTrackerSave(domains.split(/[\s,]+/).filter(Boolean));
      setTracker(t); setDomains((t.domains || []).join(", ")); notice("Saved.");
    } catch (e) { notice(e.message || "Couldn't save. Try again."); } finally { setBusy(false); }
  };

  return (
    <div style={{ display: "grid", gap: 16, fontFamily: FONT_BODY, maxWidth: 960 }}>
      <section style={{ ...card, padding: 16 }}>
        <h3 style={head}>Your website</h3>
        <p style={small}>Add this snippet to every page of your site. Visits are counted on the sites listed here. People you emailed are named when they open your site from one of your campaign emails; everyone else is counted without a name. No IP address is kept. The snippet stores a visitor id in the browser, so load it only after your own cookie banner has been accepted.</p>
        <label style={{ display: "grid", gap: 4, fontSize: 12, fontWeight: 600, color: C.slate, marginTop: 8 }}>Your sites
          <input style={input} value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="example.co.uk, shop.example.co.uk" />
        </label>
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          <button type="button" style={btn(true, busy)} disabled={busy} onClick={save}>Save sites</button>
        </div>
        {tracker && tracker.snippet ? (
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10 }}>
            <code style={{ flex: 1, minWidth: 0, fontSize: 12, padding: 8, background: C.paperSoft, borderRadius: 6, overflowWrap: "anywhere" }}>{tracker.snippet}</code>
            <button type="button" style={btn(false)} onClick={() => navigator.clipboard?.writeText(tracker.snippet).then(() => notice("Copied."))}><Copy size={14} /> Copy</button>
          </div>
        ) : null}
      </section>

      <section style={{ ...card, padding: 16 }}>
        <h3 style={head}>Who visited in the last 30 days</h3>
        {visits ? (
          <>
            <p style={small}>{visits.page_views} page views · {visits.anonymous_visitors} visitors without a name</p>
            {visits.known.length ? (
              <div style={{ display: "grid", gap: 0 }}>
                {visits.known.map((v) => (
                  <div key={v.lead_id || v.email} style={{ padding: "10px 0", borderTop: `1px solid ${C.borderLight}`, display: "flex", gap: 12, alignItems: "flex-start" }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontWeight: 600, fontSize: 13.5 }}>{v.company || v.email}</div>
                      <div style={small}>{[v.email, `${v.views} page view${v.views === 1 ? "" : "s"}`, `last ${when(v.last_at)}`].filter(Boolean).join(" · ")}</div>
                      <div style={{ ...small, overflowWrap: "anywhere" }}>{v.pages.join("  ·  ")}</div>
                    </div>
                    {v.lead_id && onOpenLead ? <button type="button" style={btn(false)} onClick={() => onOpenLead(v.lead_id)}>Open lead</button> : null}
                  </div>
                ))}
              </div>
            ) : <p style={small}>Nobody you emailed has visited yet.</p>}
          </>
        ) : <p style={small}>Loading</p>}
      </section>

      <section style={{ ...card, padding: 16 }}>
        <h3 style={head}>What people ask on your calls</h3>
        {asked ? (
          asked.questions.length ? (
            <>
              <p style={small}>From {asked.calls} calls in the last {asked.days} days, in their own words. {asked.topics.map((t) => `${t.topic}: ${t.calls}`).join(" · ")}</p>
              <ol style={{ margin: "8px 0 0", paddingLeft: 18, display: "grid", gap: 4 }}>
                {asked.questions.map((q) => <li key={q.question} style={{ fontSize: 13 }}>{q.question} <span style={small}>({q.calls} call{q.calls === 1 ? "" : "s"} · {q.topic})</span></li>)}
              </ol>
            </>
          ) : <p style={small}>No questions from calls yet.</p>
        ) : <p style={small}>Loading</p>}
      </section>
    </div>
  );
}
