import { addressRows } from "./addressLogic";
import React, { useEffect, useState } from "react";
import { C, FONT_BODY } from "../../tokens";
import { openJourney } from "../../utils/openJourney";
import { ageOf, CompanyAvatar, Drawer, Fact, HowComplete, PROFILE, SIZE_LABEL, plainSector, profileOf } from "./FindLeadsParts";
import { BottomBar, Collapsible, JourneyControl, ProfileTabs, TabPanel, openNextOn, useProfileTab } from "./ProfileLayout";
import { LatestNote, NotesTab, useNotes } from "./Notes";
import { LeadActivity } from "./LeadActivity";
import { filledSummary } from "./profileState";
import { legalTag, niceName, shortDate } from "./companyLogic";
import { GoogleView } from "./GoogleView";
import { SearchedMark } from "./SearchedMark";
import { Row, SummaryTab, useCompanyProfile } from "./SummaryParts";
import { FitBadge } from "./FitParts";

// The Find Leads profile drawer: the same tabs, folding sections and bottom bar as the saved company panel.

const muted = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };

const TABS = [
  { id: "summary", label: "Summary", tip: "The fit, who to contact, the best email and phone, and the next step" },
  { id: "overview", label: "Overview", tip: "Contact details and the register's facts, with buttons to find a missing phone, email or website" },
  { id: "notes", label: "Notes", tip: "Notes your team wrote on this company. Everyone in your organisation sees them" },
  { id: "activity", label: "Activity", tip: "Call, email or book a meeting, set the stage, and see everything that has happened" },
];

const chip = { fontFamily: FONT_BODY, fontSize: 12, fontWeight: 500, color: C.textInk, background: C.paperSoft, borderRadius: 999, padding: "2px 9px", display: "inline-flex", alignItems: "center", gap: 5, whiteSpace: "nowrap" };

function HeaderChips({ co, size, fit }) {
  const live = /^active$/i.test(co.status || "");
  const items = [ageOf(co.incorporation_date) === "–" ? "" : ageOf(co.incorporation_date) === "New" ? "Under a year old" : `${ageOf(co.incorporation_date)} old`, size, co.employees != null ? `${Number(co.employees).toLocaleString()} staff` : ""].filter(Boolean);
  return (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginTop: 8 }}>
      {co.status ? <span style={{ ...chip, color: live ? C.successInk : C.warningInk, background: live ? C.greenSoft : C.warningBg }}><span aria-hidden="true" style={{ width: 6, height: 6, borderRadius: 999, background: "currentColor" }} />{co.status}</span> : null}
      {items.map((x) => <span key={x} style={chip}>{x}</span>)}
      {fit ? <span style={{ width: 46, display: "inline-flex" }}><FitBadge fit={fit} compact /></span> : null}
    </div>
  );
}

function KeyFacts({ co }) {
  const facts = [["Registered no.", co.registration_number], ["Started", co.incorporation_date ? shortDate(co.incorporation_date) : ""], ...addressRows(co)].filter(([, v]) => v);
  if (!facts.length) return null;
  return <div role="group" aria-label="Company facts">{facts.map(([k, v]) => <Row key={k} label={k}><span style={{ overflowWrap: "anywhere" }}>{v}</span></Row>)}</div>;
}

// openCo: the result row. saved: the saved company linked to it, if any. contacts: the contact details panel for it.
export function CompanyDrawer({ openCo, saved, store, onClose, actions, saveAction, corner = null, contacts, onOpenPage = null, onReveal, onSave = null, person = null, personPanel = null, personTitle = "", personSub = "" }) {
  const [tab, setTab] = useProfileTab("drawer.v2", TABS.map((t) => t.id), "summary");
  const [campaign, setCampaign] = useState(null); // the email campaign it is in, as the bottom bar read it
  const [addAsk, setAddAsk] = useState(0); // bumped to open the bottom bar's menu of campaigns
  useEffect(() => { setAddAsk(0); }, [openCo?.id]); // the drawer stays mounted, so the next company must not open with that menu showing
  const goTab = (t) => { if (t !== "research") { setTab(t); return; } openNextOn("company", "research"); onOpenPage?.(); }; // Research is only on the full page
  const summary = useCompanyProfile(openCo?.id || "", tab === "summary");
  const notesApi = useNotes({ companyId: openCo?.id || "", accountId: saved?.id || "" });
  const base = `drawer-${openCo?.id || "none"}`;
  const fit = saved?.fit ?? summary.profile?.fit ?? openCo?.fit ?? null;
  const size = openCo && openCo.size_band && openCo.size_band !== "unknown" ? SIZE_LABEL[openCo.size_band] || openCo.size_band : "";
  const facts = openCo ? [openCo.registration_number, openCo.status, legalTag(openCo.company_category, openCo.registration_number), openCo.incorporation_date, size, openCo.address] : [];
  const sub = openCo ? [plainSector(openCo.industry), openCo.region].filter(Boolean).join(" · ") : "";
  return (
    <Drawer open={Boolean(openCo)} onClose={onClose} avatar={openCo ? <CompanyAvatar c={openCo} size={48} /> : null} title={person ? personTitle : niceName(openCo?.name || "")}
      sub={openCo ? <>{person ? <div>{personSub}</div> : null}{sub ? <div>{person ? `At ${niceName(openCo.name)} · ${sub}` : sub}</div> : null}<HeaderChips co={openCo} size={size} fit={fit} /><div style={{ marginTop: 3 }}><SearchedMark company={openCo} account={saved} /></div>{notesApi.notes[0] ? <LatestNote note={notesApi.notes[0]} onOpen={() => setTab("notes")} style={{ marginTop: 6, maxWidth: "100%" }} /> : null}</> : ""}
      actions={actions} corner={corner}
      footer={openCo ? <BottomBar journey={<JourneyControl compact openKey={addAsk} onState={setCampaign} companyId={openCo.id} accountId={saved?.id || ""} companyName={openCo.name} />} actions={saveAction} /> : null}>
      {openCo ? (
        <>
          {personPanel}
          <ProfileTabs fill idBase={base} label={`${openCo.name} sections`} value={tab} onChange={setTab} style={{ margin: "0 -16px", padding: "10px 16px" }}
            tabs={TABS.map((t) => (t.id === "notes" ? { ...t, count: notesApi.notes.length || 0 } : t))} />
          <TabPanel idBase={base} id="summary" value={tab}>
            <SummaryTab profile={summary.profile} account={saved || null} loading={summary.loading} error={summary.error} denied={summary.denied} onGoTab={goTab} companyId={openCo.id} onPicked={summary.reload}
              quietNext={Boolean(person)} onSave={onSave} campaign={campaign} onCampaign={(open) => (open ? openJourney(campaign.id) : setAddAsk((n) => n + 1))}
              closed={openCo.closed} onReveal={onReveal ? async (kind) => { await onReveal(openCo, kind); summary.reload?.(); } : null} />
            <KeyFacts co={openCo} />
          </TabPanel>
          <TabPanel idBase={base} id="overview" value={tab}>
            <Collapsible id="drawer:contacts" defaultOpen title="Contact details" summary={filledSummary([openCo.website || openCo.web_website, openCo.phone || openCo.web_phone, openCo.email || openCo.web_email])}>
              {contacts}
              <div style={{ marginTop: 10 }}><GoogleView key={openCo.id} companyId={openCo.id} /></div>
            </Collapsible>
            <Collapsible id="drawer:details" defaultOpen title="Register details" summary={filledSummary(facts)}>
              <Fact label="Registered no.">{openCo.registration_number}</Fact>
              <Fact label="Status">{openCo.status}</Fact>
              <Fact label="Type">{legalTag(openCo.company_category, openCo.registration_number)}</Fact>
              <Fact label="Incorporated">{openCo.incorporation_date}</Fact>
              <Fact label="Size (accounts)">{size}</Fact>
              {addressRows(openCo).map(([k, v]) => <Fact key={k} label={k}>{v}</Fact>)}
            </Collapsible>
            <Collapsible id="drawer:profile" title="How complete" summary={PROFILE[profileOf(openCo)]?.short || ""}>
              <HowComplete co={openCo} />
            </Collapsible>
          </TabPanel>
          <TabPanel idBase={base} id="notes" value={tab} style={{ paddingTop: 12 }}>
            <NotesTab notesApi={notesApi} />
          </TabPanel>
          <TabPanel idBase={base} id="activity" value={tab}>
            <div style={{ paddingTop: 14 }}>
              {saved ? <LeadActivity account={saved} store={store} onGoTab={setTab} find={{ text: "Find one on the Overview tab.", tab: "overview" }} />
                : <div style={muted}>Save this company first. Then you can call, email and book meetings from here, and everything that happens shows on its timeline.</div>}
            </div>
          </TabPanel>
        </>
      ) : null}
    </Drawer>
  );
}
