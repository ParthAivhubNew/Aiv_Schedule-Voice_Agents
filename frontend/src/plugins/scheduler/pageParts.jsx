import React, { useRef } from "react";
import { C, FONT_BODY } from "../../tokens";

export const pageCss = `
.sa{container-type:inline-size;max-width:1080px;margin:0 auto;font:13px/1.45 ${FONT_BODY};color:${C.ink}}
.sa h2{font-size:15px;font-weight:700;margin:0;color:${C.ink}}.sa-s{color:${C.slate};font-size:12.5px;line-height:1.45}.sa p{margin:0}
.sa-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.sa-between{justify-content:space-between}
.sa-card{background:${C.surface};border:1px solid ${C.border};border-radius:14px}.sa-pad{padding:18px}
.sa-tabs{display:flex;gap:4px;border-bottom:1px solid ${C.border};overflow-x:auto;margin-bottom:16px}
.sa-tab{all:unset;cursor:pointer;padding:10px 14px;font-weight:600;font-size:13.5px;color:${C.slate};white-space:nowrap;border-radius:8px 8px 0 0;display:flex;gap:7px;align-items:center}
.sa-tab[aria-selected=true]{color:${C.teal};background:${C.tealSoft}}.sa-tab i{width:7px;height:7px;border-radius:9px;background:${C.amber}}
.sa-panel{display:grid;gap:16px;margin-bottom:22px}.sa-panel[hidden]{display:none}
:is(.sa-tab,.sa-look,.sa-shape,.sa-switch,.sa-seg button,.sa-q):focus-visible{outline:2px solid ${C.teal};outline-offset:2px}
.sa-badge{width:40px;height:40px;border-radius:11px;display:grid;place-items:center;font-size:15px;font-weight:800;flex:none}
.sa-acc{display:grid;grid-template-columns:40px minmax(0,1.5fr) minmax(0,1fr) auto;gap:14px;align-items:center;padding:13px 16px}.sa-acc+.sa-acc{border-top:1px solid ${C.border}}
.sa-acc b{font-size:14px;overflow-wrap:anywhere}.sa-acts{display:flex;gap:2px;justify-content:flex-end;align-items:center;flex-wrap:wrap;width:210px}
.sa-state{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:12.5px;color:${C.teal}}.sa-state:before{content:"";width:8px;height:8px;border-radius:9px;background:currentColor}.sa-state.bad{color:${C.warningInk}}
.sa-tag{font-size:11px;font-weight:700;border-radius:99px;padding:2px 8px;background:${C.tealSoft};color:${C.teal};margin-left:6px}
.sa-q{all:unset;cursor:pointer;font-weight:600;font-size:12.5px;color:${C.slate};padding:6px 8px;border-radius:6px}.sa-q:hover{color:${C.teal};background:${C.paper}}
.sa-fix{background:${C.amberSoft};border:1px solid ${C.amber};border-radius:12px;padding:12px 14px}.sa-fix>span{flex:1 1 260px}
.sa-nets{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:10px;margin-top:10px}.sa-net{display:flex;gap:12px;align-items:center;padding:12px 14px}.sa-net>div{flex:1;min-width:0}.sa-net b{display:block;font-size:13.5px}
.sa-pics{display:grid;grid-template-columns:minmax(0,1fr) 268px;gap:16px;align-items:start}
.sa-looks{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px;margin-top:10px}
.sa-look{all:unset;cursor:pointer;box-sizing:border-box;border:1.5px solid ${C.border};border-radius:12px;overflow:hidden;background:${C.surface};display:flex;flex-direction:column}
.sa-look img,.sa-look .sa-own{display:grid;place-items:center;width:100%;aspect-ratio:3/2;object-fit:cover;background:${C.paper};color:${C.slate}}
.sa-look>span:last-child{padding:8px 10px}.sa-look b,.sa-shape b{display:block;font-size:12.5px}.sa-look small,.sa-shape small{color:${C.slate};font-size:11.5px}
.sa-look[aria-pressed=true],.sa-shape[aria-pressed=true]{border-color:${C.teal};box-shadow:0 0 0 1.5px ${C.teal}}
.sa-shapes{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:10px}
.sa-shape{all:unset;cursor:pointer;box-sizing:border-box;border:1.5px solid ${C.border};border-radius:12px;padding:12px 8px;display:grid;justify-items:center;text-align:center}
.sa-shape em{height:46px;display:grid;place-items:center;margin-bottom:6px}.sa-shape em i{display:block;border-radius:4px;background:${C.border}}.sa-shape[aria-pressed=true] em i{background:${C.teal}}
.sa-seg{display:inline-flex;gap:3px;padding:3px;border:1px solid ${C.border};border-radius:9px}.sa-seg button{all:unset;cursor:pointer;padding:6px 14px;border-radius:7px;font-weight:600;color:${C.slate}}.sa-seg button[aria-pressed=true]{background:${C.tealSoft};color:${C.teal}}
.sa-prev{position:sticky;top:0}.sa-frame{height:300px;display:grid;place-items:center;background:${C.paper};border-radius:10px;margin:10px 0}.sa-frame>div{overflow:hidden;border-radius:8px;box-shadow:0 6px 20px rgba(15,23,42,.18);background:${C.surface};display:grid;place-items:center;color:${C.slate}}.sa-frame img{width:100%;height:100%;object-fit:cover;display:block}
.sa-set{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px;padding:18px;align-items:start}.sa-set+.sa-set{border-top:1px solid ${C.border}}.sa-set p{margin-top:3px;color:${C.slate};max-width:62ch}
.sa-switch{all:unset;cursor:pointer;width:42px;height:24px;border-radius:99px;background:${C.slateLight};position:relative}.sa-switch:after{content:"";position:absolute;width:18px;height:18px;border-radius:99px;background:${C.surface};top:3px;left:3px;transition:left .15s}.sa-switch[aria-checked=true]{background:${C.teal}}.sa-switch[aria-checked=true]:after{left:21px}
.sa-f{display:grid;gap:4px;font-weight:600;min-width:0}.sa-f small{font-weight:400;color:${C.slate}}.sa-f :is(input,textarea,select){width:100%;box-sizing:border-box;border:1px solid ${C.border};border-radius:8px;padding:9px 11px;background:${C.surface};color:${C.ink};font:400 13px/1.45 ${FONT_BODY}}.sa-f textarea{resize:vertical}
.sa-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px;align-items:start}
.sa-src{display:flex;gap:12px;align-items:center;padding:11px 16px;border-top:1px solid ${C.border}}.sa-src>div{flex:1;min-width:0;overflow-wrap:anywhere}.sa-src b{display:block}
@container (max-width:660px){.sa-pics{grid-template-columns:minmax(0,1fr)}.sa-prev{position:static}.sa-frame{height:240px}}
@container (max-width:620px){.sa-acc{grid-template-columns:40px minmax(0,1fr)}.sa-acc>:nth-child(n+3){grid-column:2}.sa-acts{justify-content:flex-start;width:auto;margin-left:-8px}.sa-shapes{grid-template-columns:repeat(2,minmax(0,1fr))}.sa-looks{grid-template-columns:repeat(2,minmax(0,1fr))}}
`;

export function Switch({ on, label, onChange }) {
  return <button type="button" role="switch" className="sa-switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)} />;
}

export function PageTabs({ id, label, tabs, tab, setTab, marks = {}, counts = {} }) {
  const ref = useRef(null);
  const onKey = (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = tabs[(tabs.findIndex((t) => t[0] === tab) + step + tabs.length) % tabs.length][0];
    setTab(next);
    const el = ref.current && ref.current.querySelector(`#${id}-tab-${next}`);
    if (el) el.focus();
  };
  return (
    <div className="sa-tabs" role="tablist" aria-label={label} ref={ref} onKeyDown={onKey}>
      {tabs.map(([key, name]) => (
        <button key={key} type="button" role="tab" id={`${id}-tab-${key}`} aria-controls={`${id}-panel-${key}`} aria-selected={tab === key} tabIndex={tab === key ? 0 : -1} className="sa-tab" onClick={() => setTab(key)}>
          {name}{counts[key] ? <span className="sa-s">{counts[key]}</span> : null}{marks[key] ? <i role="img" aria-label={marks[key]} title={marks[key]} /> : null}
        </button>
      ))}
    </div>
  );
}

export const tabPanel = (id, key, tab) => ({ role: "tabpanel", id: `${id}-panel-${key}`, "aria-labelledby": `${id}-tab-${key}`, className: "sa-panel", hidden: tab !== key });
