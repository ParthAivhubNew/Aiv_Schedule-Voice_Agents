import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { ProfileBox } from "./EmailWriter";
import { IcpEditor } from "./IcpEditor";
import { LiaCard } from "./LiaCard";
import { SECTIONS, doneCount, sectionStates } from "./companyProfileLogic";

// Company profile: four sections as tabs (About you, Ideal customer, Email footer, Why you may email), each with a status, and a count of
// how many are done. The forms inside are the ones the page always had; this only arranges them and keeps the statuses current.
const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

const css = `
.cp-tabs { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.cp-tab { all: unset; box-sizing: border-box; cursor: pointer; display: grid; gap: 4px; padding: 12px 14px; background: var(--ui-surface);
  border: 1px solid var(--ui-line); border-radius: var(--ui-r); min-width: 0; }
.cp-tab:hover { border-color: var(--ui-line-strong); }
.cp-tab:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.cp-tab[aria-selected="true"] { border-color: var(--ui-accent); box-shadow: inset 0 0 0 1px var(--ui-accent); }
.cp-split { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 14px; align-items: start; }
@media (max-width: 960px) { .cp-tabs { grid-template-columns: repeat(2, minmax(0, 1fr)); } .cp-split { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 520px) { .cp-tabs { grid-template-columns: minmax(0, 1fr); } }
`;

function Chip({ state }) {
  if (!state) return null;
  const tone = state.done ? { background: C.successSoft, color: C.successInk } : { background: C.amberSoft, color: C.warningInk };
  return <span style={{ ...text, ...tone, fontSize: 11.5, fontWeight: 600, borderRadius: 6, padding: "2px 8px", whiteSpace: "nowrap" }}>{state.label}</span>;
}

export function CompanyProfilePage() {
  const [tab, setTab] = useState("about");
  const [data, setData] = useState({ writing: null, icp: null, lia: null });
  const alive = useRef(true);

  const refresh = useCallback(() => {
    // Each answer arrives on its own, so one that fails to load leaves only its own status blank.
    api.emailGetWritingProfile().then((writing) => alive.current && setData((d) => ({ ...d, writing }))).catch(() => {});
    api.getIcp().then((icp) => alive.current && setData((d) => ({ ...d, icp }))).catch(() => {});
    api.getLia().then((lia) => alive.current && setData((d) => ({ ...d, lia }))).catch(() => {});
  }, []);
  useEffect(() => { alive.current = true; refresh(); return () => { alive.current = false; }; }, [refresh]);

  const states = sectionStates(data);
  const done = doneCount(states);
  const keys = SECTIONS.map((s) => s.id);
  const onKey = (e) => {
    const i = keys.indexOf(tab);
    if (e.key === "ArrowRight") { e.preventDefault(); setTab(keys[(i + 1) % keys.length]); }
    if (e.key === "ArrowLeft") { e.preventDefault(); setTab(keys[(i + keys.length - 1) % keys.length]); }
  };

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <style>{css}</style>
      <div style={{ ...muted, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <span style={{ flex: "1 1 320px" }}>Set this up once. The AI uses it in every email, fit scores use it to rank companies, and it keeps your emails legal.</span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }} aria-label={`${done} of ${SECTIONS.length} sections done`}>
          <span style={{ width: 120, height: 6, borderRadius: 3, background: C.paperSoft, overflow: "hidden" }} aria-hidden="true">
            <span style={{ display: "block", height: "100%", width: `${(done / SECTIONS.length) * 100}%`, background: C.cobalt }} />
          </span>
          <span style={{ fontWeight: 600, color: C.textInk }}>{done} of {SECTIONS.length} done</span>
        </span>
      </div>

      <div className="cp-tabs" role="tablist" aria-label="Company profile sections" onKeyDown={onKey}>
        {SECTIONS.map((s) => (
          <button key={s.id} type="button" role="tab" id={`cp-tab-${s.id}`} aria-selected={tab === s.id} aria-controls="cp-panel" tabIndex={tab === s.id ? 0 : -1}
            className="cp-tab" onClick={() => setTab(s.id)}>
            <span style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <span style={{ ...text, fontSize: 14, fontWeight: 700, color: C.ink }}>{s.title}</span>
              <Chip state={states[s.id]} />
            </span>
            <span style={{ ...muted, fontSize: 12.5 }}>{s.purpose}</span>
          </button>
        ))}
      </div>

      <div id="cp-panel" role="tabpanel" aria-labelledby={`cp-tab-${tab}`}>
        {tab === "about" ? <ProfileBox page section="about" onChanged={refresh} /> : null}
        {tab === "ideal" ? <IcpEditor onChanged={refresh} /> : null}
        {tab === "footer" ? <ProfileBox page section="footer" onChanged={refresh} /> : null}
        {tab === "lia" ? <LiaCard onChanged={refresh} /> : null}
      </div>
    </div>
  );
}
