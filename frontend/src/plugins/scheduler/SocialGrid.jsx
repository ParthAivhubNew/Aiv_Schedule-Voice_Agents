import React, { useEffect, useState } from "react";
import { CalendarDays, ChevronDown, Grid3x3, LayoutGrid } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { BrandedImg } from "./SocialCarousel";

// The "Show posts as" dropdown (Calendar, Carousel, Grid) and the Grid view: every post as a small square, many on screen at once.
// Resting the pointer on a square (or reaching it with Tab) shows the whole post beside it; a click opens the post to change or approve.

export const VIEWS = [["calendar", "Calendar", CalendarDays], ["carousel", "Carousel", LayoutGrid], ["grid", "Grid", Grid3x3]];

const NAMES = { linkedin: "LinkedIn", x: "X", facebook: "Facebook", instagram: "Instagram", threads: "Threads", reddit: "Reddit", telegram: "Telegram" };
const netName = (c) => NAMES[String(c || "").toLowerCase()] || String(c || "");
// [words, tone] for a post's status, as the calendar says it.
export function gridStatus(s) {
  if (s === "posted") return ["Posted", "done"];
  if (s === "publishing") return ["Publishing", "ok"];
  if (s === "scheduled") return ["Scheduled", "ok"];
  if (s === "approved") return ["Approved", "ok"];
  if (s === "failed") return ["Failed", "bad"];
  if (s === "rejected") return ["Rejected", "bad"];
  if (s === "missed") return ["Approval missed", "bad"];
  return ["Waiting for approval", "wait"];
}
const TONE = { done: C.slate, ok: C.teal, bad: C.red, wait: C.amber };
const day = (iso) => { const d = new Date(`${iso}T12:00:00`); return Number.isNaN(d.getTime()) ? String(iso || "") : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };
// Earliest first, the same order as the calendar.
export const gridOrder = (posts) => [...(posts || [])].sort((a, b) => `${a.date || ""} ${a.time || ""}`.localeCompare(`${b.date || ""} ${b.time || ""}`));
// One group per network, in the usual order (LinkedIn first), each with its posts earliest first. Networks with no post are left out.
export function gridGroups(posts) {
  const order = Object.keys(NAMES);
  const by = {};
  gridOrder(posts).forEach((p) => { const c = String(p.channel || "linkedin").toLowerCase(); (by[c] = by[c] || []).push(p); });
  const rank = (c) => (order.indexOf(c) < 0 ? 99 : order.indexOf(c));
  return Object.keys(by).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b)).map((c) => ({ channel: c, name: netName(c), posts: by[c] }));
}
// Where the preview goes: beside the square, on whichever side has room, kept inside the window.
export function previewSpot(r, win, width = 320, height = 480) {
  const right = win.w - r.right > width + 16;
  const left = right ? r.right + 10 : Math.max(8, r.left - width - 10);
  return { left, top: Math.max(8, Math.min(r.top, win.h - height - 8)), width };
}

const css = `
.vp{position:relative;display:inline-flex;align-items:center;flex:none;font-family:${FONT_BODY}}
.vp select{appearance:none;-webkit-appearance:none;height:34px;padding:0 30px 0 34px;border:1px solid ${C.border};border-radius:9px;background:${C.surface};color:${C.ink};font:500 13.5px ${FONT_BODY};cursor:pointer}
.vp select:focus-visible{outline:2px solid ${C.teal};outline-offset:1px}.vp>svg{position:absolute;pointer-events:none;color:${C.slate}}.vp>svg.vp-i{left:11px}.vp>svg.vp-c{right:9px}
.pg{flex:1;min-height:0;overflow-y:auto;padding:16px 20px 24px;font-family:${FONT_BODY};color:${C.ink}}
.pg-top{display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-bottom:12px}.pg-top b{font-size:15px;font-weight:600}.pg-top small{display:block;font-size:12.5px;color:${C.slate}}
.pg-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(128px,1fr));gap:12px}
.pg-tile{all:unset;box-sizing:border-box;cursor:pointer;display:block;border:1px solid ${C.border};border-radius:10px;overflow:hidden;background:${C.surface}}
.pg-tile:hover,.pg-tile:focus-visible{border-color:${C.teal};box-shadow:0 0 0 1px ${C.teal}}
.pg-pic{position:relative;aspect-ratio:1;background:${C.paperSoft};display:grid;place-items:center;overflow:hidden}.pg-pic img{width:100%;height:100%;object-fit:cover;display:block}
.pg-pic span{padding:8px;font-size:12px;line-height:1.35;color:${C.slate};text-align:center;display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}
.pg-dot{position:absolute;top:6px;right:6px;width:10px;height:10px;border-radius:99px;border:2px solid ${C.surface}}
.pg-cap{padding:6px 8px;font-size:11.5px;color:${C.slate};white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.pg-cap b{color:${C.ink};font-weight:600}
.pg-prev{position:fixed;z-index:70;box-sizing:border-box;max-height:calc(100vh - 16px);overflow:hidden;display:flex;flex-direction:column;background:${C.surface};border:1px solid ${C.border};border-radius:12px;box-shadow:var(--ui-shadow-pop,0 12px 32px rgba(20,24,40,.18));pointer-events:none;font-family:${FONT_BODY}}
.pg-prev img{width:100%;max-height:300px;object-fit:cover;display:block;flex:none}.pg-prev div{padding:10px 12px;min-height:0;overflow:hidden}
.pg-prev h3{margin:0 0 2px;font-size:14px;font-weight:600;color:${C.ink};display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.pg-prev small{display:block;font-size:12px;color:${C.slate}}.pg-prev em{font-style:normal;font-weight:600}
.pg-prev p{margin:8px 0 0;font-size:13px;line-height:1.5;color:${C.textInk};white-space:pre-wrap;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:9;-webkit-box-orient:vertical;overflow:hidden}
.pg-group{margin-bottom:22px}.pg-group h3{margin:0 0 8px;font-size:14px;font-weight:600;display:flex;gap:8px;align-items:center}
.pg-group h3 span{font-size:12px;font-weight:500;color:${C.teal};background:${C.tealSoft};border-radius:99px;padding:1px 8px}
.pg-none{padding:40px 16px;text-align:center;color:${C.slate};font-size:14px}
`;

export function ViewPicker({ value, onChange }) {
  const Icon = (VIEWS.find((v) => v[0] === value) || VIEWS[0])[2];
  return (
    <span className="vp" title="Choose how your posts are shown">
      <style>{css}</style>
      <Icon className="vp-i" size={15} aria-hidden="true" />
      <select aria-label="Show posts as" value={value} onChange={(e) => onChange(e.target.value)}>
        {VIEWS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select>
      <ChevronDown className="vp-c" size={14} aria-hidden="true" />
    </span>
  );
}

function Preview({ post, kit, spot }) {
  const [words, tone] = gridStatus(post.status);
  return (
    <div className="pg-prev" role="tooltip" style={spot}>
      {post.imageUrl ? <BrandedImg post={post} kit={kit} fallback={post.imageUrl} /> : null}
      <div>
        <h3>{post.headline || "Post"}</h3>
        <small>{[day(post.date), post.time, netName(post.channel)].filter(Boolean).join(" · ")} · <em style={{ color: TONE[tone] }}>{words}</em></small>
        <p>{post.caption || (post.enriching ? "The caption is being written." : "No caption yet.")}</p>
      </div>
    </div>
  );
}

export function PostGrid({ posts, brandKit, onOpen, viewSwitch = null }) {
  const [over, setOver] = useState(null); // { id, spot }
  useEffect(() => {
    if (!over) return undefined;
    const off = () => setOver(null);
    window.addEventListener("scroll", off, true);
    return () => window.removeEventListener("scroll", off, true);
  }, [over]);
  const rows = gridOrder(posts);
  const show = (p) => (e) => setOver({ id: p.id, spot: previewSpot(e.currentTarget.getBoundingClientRect(), { w: window.innerWidth, h: window.innerHeight }) });
  const shown = over ? rows.find((p) => p.id === over.id) : null;
  return (
    <div className="pg">
      <style>{css}</style>
      <div className="pg-top">
        <div><b>All your posts ({rows.length})</b><small>Rest the pointer on a post to see all of it. Click to open it.</small></div>
        {viewSwitch}
      </div>
      {rows.length ? gridGroups(posts).map((g) => (
        <section key={g.channel} className="pg-group" aria-label={`${g.name} posts`}>
          <h3>{g.name} <span>{g.posts.length} post{g.posts.length === 1 ? "" : "s"}</span></h3>
          <div className="pg-grid">
            {g.posts.map((p) => {
              const [words, tone] = gridStatus(p.status);
              return (
                <button key={p.id} type="button" className="pg-tile" aria-label={`${p.headline || "Post"}, ${g.name}, ${day(p.date)}, ${words}. Open it`}
                  onMouseEnter={show(p)} onFocus={show(p)} onMouseLeave={() => setOver(null)} onBlur={() => setOver(null)} onClick={() => { setOver(null); onOpen(p); }}>
                  <div className="pg-pic">
                    {p.imageUrl ? <BrandedImg post={p} kit={brandKit} fallback={p.imageUrl} /> : <span>{p.headline || p.caption || "No picture yet"}</span>}
                    <i className="pg-dot" style={{ background: TONE[tone] }} title={words} />
                  </div>
                  <div className="pg-cap"><b>{day(p.date)}</b>{p.time ? ` · ${p.time}` : ""}</div>
                </button>
              );
            })}
          </div>
        </section>
      )) : <div className="pg-none">No posts yet. Ask the AI Assistant for one, and it shows here.</div>}
      {shown ? <Preview post={shown} kit={brandKit} spot={over.spot} /> : null}
    </div>
  );
}
