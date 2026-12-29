import React, { useMemo, useState } from "react";
import { C } from "../../tokens";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Avatar } from "./FindLeadsParts";
import { niceName, orgGroups } from "./companyLogic";
import { regNumberLabel } from "./regNumber";

// The people of one company drawn as an org chart. Clicking anyone opens that person's own page.
const css = `
.oc{display:grid;gap:14px;min-width:0}
.oc-scroll{overflow-x:auto;padding:4px 2px 10px}
.oc-root{display:flex;flex-direction:column;align-items:center;min-width:min-content}
.oc-rootcard{all:unset;cursor:pointer;box-sizing:border-box;background:${C.cobaltSoft};border:1px solid ${C.border};border-radius:12px;padding:10px 16px;max-width:340px;text-align:center;}
.oc-rootcard:focus-visible,.oc-card:focus-visible,.oc-head:focus-visible{outline:2px solid var(--ui-accent,#2f5bd1);outline-offset:2px}
.oc-stem{width:2px;height:18px;background:${C.lineStrong}}
.oc-cols{display:flex;gap:18px;align-items:flex-start;justify-content:center;border-top:2px solid ${C.lineStrong}}
.oc-col{position:relative;display:grid;gap:8px;width:250px;flex:0 0 250px;padding-top:18px}
.oc-col:before{content:"";position:absolute;top:0;left:50%;width:2px;height:18px;background:${C.lineStrong}}
.oc-head{all:unset;cursor:pointer;box-sizing:border-box;display:flex;align-items:center;gap:6px;border-radius:8px;padding:4px 2px;font-size:13px;font-weight:600;color:${C.slate}}
.oc-list{display:grid;gap:8px}
.oc-card{all:unset;cursor:pointer;box-sizing:border-box;display:flex;gap:10px;align-items:flex-start;border-radius:10px;padding:10px;border:1px solid ${C.border};background:${C.surface};color:${C.ink}}
.oc-card:hover{box-shadow:0 0 0 2px var(--ui-accent,#2f5bd1)}
.oc-name{display:block;font-size:13.5px;font-weight:600;overflow-wrap:anywhere}
.oc-sub{display:block;color:${C.slate};font-size:12px;overflow-wrap:anywhere}
@media (max-width:640px){.oc-root{align-items:stretch}.oc-rootcard{max-width:none}.oc-cols{flex-direction:column;align-items:stretch;border-top:0}.oc-col{width:auto;flex:1 1 auto;padding-top:0}.oc-col:before{display:none}.oc-stem{display:none}}
`;

export function OrgChart({ c, query = "", onOpenPerson, onOverview }) {
  const [shut, setShut] = useState({});
  const groups = useMemo(() => orgGroups(c.people, query), [c.people, query]);
  const total = useMemo(() => orgGroups(c.people).reduce((n, g) => n + g.people.length, 0), [c.people]);
  const name = niceName(c.name);
  const number = c.registration_number;

  return (
    <div className="oc">
      <style>{css}</style>
      <div className="oc-scroll">
        <div className="oc-root">
          <button type="button" className="oc-rootcard" onClick={onOverview} title="Open this company's overview">
            <div className="oc-name">{name}</div>
            <div className="oc-sub">{number ? regNumberLabel(number) : "Company"} · {total} {total === 1 ? "person" : "people"}</div>
          </button>
          <div className="oc-stem" />
          {groups.length ? (
            <div className="oc-cols">
              {groups.map((g) => {
                const closed = Boolean(shut[g.key]) && !query;
                return (
                  <div key={g.key} className="oc-col">
                    <button type="button" className="oc-head" title={closed ? "Show this group" : "Fold this group"} aria-expanded={!closed} onClick={() => setShut((s) => ({ ...s, [g.key]: !s[g.key] }))}>
                      {closed ? <ChevronRight size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />} {g.title} <span style={{ fontWeight: 500 }}>· {g.people.length}</span>
                    </button>
                    {closed ? null : (
                      <div className="oc-list">
                        {g.people.map((p) => (
                          <button key={p.key} type="button" className="oc-card" title="Open this person's profile" onClick={() => onOpenPerson(p)}>
                            <Avatar name={p.name} size={32} />
                            <span style={{ minWidth: 0 }}>
                            <span className="oc-name">{p.name}</span>
                            <span className="oc-sub">{p.role}{p.alsoOwner ? " · also an owner" : ""}</span>
                            {p.meta ? <span className="oc-sub">{p.meta}</span> : null}
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div style={{ fontSize: 13, color: C.slate, padding: 10 }}>{query ? "Nobody matches that." : "No people have been read from the register for this company yet."}</div>
          )}
        </div>
      </div>
      <div style={{ fontSize: 12.5, color: C.slate }}>Click anyone to open their profile. Columns are by role: the register does not say who reports to whom.</div>
    </div>
  );
}
