import React, { useCallback, useEffect, useState } from "react";
import { C } from "../../tokens";
import { api } from "../../api/apiClient";
import { Spinner } from "../../app/Loader";
import { Pill, Note, card } from "../../app/ui";
import { Pager } from "../../components/Pager";
import { Avatar, CompanyAvatar } from "./FindLeadsParts";
import { asAccount } from "./FindLeadsView";
import { AccountCard, CompanyDetails, ContactCard, DuplicateNotice, FilingsTab, NETS, NextStep, OfficerRow, useContactPoints } from "./CompanyPageParts";
import { FoldSection, Section, sectionCard } from "./Section";
import { askList } from "./Dialogs";
import { GoogleView } from "./GoogleView";
import { AccessNotice } from "./AccessNotice";
import { isOutsideAccess } from "./accessLogic";
import { OrgChart } from "./OrgChart";
import { PersonPage } from "./PersonPage";
import { PickOptions, SOCIAL } from "./PickOptions";
import { ArrowLeft, Bot, Check, Plus, Search, StickyNote } from "lucide-react";
import { SIGNAL_TONES, STATUS_PILL, TABS, activityRows, contactRows, niceName, orderSignals, peopleCount, personMeta, sameOfficer, personName, shortDate } from "./companyLogic";
import { announceCreditsChanged, useRatePrice } from "./CreditsChip";
import { JourneyControl, ProfileTabs, TabPanel, useProfileTab } from "./ProfileLayout";
import { LatestNote, NotesTab, useNotes } from "./Notes";
import { LeadActivity } from "./LeadActivity";
import { WhereFrom } from "./WhereFrom";
import { SearchedMark } from "./SearchedMark";
import { nextTarget } from "./summaryLogic";
import { onCompanyChanged } from "../../api/companySync";
import { ResearchTab } from "./accounts/ResearchFindings";

// The register-led tabs, then Research (only on full pages, never in a side panel), the team's notes and activity.
const PAGE_TABS = [...TABS.filter(([k]) => k !== "activity"), ["research", "Research"], ["notes", "Notes"], ...TABS.filter(([k]) => k === "activity")];
const TAB_TIPS = { research: "Look the company up on the web: fill in missing details, get a summary your AI uses, and see what was found", overview: "Why now, in plain words, and who to speak to", people: "Directors, officers and owners on the register", filings: "Filing dates and previous names", notes: "Notes your team wrote on this company. Everyone in your organisation sees them", activity: "Call, email or book a meeting, set the stage, and see everything that has happened" };

const small = { fontSize: 12.5, color: C.slate, lineHeight: 1.45 };
const row = { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" };
const chip = { fontSize: 12, fontWeight: 500, color: C.textInk, background: C.paperSoft, borderRadius: 999, padding: "3px 10px", display: "inline-flex", alignItems: "center", gap: 5 };
const CSS = `
.cpg-cols{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:16px;align-items:start}
.cpg-col{display:grid;grid-template-columns:minmax(0,1fr);gap:16px;min-width:0}
@media (max-width:1100px){.cpg-cols{grid-template-columns:minmax(0,1fr)}}
`;
const PEOPLE_PER_PAGE = 10;
const TONE = { green: { bg: C.successBg, ink: C.successInk }, amber: { bg: C.warningBg, ink: C.warningInk }, blue: { bg: C.infoBg, ink: "#1e40af" }, red: { bg: C.dangerBg, ink: C.dangerInk } };
const KIND_WORDS = { email: "Email", call: "Call", meeting: "Meeting", post: "Post", note: "Note", status: "Update" };

const personCard = (o) => ({ key: `officer:${o.name}`, kind: "officer", name: `${o.first_name} ${o.last_name}`.trim(), raw: o, role: o.role || "Officer", meta: personMeta(o), reason: o.reason || "", alsoOwner: false, ownership: "" });


// The people on the register, one row each, with the reason they are worth a look and a way to find their email.
function People({ c, onFindEmail, onOpenPerson, found, onOverview }) {
  const [view, setView] = useState("chart");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const { officers, leavers, read, from_registry: fromRegistry, controllers } = c.people;
  const alsoDirector = (p) => sameOfficer(p, officers);
  const hasPeople = officers.length > 0 || controllers.length > 0;
  const q = query.trim().toLowerCase();
  const people = officers.filter((o) => !q || `${o.first_name} ${o.last_name} ${o.role}`.toLowerCase().includes(q));
  const owners = controllers.filter((p) => !q || `${p.name} ${p.controls.join(" ")} owner`.toLowerCase().includes(q));
  const pageRows = people.slice((page - 1) * PEOPLE_PER_PAGE, page * PEOPLE_PER_PAGE);
  if (!hasPeople) {
    return <div style={{ ...sectionCard, ...small, padding: "16px 18px" }}>{!fromRegistry ? "This kind of organisation has no directors on the public register." : read ? "The register lists no current officers for this company." : "The people on the register haven't been read yet."}</div>;
  }
  return (
    <>
      <div style={{ ...row, gap: 10 }}>
        <div role="group" aria-label="How to show people" style={{ display: "inline-flex", gap: 2, padding: 3, borderRadius: 9, background: C.paperSoft }}>
          {[["chart", "Org chart"], ["list", "List"]].map(([k, w]) => (
            <button key={k} type="button" aria-pressed={view === k} title={k === "chart" ? "Show the people as an org chart" : "Show the people as a list"} onClick={() => setView(k)}
              style={{ all: "unset", cursor: "pointer", padding: "5px 12px", borderRadius: 7, fontSize: 13, fontWeight: 600, color: view === k ? C.ink : C.slate, background: view === k ? C.surface : "transparent", boxShadow: view === k ? "0 1px 2px rgba(0,0,0,.12)" : "none" }}>{w}</button>
          ))}
        </div>
        <label style={{ position: "relative", flex: "0 1 280px", minWidth: 0 }}>
          <Search size={14} color={C.slate} aria-hidden="true" style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)" }} />
          <input className="ui-input" type="search" value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }} placeholder="Find a person or role" aria-label="Find a person or role" style={{ width: "100%", boxSizing: "border-box", paddingLeft: 30 }} />
        </label>
      </div>
      {view === "chart" ? <div style={{ ...sectionCard, padding: 18 }}><OrgChart c={c} query={query} onOpenPerson={onOpenPerson} onOverview={onOverview} /></div> : null}
      {view === "list" && officers.length ? (
        <Section title="Directors and officers" sub="verified from the register" flush>
          {pageRows.map((o, i) => <OfficerRow key={o.name} c={c} o={o} first={i === 0} found={found} detail={personMeta(o)} onFindEmail={onFindEmail} onOpen={(x) => onOpenPerson(personCard(x))} />)}
          {!people.length ? <div style={{ ...small, padding: "16px 18px" }}>Nobody matches that.</div> : null}
          {people.length > PEOPLE_PER_PAGE ? <Pager page={page} size={PEOPLE_PER_PAGE} total={people.length} shown={pageRows.length} onPage={setPage} unit="People" /> : null}
        </Section>
      ) : null}
      {view === "list" && owners.length ? (
        <Section title="Who owns or controls it" flush>
          {owners.map((p, i) => (
            <div key={p.name} style={{ display: "flex", gap: 12, alignItems: "center", padding: "12px 18px", borderTop: i ? `1px solid ${C.borderLight}` : "none" }}>
              <Avatar name={personName(p.name).replace(/^(mr|mrs|ms|miss|dr|sir|dame|prof)\b\.?\s*/i, "")} size={36} />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 13.5, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{p.name}</div>
                <div style={small}>{[...p.controls, p.since ? `since ${p.since.slice(0, 4)}` : "", p.nationality, p.country_of_residence ? `lives in ${p.country_of_residence}` : "", alsoDirector(p) ? "also a director" : ""].filter(Boolean).join(" · ")}</div>
              </div>
            </div>
          ))}
        </Section>
      ) : null}
      {leavers.length ? <div style={small}>Left in the last year: {leavers.map((l) => `${personName(l.name)} (${l.role}, ${shortDate(l.resigned_on)})`).join("; ")}</div> : null}
    </>
  );
}

export function CompanyPage({ id, store, onBack, onGo, onAskAi, onOpenJourney, backLabel = "Back to results" }) {
  const [c, setC] = useState(null);
  const [err, setErr] = useState("");
  const [denied, setDenied] = useState(false); // the server said this company is outside the account's areas
  const [tab, setTab] = useProfileTab("company", PAGE_TABS.map(([k]) => k), "overview");
  const notesApi = useNotes({ companyId: id });
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState({ text: "", error: false });
  const [found, setFound] = useState({});
  const socialPrice = useRatePrice("lead_social");
  const [pick, setPick] = useState(null); // {kind, person, options}: a lookup that was not sure, waiting for the person to choose
  const [waiting, setWaiting] = useState({}); // kind -> the matches the person has not chosen from yet
  const [person, setPerson] = useState(null); // the person whose own page is open
  const [li, setLi] = useState(""); // the network being looked up
  const [journeyAsk, setJourneyAsk] = useState(0); // bumped to open the email campaign menu
  const points = useContactPoints(id, c ? `${c.contact.phone.value}|${c.contact.email.value}|${c.contact.website.value}|${JSON.stringify(c.links || {})}` : "");

  const load = useCallback(async () => {
    try { const r = await api.companyProfile(id); setC(r.company); setErr(""); setDenied(false); } catch (e) { setErr(e.message || "Couldn't open this company."); setDenied(isOutsideAccess(e)); }
  }, [id]);
  useEffect(() => { setC(null); setFound({}); setMsg({ text: "", error: false }); load(); }, [id, load]);
  useEffect(() => onCompanyChanged((d) => { if ((d.ids || []).includes(id)) load(); }), [id, load]); // changed from the drawer, a row or a check run: read it again

  if (!c) {
    return (
      <div style={{ display: "grid", gap: 12 }}>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ justifySelf: "start", marginLeft: -8, color: C.slate }} onClick={onBack}><ArrowLeft size={14} /> {backLabel}</button>
        {err && denied ? <AccessNotice message={err} /> : err ? <Note error>{err}</Note> : <div role="status" style={{ ...card, display: "flex", gap: 10, alignItems: "center" }}><Spinner size={16} /> Reading what we hold, and the register's people. This takes a few seconds the first time.</div>}
      </div>
    );
  }

  const name = niceName(c.name);
  const contacts = contactRows(c.contact);
  const signals = orderSignals(c.signals);
  const first = c.sic[0];
  const say = (text, error = false) => setMsg({ text, error });
  const find = async (kind) => {
    if (waiting[kind]) { setPick({ kind, person: "", anchor: kind, options: waiting[kind] }); return; }
    setBusy(kind);
    try { const r = await api.findCompanyWebsite(c.id, kind); if (r.charged) announceCreditsChanged(); if (!r.found) { setPick({ kind, person: "", anchor: kind, options: r.options || [] }); if ((r.options || []).length) setWaiting((w) => ({ ...w, [kind]: r.options })); } say(r.found ? `Found the ${kind}${r.source === "deep" ? " with the deep web search" : r.source === "web" ? " with the web search" : ""}.${r.charged ? " Credits used for this find." : ""}` : r.note || "Nothing found. Nothing was charged."); await load(); } catch (e) { say(e.message || "The lookup didn't finish. Nothing was charged.", true); }
    setBusy("");
  };
  // Opens everything our registry holds for this company. Free, once. It never searches for anything.
  const open = async () => {
    setBusy("open");
    try { await api.revealMany([c.id]); say("Opened what we hold. It stays visible from now on."); await load(); } catch (e) { say(e.message || "Couldn't open that.", true); }
    setBusy("");
  };
  const findNetwork = async (network) => {
    if (waiting[network]) { setPick({ kind: network, person: "", anchor: network, options: waiting[network] }); return; }
    setLi(network);
    try {
      const r = await api.findSocial(c.id, network);
      if (r.charged) announceCreditsChanged();
      if (!r.found) { setPick({ kind: network, person: "", anchor: network, options: r.options || [] }); if ((r.options || []).length) setWaiting((w) => ({ ...w, [network]: r.options })); }
      say(r.found ? `Found the ${NETS[network]}.` : (r.options || []).length ? "Pick the right one from the closest matches." : r.note || "Nothing confirmed yet. Add details and search again.");
      await load();
    } catch (e) { say(e.message || "The lookup didn't finish. Try again later.", true); }
    setLi("");
  };
  const dropNetwork = async (network) => {
    setLi(network);
    try {
      await api.chooseContact(c.id, { kind: network, value: c.links[network], action: "reject" });
      say(`Removed. That ${NETS[network]} won't be offered again for this company. Search again to look for the right one.`);
      await load();
    } catch (e) { say(e.message || "Couldn't remove that. Try again.", true); }
    setLi("");
  };
  const findPersonLinkedin = async (o) => {
    const key = `li:${o.name}`;
    if ((found[key]?.options || []).length) { setPick({ kind: "linkedin", person: `${o.first_name} ${o.last_name}`.trim(), names: { first_name: o.first_name, last_name: o.last_name }, anchor: key, options: found[key].options }); return; }
    setFound((m) => ({ ...m, [key]: { busy: true } }));
    try {
      const r = await api.findLinkedin(c.id, { first_name: o.first_name, last_name: o.last_name });
      if (r.charged) announceCreditsChanged();
      if (!r.found) setPick({ kind: "linkedin", person: `${o.first_name} ${o.last_name}`.trim(), names: { first_name: o.first_name, last_name: o.last_name }, anchor: key, options: r.options || [] });
      setFound((m) => ({ ...m, [key]: r.found ? { url: r.url } : (r.options || []).length ? { options: r.options } : { none: true, note: r.note || "" } }));
      if (r.found) await load();
    } catch (e) { setFound((m) => ({ ...m, [key]: { error: e.message || "Couldn't look that up." } })); }
  };
  const save = async (list = "Unsorted") => {
    setBusy("save");
    try {
      const card_ = { id: c.id, name: c.name, website: c.contact.website.value, phone: c.contact.phone.value, email: c.contact.email.value, industry: first ? first.text : "", region: c.region, registration_number: c.registration_number, status: c.status, postcode: c.postcode };
      if (await store.save([asAccount(card_)], list, { quiet: true })) {
        store.toast(`Saved to ${list}.`);
        await load();
      }
    } catch (e) { store.toast(e.message || "Couldn't save it."); }
    setBusy("");
  };
  const saveToList = async () => {
    const list = await askList({ title: `Save ${name}`, confirm: "Save" });
    if (list) await save(list);
  };
  const findEmail = async (o) => {
    setFound((m) => ({ ...m, [o.name]: { busy: true } }));
    try {
      const r = await api.findPersonEmail(c.id, { name: o.name, first_name: o.first_name, last_name: o.last_name });
      if (r.charged) announceCreditsChanged();
      setFound((m) => ({ ...m, [o.name]: r.found ? { email: r.email, status: r.verification_status } : { none: true } }));
    } catch (e) { setFound((m) => ({ ...m, [o.name]: { error: e.message || "Couldn't look that up." } })); }
  };

  const pickEl = pick ? <PickOptions key={pick.anchor} kind={pick.kind} company={name} options={pick.options} anchorKey={pick.anchor} onClose={() => setPick(null)}
    onRetry={async (hint) => {
      const k = pick.kind;
      const r = pick.names ? await api.findLinkedin(c.id, { ...pick.names, hint })
        : SOCIAL.includes(k) ? await api.findSocial(c.id, k, hint) : await api.findCompanyWebsite(c.id, k, hint);
      const matches = !r.found && (r.options || []).length ? r.options : [];
      setWaiting((w) => ({ ...w, [k]: matches.length ? matches : null }));
      if (pick.anchor?.startsWith("li:")) setFound((m) => ({ ...m, [pick.anchor]: r.found ? { url: r.url } : matches.length ? { options: matches } : { none: true } }));
      if (r.found) { say(`Found the ${k === "website" ? "website" : (NETS[k] || k)}.`); await load(); }
      return { done: Boolean(r.found), options: matches };
    }}
    onPick={async (o) => {
      const picked = await api.chooseContact(c.id, { kind: pick.kind, value: o.value, person: pick.person });
      if (picked?.charged) announceCreditsChanged();
      setWaiting((w) => ({ ...w, [pick.kind]: null }));
      if (pick.anchor?.startsWith("li:")) setFound((m) => ({ ...m, [pick.anchor]: {} }));
      say(picked?.charged ? "Saved. Credits used for this find. It will show for this company from now on." : "Saved. It will show for this company from now on.");
      await load();
    }}
    onReject={SOCIAL.includes(pick.kind) ? async (values) => {
      for (const v of values) await api.chooseContact(c.id, { kind: pick.kind, value: v, person: pick.person, action: "reject" });
      setWaiting((w) => ({ ...w, [pick.kind]: null }));
      if (pick.anchor?.startsWith("li:")) setFound((m) => ({ ...m, [pick.anchor]: { none: true } }));
      say("Noted. Those pages won't be offered again for this company.");
    } : undefined}
    onPaste={SOCIAL.includes(pick.kind) ? async (url) => {
      await api.chooseContact(c.id, { kind: pick.kind, value: url, person: pick.person, action: "paste" });
      setWaiting((w) => ({ ...w, [pick.kind]: null }));
      if (pick.anchor?.startsWith("li:")) setFound((m) => ({ ...m, [pick.anchor]: {} }));
      say("Saved. It will show for this company from now on.");
      await load();
    } : undefined} /> : null;
  if (person) {
    // the person's own page keeps the register facts fresh: the officer record is read again from the loaded company
    const live = (c.people.officers || []).find((x) => x.name === person.raw.name);
    const shown = live ? { ...person, raw: live } : person;
    return (
      <>
        {pickEl}
        <PersonPage person={shown} company={c} found={found} onBack={() => setPerson(null)} onOpenCompany={() => { setPerson(null); setTab("overview"); }}
          onFindEmail={findEmail} onFindLinkedin={findPersonLinkedin} onAskAi={onAskAi} />
      </>
    );
  }

  const next = c.next_action;
  const target = nextTarget(next);
  const startNext = !target ? null : () => { if (next.key === "email") setJourneyAsk((n) => n + 1); else setTab(target.tab); };
  const openOfficer = (o) => setPerson(personCard(o));
  const whyNow = (
    <Section title="Why now" sub={signals.length ? `${signals.length} ${signals.length === 1 ? "sign" : "signs"}` : ""}>
      {signals.length ? signals.map((s) => {
        const t = TONE[SIGNAL_TONES[s.tone]] || TONE.blue;
        return <div key={s.key} style={{ background: t.bg, color: t.ink, borderRadius: 8, padding: "9px 12px", fontSize: 13, lineHeight: 1.45 }}><strong>{s.label}.</strong> {s.detail}{s.href ? <> <a href={s.href} target="_blank" rel="noopener noreferrer" style={{ color: "inherit", textDecoration: "underline" }}>{s.href_label || "Check it"}</a></> : null}</div>;
      }) : <div style={small}>Nothing stands out on the register right now.</div>}
    </Section>
  );
  const officers = c.people.officers;
  const base = `company-${c.id}`;
  const history = activityRows(c.activity);
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 12, minWidth: 0 }}>
      <style>{CSS}</style>
      {pickEl}
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ justifySelf: "start", marginLeft: -8, color: C.slate }} onClick={onBack}><ArrowLeft size={14} /> {backLabel}</button>

      <header style={{ ...sectionCard, padding: "20px 20px 0" }}>
        <div style={{ display: "flex", gap: 16, alignItems: "flex-start", flexWrap: "wrap" }}>
          <CompanyAvatar c={{ id: c.id, name: c.name, website: c.contact.website.value }} size={60} />
          <div style={{ minWidth: 0, flex: "1 1 280px" }}>
            <h2 style={{ margin: 0, fontSize: 22, lineHeight: 1.25, color: C.ink, overflowWrap: "anywhere" }}>{name}</h2>
            <div style={{ ...small, fontSize: 13.5, marginTop: 2 }}>{[first?.text, c.region ? niceName(c.region) : ""].filter(Boolean).join(" · ")}</div>
            <div style={{ ...row, gap: 6, marginTop: 10 }}>
              {c.status ? <Pill dot tone={STATUS_PILL[c.status_tone]}>{c.status}</Pill> : null}
              {[c.age, c.type, c.size ? `${c.size} company` : ""].filter(Boolean).map((x) => <span key={x} style={chip}>{x}</span>)}
              {c.saved ? <span style={{ ...chip, color: C.successInk, background: C.greenSoft }}><Check size={12} aria-hidden="true" /> {c.lists.length === 1 ? `Saved in ${c.lists[0]}` : c.lists.length ? `Saved in ${c.lists.length} lists` : "Saved"}</span> : null}
              <SearchedMark company={c} />
            </div>
            {notesApi.notes[0] ? <LatestNote note={notesApi.notes[0]} onOpen={() => setTab("notes")} style={{ marginTop: 8, maxWidth: "100%" }} /> : null}
          </div>
          <div style={row}>
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Ask the assistant why to contact this company now, and who to speak to" onClick={() => onAskAi?.(`Tell me about ${name}: why contact them now, and who to speak to.`)}><Bot size={14} aria-hidden="true" /> Ask AI</button>
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Write a note your team can see" onClick={() => setTab("notes")}><StickyNote size={14} aria-hidden="true" /> Add note</button>
            <JourneyControl compact down primary={c.saved} openKey={journeyAsk} companyId={c.id} accountId={c.lead_id || ""} companyName={name} onOpenJourney={onOpenJourney} onNewJourney={onGo ? () => onGo("outreach") : undefined} onAdded={load} />
            {c.saved ? null : <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" title="Choose a list to save this company in" disabled={busy === "save"} onClick={saveToList}>{busy === "save" ? <Spinner size={12} /> : <Plus size={14} aria-hidden="true" />} Save</button>}
          </div>
        </div>
        <ProfileTabs idBase={base} label="Company sections" value={tab} onChange={setTab} style={{ position: "static", margin: "18px -20px 0", padding: "10px 16px", borderTop: `1px solid ${C.borderLight}`, borderBottom: 0, borderRadius: "0 0 12px 12px" }}
          tabs={PAGE_TABS.map(([k, w]) => ({ id: k, label: w, tip: TAB_TIPS[k], count: k === "people" ? peopleCount(c.people) : k === "notes" ? notesApi.notes.length : 0 }))} />
      </header>

      <div className="cpg-cols" style={{ marginTop: 4 }}>
        <main style={{ minWidth: 0 }}>
          <TabPanel idBase={base} id="overview" value={tab}>
            <div className="cpg-col">
              <NextStep next={next} saved={c.saved} onStart={startNext} />
              <DuplicateNotice data={points} />
              {signals.length ? whyNow : null}
              {c.summary || c.description ? (
                <Section title="About this company">
                  {c.summary ? <div style={{ fontSize: 14, lineHeight: 1.6, maxWidth: "72ch" }}>{c.summary}</div> : null}
                  {c.description ? <div style={{ fontSize: 13.5, lineHeight: 1.55, color: C.slate, maxWidth: "72ch" }}>{c.description}</div> : null}
                  <div style={small}>Written from what we hold. Nothing here is guessed.</div>
                </Section>
              ) : null}
              {officers.length ? (
                <Section title="Who to speak to" flush sub={`${officers.length} ${officers.length === 1 ? "person" : "people"} on the register`}
                  right={<button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ color: C.cobalt }} title="Show everyone on the register" onClick={() => setTab("people")}>See all</button>}>
                  {officers.slice(0, 3).map((o, i) => <OfficerRow key={o.name} c={c} o={o} first={i === 0} found={found} onFindEmail={findEmail} onOpen={openOfficer} />)}
                </Section>
              ) : null}
              {signals.length ? null : whyNow}
            </div>
          </TabPanel>

          <TabPanel idBase={base} id="people" value={tab}>
            <div className="cpg-col"><People c={c} onFindEmail={findEmail} onOpenPerson={setPerson} found={found} onOverview={() => setTab("overview")} /></div>
          </TabPanel>

          <TabPanel idBase={base} id="filings" value={tab}>
            <div className="cpg-col"><FilingsTab c={c} /></div>
          </TabPanel>

          <TabPanel idBase={base} id="research" value={tab}>
            <Section title="Research" sub="looks this company up on the web">
              <ResearchTab flat store={store} account={store.accounts?.find((a) => (c.lead_id && a.id === c.lead_id) || a.business_record_id === c.id) || null} companyId={c.id} onSave={c.saved ? null : () => save()} />
            </Section>
          </TabPanel>

          <TabPanel idBase={base} id="notes" value={tab}>
            <Section title="Notes" sub="everyone in your organisation sees these"><NotesTab notesApi={notesApi} /></Section>
          </TabPanel>

          <TabPanel idBase={base} id="activity" value={tab}>
            {c.saved && c.lead_id ? (
              <LeadActivity cards store={store} onGoTab={setTab} find={{ text: "Use Find in Contact details on this page.", tab: "" }}
                account={{ id: c.lead_id, name, business_record_id: c.id, email: c.contact.email.value || "", phone: c.contact.phone.value || "", connection: { stage: c.stage || "new" } }} />
            ) : (
              <Section title="Activity">
                {history.map((a, i) => (
                  <div key={i} style={{ display: "flex", gap: 10, alignItems: "baseline" }}>
                    <span style={{ ...small, width: 56, flexShrink: 0 }}>{a.when}</span>
                    <span style={{ fontSize: 13.5, minWidth: 0, overflowWrap: "anywhere" }}><strong>{KIND_WORDS[a.kind] || a.kind}</strong> · {a.summary}</span>
                  </div>
                ))}
                {c.saved ? history.length ? null : <div style={small}>Nothing has happened yet. Add it to an email campaign with the button at the top.</div> : (
                  <>
                    <div style={{ fontSize: 13.5 }}>Save this company first. Then you can call, email and book meetings here, and everything that happens shows on its timeline.</div>
                    <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" style={{ alignSelf: "flex-start" }} disabled={busy === "save"} onClick={saveToList}><Plus size={14} aria-hidden="true" /> Save</button>
                  </>
                )}
              </Section>
            )}
          </TabPanel>
        </main>

        <aside aria-label="At a glance" className="cpg-col">
          <ContactCard c={c} contacts={contacts} points={points} busy={busy} waiting={waiting} onPicked={load} onFind={find} onReveal={open} netBusy={li} onFindNetwork={findNetwork} onDropNetwork={dropNetwork} socialPrice={socialPrice} msg={msg} />
          <CompanyDetails c={c} />
          <AccountCard c={c} onOpenJourney={onOpenJourney} />
          <FoldSection title="Where this came from" sub={(c.registers || []).length ? `${c.registers.length} ${c.registers.length === 1 ? "register" : "registers"}` : ""}><WhereFrom c={c} bare /></FoldSection>
          <GoogleView companyId={c.id} />
        </aside>
      </div>
    </div>
  );
}
