import React, { useState } from "react";
import { ArrowDown, ArrowUp, Search, Users } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { SORTS, defaultDir } from "./listsAdminLogic";

// The admin's way round everyone's lists: a People panel (a dropdown on a phone), a search box, a sort and a Group by person switch.
const CSS = `
.lad{display:grid;grid-template-columns:220px minmax(0,1fr);gap:14px;align-items:start}
.lad-rail{display:block;position:sticky;top:8px}
.lad-pick{display:none}
@media (max-width:820px){.lad{grid-template-columns:minmax(0,1fr)}.lad-rail{display:none}.lad-pick{display:block}}
.lad-p{display:flex;align-items:center;gap:8px;width:100%;text-align:left;padding:8px 10px;border:0;border-radius:8px;background:transparent;cursor:pointer;font:500 13px ${FONT_BODY};color:${C.textInk};min-height:36px}
.lad-p:hover{background:${C.paperSoft}}
.lad-p[aria-pressed="true"]{background:${C.cobaltSoft};color:${C.cobaltDeep};font-weight:700}
.lad-p span:first-child{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lad-n{font-variant-numeric:tabular-nums;color:${C.slate};font-weight:500}
.lad-th{display:inline-flex;align-items:center;gap:4px;border:0;background:none;padding:0;font:inherit;color:inherit;cursor:pointer;text-transform:inherit;letter-spacing:inherit}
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
      <span style={{ display: "inline-flex", alignItems: "center", gap: 4, marginBottom: 4 }}><Users size={13} aria-hidden="true" /> Whose lists</span>
      <select className="ui-input" value={person} onChange={(e) => onPick(e.target.value)} style={{ width: "100%" }}>
        <option value="all">Everyone ({total})</option>
        {people.some((p) => p.me) ? <option value="me">Me</option> : null}
        {people.filter((p) => !p.me).map((p) => <option key={p.key} value={p.key}>{p.label} ({p.lists})</option>)}
      </select>
    </label>
  );
}

// Search, Group by person and Sort, in one row above the table.
export function AdminBar({ q, onQ, sort, onSort, group, onGroup }) {
  const flip = () => onSort({ key: sort.key, dir: sort.dir === "asc" ? "desc" : "asc" });
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      <label style={{ position: "relative", flex: "1 1 200px", maxWidth: 320 }}>
        <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Search lists</span>
        <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, top: 11, color: C.slate }} />
        <input className="ui-input" value={q} placeholder="Search lists or people" onChange={(e) => onQ(e.target.value)} style={{ height: 36, paddingLeft: 30, width: "100%" }} />
      </label>
      <div role="group" aria-label="Group" style={{ display: "inline-flex", gap: 4 }}>
        {[[false, "No grouping"], [true, "Group by person"]].map(([v, label]) => (
          <button key={label} type="button" aria-pressed={group === v} className={`ui-btn ui-btn--sm ${group === v ? "ui-btn--secondary" : "ui-btn--ghost"}`} style={{ minHeight: 36, fontWeight: group === v ? 700 : 500 }} onClick={() => onGroup(v)}>{label}</button>
        ))}
      </div>
      <label style={{ ...box, fontSize: 12.5, color: C.slate, display: "inline-flex", alignItems: "center", gap: 6 }}>
        Sort
        <select className="ui-input" value={sort.key} onChange={(e) => onSort({ key: e.target.value, dir: defaultDir(e.target.value) })} style={{ height: 36, width: "auto" }}>
          {SORTS.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 36 }} aria-label={sort.dir === "asc" ? "Ascending. Switch to descending" : "Descending. Switch to ascending"} title={sort.dir === "asc" ? "Ascending" : "Descending"} onClick={flip}>
          {sort.dir === "asc" ? <ArrowUp size={14} /> : <ArrowDown size={14} />}
        </button>
      </label>
    </div>
  );
}

// A column heading that sorts when clicked (admins' table).
export function SortHead({ label, k, sort, onSort, right = false, title }) {
  const on = sort.key === k;
  return (
    <th style={right ? { textAlign: "right" } : undefined} title={title} aria-sort={on ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" className="lad-th" onClick={() => onSort(on ? { key: k, dir: sort.dir === "asc" ? "desc" : "asc" } : { key: k, dir: defaultDir(k) })}>
        {label}{on ? (sort.dir === "asc" ? <ArrowUp size={12} aria-hidden="true" /> : <ArrowDown size={12} aria-hidden="true" />) : null}
      </button>
    </th>
  );
}

// Admins only: hand a list to a person of the organisation. Older lists have no recorded maker and are held by admins until given to someone.
export function GiveListDialog({ list, onClose, onDone }) {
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
    try { const r = await api.assignLeadListOwner(list.id, pick); onDone(r?.list, people.find((u) => u.id === pick)); } catch (e) { setError(e.message || "Couldn't give the list."); setBusy(false); }
  };
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div role="dialog" aria-label="Give this list to someone" onClick={(e) => e.stopPropagation()} className="ui-card" style={{ width: "min(100%, 420px)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ ...box, fontSize: 16, fontWeight: 600, color: C.ink }}>Give "{list.name}" to someone</div>
        <div style={{ ...box, fontSize: 13, color: C.slate }}>It becomes theirs: they see it and you still see it as an admin.</div>
        <select className="ui-input" value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Person" disabled={!people}>
          <option value="">{people ? "Choose a person" : "Loading…"}</option>
          {(people || []).map((u) => <option key={u.id} value={u.id}>{u.name} ({u.username})</option>)}
        </select>
        {error ? <div role="alert" style={{ ...box, fontSize: 13, color: C.red }}>{error}</div> : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="ui-btn ui-btn--ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="ui-btn ui-btn--primary" disabled={!pick || busy} onClick={go}>{busy ? "Giving…" : "Give list"}</button>
        </div>
      </div>
    </div>
  );
}
