import React, { useState } from "react";
import { Spinner, TopBar } from "../../../app/Loader";
import { ArrowLeft, ChevronDown, List, Map as MapIcon, Plus, Send, ShieldCheck, Star, Users, X } from "lucide-react";
import { C } from "../../../tokens";
import { CheckDialog, CheckRun } from "../CheckCompanies";
import { TpsCheckDialog } from "../TpsCheckDialog";
import { keywordTownForm, keywordTownLabel, nameAsKeywordTown } from "../companyLogic";
import { LeadsMap } from "../LeadsMap";
import { PAGE_SIZES, amountChoices, typedAmount } from "../drawShape";
import { SearchStatus } from "../SearchStatus";
import { askList } from "../Dialogs";
import { CallButton } from "../CallFlow";
import { CompaniesTable, CountTiles, Pager, countText, PeopleTable, MoreMenu, SelectionBar, ViewMenu } from "../FindLeadsParts";
import { IcpPrompt } from "../FitParts";
import { sortOptions } from "../fitLogic";
import { SelectAllNotice } from "../../../components/SelectAllNotice";
import { notice } from "../../../utils/notice";
import { EMPTY_FORM, FAVOURITES, appliedWords, asAccount, draftTitle, formToFilters, splitList } from "./findLogic";
import { NO_MAP_FILTER, mapFilterWords } from "../mapPins";
import { offerIfNew } from "../listOffer";
import { muted, text } from "./findParts";
import { FindGuide } from "./FindGuide";

// Find Leads' results card: the draft strip, the companies and people tables, the map and the pager. Moved out of FindLeadsSearch unchanged. What it uses comes in five groups (results, searching, mapArea, selection, contacts), unpacked
// here under the same names, so the body reads as it did inside the screen.
function ResultsCardBody({
  results: { companies, rows, total, capped, counting, searched, failed, tab, sort, icp, icpSet, page, pageSize, pageRef, ranked, savedTotal, people, morePeople, showMorePeople, peopleTotal, peopleOf, understood, setUnderstood, broadenedNote, asked, draft, setDraft, busy, form, setForm, custom, setCustom, isSaved, statusOf, dropTerm, missingDetail },
  searching: { search, searchPeople, goPage, changePageSize, changeSort, pickSaved, pickNotes, fillIds, fillPeople, fillRun, filling, setFilling, paused, pausedRef, setPaused },
  mapArea: { mapFilter, changeMapFilter, mapNarrowed, area, areaNote, areaPending, areaStep, setAreaStep, clearArea, countArea, countHold, drawArea, inArea, pickAmount, pinCount, points, stopArea, mapRef, mapActions, removeCompany, view, setView, mapMore },
  selection: { sel, selecting, pickedRows, selectAllMatching, selectReach, selectedWord, bulkSave, startCampaign, makingList, peopleSel, pickedPeople, pickedPeopleCompanies, bulkSavePeople, removePeople, savePerson, isPersonSaved, findPersonEmail, personEmails, setOpenPerson },
  contacts: { store, openTps, tpsNumbers, setTpsNumbers, rowStates, newOn, reveal, revealMany, revealRow, findSite, chooseHere, lookups, getContacts, contactCheck, checking, setChecking, lastRun, setLastRun, preparing, call, callAll, saveOne, openCo, setOpenCo },
  onSetIcp,
  controls,
  more,
  enriched,
  favourites,
}) {
  const { ids: enrichedIds, found: enrichedBefore, show: setEnrichedIds, remember: setRunFound } = enriched;
  const [runShown, setRunShown] = React.useState(0); // moves on at each Start, which opens the run window
  // The companies the table shows: everything found, or only what the map's legend filter keeps.
  const one = (n) => (n === 1 ? "company" : "companies");
  // One selection bar for both tabs. On People it acts on the companies the ticked people work at; Remove hides the people.
  const onPeople = tab === "people";
  const barCount = onPeople ? peopleSel.count : sel.count;
  const barRows = onPeople ? pickedPeopleCompanies : pickedRows;
  const barLabel = onPeople ? `${peopleSel.count.toLocaleString()} of ${people.length.toLocaleString()} selected` : selectedWord;
  const barClear = onPeople ? peopleSel.clear : sel.clear;
  const saveTicked = onPeople ? bulkSavePeople : bulkSave;
  const barSave = async (name) => { if (await saveTicked(name)) setSavedNow(true); };
  const saveShown = async () => {
    const name = await askList({ title: `Add ${rows.length.toLocaleString()} ${one(rows.length)} to a list`, confirm: "Add" });
    if (!name) return;
    const r = await store.save(rows.map(asAccount), name);
    if (r) offerIfNew(r);
  };
  const toMap = () => (view === "map" ? mapRef.current?.scrollIntoView({ block: "start", behavior: "smooth" }) : setView("map"));
  const showHolding = searched && tab !== "people" && !form.includeHolding && !(form.sizes || []).includes("dormant");
  const showContacted = searched && tab !== "people" && !form.includeContacted;
  const [leftOutShown, setLeftOutShown] = useState(false); // the rules always applied: one word in the toolbar, opened when wanted
  const leftOut = (showHolding ? 1 : 0) + (showContacted ? 1 : 0);
  const [savedNow, setSavedNow] = useState(false); // something was saved from here: the guide moves on to the list
  const widened = form.keep?.widened_from || [];
  return (
    <div className="ui-card fl-card" data-map={view === "map" ? "true" : undefined} style={{ overflow: "hidden", position: "relative" }}>
      <TopBar show={busy} />
      {draft && !area && tab === "companies" && searched && !busy ? (
        <div role="status" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", padding: "9px 14px", borderBottom: `1px solid ${C.border}`, background: C.cobaltSoft }}>
          <span style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink }}>{draftTitle(draft)}</span>
          <span style={{ ...muted, fontSize: 12.5 }}>
            {draft.asked && draft.asked < total ? `The ${draft.asked.toLocaleString()} you asked for, best matches first. ${countText(total, capped, counting)} match in all.` : `${countText(total, capped, counting)} match.`}
          </span>
          <span style={{ marginLeft: "auto", display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!rows.length || busy} onClick={() => sel.selectAll(rows.map((c) => c.id))}>Select all {rows.length.toLocaleString()}</button>
            {draft.asked && draft.asked < total ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={() => { pageRef.current = pageSize; setDraft({ asked: 0 }); search(null, form, 0, null, undefined, undefined, true); }}>Show all matches</button>
            ) : null}
            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => { pageRef.current = pageSize; setDraft(null); }}>Done</button>
          </span>
        </div>
      ) : null}
      {/* One row: what you're looking at (Companies / People, List / Map), the count as tabs, and the view tools on the right. */}
      <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "6px 12px", minHeight: 48, boxSizing: "border-box", borderBottom: `1px solid ${C.border}`, flexWrap: "wrap" }}>
        {controls}
        <span aria-hidden="true" style={{ width: 1, height: 22, background: C.border, margin: "0 4px" }} />
        <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink, display: "flex", alignItems: "center", minWidth: 0 }}>
          {areaPending ? (areaStep.phase === "counting" ? "Looking at your area…" : "Your area is ready") : tab === "people" ? failed && !people.length ? null : (
            <>{people.length.toLocaleString()} {people.length === 1 ? "person" : "people"} on this page <span style={{ fontWeight: 400, color: C.slate }}>&nbsp;· {capped ? "over " : ""}{peopleTotal.toLocaleString()}{peopleOf != null && peopleOf > peopleTotal ? ` of ${peopleOf.toLocaleString()}` : ""} {peopleOf != null ? (peopleOf === 1 ? "company has" : "companies have") : (peopleTotal === 1 ? "company has" : "companies have")} people on file</span></>
          ) : searched && !area ? (
            <CountTiles total={total} capped={capped} counting={counting} saved={savedTotal} filter={form.saved} onPick={(v) => pickSaved(form.saved === v ? "" : v)} notesOn={form.notes === "only"} onNotes={pickNotes ? () => pickNotes(form.notes !== "only") : undefined} busy={busy} />
          ) : null}
        </div>
        {tab === "companies" && !icp.loading && !icp.isSet && onSetIcp ? <IcpPrompt onSet={onSetIcp} compact /> : null}
        <span style={{ flex: 1 }} />
        {leftOut ? (
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-expanded={leftOutShown} title="Kinds of company this search leaves out. Open to change them" onClick={() => setLeftOutShown((v) => !v)}>
            {leftOut === 1 ? "1 rule" : `${leftOut} rules`} on <ChevronDown size={14} aria-hidden="true" />
          </button>
        ) : null}
        {sort === "best" && !ranked && !area ? <span style={{ ...muted, fontSize: 12 }} title="Best match puts the companies with the most details first. It needs the register to be ranked once on the server (scripts/rank_business_records.py). Until then the newest companies come first. The Details we hold filter still works.">Newest first · ranking not run yet</span> : null}
        <span id="fl-grid-tools" style={{ display: "contents" }} />
        {!area ? (
          <ViewMenu busy={busy} sortValue={sort} sortOptions={sortOptions(icp.isSet, Boolean(form.near?.districts?.length))}
            sortLabel={(sortOptions(icp.isSet, Boolean(form.near?.districts?.length)).find(([v]) => v === sort) || sortOptions(icp.isSet)[0])[1]}
            onSort={changeSort} pageSize={pageSize} pageSizes={PAGE_SIZES} onPageSize={changePageSize} />
        ) : null}
        <MoreMenu items={more} label="More: import, start again" />
      </div>
      {searched && !area ? <FindGuide picked={barCount} saved={savedNow} people={onPeople} /> : null}
      {broadenedNote && !busy ? (
        <div role="status" style={{ ...muted, fontSize: 12.5, padding: "8px 16px", borderBottom: `1px solid ${C.borderLight}` }}>{broadenedNote}.</div>
      ) : null}
      {(leftOutShown && leftOut) || widened.length ? (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", padding: "8px 16px", borderBottom: `1px solid ${C.borderLight}` }}>
          {leftOutShown && showHolding ? (
            <span className="ui-chip" style={{ cursor: "default", display: "inline-flex", alignItems: "center", gap: 4 }}>
              Excluding head offices, holding &amp; dormant
              <button type="button" aria-label="Include head offices, holding and dormant companies" title="Bring them back" disabled={busy}
                onClick={() => { const next = { ...form, includeHolding: true }; setForm(next); search(null, next, 0, null, undefined, undefined, true); }}
                style={{ all: "unset", cursor: "pointer", display: "inline-flex", color: C.slate }}><X size={12} /></button>
            </span>
          ) : null}
          {leftOutShown && showContacted ? (
            <span className="ui-chip" style={{ cursor: "default", display: "inline-flex", alignItems: "center", gap: 4 }}>
              Excluding companies contacted in the last
              <input type="number" min="1" max="3650" aria-label="Days back for already contacted" disabled={busy} value={form.contactedDays || "90"}
                onChange={(e) => setForm({ ...form, contactedDays: e.target.value })}
                onBlur={() => search(null, form, 0, null, undefined, undefined, true)}
                onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                style={{ width: 46, border: `1px solid ${C.borderLight}`, borderRadius: 4, font: "inherit", padding: "0 3px" }} />
              days or in a campaign
              <button type="button" aria-label="Include companies already contacted or in a campaign" title="Bring them back" disabled={busy}
                onClick={() => { const next = { ...form, includeContacted: true }; setForm(next); search(null, next, 0, null, undefined, undefined, true); }}
                style={{ all: "unset", cursor: "pointer", display: "inline-flex", color: C.slate }}><X size={12} /></button>
            </span>
          ) : null}
          {widened.map((w) => (
            <span key={w.term} className="ui-chip" style={{ cursor: "default", display: "inline-flex", alignItems: "center", gap: 4 }}>
              also including {w.term}
              <button type="button" aria-label={`Stop including ${w.term}`} disabled={busy}
                onClick={() => {
                  const gone = new Set(w.sic_codes || []);
                  const left = form.keep.widened_from.filter((x) => x !== w);
                  const keep = { ...form.keep, widened_from: left };
                  if (!left.length) delete keep.widened_from;
                  const next = { ...form, sic: splitList(form.sic).filter((c) => !gone.has(c)).join(", "), keep };
                  setForm(next);
                  search(null, next, 0, null, undefined, undefined, true);
                }}
                style={{ all: "unset", cursor: "pointer", display: "inline-flex", color: C.slate }}><X size={12} /></button>
            </span>
          ))}
        </div>
      ) : null}
      {understood.length ? (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", padding: "8px 16px", borderBottom: `1px solid ${C.borderLight}` }}>
          <span style={{ ...muted, fontSize: 12.5 }}>Also looking for:</span>
          {[...new Set(understood.flatMap((u) => u.terms))].map((t) => (
            <span key={t} className="ui-chip" style={{ cursor: "default", display: "inline-flex", alignItems: "center", gap: 4 }}>
              {t}
              <button type="button" aria-label={`Stop looking for ${t}`} disabled={busy} onClick={() => dropTerm(t)}
                style={{ all: "unset", cursor: "pointer", display: "inline-flex", color: C.slate }}><X size={12} /></button>
            </span>
          ))}
        </div>
      ) : null}
      {view === "map" ? (
        <div ref={mapRef} style={{ padding: 12, scrollMarginTop: 8 }}>
          <LeadsMap onClose={() => setView("list")} companies={mapMore?.companies || companies} more={mapMore?.more} points={points} area={area} busy={busy} onArea={drawArea} onClear={clearArea} hint={form.sector} statusOf={statusOf} actions={mapActions} filter={mapFilter} onFilter={changeMapFilter} />
          {area && areaNote ? <div role="status" style={{ ...muted, marginTop: 8 }}>{areaNote}</div> : null}
          {area && rows.some((c) => c.phone) ? (
            <div style={{ marginTop: 8, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <CallButton label={`Call the ${rows.filter((c) => c.phone).length} with a phone number ${mapNarrowed ? "shown" : "in this area"}`} lockedLabel="Call these · add Voice" variant="secondary"
                title="Saves them to your Unsorted list, then shows who can be called"
                onClick={() => callAll(rows)} onLocked={() => call.open({ kind: "selected", ids: [], name: "the companies in your area" }, true)} />
            </div>
          ) : null}
          {areaStep && area ? (
            <div className="ui-card" role="status" style={{ marginTop: 10, padding: "10px 14px", display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              {areaStep.phase === "counting" ? (
                <div style={{ width: "100%" }}>
                  <SearchStatus title="Counting the companies inside your area"
                    detail={`${[appliedWords(form), "inside the shape you drew"].filter(Boolean).join(" · ")}. This takes a few seconds and costs nothing.`}
                    paused={countHold.paused} holding onPause={countHold.pause} onResume={countHold.resume} onCancel={clearArea} />
                </div>
              ) : null}
              {areaStep.phase === "choose" ? (
                areaStep.candidates ? (
                  <>
                    <span style={{ ...text, fontSize: 13, color: C.textInk, marginRight: "auto" }}>
                      Up to <strong>{areaStep.candidates.toLocaleString()}{areaStep.capped ? "+" : ""}</strong> companies are in this area. How many do you want to see?
                    </span>
                    {amountChoices(areaStep.candidates).map((o) => (
                      <button key={String(o.value)} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Read this many companies from the area" onClick={() => pickAmount(o.value)}>{o.label}</button>
                    ))}
                    <form onSubmit={(e) => { e.preventDefault(); const n = typedAmount(custom, areaStep.candidates); if (n) pickAmount(n); }}
                      style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                      <input className="ui-input" inputMode="numeric" aria-label="Type how many to see" placeholder="Or type a number" value={custom}
                        onChange={(e) => setCustom(e.target.value)} style={{ width: 130, height: 30 }} />
                      <button type="submit" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!typedAmount(custom, areaStep.candidates)} title="Show this many companies from the area">Show</button>
                      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={!custom} onClick={() => setCustom("")} title="Clear the number">Reset</button>
                    </form>
                  </>
                ) : areaStep.inArea ? (
                  <>
                    <span style={{ ...muted, marginRight: "auto" }}>{areaStep.inArea.toLocaleString()} {areaStep.inArea === 1 ? "company is" : "companies are"} in this area, but none match your filters.</span>
                    <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={() => { const next = { ...EMPTY_FORM }; setForm(next); countArea(area, next, []); }}>Show every company in this area</button>
                  </>
                ) : Object.keys(formToFilters(form)).length ? (
                  <>
                    <span style={{ ...muted, marginRight: "auto" }}>No company in this area matches your filters.</span>
                    <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={() => { const next = { ...EMPTY_FORM }; setForm(next); setUnderstood([]); countArea(area, next, []); }}>Show every company in this area</button>
                  </>
                ) : <span style={muted}>Nothing found inside this area. Our data covers the UK, so draw over a UK town or a few postcodes, or use "Redraw area" for a bigger area.</span>
              ) : null}
              {areaStep.phase === "running" ? (
                <div style={{ width: "100%" }}>
                  <SearchStatus title={`Reading the area: ${(areaStep.found || 0).toLocaleString()} of ${(areaStep.target || 0).toLocaleString()} found`}
                    detail={areaStep.candidates
                      ? `Checked ${(areaStep.scanned || 0).toLocaleString()} of up to ${areaStep.candidates.toLocaleString()}${areaStep.capped ? "+" : ""} companies in the shape. Pins appear as they are found.`
                      : `Checked ${(areaStep.scanned || 0).toLocaleString()} companies so far, while the area is counted. Pins appear as they are found.`}
                    found={areaStep.found} total={areaStep.target} paused={paused}
                    onPause={() => { pausedRef.current = true; setPaused(true); }} onResume={() => { pausedRef.current = false; setPaused(false); }}
                    onCancel={() => { stopArea.current = true; pausedRef.current = false; setPaused(false); }} cancelLabel="Stop and keep what's found" />
                </div>
              ) : null}
              {areaStep.phase === "done" ? (
                <>
                  <span style={{ ...text, fontSize: 13, color: C.textInk, marginRight: "auto" }}>
                    {areaStep.shown
                      ? `Showing ${areaStep.shown.toLocaleString()}${areaStep.candidates ? ` of up to ${areaStep.candidates.toLocaleString()}${areaStep.capped ? "+" : ""}` : ""} companies in this area · ${pinCount.toLocaleString()} on the map.`
                      : "No companies from our data are inside this exact shape."}
                  </span>
                  {areaStep.capped ? (
                    <span style={{ ...muted, fontSize: 12.5, width: "100%", order: 9 }}>
                      This area holds more than {(areaStep.candidates || 0).toLocaleString()} companies. Add a filter, such as an industry, or draw a smaller area to narrow it.
                    </span>
                  ) : null}
                  {areaStep.candidates ? amountChoices(areaStep.candidates).filter((o) => o.value > (areaStep.shown || 0)).slice(0, 3).map((o) => (
                    <button title="Read this many companies from the area" key={String(o.value)} type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => pickAmount(o.value)}>
                      Show {o.label}
                    </button>
                  )) : null}
                  {areaStep.candidates ? <button title="Pick how many companies to read from the area" type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setAreaStep({ phase: "choose", candidates: areaStep.candidates })}>Choose a number…</button> : null}
                </>
              ) : null}
            </div>
          ) : null}
          <div style={{ ...muted, fontSize: 12.5, marginTop: 8 }}>
            {companies.some((c) => !points[c.id]) && busy === false && asked.current.size
              ? "Companies without a usable postcode aren't on the map; they're still in the List view." : "Pins are placed at each company's registered postcode."}
          </div>
        </div>
      ) : null}
            <SelectionBar count={barCount} label={barLabel} onClear={barClear} noun={onPeople ? "people" : "companies"}>
            {startCampaign ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={makingList} title={`Make a list of the ticked ${onPeople ? "people" : "companies"} and open a new email campaign with it`} onClick={startCampaign}>{makingList ? <Spinner size={14} /> : <Send size={14} />} Start campaign</button> : null}
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Save the ticked companies to your Unsorted list" onClick={() => barSave("Unsorted")}><Plus size={14} /> Save {barCount.toLocaleString()}</button>
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Put the ticked companies in a list you name" onClick={async () => { const name = await askList({ title: `Add ${barRows.length.toLocaleString()} ${barRows.length === 1 ? "company" : "companies"} to a list`, confirm: "Add" }); if (name) barSave(name); }}><List size={14} /> Add to list</button>
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Put the ticked companies in your Favourites list" onClick={() => barSave(FAVOURITES)}><Star size={14} /> Favourite</button>
            {barRows.length ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={preparing || contactCheck.job?.status === "running"}
                title="Look for the website, phone and email these companies are missing. You see the most it can cost, and what you get, before anything is charged"
                onClick={() => getContacts(barRows)}>
                <ShieldCheck size={14} /> {preparing ? "Getting ready…" : `Enrich contact (${barRows.length.toLocaleString()})`}
              </button>
            ) : null}
            {barRows.length ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={preparing || !barRows.some((c) => c.phone)}
                title="Check every phone number on the ticked companies against the TPS and CTPS registers. You see the cost first."
                onClick={() => openTps(barRows)}>
                <ShieldCheck size={14} /> Check TPS/CTPS
              </button>
            ) : null}
            {barRows.some((c) => Object.keys(c.closed || {}).length) ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Show the website, phone and email we hold for the ticked companies. Free." onClick={() => revealMany(barRows)}>Reveal {barRows.filter((c) => Object.keys(c.closed || {}).length).length.toLocaleString()}</button>
            ) : null}
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!barRows.some((c) => c.phone)} title="Save them and have your AI caller phone the ones with a number" onClick={() => callAll(barRows)}>Call</button>
            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Hide the ticked companies from this search" onClick={() => { if (onPeople) { removePeople(); return; } const n = pickedRows.length; pickedRows.forEach(removeCompany); sel.clear(); notice(`Hid ${n.toLocaleString()} ${n === 1 ? "company" : "companies"} from this search.`); }}><X size={14} /> Remove</button>
          </SelectionBar>
      <CheckRun check={contactCheck} openSignal={runShown} title="Enriching" onShowCompanies={() => { const ids = lastRun ? lastRun.ids : []; setRunFound(ids); setEnrichedIds(ids); }}
            onMore={lastRun ? (job) => setChecking({ ids: lastRun.ids, alreadyUsed: job.selected || null }) : undefined} />
          {tpsNumbers ? <TpsCheckDialog numbers={tpsNumbers} wallet="leadgen" onClose={() => setTpsNumbers(null)} onDone={() => store.reload()} /> : null}
          {checking ? <CheckDialog ids={checking.ids} mode="contacts" alreadyUsed={checking.alreadyUsed} onStart={(b) => { setLastRun({ ids: b.ids }); setRunShown((k) => k + 1); return contactCheck.start(b); }} onClose={() => setChecking(null)} /> : null}
      {tab === "people" ? (
        <>
          {filling ? (
            <div role="status" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", padding: "8px 14px", borderBottom: `1px solid ${C.borderLight}`, ...text, fontSize: 13, color: C.textInk }}>
              <Spinner size={14} /> Reading the registry for the people at {filling.done} of {filling.of} companies. Free.
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => { fillRun.current += 1; setFilling(null); searchPeople(null, form, 0); }}>Stop and show what is found</button>
            </div>
          ) : fillIds.length ? (
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", padding: "8px 14px", borderBottom: `1px solid ${C.borderLight}`, ...muted, fontSize: 12.5 }}>
              Some of these companies have no people on file yet. Reading them from the registry is free.
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} title="Read the registry for the best-ranked companies that have no people on file yet, and show who was found at the top. Free" onClick={() => fillPeople(fillIds)}>
                <Users size={14} /> Find people at the next {fillIds.length} companies
              </button>
            </div>
          ) : null}
          {people.length ? (
            <PeopleTable more={morePeople} onMore={showMorePeople} rows={people} onChoose={chooseHere} onOpen={(c, p) => { setOpenPerson(p || null); setOpenCo(c); }} isSaved={isPersonSaved} onSave={savePerson}
              rowStates={rowStates} found={personEmails} onFindEmail={findPersonEmail} onGetContacts={getContacts} onReveal={reveal} onFindSite={findSite} lookups={lookups}
              picked={peopleSel.ids} onPick={peopleSel.toggle} onPickAll={() => peopleSel.togglePage(people.map((p) => p.id))} />
          ) : searched && !busy && !filling && !failed ? (
            <div style={{ ...muted, padding: 16 }}>
              {area ? "People can't be listed for an area drawn on the map. Go back to Companies, or clear the area to see people."
                : fillIds.length
                ? `No people are on file yet for these companies${form.title ? ` with "${form.title}" in their role` : ""}. Use "Find people" above to read them from the registry.`
                : `No current directors or officers are listed for these companies${form.title ? ` with "${form.title}" in their role` : ""}. Try another role word, or widen the search.`}
            </div>
          ) : null}
          {peopleTotal > 0 || people.length ? <Pager page={page} size={pageSize} total={peopleTotal} capped={capped} counting={counting} pageable={Infinity} shown={new Set(people.filter((x) => !x.isNew).map((x) => x.company.id)).size} onPage={goPage} busy={busy} unit="Companies" /> : null}
        </>
      ) : (
        <>
          {enrichedIds ? (
            <div role="group" aria-label="Which companies" style={{ padding: "8px 12px", borderBottom: `1px solid ${C.borderLight}`, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Back to all the results" onClick={() => setEnrichedIds(null)}><ArrowLeft size={14} /> Back</button>
              <button type="button" aria-pressed="true" className="ui-btn ui-btn--sm ui-btn--primary">Enriched this run · {enrichedIds.length.toLocaleString()}</button>
              <button type="button" aria-pressed="false" className="ui-btn ui-btn--sm ui-btn--secondary" onClick={() => setEnrichedIds(null)}>All results</button>
            </div>
          ) : null}
          {favourites.count || favourites.on ? (
            <div role="group" aria-label="Favourites filter" style={{ padding: "8px 12px", borderBottom: `1px solid ${C.borderLight}`, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <button type="button" aria-pressed={favourites.on} className={`ui-btn ui-btn--sm ${favourites.on ? "ui-btn--primary" : "ui-btn--secondary"}`} title="Show only the favourites among these results" onClick={favourites.toggle}>
                <Star size={14} fill={favourites.on ? "currentColor" : "none"} /> Favourites · {favourites.count.toLocaleString()}
              </button>
              {favourites.on ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={favourites.toggle}>Show all</button> : null}
            </div>
          ) : null}
          {!enrichedIds && rows.length && enrichedBefore.length ? (
            <div role="group" aria-label="Which companies" style={{ padding: "8px 12px", borderBottom: `1px solid ${C.borderLight}`, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <button type="button" className="ui-btn ui-btn--sm ui-btn--secondary" onClick={() => setEnrichedIds(enrichedBefore)}>Enriched this run · {enrichedBefore.length.toLocaleString()}</button>
              <button type="button" aria-pressed="true" className="ui-btn ui-btn--sm ui-btn--primary">All results</button>
            </div>
          ) : null}
          {inArea || mapNarrowed ? (
            <div role="status" style={{ ...muted, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", padding: "8px 14px", borderBottom: `1px solid ${C.border}` }}>
              <MapIcon size={14} aria-hidden="true" />
              <span>
                {mapNarrowed
                  ? <>Showing {rows.length.toLocaleString()} of the {companies.length.toLocaleString()} {one(companies.length)} {inArea ? "the map found" : "on this page"}: <strong style={{ color: C.ink, fontWeight: 600 }}>{mapFilterWords(mapFilter, companies, form.sector)}</strong>, as filtered on the map.</>
                  : <>Showing the {companies.length.toLocaleString()} {one(companies.length)} the map found.</>}
              </span>
              {rows.length && !busy ? (
                <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" title="Put every company in this table in a list you name" onClick={saveShown}><List size={14} /> Add these {rows.length.toLocaleString()} to a list</button>
              ) : null}
              {mapNarrowed ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Take off the map's filter" onClick={() => changeMapFilter(NO_MAP_FILTER)}>Show everything</button> : null}
              {inArea ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={clearArea}>Show the whole list</button> : null}
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={toMap}>Back to the map</button>
            </div>
          ) : null}
          <SelectAllNotice sel={sel} pageIds={rows.map((c) => c.id)} total={inArea || mapNarrowed ? rows.length : total} capped={!inArea && !mapNarrowed && capped} reach={selectReach} busy={selecting} onSelectAll={selectAllMatching} quiet />
          {rows.length ? (
            <CompaniesTable contactOn={{ has_phone: form.hasPhone, has_email: form.hasEmail }} onToggleContact={(key) => { const next = { ...form, [key]: !form[key] }; setForm(next); search(null, next, 0, null, undefined, undefined, true); }} rowStates={rowStates} newOn={newOn} onGetContacts={getContacts} busy={busy} rows={rows} picked={sel.ids} activeId={openCo?.id}
              showFit={icpSet} fitSorted={sort === "fit"} onSortFit={area ? undefined : () => changeSort("fit")} sortKey={sort} onSortBy={area ? undefined : changeSort}
              onPick={sel.toggle}
              onPickAll={() => sel.togglePage(rows.map((c) => c.id))}
              onChoose={chooseHere} onOpen={(c) => { setOpenPerson(null); setOpenCo(c); }} isSaved={(c) => isSaved(c) || c.saved} onSave={saveOne} onFindSite={findSite} onReveal={reveal} onRevealRow={revealRow} lookups={lookups} />
          ) : mapNarrowed && companies.length ? (
            <div style={{ ...muted, padding: 16 }}>None of these companies matches the map's filter. Use "Show everything" to see them all.</div>
          ) : searched && !inArea && !busy && !failed ? (
            <div style={{ ...muted, padding: 16, display: "grid", gap: 8, justifyItems: "start" }}>
              {nameAsKeywordTown(form.name) ? (
                <>
                  <div>No company is named "{form.name.trim()}".</div>
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => { const next = keywordTownForm(form, nameAsKeywordTown(form.name)); setForm(next); search(null, next, 0, null, undefined, undefined, true); }}>
                    Search {keywordTownLabel(nameAsKeywordTown(form.name))} instead
                  </button>
                </>
              ) : <div>No companies match these filters. Try a wider town, a broader industry word, or tick "Include closed".</div>}
            </div>
          ) : null}
          {companies.length && !area && !(draft?.asked && draft.asked < total) ? <Pager page={page} size={pageSize} total={total} capped={capped} counting={counting} pageable={Infinity} shown={companies.length} onPage={goPage} busy={busy} sizes={PAGE_SIZES} onSize={changePageSize} /> : null}
        </>
      )}
    </div>
  );
}

export function ResultsCard(props) {
  const [found, setFound] = useState([]); // the companies the last enrich found, kept so the person can come back to them
  const [ids, setIds] = useState(null); // set while only those are shown; null shows every result
  const all = props.results.rows;
  const saved = ids ? (props.contacts.store.accounts || []).filter((a) => ids.includes(a.id)) : [];
  const isEnriched = (c) => saved.some((a) => (a.business_record_id && a.business_record_id === c.id) || String(a.name || "").toLowerCase() === String(c.name || "").toLowerCase());
  const [favOnly, setFavOnly] = useState(false);
  const favCount = all.filter((c) => c.favourite).length;
  const narrowed = ids ? all.filter(isEnriched) : all;
  const rows = favOnly ? narrowed.filter((c) => c.favourite) : narrowed;
  const results = rows === all ? props.results : { ...props.results, rows };
  return <ResultsCardBody {...props} results={results} enriched={{ ids, found, show: setIds, remember: setFound }}
    favourites={{ on: favOnly, count: favCount, toggle: () => setFavOnly((v) => !v) }} />;
}
