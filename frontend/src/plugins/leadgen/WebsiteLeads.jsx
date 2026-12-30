import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowLeft, Ban, Copy, Eye, FileText, Globe, RefreshCw, Search, ShieldCheck, UserCheck, UserPlus, Users } from "lucide-react";
import { CardsSkeleton } from "../../app/Loader";
import { api } from "../../api/apiClient";
import { Pill } from "../../app/ui";
import { Figure, shortNumber } from "../../components/Figures";
import { HeadTabs } from "../../components/HeadTabs";
import { Pager } from "../../components/Pager";
import { useHeadSlot, useHeadSlotFits } from "../../hub/headSlot";
import { InboundFormsView } from "./InboundForms";
import { whenShort } from "./inboundFormLogic";
import { FILTERS, mergePeople, stateOf, whatTheyDid } from "./websiteLeadsLogic";
import "./websiteLeads.css";

export const WEBSITE_VIEWS = ["website_leads", "inbound_forms", "visitors"];
const TABS = [["website_leads", "People", Users], ["inbound_forms", "Forms", FileText], ["visitors", "Website setup", Globe]];
const TABS_WIDTH = 400;
const SIZE = 10;
const STATE = { lead: ["green", "Saved as a lead"], checking: ["amber", "Checking email"], blocked: ["slate", "Blocked"], visited: ["slate", "Visited"] };

const titleOf = (r) => r.name || r.company || r.email;
const shownAbove = (form, id) => ["contact_name", "name", "email"].includes((form.fields || []).find((f) => f.id === id)?.maps_to);
const initials = (r) => titleOf(r).split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
const pathOf = (url) => { try { const u = new URL(url); return u.pathname === "/" ? "Home page" : u.pathname; } catch (_) { return url; } };

export function WebsiteLeadsView({ view, onView, toast, onOpenLead }) {
  const [editing, setEditing] = useState(false);
  const slot = useHeadSlot();
  const fits = useHeadSlotFits(TABS_WIDTH);
  useEffect(() => { if (view !== "inbound_forms") setEditing(false); }, [view]);
  const inBar = slot && fits;
  const tabs = <HeadTabs items={TABS} value={view} onChange={onView} label="Forms & visitors" onPage={!inBar} />;
  return (
    <div className={`wl-root${view === "website_leads" ? " is-fit" : ""}`}>
      {editing ? null : inBar ? createPortal(tabs, slot) : tabs}
      {view === "website_leads" ? <People toast={toast} onOpenLead={onOpenLead} onView={onView} /> : null}
      {view === "inbound_forms" ? <InboundFormsView toast={toast} onOpenLead={onOpenLead} onEditing={setEditing} /> : null}
      {view === "visitors" ? <Setup toast={toast} onView={onView} /> : null}
    </div>
  );
}

function People({ toast, onOpenLead, onView }) {
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState("all");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [picked, setPicked] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [{ forms = [] }, visits, got] = await Promise.all([api.listInboundForms(), api.siteVisitors(30), api.listAllInboundSubmissions()]);
      const submissions = got.submissions || [];
      setData({ forms, visits, loaded: submissions.length, rows: mergePeople(forms, submissions, got.labels || {}, visits.known || []) });
    } catch (e) { setData((d) => d || { forms: [], visits: { known: [] }, rows: [] }); toast?.(e.message || "Couldn't load your forms and visitors."); }
  }, [toast]);
  useEffect(() => { load(); }, [load]);

  const rows = data?.rows;
  const shown = useMemo(() => {
    const test = FILTERS.find(([id]) => id === filter)[2];
    const words = q.trim().toLowerCase();
    return (rows || []).filter(test).filter((r) => !words || `${r.name} ${r.company} ${r.email}`.toLowerCase().includes(words));
  }, [rows, filter, q]);
  if (!data) return <CardsSkeleton count={3} label="Loading your forms and visitors" />;

  const answers = data.forms.reduce((n, f) => n + (f.submissions || 0), 0);
  const pages = Math.max(1, Math.ceil(shown.length / SIZE));
  const at = Math.min(page, pages);
  const onPage = shown.slice((at - 1) * SIZE, at * SIZE);
  const row = onPage.find((r) => r.id === picked) || onPage[0];
  const act = async (fn, said) => {
    setBusy(true);
    try { await fn(); toast?.(said); await load(); } catch (e) { toast?.(e.message || "That didn't work. Try again."); } finally { setBusy(false); }
  };

  if (!rows.length) {
    return (
      <div className="ui-card wl-empty">
        <Users size={26} aria-hidden="true" />
        <h3 style={{ margin: "8px 0 4px", fontSize: 16 }}>Nobody yet</h3>
        <p>People appear here when they fill in a form, yours or one already on your website, or when someone you emailed opens your website.</p>
        <div className="wl-line" style={{ justifyContent: "center", marginTop: 14 }}>
          <button type="button" className="ui-btn ui-btn--primary" onClick={() => onView("inbound_forms")}>Make a form</button>
          <button type="button" className="ui-btn ui-btn--secondary" onClick={() => onView("visitors")}>Set up your website</button>
        </div>
      </div>
    );
  }
  return (
    <>
      <div className="wl-top">
        <Figure value={rows.length} label="People" />
        <Figure value={answers} label={answers > data.loaded ? `Form answers, latest ${data.loaded} below` : "Form answers"} />
        <Figure value={data.visits.page_views || 0} label="Page views, 30 days" />
        <Figure value={data.visits.anonymous_visitors || 0} label="Visitors without a name" hint="People you emailed, or who filled in a form, are named. Everyone else is counted." />
        <div className="wl-tools">
          <label className="wl-find"><Search size={14} aria-hidden="true" /><input className="ui-input" aria-label="Search people" placeholder="Search people" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></label>
        </div>
      </div>
      <div className="wl-chips" role="group" aria-label="Show">
        {FILTERS.map(([id, name, test]) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => { setFilter(id); setPage(1); }}>{name} <span>{shortNumber(rows.filter(test).length)}</span></button>)}
      </div>
      <div className={`wl-split${open ? " is-open" : ""}`}>
        <div className="ui-card wl-list">
          <div className="wl-rows">
            {onPage.map((r) => {
              const [tone, word] = STATE[stateOf(r)];
              return (
                <button key={r.id} type="button" className="wl-row" aria-current={r === row} onClick={() => { setPicked(r.id); setOpen(true); }}>
                  <span className="wl-face" aria-hidden="true">{initials(r)}</span>
                  <span style={{ minWidth: 0 }}><b>{titleOf(r)}{r.name && r.company ? `, ${r.company}` : ""}</b><span className="wl-muted">{whatTheyDid(r)}</span></span>
                  <span className="wl-end"><Pill tone={tone}>{word}</Pill><span className="wl-muted">{whenShort(r.at)}</span></span>
                </button>
              );
            })}
            {!shown.length ? <p className="wl-empty">Nobody matches. Clear the search or pick Everyone.</p> : null}
          </div>
          <Pager page={at} size={SIZE} total={shown.length} shown={onPage.length} onPage={setPage} />
        </div>
        {row ? <Person row={row} busy={busy} act={act} onOpenLead={onOpenLead} onBack={() => setOpen(false)} /> : null}
      </div>
    </>
  );
}

function Person({ row, busy, act, onOpenLead, onBack }) {
  const open = row.answers.find((a) => a.status !== "approved");
  const [tone, word] = STATE[stateOf(row)];
  return (
    <section className="ui-card wl-side" aria-label={titleOf(row)}>
      <div className="wl-side-body">
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm wl-back" onClick={onBack}><ArrowLeft size={14} /> Everyone</button>
        <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
          <span className="wl-face" aria-hidden="true">{initials(row)}</span>
          <div style={{ minWidth: 0, flex: 1 }}>
            <h3 style={{ fontSize: 16, fontWeight: 700 }}>{titleOf(row)}</h3>
            <p className="wl-muted" style={{ overflowWrap: "anywhere" }}>{[row.name && row.company, row.email].filter(Boolean).join(" · ")}</p>
          </div>
          <Pill tone={tone}>{word}</Pill>
        </div>
        {row.answers.map((a) => (
          <div key={a.id} className="wl-step">
            <h4><FileText size={15} aria-hidden="true" /> Filled in {a.form.name}<span className="wl-muted">{whenShort(a.created_at)}</span></h4>
            <dl>{Object.entries(a.answers || {}).filter(([k, v]) => v && a.labels[k] && !shownAbove(a.form, k)).map(([k, v]) => <div key={k}><dt>{a.labels[k]}</dt><dd>{String(v)}</dd></div>)}</dl>
            {a.page ? <p className="wl-muted" style={{ marginTop: 8, overflowWrap: "anywhere" }}>Sent from {a.page.replace(/^https?:\/\//, "")}</p> : null}
            {a.reason && !["auto", "owner"].includes(a.reason) ? <p className="wl-muted" style={{ marginTop: 8 }}>{a.reason}</p> : null}
          </div>
        ))}
        {row.visit ? (
          <div className="wl-step">
            <h4><Eye size={15} aria-hidden="true" /> Opened your website<span className="wl-muted">{whenShort(row.visit.last_at)}</span></h4>
            <p className="wl-muted" style={{ marginBottom: 6 }}>{row.visit.views} page view{row.visit.views === 1 ? "" : "s"} in the last 30 days</p>
            <ul className="wl-pages">{row.visit.pages.map((p) => <li key={p} title={p}>{pathOf(p)}</li>)}</ul>
          </div>
        ) : null}
      </div>
      <div className="wl-side-foot">
        {row.leadId ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={() => onOpenLead(row.leadId)}><UserCheck size={14} /> Open lead</button> : null}
        {!row.leadId && open ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy} onClick={() => act(() => api.approveInboundSubmission(open.id), "Saved as a lead.")}><UserPlus size={14} /> Save as lead</button> : null}
        {!row.leadId && open?.status === "pending" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} onClick={() => act(() => api.blockInboundSubmission(open.id), "Blocked.")}><Ban size={14} /> Block</button> : null}
      </div>
    </section>
  );
}

function Setup({ toast, onView }) {
  const [tracker, setTracker] = useState(null);
  const [sites, setSites] = useState("");
  const [views, setViews] = useState(null);
  const [busy, setBusy] = useState("");
  const check = useCallback(async () => { setViews((await api.siteVisitors(30)).page_views || 0); }, []);
  useEffect(() => {
    api.siteTracker().then((t) => { setTracker(t); setSites((t.domains || []).join(", ")); }).catch((e) => { setTracker({}); toast?.(e.message || "Couldn't load your website setup."); });
    check().catch(() => setViews(0));
  }, [check, toast]);
  if (!tracker) return <CardsSkeleton count={2} label="Loading your website setup" />;
  const run = async (name, fn, said) => {
    setBusy(name);
    try { await fn(); if (said) toast?.(said); } catch (e) { toast?.(e.message || "That didn't work. Try again."); } finally { setBusy(""); }
  };
  const save = () => run("save", async () => {
    const t = await api.siteTrackerSave({ domains: sites.split(/[\s,]+/).filter(Boolean) });
    setTracker(t); setSites((t.domains || []).join(", "));
  }, "Websites saved.");
  const collect = (on) => run("forms", async () => setTracker(await api.siteTrackerSave({ capture_forms: on })),
    on ? "Switched on. Answers start to arrive within the hour." : "Switched off. No more answers are collected.");
  const changed = sites.split(/[\s,]+/).filter(Boolean).join() !== (tracker.domains || []).join();
  return (
    <div className="wl-setup">
      <div className="ui-card">
        <div className="wl-num"><i>1</i><div>
          <h3>Which websites are yours?</h3>
          <p className="wl-muted">Visits are counted on these sites only.</p>
          <div className="wl-line">
            <input className="ui-input" aria-label="Your websites" value={sites} placeholder="example.co.uk, shop.example.co.uk" onChange={(e) => setSites(e.target.value)} />
            <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!changed || busy === "save"} onClick={save}>Save</button>
          </div>
        </div></div>
        <div className="wl-num"><i>2</i><div>
          <h3>Add this code to every page</h3>
          <p className="wl-muted" style={{ marginBottom: 8 }}>Give it to whoever looks after your website. It should load only after a visitor accepts your cookie banner.</p>
          {tracker.snippet ? <code>{tracker.snippet}</code> : null}
          <div className="wl-line"><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!tracker.snippet} onClick={() => run("copy", () => navigator.clipboard.writeText(tracker.snippet), "Code copied.")}><Copy size={14} /> Copy code</button></div>
        </div></div>
        <div className="wl-num"><i>3</i><div>
          <label className="wl-switch">
            <h3>Collect answers from forms already on your site</h3>
            <input type="checkbox" role="switch" checked={!!tracker.capture_forms} disabled={!tracker.domains?.length || busy === "forms"} onChange={(e) => collect(e.target.checked)} />
          </label>
          <p className="wl-muted">Keep the forms you have. When someone sends one with their email address, you get a copy under People and a new lead, and their earlier visits get their name.</p>
          <p className="wl-muted" style={{ marginTop: 6 }}>Forms that ask for a password or card are never read. Say in your privacy notice that form answers are shared with us.</p>
          {tracker.capture_forms ? <div className="wl-line"><button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onView("inbound_forms")}>See forms found</button></div> : null}
          {!tracker.domains?.length ? <p className="wl-muted" style={{ marginTop: 6 }}>Save your websites first.</p> : null}
        </div></div>
        <div className="wl-num"><i>4</i><div>
          <h3>{views ? `Working: ${views.toLocaleString("en-GB")} page views in the last 30 days` : "Waiting for the first visit"}</h3>
          <p className="wl-muted">{views ? "New visits appear under People." : "Open your website once the code is added, then check again."}</p>
          <div className="wl-line">
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy === "check"} onClick={() => run("check", check, "Checked just now.")}><RefreshCw size={14} /> Check again</button>
            {views ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onView("website_leads")}>See people</button> : null}
          </div>
        </div></div>
      </div>
      <div className="ui-card wl-know">
        <h3 style={{ fontSize: 14.5, fontWeight: 600 }}>Who you will see</h3>
        <div><UserCheck size={16} aria-hidden="true" /><p><b>People you emailed</b> are named when they open your site from one of your campaign emails.</p></div>
        <div><Users size={16} aria-hidden="true" /><p><b>People who fill in a form</b> on your site are named, with the pages they opened before, once step 3 is on.</p></div>
        <div><Eye size={16} aria-hidden="true" /><p><b>Everyone else</b> is counted, without a name.</p></div>
        <div><ShieldCheck size={16} aria-hidden="true" /><p><b>For visits, no IP address is kept.</b> A visitor id is stored in their browser.</p></div>
        <div><FileText size={16} aria-hidden="true" /><p><b>Want names from new visitors?</b> Collect the forms you have, or make a new one here.</p></div>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ justifySelf: "start" }} onClick={() => onView("inbound_forms")}>Go to forms</button>
      </div>
    </div>
  );
}
