import { ArrowRight, Smartphone, Workflow } from "lucide-react";
import React, { useEffect, useState } from "react";
import { C, FONT_BODY } from "../app/constants";
import { Loader } from "../app/Loader";
import { AppChrome } from "../app/ui";
import { api } from "../api/apiClient";
import { fmt, money } from "../team/CreditsTab";
import { navigateHash } from "../utils/route";
import { openWorkflows } from "../workflows/openWorkflows";
import { APPS } from "./apps";
import { HomeSteps } from "./HomeSteps";
import { NextStep, openStep, saveStepsChoice, stepsChoice } from "./OnboardingChecklist";
import { homeActivity } from "./homeActivity";
import { homeHeading, homeMode, homeTodo, nextFirstStep, quickStart } from "./homeNext";
import { meetingsAhead } from "../plugins/leadgen/pageNext";
import { isRegionalManagerOnly } from "../plugins/leadgen/team/teamLogic";
import { settingsHashForTeam } from "./settingsPages";
import { BillingReturnBanner } from "./BillingReturnBanner";
import { BrandLockup } from "./BrandMark";
import { UserProfileMenu } from "./PluginHub";
import { SearchButton } from "./CommandPalette";
import { planName } from "./planName";
import { InstallStepsSheet } from "../components/InstallSteps";
import { useShowInstallSteps } from "../components/installState";
import { useBodyClass, usePhone } from "../components/usePhone";

const LIVE_PLAN = ["active", "past_due", "trialing"];
const head = { fontFamily: FONT_BODY, fontSize: 15, fontWeight: 600, color: C.textInk, margin: 0 };
const pad = { padding: "14px 18px" };
const rowLine = { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "10px 16px", padding: "13px 18px", borderTop: `1px solid ${C.borderLight}` };
const small = { fontSize: 13, color: C.slate, lineHeight: 1.45 };

// A person's first visit is a hello; after that, the time of day.
const greeting = (firstName, needsName, firstVisit, hour = new Date().getHours()) => {
  const named = firstName && !needsName;
  if (firstVisit) return named ? `Hi, ${firstName}` : "Hi there";
  const part = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  return named ? `${part}, ${firstName}` : part;
};
const todayWords = () => new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

// What a card or tile says about an app, in plain words (plan 13, 3.3). An app you have: its credits, or its plan. Running out is
// amber with a way to top up, not red. An app you haven't added is an offer in neutral colours, never "Out of credits".
export function appStatus(state, unit) {
  const { wallet, plan, from, vat = "" } = state || {};
  const left = wallet ? Math.max(wallet.balance, 0) : 0;
  if (plan) {
    if (wallet && wallet.empty) return { text: "Out of credits: top up to carry on", tone: "amber" };
    if (left > 0) return { text: `${fmt(left)} ${unit} left`, tone: wallet.low ? "amber" : "ink" };
    return { text: planName(plan.name), tone: "ink" };
  }
  if (!wallet && !from) return null; // nothing known (not an admin): just the app
  if (left > 0 && !wallet.empty) return { text: `${fmt(left)} ${unit} left to try it`, tone: "muted" };
  if (from) return { text: `From ${money(from.priceUsdCents, from.currency)}/month${vat}`, tone: "muted" };
  return { text: "Not added yet", tone: "muted" };
}
const TONE = { ink: C.textInk, amber: C.amber, muted: C.slate };

function AppIcon({ app, quiet, size = 36 }) {
  const Icon = app.icon;
  return (
    <span aria-hidden="true" style={{ width: size, height: size, borderRadius: 9, flex: "none", display: "inline-flex", alignItems: "center", justifyContent: "center", background: quiet ? C.paperSoft : `color-mix(in srgb, ${app.accent} 12%, transparent)` }}>
      <Icon size={size / 2} color={quiet ? C.slate : app.accent} />
    </span>
  );
}

// One app. An app the company has: its plan, its credits and Open (Top up when it is out). One it hasn't added is a quiet offer: See
// plans, or try it first.
function AppRow({ app, state, unit, offer, main, onOpen, onPlans }) {
  const said = appStatus(state, unit);
  const status = said && state.plan && said.text === planName(state.plan.name) ? null : said; // the plan's name is already beside the app's
  const empty = state.plan && state.wallet?.empty;
  return (
    <div style={rowLine}>
      <AppIcon app={app} quiet={offer} />
      <div style={{ flex: "1 1 200px", minWidth: 0 }}>
        <div style={{ fontSize: 14, fontWeight: 600, color: C.textInk }}>
          {app.name} <span style={{ fontWeight: 400, color: C.slate }}>· {app.role}</span>
          {state.plan ? <span style={{ marginLeft: 8, fontSize: 11.5, fontWeight: 600, borderRadius: 999, padding: "2px 8px", whiteSpace: "nowrap", color: C.slate, background: C.paperSoft }}>{planName(state.plan.name)}</span> : null}
        </div>
        <div style={small}>{app.blurb}</div>
      </div>
      {status ? <span style={{ fontSize: 13, fontWeight: 500, fontVariantNumeric: "tabular-nums", color: TONE[status.tone] }}>{status.text}</span> : null}
      {offer ? (
        <>
          <button type="button" className="ui-btn ui-btn--ghost" aria-label={`Try ${app.name} first`} onClick={onOpen}>Try it first</button>
          <button type="button" className="ui-btn ui-btn--secondary" aria-label={`See plans for ${app.name}`} onClick={onPlans}>See plans</button>
        </>
      ) : (
        <button type="button" className={`ui-btn ui-btn--${main ? "primary" : "secondary"}`} aria-label={`${empty ? "Top up" : "Open"} ${app.name}`} onClick={empty ? onPlans : onOpen}>{empty ? "Top up" : "Open"}</button>
      )}
    </div>
  );
}

// What needs the person today, most pressing first. Only the first has a green button.
export function TodoCard({ todo, onGo }) {
  return (
    <section className="ui-card" aria-label="Needs you today" style={{ overflow: "hidden" }}>
      {todo.map((t, i) => (
        <div key={t.key} style={{ ...rowLine, borderTop: i ? rowLine.borderTop : 0 }}>
          <div style={{ flex: "1 1 240px", minWidth: 0, overflowWrap: "anywhere" }}>
            <div style={{ fontSize: 14, fontWeight: 600, color: C.textInk }}>{t.what}</div>
            {t.why ? <div style={small}>{t.why}</div> : null}
          </div>
          <button type="button" className={`ui-btn ui-btn--${i ? "secondary" : "primary"}`} aria-label={`${t.button}: ${t.what}`} onClick={() => onGo(t.href)}>{t.button}</button>
        </div>
      ))}
    </section>
  );
}

// The numbers behind the page, each one opening what it counts.
function Numbers({ items, onGo, onPick }) {
  return (
    <section className="ui-card" style={{ ...pad, minWidth: 0 }}>
      <h2 style={{ ...head, marginBottom: 6 }}>At a glance</h2>
      {items.map((t) => (
        <button key={t.key} type="button" onClick={() => (t.href ? onGo(t.href) : onPick(t.app))}
          style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", width: "100%", display: "flex", justifyContent: "space-between", gap: 12, padding: "7px 0", borderBottom: `1px solid ${C.borderLight}`, fontSize: 13.5, color: C.slate }}
          onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) e.currentTarget.style.outline = `2px solid ${C.cobalt}`; }} onBlur={(e) => { e.currentTarget.style.outline = "none"; }}>
          <span>{t.label.charAt(0).toUpperCase() + t.label.slice(1)}</span>
          <b style={{ fontWeight: 600, color: C.textInk, fontVariantNumeric: "tabular-nums" }}>{t.value}</b>
        </button>
      ))}
    </section>
  );
}

function Meetings({ rows, onOpen }) {
  return (
    <section className="ui-card" style={{ ...pad, minWidth: 0 }}>
      <h2 style={{ ...head, marginBottom: 6 }}>Next meetings</h2>
      {rows.length ? rows.slice(0, 3).map((m) => (
        <div key={m.id} style={{ display: "flex", justifyContent: "space-between", gap: 12, padding: "7px 0", borderBottom: `1px solid ${C.borderLight}`, fontSize: 13.5, color: C.textInk }}>
          <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>{m.prospect || m.attendee || "Meeting"}</span>
          <span style={{ color: C.slate, whiteSpace: "nowrap" }}>{shortDay(m.date)}, {m.time}</span>
        </div>
      )) : <div style={small}>Nothing is booked yet.</div>}
      <button type="button" className="ui-btn ui-btn--secondary" style={{ marginTop: 12 }} onClick={onOpen}>Open calendar</button>
    </section>
  );
}
const shortDay = (iso) => { const d = new Date(`${iso}T12:00`); return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };

// Phone Home: the three apps as large tiles, two on top and one centred below, on one screen with
// nothing to scroll. The tiles keep one order (they do not shuffle once plans load under a finger about to tap).
// Above them is the one thing to do next, if there is one. Each tile opens its app; plans and credits are in the profile menu and inside the app.
function PhoneHome({ operator, firstName, needsName, firstVisit, apps, statusOf, onPick, menuProps, next }) {
  const [installOpen, setInstallOpen] = useState(false);
  const installable = useShowInstallSteps();
  useBodyClass("phone-home-on");
  return (
    <div className="phone-home" style={{ display: "flex", flexDirection: "column", background: C.paper, fontFamily: FONT_BODY }}>
      <AppChrome />
      <header style={{ height: 56, flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, padding: "0 16px", background: C.surface, borderBottom: `1px solid ${C.border}` }}>
        <BrandLockup size={28} />
        <UserProfileMenu operator={operator} compact {...menuProps} />
      </header>
      <main style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", padding: "20px 16px calc(16px + env(safe-area-inset-bottom))", boxSizing: "border-box" }}>
        <h1 style={{ fontWeight: 600, fontSize: 22, color: C.ink, letterSpacing: "-0.02em", margin: 0 }}>
          {greeting(firstName, needsName, firstVisit)}
        </h1>
        <p style={{ fontSize: 15, color: C.slate, margin: "4px 0 0" }}>{firstVisit ? "Good to have you here. Pick an app to get started." : "Choose an app to open."}</p>
        <BillingReturnBanner />
        {next ? (
          <button type="button" onClick={next.go} style={{ all: "unset", boxSizing: "border-box", cursor: "pointer", display: "flex", alignItems: "center", gap: 10, minHeight: 52, marginTop: 14, padding: "8px 14px", borderRadius: 12, background: C.cobaltSoft }}>
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: "block", fontSize: 15, fontWeight: 600, color: C.ink }}>Next: {next.label}</span>
              {next.more ? <span style={{ display: "block", fontSize: 13, color: C.slate }}>{next.more}</span> : null}
            </span>
            <ArrowRight size={18} color={C.cobalt} aria-hidden="true" />
          </button>
        ) : null}
        <div className="home-triangle">
          {apps.map((app, i) => {
            const Icon = app.icon;
            const status = statusOf(app);
            return (
              <button key={app.id} type="button" className={i === 2 ? "home-tile home-tile--base" : "home-tile"} onClick={() => onPick(app.id)} style={{ "--accent": app.accent }}>
                <span className="home-tile-icon" style={{ background: `color-mix(in srgb, ${app.accent} 10%, transparent)` }}>
                  <Icon size={28} color={app.accent} />
                </span>
                <span style={{ fontSize: 18, fontWeight: 700, color: C.ink }}>{app.name}</span>
                <span style={{ fontSize: 14, color: C.slate }}>{app.role}</span>
                {status ? <span style={{ fontSize: 13, fontWeight: 500, color: status.tone }}>{status.text}</span> : null}
              </button>
            );
          })}
        </div>
        {installable ? (
          <button type="button" onClick={() => setInstallOpen(true)} style={{ minHeight: 48, border: `1px solid ${C.border}`, borderRadius: 12, background: C.surface, color: C.cobalt, fontFamily: FONT_BODY, fontSize: 15, fontWeight: 600, display: "flex", alignItems: "center", justifyContent: "center", gap: 8, cursor: "pointer" }}>
            <Smartphone size={18} /> Get the app on your phone
          </button>
        ) : null}
        <InstallStepsSheet open={installOpen} onClose={() => setInstallOpen(false)} />
      </main>
    </div>
  );
}

// Home: the apps of the suite side by side. The ones the organisation has a plan for come first;
// the others can be opened to try and added at any time.
export function AppHome({ operator, onPick, onLogout, commonAi, onOpenCommonAi, onOpenProfileSettings, onOpenSettings }) {
  const phone = usePhone();
  // Plans and credits are for admins; everyone else simply sees the apps.
  const [billing, setBilling] = useState(operator?.is_admin ? undefined : null);
  useEffect(() => {
    if (!operator?.is_admin) return;
    api.getBillingOverview().then(setBilling).catch(() => setBilling(null));
  }, [operator]);

  // What is happening in each app, for everyone (the server leaves out apps the company doesn't have). undefined: still loading.
  const [today, setToday] = useState(undefined);
  const [actions, setActions] = useState(undefined);
  const [meetings, setMeetings] = useState(null);
  const managerOnly = isRegionalManagerOnly(operator); // sees Team activity and nothing else in Leads
  useEffect(() => {
    if (!operator) return;
    api.getToday().then(setToday).catch(() => setToday(null));
    if (managerOnly) { setActions(null); return; }
    api.getNextActions(3).then(setActions).catch(() => setActions(null));
    api.getMeetings().then((r) => setMeetings(Array.isArray(r) ? r : null)).catch(() => setMeetings(null));
  }, [operator, managerOnly]);

  // The first steps, for admins, who are the ones who can do them.
  const [onboarding, setOnboarding] = useState(operator?.is_admin ? undefined : null);
  const [choice, setChoice] = useState(() => stepsChoice(operator?.org_id));
  useEffect(() => {
    if (!operator?.is_admin) return;
    api.getOnboarding().then(setOnboarding).catch(() => setOnboarding(null));
  }, [operator]);
  const choose = (value) => { saveStepsChoice(operator.org_id, value); setChoice(value); };

  const held = billing && LIVE_PLAN.includes(billing.subscription.status) ? billing.subscription.plans : {};
  const stateOf = (app) => {
    if (!billing) return {};
    const onSale = billing.stripeReady && app.plans ? billing.plans.filter((p) => p.wallet === app.wallet) : [];
    const monthly = onSale.filter((p) => p.kind === "plan").sort((a, b) => a.priceUsdCents - b.priceUsdCents);
    return { wallet: billing.wallets.find((w) => w.key === app.wallet), plan: billing.plans.find((p) => p.id === held[app.wallet]), from: monthly[0], canBuy: onSale.length > 0, vat: billing.taxAdded ? " + VAT" : "" };
  };
  const unitOf = (app) => (app.wallet === "voice" && billing?.rates.voice_minute?.credits === 1 ? "minutes of calls" : "credits");
  const mine = APPS.filter((app) => stateOf(app).plan);
  const rest = APPS.filter((app) => !mine.includes(app));
  const firstName = String(operator?.name || "").trim().split(/\s+/)[0];
  // A name that is only the login (admin, the username) is not a real name: ask for one.
  const needsName = !firstName || [operator?.username, "admin", "administrator"].some((n) => n && firstName.toLowerCase() === String(n).toLowerCase());

  const firstVisit = Boolean(operator?.first_visit);

  const menuProps = { onLogout, commonAi, onOpenCommonAi, onOpenProfileSettings, onOpenSettings };
  const statusOf = (app) => {
    const st = appStatus(stateOf(app), unitOf(app) === "credits" ? "credits" : "minutes");
    return st ? { text: st.text.split(":")[0], tone: TONE[st.tone] } : null; // a tile has room for the first half only
  };
  const go = (to) => navigateHash(String(to).startsWith("team:") ? settingsHashForTeam(String(to).slice(5)) : to);
  const loading = today === undefined || actions === undefined || onboarding === undefined || billing === undefined;
  const todo = loading ? [] : homeTodo({ today, actions, empty: mine.filter((app) => stateOf(app).wallet?.empty) });
  const step = choice === "1" ? null : nextFirstStep(onboarding?.steps);
  if (phone) {
    const next = todo.length ? { label: todo[0].what, more: todo.length > 1 ? `Then ${todo.length - 1} more` : todo[0].why, go: () => go(todo[0].href) }
      : step && !loading ? { label: step.label, more: `${onboarding.done} of ${onboarding.total} first steps done`, go: () => openStep(step, go) } : null;
    return <PhoneHome next={next} operator={operator} firstName={firstName} needsName={needsName} firstVisit={firstVisit} apps={APPS} statusOf={statusOf} onPick={onPick} menuProps={menuProps} />;
  }

  const activity = homeActivity(today);
  const mode = loading ? "" : homeMode({ onboarding, skipped: Boolean(choice), todo });
  const heading = homeHeading(todo, { known: Boolean(today && actions && activity.items.length), hasApps: mine.length > 0 });
  const starts = managerOnly ? [] : quickStart(Object.keys(activity.byApp));
  const showMeetings = Boolean(meetings) && !managerOnly && Boolean(activity.byApp.leadgen || activity.byApp.voice);
  const yours = mine.length ? mine : rest;
  const calm = mode === "today" && !todo.length; // nothing to do: the green button is the first shortcut, or the first app
  return (
    <div style={{ minHeight: "100vh", background: C.paper, fontFamily: FONT_BODY }}>
      <AppChrome />
      <header style={{ height: 60, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, padding: "0 clamp(16px, 4vw, 32px)", background: C.surface, borderBottom: `1px solid ${C.border}` }}>
        <BrandLockup size={30} />
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <SearchButton />
          <UserProfileMenu operator={operator} {...menuProps} />
        </div>
      </header>

      <main style={{ width: "100%", maxWidth: 924, boxSizing: "border-box", margin: "0 auto", padding: "clamp(20px, 4vw, 32px) clamp(16px, 4vw, 32px) 64px", display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 18 }}>
        <p style={{ fontSize: 13.5, color: C.slate, margin: 0 }}>
          {greeting(firstName, needsName, firstVisit)} · {todayWords()}
          {needsName && onOpenProfileSettings ? <> · <button type="button" onClick={onOpenProfileSettings} style={{ all: "unset", cursor: "pointer", color: C.cobalt, fontWeight: 500 }}>Add your name</button></> : null}
        </p>
        <BillingReturnBanner />

        {loading ? <Loader compact label="Loading your day" /> : mode === "steps" ? <HomeSteps data={onboarding} onGo={go} onSkip={() => choose("skip")} /> : (
          <>
            <div>
              <h1 style={{ fontSize: 26, lineHeight: 1.3, fontWeight: 600, letterSpacing: "-0.018em", color: C.ink, margin: 0 }}>{heading.title}</h1>
              {heading.line ? <p style={{ fontSize: 14, color: C.slate, margin: "2px 0 0" }}>{heading.line}</p> : null}
            </div>
            {todo.length ? <TodoCard todo={todo} onGo={go} /> : null}
            {step ? <NextStep data={onboarding} onGo={go} onHide={() => choose("1")} /> : null}
            {starts.length ? (
              <section aria-label="Quick start" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
                <h2 style={{ ...head, marginRight: 6 }}>Quick start</h2>
                {starts.map((q, i) => <button key={q.label} type="button" className={`ui-btn ui-btn--${calm && !i ? "primary" : "secondary"}`} onClick={() => go(q.href)}>{q.label}</button>)}
              </section>
            ) : null}
            {activity.items.length || showMeetings ? (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 300px), 1fr))", gap: 16, alignItems: "start" }}>
                {activity.items.length ? <Numbers items={activity.items} onGo={go} onPick={onPick} /> : null}
                {showMeetings ? <Meetings rows={meetingsAhead(meetings)} onOpen={() => go(activity.byApp.leadgen ? "#/leadgen/meeting_hours" : "#/voice/schedule")} /> : null}
              </div>
            ) : null}
          </>
        )}

        <section className="ui-card" aria-label="Your apps" style={{ overflow: "hidden" }}>
          <h2 style={{ ...head, ...pad }}>{mine.length ? "Your apps" : "Apps"}</h2>
          {yours.map((app, i) => <AppRow key={app.id} app={app} state={stateOf(app)} unit={unitOf(app)} main={calm && !starts.length && !i} onOpen={() => onPick(app.id)} onPlans={() => go(app.plans)} />)}
          <div style={rowLine}>
            <span aria-hidden="true" style={{ width: 36, height: 36, borderRadius: 9, flex: "none", background: C.cobaltSoft, color: C.cobalt, display: "inline-flex", alignItems: "center", justifyContent: "center" }}><Workflow size={18} /></span>
            <div style={{ flex: "1 1 200px", minWidth: 0 }}>
              <div style={{ fontSize: 14, fontWeight: 600, color: C.textInk }}>Workflows</div>
              <div style={small}>Do things automatically across your apps: when a call ends, someone replies or a meeting is booked.</div>
            </div>
            <button type="button" className="ui-btn ui-btn--secondary" aria-label="Open Workflows" onClick={() => openWorkflows({})}>Open</button>
          </div>
        </section>
        {mine.length && rest.length ? (
          <section className="ui-card" aria-label="Add to Outreach" style={{ overflow: "hidden" }}>
            <h2 style={{ ...head, ...pad }}>Add to Outreach</h2>
            {rest.map((app) => <AppRow key={app.id} app={app} state={stateOf(app)} unit={unitOf(app)} offer onOpen={() => onPick(app.id)} onPlans={() => go(app.plans)} />)}
          </section>
        ) : null}
      </main>
    </div>
  );
}
