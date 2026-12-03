import { C, FONT_BODY } from "../tokens";

// The Company profile layout shared by Leads, Voice and Social: a line saying what the page is for, how many sections are done, and a row of
// section tabs (title, what it is for, a status chip), with the open section below. Each plugin passes its own sections and forms.
// sections: [{ id, title, purpose, state?: { done, label } }]. A section without a state shows no chip, and "done of" counts only those with one.
const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

const css = `
.cp-tabs { display: grid; grid-template-columns: repeat(var(--cp-cols, 4), minmax(0, 1fr)); gap: 10px; }
.cp-tab { all: unset; box-sizing: border-box; cursor: pointer; display: grid; gap: 4px; padding: 12px 14px; background: var(--ui-surface);
  border: 1px solid var(--ui-line); border-radius: var(--ui-r); min-width: 0; }
.cp-tab:hover { border-color: var(--ui-line-strong); }
.cp-tab:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.cp-tab[aria-selected="true"] { border-color: var(--ui-accent); box-shadow: inset 0 0 0 1px var(--ui-accent); }
.cp-split { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 14px; align-items: start; }
@media (max-width: 960px) { .cp-tabs { grid-template-columns: repeat(2, minmax(0, 1fr)); } .cp-split { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 520px) { .cp-tabs { grid-template-columns: minmax(0, 1fr); } }
`;

export function ProfileChip({ state }) {
  if (!state) return null;
  const tone = state.done ? { background: C.successSoft, color: C.successInk } : { background: C.amberSoft, color: C.warningInk };
  return <span style={{ ...text, ...tone, fontSize: 11.5, fontWeight: 600, borderRadius: 6, padding: "2px 8px", whiteSpace: "nowrap" }}>{state.label}</span>;
}

export function ProfileTabs({ intro, sections, active, onChange, label = "Company profile sections", children }) {
  const counted = sections.filter((s) => s.state);
  const done = counted.filter((s) => s.state.done).length;
  const keys = sections.map((s) => s.id);
  const onKey = (e) => {
    const i = keys.indexOf(active);
    if (e.key === "ArrowRight") { e.preventDefault(); onChange(keys[(i + 1) % keys.length]); }
    if (e.key === "ArrowLeft") { e.preventDefault(); onChange(keys[(i + keys.length - 1) % keys.length]); }
  };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <style>{css}</style>
      <div style={{ ...muted, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <span style={{ flex: "1 1 320px" }}>{intro}</span>
        {counted.length ? (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }} aria-label={`${done} of ${counted.length} sections done`}>
            <span style={{ width: 120, height: 6, borderRadius: 3, background: C.paperSoft, overflow: "hidden" }} aria-hidden="true">
              <span style={{ display: "block", height: "100%", width: `${(done / counted.length) * 100}%`, background: C.cobalt }} />
            </span>
            <span style={{ fontWeight: 600, color: C.textInk }}>{done} of {counted.length} done</span>
          </span>
        ) : null}
      </div>

      <div className="cp-tabs" role="tablist" aria-label={label} onKeyDown={onKey} style={{ "--cp-cols": Math.min(sections.length, 4) }}>
        {sections.map((s) => (
          <button key={s.id} type="button" role="tab" id={`cp-tab-${s.id}`} aria-selected={active === s.id} aria-controls="cp-panel" tabIndex={active === s.id ? 0 : -1}
            className="cp-tab" onClick={() => onChange(s.id)}>
            <span style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <span style={{ ...text, fontSize: 14, fontWeight: 700, color: C.ink }}>{s.title}</span>
              <ProfileChip state={s.state} />
            </span>
            <span style={{ ...muted, fontSize: 12.5 }}>{s.purpose}</span>
          </button>
        ))}
      </div>

      <div id="cp-panel" role="tabpanel" aria-labelledby={`cp-tab-${active}`}>{children}</div>
    </div>
  );
}
