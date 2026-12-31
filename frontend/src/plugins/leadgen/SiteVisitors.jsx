import React, { useCallback, useEffect, useState } from "react";
import { Copy } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { card, when } from "../../app/ui";
import { notice } from "../../utils/notice";
import { NextLine } from "./StatStrip";
import { visitorsNext } from "./pageNext";

const muted = { fontSize: 12.5, color: C.slate, lineHeight: 1.5, margin: 0 };
const h2 = { fontSize: 15, fontWeight: 600, color: C.ink, margin: 0 };
const box = { ...card, padding: 18, display: "grid", gap: 12, alignContent: "start", minWidth: 0 };
const line = { display: "flex", justifyContent: "space-between", gap: 12, padding: "8px 0", borderBottom: `1px solid ${C.borderLight}`, fontSize: 13.5 };

export function ConnectSite({ tracker, domains, setDomains, busy, onSave, onCopy }) {
  const saved = (tracker?.domains || []).join(", ");
  const has = Boolean(tracker?.domains?.length);
  return (
    <section style={box}>
      <h2 style={h2}>{has ? "Your website" : "Connect your website"}</h2>
      <p style={muted}>Add your site, then paste one line of code into every page. Load it only after your own cookie banner has been accepted.</p>
      <label style={{ display: "grid", gap: 4, fontSize: 12.5, color: C.slate }}>Your sites
        <input className="ui-input" value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="example.co.uk, shop.example.co.uk" style={{ width: "100%" }} />
      </label>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className={has && domains === saved ? "ui-btn ui-btn--secondary" : "ui-btn ui-btn--primary"} disabled={busy} onClick={onSave}>Save sites</button>
        {tracker?.snippet ? <button type="button" className="ui-btn ui-btn--secondary" onClick={onCopy}><Copy size={14} aria-hidden="true" /> Copy code</button> : null}
      </div>
      {tracker?.snippet ? <code style={{ fontSize: 12, padding: 8, background: C.paperSoft, borderRadius: 6, overflowWrap: "anywhere" }}>{tracker.snippet}</code> : null}
      <details style={muted}>
        <summary style={{ cursor: "pointer" }}>What is counted and kept</summary>
        <p style={{ ...muted, marginTop: 6 }}>Visits are counted on the sites listed here. People you emailed are named when they open your site from one of your campaign emails; everyone else is counted without a name. No IP address is kept. The code stores a visitor id in the browser, which is why your cookie banner comes first.</p>
      </details>
    </section>
  );
}

export function RecentVisits({ visits, onOpenLead }) {
  return (
    <section style={box}>
      <h2 style={h2}>Last 30 days</h2>
      {!visits ? <p style={muted}>Loading</p> : (
        <div>
          <div style={line}><span>Page views</span><span>{visits.page_views.toLocaleString()}</span></div>
          <div style={line}><span>Visitors without a name</span><span>{visits.anonymous_visitors.toLocaleString()}</span></div>
          {visits.known.map((v) => (
            <div key={v.lead_id || v.email} style={{ ...line, alignItems: "flex-start" }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600 }}>{v.company || v.email}</div>
                <div style={{ ...muted, overflowWrap: "anywhere" }}>{[v.email, `${v.views} page view${v.views === 1 ? "" : "s"}`, `last ${when(v.last_at)}`].filter(Boolean).join(" · ")}</div>
                <div style={{ ...muted, overflowWrap: "anywhere" }}>{v.pages.join("  ·  ")}</div>
              </div>
              {v.lead_id && onOpenLead ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ flex: "none" }} onClick={() => onOpenLead(v.lead_id)}>Open lead</button> : null}
            </div>
          ))}
          {!visits.known.length ? <p style={{ ...muted, marginTop: 12 }}>People you emailed are named here when they open your site from that email. Nobody has yet.</p> : null}
        </div>
      )}
    </section>
  );
}

export function CallQuestions({ asked }) {
  return (
    <section style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8, marginTop: 8 }}>
      <h2 style={h2}>What people ask on your calls</h2>
      {!asked ? <p style={muted}>Loading</p> : !asked.questions.length ? <p style={muted}>No questions from calls yet.</p> : (
        <>
          <p style={muted}>From {asked.calls} {asked.calls === 1 ? "call" : "calls"} in the last {asked.days} days, in their own words. {asked.topics.map((t) => `${t.topic}: ${t.calls}`).join(" · ")}</p>
          <div style={{ overflowX: "auto", border: `1px solid ${C.border}`, borderRadius: 12, background: C.surface }}>
            <table className="ui-table" style={{ width: "100%", minWidth: 480 }}>
              <thead><tr><th scope="col">Question</th><th scope="col">Topic</th><th scope="col" style={{ textAlign: "right" }}>Calls</th></tr></thead>
              <tbody>{asked.questions.map((q) => <tr key={q.question}><td style={{ whiteSpace: "normal" }}>{q.question}</td><td>{q.topic}</td><td style={{ textAlign: "right" }}>{q.calls}</td></tr>)}</tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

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
      setTracker(t); setDomains((t.domains || []).join(", ")); notice(t.snippet ? "Saved. Now copy the code into your site." : "Saved.");
    } catch (e) { notice(e.message || "Couldn't save. Try again."); } finally { setBusy(false); }
  };
  const copy = () => navigator.clipboard?.writeText(tracker.snippet).then(() => notice("Code copied. Paste it into every page of your site."), () => notice("Couldn't copy. Select the code and copy it."));
  const next = visitorsNext(tracker, visits);

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16, fontFamily: FONT_BODY }}>
      {next && (next.go === "copy" || onOpenLead) ? <NextLine what={next.what} why={next.why} button={next.button} onGo={() => (next.go === "copy" ? copy() : onOpenLead(next.id))} /> : null}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(300px, 100%), 1fr))", gap: 16, alignItems: "start" }}>
        <ConnectSite tracker={tracker} domains={domains} setDomains={setDomains} busy={busy} onSave={save} onCopy={copy} />
        <RecentVisits visits={visits} onOpenLead={onOpenLead} />
      </div>
      <CallQuestions asked={asked} />
    </div>
  );
}
