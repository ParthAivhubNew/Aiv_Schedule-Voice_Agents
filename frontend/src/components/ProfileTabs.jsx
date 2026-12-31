import React from "react";
import { C, FONT_BODY } from "../tokens";

// The Company profile layout shared by Leads, Voice and Social: a line saying what the page is for, how many sections are done, and a row of
// section tabs (title, what it is for, a status chip), with the open section below. Each plugin passes its own sections and forms.
// sections: [{ id, title, purpose, state?: { done, label } }]. A section without a state shows no chip, and "done of" counts only those with one.
const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

const css = `
.cp-tabs { display: inline-flex; max-width: 100%; box-sizing: border-box; min-height: 36px; gap: 3px; padding: 3px; overflow-x: auto; background: var(--ui-sunken); border: 1px solid var(--ui-line); border-radius: 10px; }
.cp-tab { all: unset; box-sizing: border-box; cursor: pointer; display: inline-flex; align-items: center; gap: 8px; min-height: 30px; padding: 0 12px; border-radius: 7px; white-space: nowrap; color: var(--ui-muted); }
.cp-tab:hover { color: var(--ui-ink); }
.cp-tab:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: -2px; }
.cp-tab[aria-selected="true"] { background: var(--ui-surface); color: var(--ui-ink); box-shadow: 0 1px 3px rgba(0,0,0,.12); }
.cp-split { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 14px; align-items: start; }
@media (max-width: 960px) { .cp-split { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 760px) { .cp-tab { min-height: 40px; } }
`;

export function ProfileChip({ state }) {
  if (!state) return null;
  const tone = state.done ? { background: C.successSoft, color: C.successInk } : { background: C.amberSoft, color: C.warningInk };
  return <span style={{ ...text, ...tone, fontSize: 11.5, fontWeight: 600, borderRadius: 6, padding: "2px 8px", whiteSpace: "nowrap" }}>{state.label}</span>;
}

export function ProfileTabs({ intro, sections, active, onChange, label = "Company profile sections", next = null, children }) {
  const counted = sections.filter((s) => s.state);
  const done = counted.filter((s) => s.state.done).length;
  const purpose = String(sections.find((s) => s.id === active)?.purpose || "").replace(/\.$/, "");
  const keys = sections.map((s) => s.id);
  const onKey = (e) => {
    const i = keys.indexOf(active);
    if (e.key === "ArrowRight") { e.preventDefault(); onChange(keys[(i + 1) % keys.length]); }
    if (e.key === "ArrowLeft") { e.preventDefault(); onChange(keys[(i + keys.length - 1) % keys.length]); }
  };
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 14 }}>
      <style>{css}</style>
      <div style={{ ...muted, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <span style={{ flex: "1 1 320px" }}>{intro}</span>
        {counted.length ? (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }} aria-label={`${done} of ${counted.length} sections done`}>
            <span style={{ width: 120, height: 6, borderRadius: 3, background: C.border, overflow: "hidden" }} aria-hidden="true">
              <span style={{ display: "block", height: "100%", width: `${(done / counted.length) * 100}%`, background: C.cobalt }} />
            </span>
            <span style={{ fontWeight: 600, color: C.textInk }}>{done} of {counted.length} done</span>
          </span>
        ) : null}
      </div>

      {next}
      <div className="cp-tabs" role="tablist" aria-label={label} onKeyDown={onKey} style={{ justifySelf: "start" }}>
        {sections.map((s) => (
          <button key={s.id} type="button" role="tab" id={`cp-tab-${s.id}`} aria-selected={active === s.id} aria-controls="cp-panel" tabIndex={active === s.id ? 0 : -1}
            className="cp-tab" onClick={() => onChange(s.id)}>
            <span style={{ ...text, fontSize: 13, fontWeight: 600 }}>{s.title}</span>
            <ProfileChip state={s.state} />
          </button>
        ))}
      </div>

      <div id="cp-panel" role="tabpanel" aria-labelledby={`cp-tab-${active}`}>
        {purpose ? <p style={{ ...muted, margin: "0 0 10px" }}>{purpose}.</p> : null}
        {children}
      </div>
    </div>
  );
}
