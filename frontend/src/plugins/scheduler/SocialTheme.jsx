import React, { useEffect, useRef, useState } from "react";
import { Globe, Upload } from "lucide-react";
import { Loader } from "../../app/Loader";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { COLOURS, kitChanges, LAYOUTS, movedOn, POSITION_NAMES, setColour } from "./brandLookChanges";
import { PageTabs, pageCss, Switch, tabPanel } from "./pageParts";
import { SaveBar, usePageSaver, useSaveSection } from "./PageSaver";

// Brand look: the company's logo, colours and what it does, kept once and used in every post. services/brand_kit.py puts them on the pictures.

const TABS = [["logo", "Logo"], ["colours", "Colours"], ["layout", "Bar and footer"], ["business", "Your business"]];
const TAB_NAMES = { switch: "On and off", ...Object.fromEntries(TABS) };
const FOUND = [["name", "Name"], ["logo", "Logo"], ["colour", "Colours"], ["about", "What you do"], ["products", "What you sell"]];
const AFTER_SAVE = [
  ["Posts still to go out", "Their pictures get the new logo, colours and bar straight away. Posts already approved stay approved."],
  ["Posts already published", "What is on LinkedIn, Instagram and the rest does not change."],
  ["Your business details", "Used the next time the AI writes a post. Posts already written keep their words."],
  ["AI picture colours", "Used for the next picture the AI makes. Pictures already made are not redrawn."],
];

const css = `
.bl{display:grid;gap:16px}.bl .sa-tabs,.bl .sa-panel{margin-bottom:0}.bl h2+.sa-s{margin-top:2px}
.bl-head{display:flex;gap:14px;align-items:center;flex-wrap:wrap;padding:14px 18px}.bl-head>div{flex:1 1 220px;min-width:0}.bl-head b{font-size:14px}
.bl-in{width:100%;box-sizing:border-box;border:1px solid ${C.border};border-radius:8px;padding:9px 11px;background:${C.surface};color:${C.ink};font:400 13px/1.45 ${FONT_BODY}}.bl-in:focus-visible{outline:2px solid ${C.teal};outline-offset:1px}
.bl-stack{display:grid;gap:14px;min-width:0}.bl-work{display:grid;grid-template-columns:minmax(0,1fr) clamp(230px,34cqw,320px);gap:16px;align-items:start}.bl-work.wide{grid-template-columns:minmax(0,1fr)}
.bl-prev{position:sticky;top:0;padding:14px}.bl-prev[hidden]{display:none}.bl-pic{position:relative;aspect-ratio:4/5;border-radius:10px;overflow:hidden;margin:10px 0;background:${C.paper}}.bl-pic img{width:100%;height:100%;display:block;object-fit:cover}
.bl-spots{position:absolute;inset:0;display:grid;grid-template:repeat(3,1fr)/repeat(3,1fr)}.bl-spots button{all:unset;cursor:pointer;display:grid;place-items:center}.bl-spots button:after{content:"";width:15px;height:15px;border-radius:99px;border:2px dashed ${C.surface};background:rgba(15,23,42,.28)}
.bl-spots button[aria-pressed=true]:after{background:${C.teal};border-style:solid}.bl-spots button:hover:after{background:${C.teal}}.bl-spots button:focus-visible{outline:3px solid ${C.teal};outline-offset:-4px}
.bl-tiles{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}
:is(.bl-logo,.bl-pre,.bl-tpl){all:unset;box-sizing:border-box;cursor:pointer;border:1.5px solid ${C.border};border-radius:12px;background:${C.surface}}:is(.bl-logo,.bl-pre,.bl-tpl)[aria-pressed=true]{border-color:${C.teal};box-shadow:0 0 0 1.5px ${C.teal}}:is(.bl-logo,.bl-pre,.bl-tpl):focus-visible{outline:2px solid ${C.teal};outline-offset:2px}
.bl-logo{width:132px;height:80px;padding:8px;display:grid;place-items:center;font-weight:600;color:${C.slate}}.bl-logo img{max-width:100%;max-height:60px;object-fit:contain}.bl-logo.up{border-style:dashed}
.bl-rng{display:grid;grid-template-columns:90px minmax(0,1fr) 48px;gap:12px;align-items:center;font-weight:600}.bl-rng input{width:100%;accent-color:${C.teal}}.bl-rng output{text-align:right;color:${C.slate}}
.bl-pres{display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:10px;margin-top:12px}.bl-pre{overflow:hidden}.bl-pre i{display:flex;height:42px}.bl-pre i s{flex:1}.bl-pre i s:first-child{flex:2}.bl-pre b{display:block;padding:7px 10px;font-size:12.5px}
.bl-col{display:grid;grid-template-columns:44px minmax(0,1fr) 104px;gap:12px;align-items:center;padding:10px 0}.bl-col+.bl-col{border-top:1px solid ${C.border}}.bl-col b{display:block}.bl-col input[type=color]{width:44px;height:38px;padding:2px;border:1px solid ${C.border};border-radius:9px;background:${C.surface};cursor:pointer}
.bl-tpls{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-top:12px}.bl-tpl{padding:12px}.bl-tpl em{display:block;position:relative;height:92px;border-radius:8px;overflow:hidden;background:${C.border};margin-bottom:8px}.bl-tpl em i{position:absolute}.bl-tpl b{display:block}.bl-tpl small{color:${C.slate}}
.bl-it{display:flex;align-items:center;gap:10px;padding:5px 0}.bl-it+.bl-it{border-top:1px solid ${C.border}}.bl-it .bl-in{border-color:transparent;padding:6px 8px}.bl-it .bl-in:hover{border-color:${C.border}}.bl-it u{text-decoration:none;width:22px;height:22px;border-radius:99px;background:${C.tealSoft};color:${C.teal};display:grid;place-items:center;font-size:11.5px;font-weight:700;flex:none}
.bl-ok{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;list-style:none;margin:0;padding:0}.bl-ok li{border:1px solid ${C.border};border-radius:9px;padding:8px 10px;font-weight:600;color:${C.teal}}.bl-ok .n{color:${C.warningInk};background:${C.amberSoft};border-color:${C.amber}}
.bl-err{color:${C.red};font-weight:600}
.bl-what{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px;margin-top:12px}.bl-what div{border:1px solid ${C.border};border-radius:11px;padding:11px 13px}.bl-what b{display:block}
@container (max-width:600px){.bl-work{grid-template-columns:minmax(0,1fr)}.bl-prev{position:static;order:-1}.bl-pic{max-width:250px;margin:10px auto}}
@container (max-width:480px){.bl-col{grid-template-columns:44px minmax(0,1fr)}.bl-col>.bl-in{grid-column:2}}
`;

function Setting({ title, note, on, onChange }) {
  return <div className="sa-set"><div><h2>{title}</h2><p>{note}</p></div><Switch on={on} label={title} onChange={onChange} /></div>;
}

function ColourRow({ name, note, value, onPick }) {
  const [typed, setTyped] = useState(null); // what is in the box until it is a whole colour code
  const type = (v) => {
    const m = /^#?([0-9a-f]{6})$/i.exec(v.trim());
    setTyped(m ? null : v);
    if (m) onPick("#" + m[1].toUpperCase());
  };
  return (
    <div className="bl-col">
      <input type="color" aria-label={`Pick: ${name}`} value={value} onChange={(e) => { setTyped(null); onPick(e.target.value.toUpperCase()); }} />
      <span><b>{name}</b><span className="sa-s">{note}</span></span>
      <input className="bl-in" aria-label={`${name} code`} value={typed ?? value} maxLength={7} onChange={(e) => type(e.target.value)} onBlur={() => setTyped(null)} />
    </div>
  );
}

function Rows({ title, items, onChange, add, most, width, numbered }) {
  const [text, setText] = useState("");
  const put = () => {
    const t = text.trim();
    if (t && !items.includes(t)) onChange([...items, t]);
    setText("");
  };
  return (
    <div className="sa-card sa-pad"><h2>{title}</h2>
      {items.length ? items.map((t, i) => (
        <div key={i} className="bl-it">
          {numbered ? <u aria-hidden="true">{i + 1}</u> : null}
          <input className="bl-in" aria-label={`${title}, ${i + 1}`} value={t} maxLength={width} onChange={(e) => onChange(items.map((x, n) => (n === i ? e.target.value : x)))} onBlur={() => { if (!t.trim()) onChange(items.filter((_, n) => n !== i)); }} />
          <button type="button" className="sa-q" aria-label={`Remove ${t}`} onClick={() => onChange(items.filter((_, n) => n !== i))}>Remove</button>
        </div>
      )) : <div className="sa-s" style={{ margin: "4px 0" }}>Nothing added yet.</div>}
      {items.length < most ? (
        <form className="sa-row" style={{ marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); put(); }}>
          <input className="bl-in" style={{ flex: "1 1 160px", width: "auto" }} aria-label={add} placeholder={add} value={text} maxLength={width} onChange={(e) => setText(e.target.value)} onBlur={put} />
          <button type="submit" className="ui-btn ui-btn--secondary">Add</button>
        </form>
      ) : <div className="sa-s" style={{ marginTop: 8 }}>That is the most you can add ({most}).</div>}
    </div>
  );
}

function LayoutPicture({ id, colour }) {
  const bar = { left: 0, right: 0, height: 18, background: colour };
  return (
    <em aria-hidden="true">
      {id === "logo" ? <i style={{ left: 8, bottom: 8, width: 26, height: 12, borderRadius: 3, background: colour }} /> : <i style={{ ...bar, [id === "banner" ? "top" : "bottom"]: 0 }} />}
      {id === "frame" ? <i style={{ inset: 0, border: `5px solid ${colour}` }} /> : null}
    </em>
  );
}

export function ThemePage({ showToast, onOpenVoice }) {
  const [meta, setMeta] = useState(null);
  const [kit, setKit] = useState(null);
  const [saved, setSaved] = useState(null);
  const [filling, setFilling] = useState(false); // past the first "Start with your website" card
  const [tab, setTab] = useState("logo");
  const [more, setMore] = useState(false);
  const [dark, setDark] = useState(false);
  const [site, setSite] = useState("");
  const [readOpen, setReadOpen] = useState(false);
  const [reading, setReading] = useState(false);
  const [found, setFound] = useState(null);
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [filed, setFiled] = useState(null); // what the person's own files gave us
  const [reading2, setReading2] = useState(false);
  const [problem, setProblem] = useState(null); // { at: "load" | "site" | "logo", text }
  const [preview, setPreview] = useState("");
  const [previewError, setPreviewError] = useState("");
  const docsRef = useRef(null);
  const fileRef = useRef(null);
  const saver = usePageSaver();

  useEffect(() => {
    api.getBrandKit().then((d) => {
      const start = !d.saved && !d.kit.logoUrl;
      setMeta({ ...d, fresh: start });
      setFilling(!start);
      setKit(start ? { ...d.kit, enabled: true } : d.kit);
      setSaved(d.kit);
      setSite(d.kit.website || "");
    }).catch((e) => setProblem({ at: "load", text: e.message || "Could not load your brand look." }));
  }, []);

  useEffect(() => {
    if (!kit || !filling) return undefined;
    let alive = true;
    const t = window.setTimeout(() => {
      api.previewBrandKit({ kit, sample: dark ? "dark" : "light" }).then((r) => { if (alive) { setPreview(r.image); setPreviewError(""); } })
        .catch((e) => { if (alive) setPreviewError(e.message || "The preview could not be drawn."); });
    }, 350);
    return () => { alive = false; window.clearTimeout(t); };
  }, [kit, dark, filling]);

  const changes = filling ? kitChanges(saved, kit, meta ? meta.presets : []) : [];
  const tabsChanged = [...new Set(changes.map((c) => c.tab))];
  const undoAll = () => {
    setKit(meta.fresh ? { ...saved, enabled: true } : saved);
    if (meta.fresh) setFilling(false);
    setFound(null); setFiled(null); setProblem(null); setReadOpen(false); setPasting(false);
  };
  const save = async () => {
    const r = await api.saveBrandKit(kit);
    setSaved(r.kit);
    setKit((now) => (now === kit ? r.kit : now));
    setMeta((m) => ({ ...m, fresh: false }));
    window.dispatchEvent(new Event("aivhub:brand-kit"));
  };
  useSaveSection(saver, "look", {
    label: tabsChanged.map((t) => TAB_NAMES[t]).join(", "), dirty: changes.length > 0, save, undo: undoAll,
    changes: changes.map(({ back, tab: _, ...c }) => ({ ...c, undo: () => setKit(back) })),
  });

  if (problem && problem.at === "load") return <div role="alert" style={{ padding: 24, color: C.red }}>{problem.text}</div>;
  if (!kit || !meta) return <Loader compact label="Loading your brand look" />;
  const set = (k, v) => setKit((o) => ({ ...o, [k]: v }));
  const setBusiness = (k, v) => setKit((o) => ({ ...o, business: { ...o.business, [k]: v } }));
  const pickPreset = (p) => setKit((o) => ({ ...o, preset: p.id, colours: { ...p.colours }, primary: p.colours.primary }));

  const readSite = async (e) => {
    e.preventDefault();
    if (!site.trim()) return;
    setReading(true); setProblem(null); setFound(null); setFiled(null);
    try {
      const r = await api.brandKitFromWebsite(site.trim(), pasted);
      setKit((o) => ({
        ...o,
        name: r.name || o.name, website: r.website || o.website, footerText: r.footerText || o.footerText,
        preset: "custom", colours: { ...o.colours, ...(r.palette || {}) }, primary: (r.palette && r.palette.primary) || o.primary,
        logoUrl: r.logoUrl || o.logoUrl, logoOptions: r.logos && r.logos.length ? r.logos : o.logoOptions,
        template: o.template === "logo" && !(r.logoUrl || o.logoUrl) ? "footer" : o.template,
        business: { ...o.business, ...Object.fromEntries(Object.entries(r.business || {}).filter(([, v]) => (Array.isArray(v) ? v.length : v))) },
        useInPosts: Boolean(r.found && r.found.about) || o.useInPosts,
      }));
      setFound(r);
      setFilling(true);
      setReadOpen(true);
    } catch (err) { setProblem({ at: "site", text: err.message || "We could not read that website." }); }
    setReading(false);
  };

  const pickLogo = async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try { const r = await api.uploadBrandLogo(file); setKit((o) => ({ ...o, logoUrl: r.logoUrl, logoOptions: [r.logoUrl, ...o.logoOptions.filter((u) => u !== r.logoUrl)].slice(0, 6) })); setProblem(null); }
    catch (err) { setProblem({ at: "logo", text: err.message || "That logo could not be uploaded." }); }
  };

  const readFiles = async (e) => {
    const picked = Array.from((e.target.files) || []);
    e.target.value = "";
    if (!picked.length) return;
    setReading2(true); setProblem(null); setFiled(null);
    try {
      const r = await api.uploadBrandDocuments(picked);
      const b = r.business || {};
      setKit((o) => {
        const merge = (a, extra) => [...a, ...extra.filter((x) => !a.some((y) => y.toLowerCase() === x.toLowerCase()))].slice(0, 10);
        return {
          ...o,
          logoUrl: o.logoUrl || (r.logos && r.logos[0]) || "",
          logoOptions: [...o.logoOptions, ...(r.logos || []).filter((u) => !o.logoOptions.includes(u))].slice(0, 6),
          colours: found && found.found && found.found.colour ? o.colours : { ...o.colours, ...(r.palette || {}) },
          preset: r.palette && r.palette.primary && !(found && found.found && found.found.colour) ? "custom" : o.preset,
          primary: r.palette && r.palette.primary && !(found && found.found && found.found.colour) ? r.palette.primary : o.primary,
          footerText: o.footerText && o.footerText.includes("·") && r.phone && !o.footerText.includes(r.phone) ? `${o.footerText} · ${r.phone}`.slice(0, 120) : o.footerText,
          business: { ...o.business, summary: o.business.summary || b.summary || "", products: merge(o.business.products, b.products || []), howItWorks: merge(o.business.howItWorks, b.howItWorks || []) },
          useInPosts: Boolean(b.summary || (b.products && b.products.length)) || o.useInPosts,
        };
      });
      setFiled(r);
    } catch (err) { setProblem({ at: "site", text: err.message || "We could not read those files." }); }
    setReading2(false);
  };

  const logos = [...new Set([kit.logoUrl, ...kit.logoOptions].filter(Boolean))].sort((a, b) => kit.logoOptions.indexOf(a) - kit.logoOptions.indexOf(b));
  const moving = tab === "logo" && kit.enabled && Boolean(kit.logoUrl);
  const err = (at) => (problem && problem.at === at ? <div role="alert" className="bl-err">{problem.text}</div> : null);

  const websiteCard = (
    <section className="sa-card sa-pad bl-stack" aria-labelledby="bl-site">
      <div><h2 id="bl-site">{filling ? "Read from your website" : "Start with your website"}</h2>
        <div className="sa-s">{found ? "Here is what we found. Check the tabs below, then save." : filling ? "Read it again if your website has changed. You check it before anything is saved." : "We read it and fill in your logo, colours and what you sell. You check it before anything is saved."}</div></div>
      <form className="sa-row" onSubmit={readSite}>
        <input className="bl-in" style={{ flex: "1 1 220px", width: "auto" }} type="text" inputMode="url" autoComplete="url" aria-label="Website address" placeholder="yourcompany.com" value={site} onChange={(e) => setSite(e.target.value)} />
        <button type="submit" className="ui-btn ui-btn--primary" disabled={reading || !site.trim()}><Globe size={15} aria-hidden="true" /> {reading ? "Reading…" : "Read my website"}</button>
        {filling ? null : <button type="button" className="sa-q" disabled={reading} onClick={() => { setProblem(null); setFilling(true); }}>Fill it in myself</button>}
      </form>
      {err("site")}
      {found ? (
        <>
          <ul className="bl-ok" role="status" aria-label={`Found on ${found.website}`}>
            {FOUND.map(([k, w]) => <li key={k} className={found.found[k] ? "" : "n"}>{found.found[k] ? `✓ ${w}` : `${w}: still needed`}</li>)}
          </ul>
          {found.note ? <div className="sa-s">{found.note}</div> : null}
          <div className="sa-row">
            <span className="sa-s" style={{ flex: "1 1 240px" }}>Missing something? Send a brochure, a price list or your logo, or paste the words. Files are read here and not kept.</span>
            <button type="button" className="ui-btn ui-btn--secondary" disabled={reading2} onClick={() => docsRef.current && docsRef.current.click()}><Upload size={15} aria-hidden="true" /> {reading2 ? "Reading…" : "Upload files"}</button>
            <button type="button" className="ui-btn ui-btn--secondary" aria-expanded={pasting} onClick={() => setPasting(!pasting)}>Paste text</button>
            <input ref={docsRef} type="file" multiple accept=".pdf,.docx,.txt,.md,.csv,image/png,image/jpeg,image/webp" onChange={readFiles} style={{ display: "none" }} aria-label="Documents or pictures" />
          </div>
          {pasting ? (
            <div className="bl-stack">
              <textarea className="bl-in" rows={4} maxLength={20000} aria-label="Text about your business" placeholder="Paste your About text, a brochure or a product list." value={pasted} onChange={(e) => setPasted(e.target.value)} />
              <div><button type="button" className="ui-btn ui-btn--secondary" disabled={!pasted.trim() || reading} onClick={readSite}>{reading ? "Reading…" : "Use this text"}</button></div>
            </div>
          ) : null}
        </>
      ) : null}
      {filed ? (
        <div role="status">
          {filed.read.length ? `Read ${filed.read.length} ${filed.read.length === 1 ? "file" : "files"}. Check the tabs below.` : "We could not use those files."}
          {filed.skipped.map((s) => <div key={s.name} className="bl-err">{s.name}: {s.reason}</div>)}
        </div>
      ) : null}
    </section>
  );

  const logoTab = (
    <>
      <div className="sa-card sa-pad"><h2>Which logo</h2><div className="sa-s">A PNG with a clear background works best.</div>
        <div className="bl-tiles" role="group" aria-label="Logos">
          {logos.map((u, i) => <button key={u} type="button" className="bl-logo" aria-pressed={kit.logoUrl === u} aria-label={`Logo ${i + 1}`} onClick={() => set("logoUrl", u)}><img src={u} alt="" /></button>)}
          <button type="button" className="bl-logo up" onClick={() => fileRef.current && fileRef.current.click()}>+ Upload</button>
          <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={pickLogo} style={{ display: "none" }} aria-label="Logo file" />
        </div>
        {err("logo")}
        {kit.logoUrl ? <button type="button" className="sa-q" style={{ marginLeft: -8 }} onClick={() => set("logoUrl", "")}>Use no logo</button> : null}
      </div>
      {kit.logoUrl ? (
        <>
          <div className="sa-card sa-pad bl-stack">
            <div><h2>Where it goes and how big</h2><div className="sa-s">{kit.enabled ? "Click a spot on the picture. " : "Switch your branding on to move it. "}Now: <b>{POSITION_NAMES[kit.logoPosition]}</b>.</div></div>
            <label className="bl-rng">Size<input type="range" min={8} max={40} value={kit.logoSize} onChange={(e) => set("logoSize", Number(e.target.value))} /><output>{kit.logoSize}%</output></label>
            <label className="bl-rng">See-through<input type="range" min={0} max={90} step={5} value={100 - kit.logoOpacity} onChange={(e) => set("logoOpacity", 100 - Number(e.target.value))} /><output>{100 - kit.logoOpacity}%</output></label>
            {Object.keys(kit.networks || {}).length ? (
              <div className="sa-row sa-fix"><span>You moved the logo by hand for <b>{movedOn(kit.networks)}</b>. Those posts keep their own spot.</span>
                <button type="button" className="ui-btn ui-btn--secondary" onClick={() => set("networks", {})}>Use this spot everywhere</button></div>
            ) : null}
          </div>
          <div className="sa-card">
            <Setting title="Remove the logo's white background" note="For a logo saved on a white block." on={kit.logoKnockout} onChange={(v) => set("logoKnockout", v)} />
            <Setting title="Put a plain block behind the logo" note="Helps when the logo is hard to see on a busy picture." on={kit.logoBackdrop} onChange={(v) => set("logoBackdrop", v)} />
          </div>
        </>
      ) : null}
    </>
  );

  const coloursTab = (
    <>
      <div className="sa-card sa-pad"><h2>Start from a set</h2><div className="sa-s">Pick one, or set your own colours below.</div>
        <div className="bl-pres" role="group" aria-label="Colour sets">
          {meta.presets.map((p) => (
            <button key={p.id} type="button" className="bl-pre" aria-pressed={kit.preset === p.id} onClick={() => pickPreset(p)}>
              <i aria-hidden="true">{["primary", "accent", "accent2"].map((r) => <s key={r} style={{ background: p.colours[r] }} />)}</i><b>{p.name}</b>
            </button>
          ))}
        </div>
      </div>
      <div className="sa-card sa-pad"><h2>Your colours</h2>
        {COLOURS.slice(0, more ? 5 : 3).map(([role, name, note]) => <ColourRow key={role} name={name} note={note} value={kit.colours[role]} onPick={(v) => setKit((o) => setColour(o, saved, role, v))} />)}
        <button type="button" className="sa-q" style={{ marginLeft: -8 }} aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Show fewer" : "More colours"}</button>
      </div>
      <div className="sa-card"><Setting title="Use my colours in new AI pictures" note="The AI draws around your main colour and highlights." on={kit.useInPictures} onChange={(v) => set("useInPictures", v)} /></div>
    </>
  );

  const layoutTab = (
    <>
      <div className="sa-card sa-pad"><h2>What goes around the picture</h2>
        <div className="bl-tpls" role="group" aria-label="Layout">
          {Object.entries(LAYOUTS).map(([id, [name, note]]) => (
            <button key={id} type="button" className="bl-tpl" aria-pressed={kit.template === id} onClick={() => set("template", id)}><LayoutPicture id={id} colour={kit.colours.primary} /><b>{name}</b><small>{note}</small></button>
          ))}
        </div>
      </div>
      <div className="sa-card">
        {kit.template === "logo" ? <div className="sa-s sa-pad">“Logo only” has no bar, so there is no footer line. Pick another layout to add one.</div> : (
          <>
            <label className="sa-f sa-pad">Footer line<small>Your name, website or phone number. {kit.footerText.length} of 120 characters.</small>
              <input value={kit.footerText} maxLength={120} placeholder="Your name · yourcompany.com · 0113 000 0000" onChange={(e) => set("footerText", e.target.value)} /></label>
            <Setting title="Thin highlight line on the bar" note="A fine line in your highlight colour." on={kit.accentLine} onChange={(v) => set("accentLine", v)} />
          </>
        )}
      </div>
    </>
  );

  const businessTab = (
    <>
      <div className="sa-card sa-pad bl-stack">
        <div><h2>What the AI knows about you</h2><div className="sa-s">It writes your posts from these facts, so it never has to guess.</div></div>
        <label className="sa-f">Business name<input value={kit.name} maxLength={80} onChange={(e) => set("name", e.target.value)} /></label>
        <label className="sa-f">What you do<textarea value={kit.business.summary} maxLength={600} rows={3} onChange={(e) => setBusiness("summary", e.target.value)} /></label>
        <label className="sa-f">Your slogan<input value={kit.business.tagline} maxLength={140} onChange={(e) => setBusiness("tagline", e.target.value)} /></label>
      </div>
      <div className="sa-two">
        <Rows title="What you sell" items={kit.business.products} onChange={(v) => setBusiness("products", v)} add="Add a product or service" most={10} width={80} />
        <Rows title="How it works" items={kit.business.howItWorks} onChange={(v) => setBusiness("howItWorks", v)} add="Add a step" most={8} width={120} numbered />
      </div>
      <div className="sa-card"><Setting title="Use this when the AI writes my posts" note="Only these facts are given to it. It is told not to invent products, prices or claims." on={kit.useInPosts} onChange={(v) => set("useInPosts", v)} /></div>
      {onOpenVoice ? (
        <div className="sa-card sa-pad sa-row sa-between"><div><h2>How your posts sound</h2><div className="sa-s">Tone, who you write for, and words to use or avoid.</div></div>
          <button type="button" className="ui-btn ui-btn--secondary" onClick={onOpenVoice}>Open Brand voice</button></div>
      ) : null}
    </>
  );
  const content = { logo: logoTab, colours: coloursTab, layout: layoutTab, business: businessTab };

  return (
    <div style={{ padding: "18px clamp(14px, 2.5vw, 28px) 48px" }}>
      <style>{pageCss + css}</style>
      <div className="sa"><div className="bl">
        {filling ? (
          <div className="sa-card bl-head">
            <Switch on={kit.enabled} label="Put my branding on every post picture" onChange={(v) => set("enabled", v)} />
            <div><b>{kit.enabled ? "Your branding goes on every post picture" : "Your branding is off"}</b>
              <div className="sa-s">{kit.enabled !== saved.enabled ? (kit.enabled ? "Not on yet. It starts when you save." : "Still on until you save.") : kit.enabled ? "You can turn it off for a single post, under its picture." : "Pictures go out without your logo, bar or footer."}</div></div>
            <button type="button" className="ui-btn ui-btn--secondary" aria-expanded={readOpen} onClick={() => setReadOpen(!readOpen)}>{readOpen ? "Close" : "Read my website"}</button>
          </div>
        ) : null}
        {!filling || readOpen ? websiteCard : null}
        {filling ? (
          <>
            <PageTabs id="bl" label="Brand look" tabs={TABS} tab={tab} setTab={setTab} marks={Object.fromEntries(tabsChanged.map((t) => [t, "Not saved yet"]))} />
            <div className={`bl-work${tab === "business" ? " wide" : ""}`}>
              <div style={{ minWidth: 0 }}>{TABS.map(([id]) => <div key={id} {...tabPanel("bl", id, tab)}>{content[id]}</div>)}</div>
              <aside className="sa-card bl-prev" aria-label="Preview" hidden={tab === "business"}>
                <div className="sa-row sa-between"><h2>Preview</h2>
                  <span className="sa-seg" role="group" aria-label="Sample picture"><button type="button" aria-pressed={!dark} onClick={() => setDark(false)}>Light</button><button type="button" aria-pressed={dark} onClick={() => setDark(true)}>Dark</button></span></div>
                <div className="bl-pic">
                  {preview ? <img src={preview} alt="A sample post picture with your branding" /> : null}
                  {moving ? (
                    <div className="bl-spots" role="group" aria-label="Where the logo goes">
                      {meta.positions.map((p) => <button key={p} type="button" aria-pressed={kit.logoPosition === p} aria-label={POSITION_NAMES[p]} title={POSITION_NAMES[p]} onClick={() => set("logoPosition", p)} />)}
                    </div>
                  ) : null}
                </div>
                {previewError ? <div role="alert" className="bl-err">{previewError}</div> : <div className="sa-s">{moving ? "Click a circle to move your logo." : "A sample picture. Your real pictures keep their own look."}</div>}
              </aside>
            </div>
            <section className="sa-card sa-pad" aria-labelledby="bl-after"><h2 id="bl-after">What happens after you save</h2>
              <div className="bl-what">{AFTER_SAVE.map(([t, s]) => <div key={t}><b>{t}</b><span className="sa-s">{s}</span></div>)}</div></section>
          </>
        ) : null}
        <SaveBar saver={saver} showToast={showToast} savedText={saved.enabled ? "Your posts still to go out use this look now." : "Your branding stays off until you switch it on."} />
      </div></div>
    </div>
  );
}
