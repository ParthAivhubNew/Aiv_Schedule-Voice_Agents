import React, { useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Search, Users } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { ActionMenu } from "./ActionMenu";
import { SORTS, defaultDir } from "./listsAdminLogic";

// The admin's way round everyone's lists: a People panel (a dropdown on a phone), a search box, a sort and a Group by person switch.
export const CSS = `
.lad{display:block}
.lad-seg{display:inline-flex;min-height:36px;box-sizing:border-box;background:var(--ui-sunken);border:1px solid var(--ui-line);border-radius:10px;padding:3px;gap:3px}
.lad-seg button{border:none;cursor:pointer;border-radius:7px;padding:0 12px;font:600 13px Inter,sans-serif;background:transparent;color:var(--ui-muted);white-space:nowrap}
.lad-seg button[data-on="true"]{background:${C.surface};color:var(--ui-ink);box-shadow:0 1px 3px rgba(0,0,0,.12)}
.lad-seg button:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
.lad-pick{display:inline-flex;align-items:center;gap:6px}
.lad-p{display:flex;align-items:center;gap:8px;width:100%;text-align:left;padding:8px 10px;border:0;border-radius:8px;background:transparent;cursor:pointer;font:500 13px ${FONT_BODY};color:${C.textInk};min-height:36px}
.lad-p:hover{background:${C.paperSoft}}
.lad-p[aria-pressed="true"]{background:${C.cobaltSoft};color:${C.cobaltDeep};font-weight:700}
.lad-p span:first-child{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lad-n{font-variant-numeric:tabular-nums;color:${C.slate};font-weight:500}
.lad-th{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;gap:5px;cursor:pointer;padding:4px 9px;margin:-5px -10px;border-radius:8px;border:1px solid ${C.lineStrong};background:${C.surface};box-shadow:0 1px 2px rgba(20,28,50,.08);font:inherit;color:inherit;text-transform:inherit;letter-spacing:inherit;white-space:nowrap}
.lad-th:hover{background:${C.paperSoft};border-color:var(--ui-accent,${C.cobalt});color:${C.ink}}
.lad-th:active{box-shadow:none}
.lad-th:focus-visible{outline:2px solid var(--ui-accent);outline-offset:1px}
.lad-th[data-on="true"]{color:${C.ink};font-weight:700;border-color:var(--ui-accent,${C.cobalt})}
.lad-ar{display:inline-flex;opacity:0;width:0;margin-left:-5px;overflow:hidden;transition:opacity .12s}
.lad-th:hover .lad-ar{opacity:.55;width:13px;margin-left:0}
.lad-th[data-on="true"] .lad-ar{opacity:1;width:13px;margin-left:0;color:var(--ui-accent)}
.lb-c + th{padding-left:4px!important}
.ls-tbl td .row-tick{min-height:36px}
.ui-table tr[data-picked="true"] td{background:${C.cobaltSoft}}
/* The lists table is set like the Find Leads table: small capital headings, compact rows, headings that stay put. */
.ls-tbl th{padding:7px 12px;height:auto;font-size:11.5px;font-weight:600;color:${C.slate};text-transform:uppercase;letter-spacing:.04em;background:${C.neutralBg};border-bottom:1px solid ${C.border}}
.ls-tbl td{padding:3px 12px;height:36px;font-size:13px;color:${C.textInk};border-bottom:1px solid ${C.borderLight}}
.ls-tbl .lad-th{border-color:transparent;background:transparent;box-shadow:none}
.ls-tbl .lad-th:hover{background:${C.paperSoft};border-color:${C.lineStrong}}
.ls-tbl .lad-th[data-on="true"]{border-color:transparent;color:${C.ink}}
.ls-src summary{list-style:none;display:flex;align-items:center;justify-content:space-between;min-height:44px;padding:0 16px;cursor:pointer;font:500 13.5px ${FONT_BODY};color:${C.ink};border-radius:8px}
.ls-src summary::-webkit-details-marker{display:none}
.ls-src summary:focus-visible{outline:2px solid var(--ui-accent);outline-offset:-2px}
.ls-src summary svg{color:${C.slate};transition:transform .12s}
.ls-src[open] summary svg{transform:rotate(180deg)}
.ls-src th{height:30px}
.ls-src td{height:32px}
.ls-toggle[aria-pressed="true"]{background:${C.cobaltSoft};color:${C.cobaltDeep}}
/* The Lists page itself: roomier rows, plain headings, and one coloured thing per row, its next step. */
.ls-lists th{padding:9px 12px;font-size:12.5px;font-weight:500;text-transform:none;letter-spacing:0;background:${C.surface}}
.ls-lists td{padding:6px 12px;height:48px;font-size:13.5px}
.ls-num{text-align:right;font-variant-numeric:tabular-nums}
.ls-quiet{color:${C.slate}!important;white-space:nowrap}
.ls-pill{display:inline-block;min-width:28px;box-sizing:border-box;padding:2px 8px;border-radius:6px;text-align:center;font-weight:500;background:var(--ui-hover);color:${C.slate}}
.ls-pill[data-ok="true"]{background:${C.cobaltSoft};color:${C.cobaltDeep}}
.ls-next{all:unset;box-sizing:border-box;cursor:pointer;font:600 13px ${FONT_BODY};color:var(--ui-accent);white-space:nowrap;padding:6px 0;border-radius:4px}
.ls-next:hover{text-decoration:underline}
.ls-next:focus-visible{outline:2px solid var(--ui-accent);outline-offset:3px}
/* The next step and the "..." menu stay in sight at the right edge while the other columns scroll under them. */
@media (min-width:641px){
  .ls-lists .ls-do,.ls-lists .ls-menu{position:sticky;z-index:1;background:${C.surface}}
  .ls-lists th.ls-do,.ls-lists th.ls-menu{z-index:2}
  .ls-lists .ls-menu{right:0;width:52px;min-width:52px;padding:0 6px}
  .ls-lists .ls-do{right:52px;width:124px;min-width:124px;border-left:1px solid ${C.borderLight}}
  .ls-lists tbody tr:hover .ls-do,.ls-lists tbody tr:hover .ls-menu{background:var(--ui-sunken)}
  .ls-lists tbody tr[data-picked="true"] .ls-do,.ls-lists tbody tr[data-picked="true"] .ls-menu{background:${C.cobaltSoft}}
}
.ls-phone{display:none}
/* On a phone each list is a card: its name, its numbers with their names beside them, and its next step. Nothing is off to the side. */
@media (max-width:640px){
  .ls-phone{display:flex}
  .ls-where{order:9}
  .ls-lists{display:block;min-width:0!important}
  .ls-lists thead,.ls-lists tbody{display:block}
  .ls-lists thead tr{display:flex;align-items:center;border-bottom:1px solid ${C.border}}
  .ls-lists thead th{display:none}
  .ls-lists thead th.lb-c{display:block;width:auto!important;border:0}
  .ls-lists thead .row-tick{justify-content:flex-start;gap:12px;padding-left:15px;color:${C.slate}}
  .ls-lists thead .row-tick::after{content:"Tick all shown"}
  .ls-lists tbody tr{position:relative;display:flex;flex-wrap:wrap;gap:2px 14px;padding:12px 52px 10px 48px;border-bottom:1px solid ${C.borderLight}}
  .ls-lists tbody td{height:auto;padding:0;border:0;text-align:left;white-space:normal}
  .ls-lists tbody td.lb-c{position:absolute;left:0;top:0}
  .ls-lists tbody td.ls-menu{position:absolute;right:6px;top:4px}
  .ls-lists tbody td.ls-name,.ls-lists tbody td.ls-do{flex:1 0 100%}
  .ls-lists tbody td[data-label]::before{content:attr(data-label) " ";color:${C.slate}}
  .ls-lists tbody td[data-empty="true"],.ls-lists tbody td.ls-made{display:none}
  .ls-lists tbody tr.lad-grp,.ls-lists tbody tr.ls-none{padding:10px 14px;background:${C.paperSoft}}
}
.lad-grp td{background:${C.paperSoft};font:600 12.5px ${FONT_BODY};color:${C.textInk}}
`;

const box = { fontFamily: FONT_BODY };

// People: "Everyone", "Me" and each person who has lists. `people` comes from peopleOf().
export function PeoplePanel({ people, total, person, onPick }) {
  const [find, setFind] = useState("");
  const shown = find.trim() ? people.filter((p) => p.label.toLowerCase().includes(find.trim().toLowerCase())) : people;
  const me = people.find((p) => p.me);
  return (
    <>
      <style>{CSS}</style>
      <nav className="lad-rail ui-card" aria-label="Whose lists" style={{ padding: 8, display: "grid", gap: 2 }}>
        <div style={{ ...box, fontSize: 11, fontWeight: 700, letterSpacing: ".05em", textTransform: "uppercase", color: C.slate, padding: "4px 10px" }}>People</div>
        <button type="button" className="lad-p" aria-pressed={person === "all"} onClick={() => onPick("all")}><span>Everyone</span><span className="lad-n">{total}</span></button>
        {me ? <button type="button" className="lad-p" aria-pressed={person === "me"} onClick={() => onPick("me")}><span>Me</span><span className="lad-n">{me.lists}</span></button> : null}
        {people.length > 8 ? (
          <label style={{ position: "relative", display: "block", margin: "4px 4px 2px" }}>
            <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Find a person</span>
            <Search size={13} aria-hidden="true" style={{ position: "absolute", left: 8, top: 10, color: C.slate }} />
            <input className="ui-input" value={find} placeholder="Find person" onChange={(e) => setFind(e.target.value)} style={{ height: 32, paddingLeft: 26, width: "100%" }} />
          </label>
        ) : null}
        {shown.filter((p) => !p.me).map((p) => (
          <button key={p.key} type="button" className="lad-p" aria-pressed={person === p.key} title={`${p.label}: ${p.lists} lists, ${p.companies.toLocaleString("en-GB")} companies`} onClick={() => onPick(p.key)}>
            <span>{p.label}</span><span className="lad-n">{p.lists}</span>
          </button>
        ))}
        {find.trim() && !shown.length ? <div style={{ ...box, fontSize: 12.5, color: C.slate, padding: "6px 10px" }}>Nobody by that name.</div> : null}
      </nav>
    </>
  );
}

// The phone version of the panel.
export function PersonSelect({ people, total, person, onPick }) {
  return (
    <label className="lad-pick" style={{ ...box, fontSize: 12.5, color: C.slate }}>
      <select className="ui-input" aria-label="Whose lists" value={person} onChange={(e) => onPick(e.target.value)} style={{ height: 36, width: "auto", minWidth: 130 }}>
        <option value="all">Everyone ({total})</option>
        {people.some((p) => p.me) ? <option value="me">Me</option> : null}
        {people.filter((p) => !p.me).map((p) => <option key={p.key} value={p.key}>{p.label} ({p.lists})</option>)}
      </select>
    </label>
  );
}

// Every order in one menu: pick a column (picking it again turns it round), or turn the order round with the last item.
export function SortMenu({ sort, onSort }) {
  const now = SORTS.find((s) => s.key === sort.key);
  const turn = () => onSort({ key: sort.key, dir: sort.dir === "asc" ? "desc" : "asc" });
  return (
    <ActionMenu label="Sort" icon={ArrowUpDown} title={now ? `Sorted by ${now.label.toLowerCase()}, ${sort.dir === "asc" ? "ascending" : "descending"}` : "Change the order of the lists"} items={[
      ...SORTS.map((s) => ({ label: s.label, checked: s.key === sort.key, onClick: () => (s.key === sort.key ? turn() : onSort({ key: s.key, dir: defaultDir(s.key) })) })),
      now ? "line" : null,
      now ? { label: sort.dir === "asc" ? "Switch to descending" : "Switch to ascending", icon: sort.dir === "asc" ? ArrowDown : ArrowUp, onClick: turn } : null,
    ]} />
  );
}

// Whose lists and search on the left; grouping and order, needed less often, stay quiet on the right.
export function AdminBar({ q, onQ, sort, onSort, group, onGroup, lead = null }) {
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      {lead}
      <label style={{ position: "relative", flex: "1 1 140px", maxWidth: 320 }}>
        <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Search lists</span>
        <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, top: 11, color: C.slate }} />
        <input className="ui-input" value={q} placeholder="Search lists or people" onChange={(e) => onQ(e.target.value)} style={{ height: 36, paddingLeft: 30, width: "100%" }} />
      </label>
      <span style={{ flex: 1 }} />
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm ls-toggle" aria-pressed={group} title={group ? "Show the lists without grouping" : "Put each person's lists together"} onClick={() => onGroup(!group)}><Users size={15} aria-hidden="true" /> Group by person</button>
      <SortMenu sort={sort} onSort={onSort} />
    </div>
  );
}

// A column heading that sorts when clicked (admins' table).
export function SortHead({ label, k, sort, onSort, right = false, title, dirFor = defaultDir, style }) {
  const on = sort.key === k;
  return (
    <th style={right ? { ...style, textAlign: "right" } : style} title={title} aria-sort={on ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" className="lad-th" data-on={on} onClick={() => onSort(on ? { key: k, dir: sort.dir === "asc" ? "desc" : "asc" } : { key: k, dir: dirFor(k) })}>
        {label}
        <span className="lad-ar" aria-hidden="true">{on ? (sort.dir === "asc" ? <ArrowUp size={13} /> : <ArrowDown size={13} />) : <ArrowUpDown size={13} />}</span>
      </button>
    </th>
  );
}

// Admins only: hand a list to a person of the organisation. Older lists have no recorded maker and are held by admins until given to someone.
export function GiveListDialog({ list, lists, onClose, onDone }) {
  const many = lists || (list ? [list] : []);
  const [people, setPeople] = useState(null);
  const [pick, setPick] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  React.useEffect(() => {
    let live = true;
    api.getUsers().then((r) => { if (live) setPeople((Array.isArray(r) ? r : r?.users || []).filter((u) => u.is_active !== false)); }).catch(() => { if (live) setPeople([]); });
    return () => { live = false; };
  }, []);
  const go = async () => {
    setBusy(true); setError("");
    let last = null;
    try {
      for (const l of many) last = await api.assignLeadListOwner(l.id, pick);
      onDone(last?.list, people.find((u) => u.id === pick), many.length);
    } catch (e) { setError(e.message || "Couldn't give the list."); setBusy(false); }
  };
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div role="dialog" aria-label="Give this list to someone" onClick={(e) => e.stopPropagation()} className="ui-card" style={{ width: "min(100%, 420px)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ ...box, fontSize: 16, fontWeight: 600, color: C.ink }}>{many.length > 1 ? `Give ${many.length} lists to someone` : `Give "${many[0]?.name}" to someone`}</div>
        <div style={{ ...box, fontSize: 13, color: C.slate }}>{many.length > 1 ? "They become theirs: they see them and you still see them as an admin." : "It becomes theirs: they see it and you still see it as an admin."}</div>
        <select className="ui-input" value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Person" disabled={!people}>
          <option value="">{people ? "Choose a person" : "Loading…"}</option>
          {(people || []).map((u) => <option key={u.id} value={u.id}>{u.name} ({u.username})</option>)}
        </select>
        {error ? <div role="alert" style={{ ...box, fontSize: 13, color: C.red }}>{error}</div> : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="ui-btn ui-btn--primary" disabled={!pick || busy} onClick={go}>{busy ? "Giving…" : many.length > 1 ? "Give lists" : "Give list"}</button>
        </div>
      </div>
    </div>
  );
}
