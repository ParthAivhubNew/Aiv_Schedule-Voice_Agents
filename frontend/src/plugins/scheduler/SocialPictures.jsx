import React, { useEffect, useState } from "react";
import { Loader } from "../../app/Loader";
import { Pencil } from "lucide-react";
import { api } from "../../api/apiClient";
import { sayChange, useSaveSection } from "./PageSaver";

// How this company's AI pictures look: a ready look or their own description, the shape and the quality.
// The picture AI itself is chosen by Outreach; these choices only shape what it is asked to draw.

export const LOOKS = [
  ["post_graphic", "Designed post", "Headline, short points and a photo in your colours"],
  ["editorial", "Natural photo", "Real moments in daylight, like a magazine"],
  ["modern_saas", "Modern illustration", "Bold shapes, few colours, light grain"],
  ["minimalist_3d", "Soft 3D", "Clay-like 3D with gentle light"],
  ["cinematic", "Cinematic", "Film-still light and colour"],
  ["b2b_ad", "Bold poster", "Strong shapes, high contrast"],
  ["neon_tech", "Dark and glowing", "Moody scene with glowing light"],
  ["custom", "My own look", "Describe it in your own words"],
];
export const SHAPES = [["4:5", "Portrait", "Instagram, Facebook, LinkedIn"], ["1:1", "Square", "Every network"], ["9:16", "Tall", "Stories and Reels"], ["16:9", "Wide", "X and LinkedIn links"]];
export const QUALITIES = [["standard", "Standard", "Faster"], ["high", "High", "Sharper detail, takes longer"]];

const DRAWN = import.meta.glob("./looks/*.svg", { eager: true, query: "?url", import: "default" });

// A real picture in that look once the server has one, else a drawing of it.
function LookPicture({ look, examples }) {
  const [broken, setBroken] = useState("");
  const drawn = DRAWN[`./looks/${look}.svg`];
  const real = examples[look];
  if (!drawn) return <span className="sa-own"><Pencil size={22} aria-hidden="true" /></span>;
  return <img src={real && broken !== real ? real : drawn} alt="" onError={() => setBroken(real)} />;
}

const PICTURE_KEYS = ["style", "styleCustom", "aspectRatio", "quality"];
const PICTURE_NAMES = { style: ["Look", LOOKS], styleCustom: ["Your own look", []], aspectRatio: ["Shape", SHAPES], quality: ["Quality", QUALITIES] };

export function PictureSettings({ saver, onOpenTheme }) {
  const [s, setS] = useState(null);
  const [saved, setSaved] = useState(null);
  const [examples, setExamples] = useState({});
  useEffect(() => { api.getLookExamples().then((d) => setExamples(d.looks || {})).catch(() => {}); }, []);
  useEffect(() => { api.getImageSettings().then((d) => { setS(d); setSaved(d); }).catch(() => setS(false)); }, []);
  const save = async () => {
    if (s.style === "custom" && (s.styleCustom || "").trim().length < 5) throw new Error("describe your look in a few words first.");
    const d = await api.saveImageSettings(Object.fromEntries(PICTURE_KEYS.map((k) => [k, s[k]])));
    setSaved(d);
    setS((now) => (now === s ? d : now));
  };
  const changes = s && saved ? PICTURE_KEYS.filter((k) => (s[k] ?? "") !== (saved[k] ?? "")).map((k) => {
    const [name, choices] = PICTURE_NAMES[k];
    const say = (v) => (choices.find((x) => x[0] === v) || [])[1] || v || "";
    return { name, ...sayChange(say(saved[k]), say(s[k])), undo: () => setS((o) => ({ ...o, [k]: saved[k] })) };
  }) : [];
  useSaveSection(saver, "pictures", {
    label: "AI pictures", dirty: changes.length > 0, save, undo: () => setS(saved), changes,
  });
  if (s === false) return null;
  if (!s) return <Loader compact label="Loading picture settings" />;
  const set = (k, v) => setS((o) => ({ ...o, [k]: v }));
  const shape = SHAPES.find((x) => x[0] === s.aspectRatio) || SHAPES[0];
  const [w, h] = shape[0].split(":").map(Number);
  const fit = (maxW, maxH) => { const m = Math.min(maxW / w, maxH / h); return { width: w * m, height: h * m }; };
  const look = LOOKS.find((x) => x[0] === s.style) || LOOKS[0];
  return (
    <div className="sa-pics">
      <div className="sa-card sa-pad" style={{ display: "grid", gap: 22 }}>
        <section aria-labelledby="sa-look">
          <h2 id="sa-look">Look</h2>
          <div className="sa-s">The style of every picture the AI draws. You can still ask for something else in a single post.</div>
          <div className="sa-looks">
            {LOOKS.map(([id, name, note]) => (
              <button key={id} type="button" className="sa-look" aria-pressed={s.style === id} onClick={() => set("style", id)}>
                <LookPicture look={id} examples={examples} />
                <span><b>{name}</b><small>{note}</small></span>
              </button>
            ))}
          </div>
          {s.style === "custom" ? (
            <label className="sa-f" style={{ marginTop: 12 }}>Describe your look
              <textarea value={s.styleCustom || ""} maxLength={400} rows={3} onChange={(e) => set("styleCustom", e.target.value)}
                placeholder="e.g. Watercolour, soft pastel colours, lots of white space" />
            </label>
          ) : null}
        </section>
        <section aria-labelledby="sa-shape">
          <h2 id="sa-shape">Shape</h2>
          <div className="sa-shapes">
            {SHAPES.map(([id, name, note]) => {
              const [a, b] = id.split(":").map(Number);
              const m = 46 / Math.max(a, b);
              return (
                <button key={id} type="button" className="sa-shape" aria-pressed={s.aspectRatio === id} onClick={() => set("aspectRatio", id)}>
                  <em aria-hidden="true"><i style={{ width: a * m, height: b * m }} /></em><b>{name}</b><small>{note}</small>
                </button>
              );
            })}
          </div>
        </section>
        <section className="sa-row sa-between" aria-labelledby="sa-quality">
          <div><h2 id="sa-quality">Quality</h2><div className="sa-s">High has sharper detail and takes longer.</div></div>
          <div className="sa-seg">
            {QUALITIES.map(([id, name]) => <button key={id} type="button" aria-pressed={s.quality === id} onClick={() => set("quality", id)}>{name}</button>)}
          </div>
        </section>
      </div>
      <aside className="sa-card sa-pad sa-prev" aria-label="Preview">
        <h2>Preview</h2>
        <div className="sa-frame"><div style={fit(230, 276)}><LookPicture look={s.style} examples={examples} /></div></div>
        <b>{look[1]}, {shape[1].toLowerCase()}</b>
        <p className="sa-s" style={{ margin: "2px 0 12px" }}>{s.style === "custom" ? "Your own look has no example. The AI follows your description." : "An example of the style. Your posts get their own pictures."}</p>
        {onOpenTheme ? <button type="button" className="ui-btn ui-btn--secondary" onClick={onOpenTheme}>Set logo and colours</button> : null}
      </aside>
    </div>
  );
}
