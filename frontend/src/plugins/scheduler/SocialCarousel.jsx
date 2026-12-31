import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { HeadTabs } from "../../components/HeadTabs";
import { CalendarDays, Check, ChevronLeft, ChevronRight, LayoutGrid, Move, Palette, RefreshCw, Send, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { AccountPick } from "./AccountPick";
import { connectedNetworks } from "./socialRulesUi";
import { LogoMover } from "./LogoMover";
import { PinStrip } from "./PinnedDays";
import { FilterBar, PostFilter } from "./PostFilter";
import { approvalGroups, dotWindow, nextDay } from "./approvePick";
import { NO_MADE, isLoading, madeFirst, madeLabel, madeReady } from "./madePosts";
import { EditableText, GenProgressBar, dayLabel, isPastSlot, postDueMs, queueProgress, todayIso } from "./SocialWorkspace";

const NETWORKS = {
  linkedin: { label: "LinkedIn", color: "#0A66C2", mark: "in" },
  x: { label: "X", color: "#0F1419", mark: "X" },
  facebook: { label: "Facebook", color: "#1877F2", mark: "f" },
  instagram: { label: "Instagram", color: "#E4405F", mark: "Ig" },
  threads: { label: "Threads", color: "#000000", mark: "@" },
  reddit: { label: "Reddit", color: "#D93A00", mark: "r/" },
  telegram: { label: "Telegram", color: "#229ED9", mark: "tg" },
};
const ORDER = Object.keys(NETWORKS);

const net = (ch) => NETWORKS[ch] || { label: ch, color: C.ink, mark: String(ch || "?").slice(0, 2) };
export const isWaiting = (p) => !p.status || p.status === "draft";
const isDone = (p) => p.status === "posted" || p.status === "publishing";
const needsFix = (p) => p.status === "failed" || p.status === "missed" || p.status === "rejected";
const STATUS = {
  draft: { label: "NEEDS APPROVAL", bg: C.amberSoft, fg: "#92400E", edge: C.amber },
  approved: { label: "SCHEDULED", bg: C.tealSoft, fg: C.teal, edge: C.teal },
  scheduled: { label: "SCHEDULED", bg: C.tealSoft, fg: C.teal, edge: C.teal },
  publishing: { label: "POSTING", bg: C.tealSoft, fg: C.teal, edge: C.teal },
  posted: { label: "POSTED", bg: "#E2E8F0", fg: "#334155", edge: "#94A3B8" },
  failed: { label: "FAILED", bg: "#FEE2E2", fg: "#B91C1C", edge: C.red },
  missed: { label: "MISSED APPROVAL", bg: "#FEE2E2", fg: "#B91C1C", edge: C.red },
  rejected: { label: "REJECTED", bg: "#FEE2E2", fg: "#B91C1C", edge: C.red },
};
const statusOf = (p) => STATUS[p.status] || STATUS.draft;

export function useBrandKit() {
  const [kit, setKit] = useState(null);
  useEffect(() => {
    let alive = true;
    const read = () => api.getBrandKit().then((d) => { if (alive) setKit((d && d.kit) || null); }).catch(() => {});
    read();
    window.addEventListener("aivhub:brand-kit", read);
    return () => { alive = false; window.removeEventListener("aivhub:brand-kit", read); };
  }, []);
  return kit;
}

const firstImage = (p) => (p.media && p.media.length ? p.media : (p.imageUrl ? [{ url: p.imageUrl, kind: "image" }] : [])).find((m) => m.kind !== "video");
export const brandOffFor = (p) => !!((p.channelOptions || {})._brand || {}).off;
// "on" | "off" for this post when the company's branding is switched on; "setup" when it is not, so the button leads to Brand look.
export function brandState(kit, p) {
  if (!kit || !kit.enabled) return "setup";
  return p && brandOffFor(p) ? "off" : "on";
}

const brandedCache = new Map();
const brandedWaiting = new Map();
const turns = [];
let drawing = 0;
function nextTurn() {
  if (drawing >= 3 || !turns.length) return;
  drawing += 1;
  turns.shift()().finally(() => { drawing -= 1; nextTurn(); });
}
const inTurn = (work) => new Promise((done, fail) => { turns.push(() => work().then(done, fail)); nextTurn(); });
function fetchBranded(key, postId) {
  if (brandedCache.has(key)) return Promise.resolve(brandedCache.get(key));
  if (!brandedWaiting.has(key)) {
    // A failure is not kept, so the next look at the post tries again.
    brandedWaiting.set(key, inTurn(() => api.previewPostBrand(postId))
      .then((r) => { const img = (r && r.image) || ""; brandedCache.set(key, img); return img; })
      .catch(() => "")
      .finally(() => brandedWaiting.delete(key)));
  }
  return brandedWaiting.get(key);
}

// The post's picture as it will go out with the brand on it. Display only: the post's own picture is never replaced.
function useBrandedPicture(p, kit, active) {
  const first = p ? firstImage(p) : null;
  const want = !!(active && first && brandState(kit, p) === "on");
  const key = want ? `${p.id}|${first.url}|${JSON.stringify(kit)}|${JSON.stringify((p.channelOptions || {})._brand || {})}` : "";
  const [shown, setShown] = useState({ key: "", image: "" });
  useEffect(() => {
    if (!key) return undefined;
    let alive = true;
    if (brandedCache.has(key)) { setShown({ key, image: brandedCache.get(key) }); return undefined; }
    fetchBranded(key, p.id).then((image) => { if (alive) setShown({ key, image }); });
    return () => { alive = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!key) return { image: "", busy: false };
  const image = shown.key === key ? shown.image : (brandedCache.get(key) || "");
  return { image, busy: shown.key !== key && !brandedCache.has(key) };
}

// The post's first picture as it will go out. Drawn once it is on screen, so a long list does not ask for every picture at once.
export function BrandedImg({ post, kit, fallback, ...img }) {
  const ref = useRef(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (seen || !ref.current) return undefined;
    if (typeof IntersectionObserver === "undefined") { setSeen(true); return undefined; }
    const io = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) setSeen(true); });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [seen]);
  const { image } = useBrandedPicture(post, kit, seen);
  return <img ref={ref} alt="" {...img} src={image || fallback || (firstImage(post) || {}).url} />;
}

export function deckGroups(posts, hidden) {
  const by = {};
  const skip = new Set(hidden || []);
  (posts || []).filter((p) => !skip.has(p.id)).forEach((p) => {
    const ch = String(p.channel || "linkedin").toLowerCase();
    (by[ch] = by[ch] || []).push(p);
  });
  return Object.keys(by)
    .sort((a, b) => (ORDER.indexOf(a) + 99 * (ORDER.indexOf(a) < 0)) - (ORDER.indexOf(b) + 99 * (ORDER.indexOf(b) < 0)))
    .map((ch) => ({ channel: ch, posts: by[ch].sort((a, b) => postDueMs(a) - postDueMs(b)) }));
}

// The suggestion buttons above the chat box. `ask` goes to the chat; `run` is done here, without the AI.
export function deckSuggestions(ctx, posts, kit) {
  if (!ctx) {
    return {
      title: "Your posts",
      tip: "Click a post, its caption, its picture, its time or a network on the left to get suggestions for it here.",
      actions: [
        { label: "Plan a week of posts", ask: "Plan a week of posts" },
        { label: "What goes out next?", ask: "What is scheduled to go out next?" },
        { label: "Suggest post ideas", ask: "Suggest post ideas for my audience" },
      ],
    };
  }
  const name = net(ctx.channel).label;
  if (ctx.type === "channel") {
    const list = (posts || []).filter((p) => p.channel === ctx.channel);
    const waiting = list.filter(isWaiting).length;
    return {
      title: name,
      tip: `${list.length} ${list.length === 1 ? "post" : "posts"} on ${name}. Use the arrows or scroll sideways to move through them.`,
      actions: [
        { label: `Add 2 more ${name} posts`, ask: `Add 2 more ${name} posts` },
        { label: `Polish all ${name} drafts`, ask: `Polish the tone of all my upcoming ${name} drafts` },
        { label: `Best times on ${name}`, ask: `What are the best times to post on ${name}?` },
        ...(waiting ? [{ label: `Approve ${waiting} waiting`, run: "approveChannel" }] : []),
      ],
    };
  }
  const p = (posts || []).find((x) => x.id === ctx.postId);
  if (!p) return deckSuggestions(null, posts, kit);
  const head = String(p.headline || "Post");
  // `fresh` asks are sent without the selected post, which the AI would otherwise rewrite in place.
  const followUp = { label: "Write a follow-up post", ask: `Write a new ${name} post that follows up on "${head}"`, fresh: true };
  const bestTimes = { label: `Best times on ${name}`, ask: `What are the best times to post on ${name}?`, fresh: true };
  if (ctx.element === "picture") {
    return {
      title: `Picture · ${name}`,
      tip: "A clear subject and strong contrast stop the scroll better than a busy scene.",
      actions: [
        { label: "Make a stronger picture", ask: "Make a stronger picture for this post" },
        { label: "Redraw the picture", run: "redraw" },
        { label: "Rewrite the headline to match", ask: "Rewrite this post's headline to match its picture" },
      ],
    };
  }
  if (ctx.element === "copy" || ctx.element === "headline") {
    return {
      title: `Caption · ${name}`,
      tip: `Keep the opening line short on ${name} and end with a clear question or takeaway.`,
      actions: [
        { label: "Make it punchier", ask: `Rewrite this ${name} post to be punchier` },
        { label: `Add hashtags for ${name}`, ask: `Add 3 hashtags for ${name} to this post` },
        { label: "Shorten it", ask: "Shorten this post's caption for faster reading" },
      ],
    };
  }
  if (ctx.element === "schedule") {
    return {
      title: `Time · ${name}`,
      tip: `Change the date and time at the top, or ask when your ${name} audience is most active.`,
      actions: [
        isWaiting(p) ? { label: "Approve this post", run: "approve" } : followUp,
        bestTimes,
      ],
    };
  }
  return {
    title: `${name} · "${head.length > 28 ? head.slice(0, 28) + "…" : head}"`,
    tip: isWaiting(p) ? "This draft is waiting for you. Polish it or approve it." : isDone(p) ? "This post has gone out. Write a follow-up or reuse the idea." : needsFix(p) ? "This post did not go out. Fix it at the top of the post, or polish it here first." : "This post is scheduled. You can still change it or write a follow-up.",
    actions: [
      { label: "Make it punchier", ask: `Rewrite this ${name} post to be punchier` },
      { label: "Make a stronger picture", ask: "Make a stronger picture for this post" },
      { label: `Add hashtags for ${name}`, ask: `Add 3 hashtags for ${name} to this post` },
      isWaiting(p) ? { label: "Approve this post", run: "approve" } : followUp,
    ],
  };
}

export function DeckSuggestions({ rec, busy, onPick, onReset }) {
  return (
    <div className="sd-rec" role="group" aria-label="Suggestions for what you picked">
      <style>{REC_CSS}</style>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <strong style={{ fontSize: 12, color: C.teal, display: "inline-flex", alignItems: "center", gap: 5, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          <Sparkles size={12} aria-hidden="true" /> {rec.title}
        </strong>
        {onReset ? <button type="button" className="sd-rec-reset" onClick={onReset}>Reset</button> : null}
      </div>
      <div style={{ fontSize: 11.5, color: C.slate, lineHeight: 1.4 }}>{rec.tip}</div>
      <div className="sd-rec-grid">
        {rec.actions.map((a) => (
          <button key={a.label} type="button" className="sd-rec-btn" disabled={busy && !!a.ask} onClick={() => onPick(a)}>
            <Sparkles size={11} color={C.teal} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} /> <span>{a.label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function BrandRow({ state, disabled, onToggle, onLook, onMove }) {
  if (state === "setup") {
    return (
      <div className="sd-brand">
        <Palette size={13} color={C.teal} aria-hidden="true" style={{ flexShrink: 0 }} />
        <span style={{ flex: 1, minWidth: 0 }}><b>Branding is not on yet.</b> Add your logo and colours once and they go on every picture.</span>
        <button type="button" className="sd-btn sd-btn--xs sd-btn--primary" onClick={onLook}>Set up brand look</button>
      </div>
    );
  }
  const on = state === "on";
  return (
    <div className="sd-brand">
      <label style={{ display: "flex", alignItems: "center", gap: 8, flex: 1, minWidth: 0, cursor: disabled ? "default" : "pointer" }}>
        <input type="checkbox" role="switch" className="sd-toggle" checked={on} disabled={disabled} onChange={onToggle} aria-label="Your branding on this picture" />
        <span style={{ minWidth: 0 }}><b>Your branding {on ? "on" : "off"}</b> · {on ? "logo and colours shown as they will go out" : "this picture goes out as it is"}</span>
      </label>
      {onMove && on ? <button type="button" className="sd-btn sd-btn--xs" disabled={disabled} onClick={onMove} title="Drag your logo, and change its size and opacity"><Move size={11} /> Move logo</button> : null}
      <button type="button" className="sd-btn sd-btn--xs" onClick={onLook} title="Change your logo, colours and footer for every post"><Palette size={11} /> Brand look</button>
    </div>
  );
}

const RULES = {
  linkedin: { limit: 3000, fold: 210, tags: [3, 5] },
  x: { limit: 280, fold: 280, tags: [1, 2] },
  facebook: { limit: 63206, fold: 125, tags: [0, 3] },
  instagram: { limit: 2200, fold: 125, tags: [3, 10] },
  threads: { limit: 500, fold: 500, tags: [0, 3] },
  reddit: { limit: 40000, fold: 300, tags: [0, 0] },
};

const hasPicture = (p) => !!((p.media && p.media.length) || p.imageUrl);

// Plain checks against each network's own limits, so the panel can point at what to fix before any AI call.
export function postChecks(p) {
  const ch = String(p.channel || "linkedin").toLowerCase();
  const name = net(ch).label;
  const r = RULES[ch] || RULES.linkedin;
  const text = String(p.caption || "").trim();
  const first = (text.split(/\n/).find((l) => l.trim()) || "").trim();
  const tags = (text.match(/#\w+/g) || []).length;
  const out = [];
  if (!text) return [{ ok: false, text: "There is no caption yet.", ask: `Write a caption for this ${name} post` }];
  out.push(text.length > r.limit
    ? { ok: false, text: `${text.length.toLocaleString()} characters, over ${name}'s ${r.limit.toLocaleString()} limit.`, ask: `Shorten this post to fit ${name}'s ${r.limit} character limit` }
    : { ok: true, text: `${text.length.toLocaleString()} characters, within ${name}'s limit.` });
  if (r.fold < r.limit) {
    out.push(first.length > r.fold
      ? { ok: false, text: `The opening line is ${first.length} characters. ${name} shows about ${r.fold} before "see more".`, ask: `Rewrite the opening line of this post as a short hook under ${r.fold} characters` }
      : { ok: true, text: `The opening line fits before ${name}'s "see more".` });
  }
  if (r.tags[1] > 0) {
    if (tags > r.tags[1]) out.push({ ok: false, text: `${tags} hashtags. ${r.tags[0]} to ${r.tags[1]} works best on ${name}.`, ask: `Cut this post's hashtags to the best ${r.tags[1]} for ${name}` });
    else if (tags < r.tags[0]) out.push({ ok: false, text: tags ? `Only ${tags} hashtag${tags === 1 ? "" : "s"}. ${r.tags[0]} to ${r.tags[1]} helps people find it.` : `No hashtags. ${r.tags[0]} to ${r.tags[1]} helps people find it on ${name}.`, ask: `Add ${r.tags[0]} relevant hashtags for ${name} to this post` });
    else out.push({ ok: true, text: `${tags} hashtags, a good number for ${name}.` });
  }
  out.push(hasPicture(p)
    ? { ok: true, text: "Has a picture." }
    : { ok: false, text: "No picture. Posts with one get noticed more.", ask: "Make a picture for this post" });
  const lines = text.split(/\n/).map((l) => l.trim()).filter((l) => l && !/^(#\w+\s*)+$/.test(l));
  const asks = /\?/.test(lines[lines.length - 1] || "");
  out.push(asks
    ? { ok: true, text: "Ends with a question, which invites comments." }
    : { ok: false, text: "No question or next step at the end.", ask: "End this post with one short question that invites comments" });
  return out;
}

const noAccountFor = (p, connectedTo) => !!connectedTo && !connectedTo.includes(String(p.channel || "linkedin").toLowerCase());

export function statusLine(p, connectedTo = null) {
  const when = `${dayLabel(p.date)} at ${p.time || "09:00"}`;
  if (p.status === "missed" && noAccountFor(p, connectedTo)) return { tone: "bad", text: `Its time (${when}) passed with no ${net(p.channel).label} account connected, so it did not go out. Connect one under Accounts, then pick a new time.` };
  if (p.status === "missed") return { tone: "bad", text: `Nobody approved it before ${when}, so it did not go out. Pick a new time at the top, then approve it.` };
  if (p.status === "failed") return { tone: "bad", text: `${net(p.channel).label} did not accept it${p.lastError ? `: ${p.lastError}` : "."} Fix it, then send it again.`, fix: true };
  if (p.status === "rejected") return { tone: "bad", text: "It was rejected, so it will not go out. Change it, then send it for approval again.", fix: true };
  if (isDone(p)) return { tone: "done", text: p.status === "publishing" ? "It is going out now." : `It went out on ${dayLabel(p.date)}. It can no longer be changed, but you can reuse the idea.` };
  if (isWaiting(p) && noAccountFor(p, connectedTo)) return { tone: "wait", text: `Saved as a draft. No ${net(p.channel).label} account is connected, so it will not go out until you connect one under Accounts and approve it.` };
  if (isWaiting(p)) return { tone: "wait", text: isPastSlot(p.date, p.time) ? `Its time (${when}) has passed. Pick a new time at the top, then approve it.` : `Waiting for your approval. Once approved it goes out ${when}.` };
  return { tone: "ok", text: `Scheduled to go out ${when}.` };
}

const TONES = {
  bad: { bg: "#FEF2F2", line: "#FECACA", fg: "#991B1B" },
  wait: { bg: C.amberSoft, line: "#FDE68A", fg: "#92400E" },
  ok: { bg: C.tealSoft, line: "#99F6E4", fg: C.teal },
  done: { bg: "#F1F5F9", line: "#E2E8F0", fg: "#334155" },
};

export function DeckChatIntro({ post, brandKit, busy, onAsk, onFix, connectedTo = null }) {
  const n = net(String(post.channel || "").toLowerCase());
  const head = String(post.headline || "this post");
  const st = statusLine(post, connectedTo);
  const tone = TONES[st.tone];
  const done = isDone(post);
  const checks = done ? [] : postChecks(post);
  const todo = checks.filter((c) => !c.ok);
  const media = (post.media && post.media[0]) || (post.imageUrl ? { url: post.imageUrl, kind: "image" } : null);
  const ask = (q) => { if (onAsk && !busy) onAsk(q); };
  const examples = done
    ? [`Write a follow-up to "${head}"`, `Turn this into a post for another network`]
    : [`Make the opening line grab ${n.label} readers`, "Make it sound more like us", "Give me two other versions to compare"];
  return (
    <div className="sd-intro">
      <style>{INTRO_CSS}</style>
      <div style={{ display: "flex", gap: 11, alignItems: "center" }}>
        {media && media.kind !== "video"
          ? <BrandedImg post={post} kit={brandKit} style={{ width: 52, height: 52, borderRadius: 10, objectFit: "cover", flex: "none", border: `1px solid ${C.border}` }} />
          : <span aria-hidden="true" style={{ width: 52, height: 52, borderRadius: 10, background: n.color, color: "#fff", display: "grid", placeItems: "center", fontWeight: 800, fontSize: 15, flex: "none" }}>{n.mark}</span>}
        <div style={{ minWidth: 0, flex: 1 }}>
          <div style={{ fontSize: 14, fontWeight: 700, color: C.ink, lineHeight: 1.3, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{head}</div>
          <div style={{ fontSize: 12, color: C.slate, marginTop: 3, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <span style={{ fontWeight: 600, color: n.color }}>{n.label}</span><span>·</span><StatusPill p={post} /><span>·</span><span>{dayLabel(post.date)} {post.time || ""}</span>
          </div>
        </div>
      </div>
      <div className="sd-intro-status" style={{ background: tone.bg, borderColor: tone.line, color: tone.fg }}>
        <span style={{ flex: 1 }}>{st.text}</span>
        {st.fix && onFix ? <button type="button" className="sd-intro-fix" onClick={onFix}>Fix this post <ChevronRight size={12} /></button> : null}
      </div>
      {checks.length ? (
        <div className="sd-intro-card">
          <div className="sd-intro-h">
            <span>Quick check</span>
            <span style={{ fontWeight: 600, color: todo.length ? "#92400E" : C.teal }}>{todo.length ? `${todo.length} to improve` : "All good"}</span>
          </div>
          <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 2 }}>
            {checks.map((c) => (
              <li key={c.text} className="sd-intro-row">
                <span aria-hidden="true" className={"sd-intro-dot" + (c.ok ? " ok" : "")}>{c.ok ? <Check size={10} /> : "!"}</span>
                <span style={{ flex: 1, color: c.ok ? C.slate : C.ink }}>{c.text}</span>
                {!c.ok && c.ask ? <button type="button" className="sd-intro-fix" disabled={busy} onClick={() => ask(c.ask)}><Sparkles size={11} /> Fix</button> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="sd-intro-card">
        <div className="sd-intro-h"><span>{done ? "Reuse it" : "Or ask me in your own words"}</span></div>
        <div style={{ fontSize: 12, color: C.slate, lineHeight: 1.45 }}>
          {done ? "I can turn this post into new ones." : "I change this post in place: the wording, the picture, the hashtags or the time. You can also click any part of it on the left."}
        </div>
        <div style={{ display: "grid", gap: 5 }}>
          {examples.map((q) => (
            <button key={q} type="button" className="sd-intro-ex" disabled={busy} onClick={() => ask(q)}>"{q}"</button>
          ))}
        </div>
      </div>
    </div>
  );
}

const INTRO_CSS = `
.sd-intro{font-family:${FONT_BODY};padding:6px 2px;display:flex;flex-direction:column;gap:10px}
.sd-intro-status{display:flex;align-items:center;gap:8px;font-size:12.5px;line-height:1.45;padding:9px 11px;border:1px solid;border-radius:10px}
.sd-intro-card{border:1px solid ${C.border};border-radius:10px;background:${C.surface};padding:10px 12px;display:flex;flex-direction:column;gap:7px}
.sd-intro-h{display:flex;justify-content:space-between;align-items:center;font-size:11.5px;font-weight:700;color:${C.ink};text-transform:none}
.sd-intro-row{display:flex;align-items:flex-start;gap:8px;font-size:12.5px;line-height:1.4;padding:4px 0}
.sd-intro-dot{width:16px;height:16px;border-radius:99px;display:grid;place-items:center;flex:none;margin-top:1px;font-size:10px;font-weight:800;background:#FEF3C7;color:#92400E}
.sd-intro-dot.ok{background:${C.tealSoft};color:${C.teal}}
.sd-intro-fix{all:unset;cursor:pointer;flex:none;display:inline-flex;align-items:center;gap:4px;font-size:11.5px;font-weight:600;color:${C.teal};padding:2px 8px;border:1px solid ${C.border};border-radius:7px;background:${C.surface};white-space:nowrap}
.sd-intro-fix:hover:not(:disabled),.sd-intro-fix:focus-visible{border-color:${C.teal}}
.sd-intro-fix:disabled{opacity:.5;cursor:default}
.sd-intro-ex{all:unset;cursor:pointer;font-size:12.5px;color:${C.ink};padding:7px 10px;border-radius:8px;background:var(--ui-sunken,#F8FAFC);border:1px solid transparent}
.sd-intro-ex:hover:not(:disabled),.sd-intro-ex:focus-visible{border-color:${C.teal};color:${C.teal}}
.sd-intro-ex:disabled{opacity:.5;cursor:default}
`;

const BRAND_CSS = `
.sd-brand{display:flex;align-items:center;gap:8px;padding:7px 9px;border-radius:9px;background:${C.tealSoft};font-size:11.5px;color:${C.ink};line-height:1.35}
.sd-toggle{appearance:none;-webkit-appearance:none;flex:none;width:30px;height:17px;border-radius:99px;background:#CBD5E1;position:relative;cursor:pointer;margin:0;transition:background .15s}
.sd-toggle::after{content:"";position:absolute;top:2px;left:2px;width:13px;height:13px;border-radius:99px;background:#fff;transition:transform .15s;box-shadow:0 1px 2px rgba(0,0,0,.2)}
.sd-toggle:checked{background:${C.teal}}
.sd-toggle:checked::after{transform:translateX(13px)}
.sd-toggle:disabled{opacity:.5;cursor:default}
.sd-toggle:focus-visible{outline:2px solid ${C.teal};outline-offset:2px}
`;

const REC_CSS = `
.sd-rec{font-family:${FONT_BODY};margin:0 0 8px;padding:9px 11px;border-radius:10px;background:var(--ui-sunken,#F8FAFC);border:1px solid var(--ui-line,#E3E6EF);border-left:3px solid ${C.teal};display:flex;flex-direction:column;gap:7px}
.sd-rec-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.sd-rec-btn{all:unset;box-sizing:border-box;display:flex;align-items:flex-start;gap:6px;padding:7px 9px;border:1px solid var(--ui-line,#E3E6EF);border-radius:8px;background:${C.surface};font:600 11.5px/1.35 ${FONT_BODY};color:${C.ink};cursor:pointer}
.sd-rec-btn:hover:not(:disabled),.sd-rec-btn:focus-visible{border-color:${C.teal};color:${C.teal}}
.sd-rec-btn:disabled{opacity:.55;cursor:default}
.sd-rec-reset{all:unset;cursor:pointer;font:600 11px ${FONT_BODY};color:${C.slate};padding:2px 7px;border:1px solid var(--ui-line,#E3E6EF);border-radius:6px;background:${C.surface}}
`;

// Fixed frame per place, whole picture always shown (blurred fill behind), so nothing is cut or oversized.
function Picture({ p, tall, compact, branded }) {
  const media = (p.media && p.media.length ? p.media : p.imageUrl ? [{ url: p.imageUrl, kind: "image" }] : []);
  const first = media[0] && branded && media[0].kind !== "video" ? { ...media[0], url: branded } : media[0];
  const ratio = tall && !compact ? "1 / 1" : "16 / 9";
  if (!first) {
    return (
      <div style={{ aspectRatio: ratio, background: `linear-gradient(135deg, ${C.teal}, #0F172A)`, color: "#fff", padding: compact ? 16 : 22, boxSizing: "border-box", display: "flex", alignItems: "flex-end" }}>
        <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 800, fontSize: compact ? 16 : 21, lineHeight: 1.25 }}>{p.headline || "No picture yet"}</div>
      </div>
    );
  }
  const fit = { position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", display: "block" };
  return (
    <div className="sd-pic" style={{ aspectRatio: ratio }}>
      {first.kind === "video"
        ? <video src={first.url} muted playsInline preload="metadata" style={fit} />
        : (
          <>
            <img src={first.url} alt="" aria-hidden="true" loading="lazy" className="sd-pic-fill" />
            <img src={first.url} alt={p.altText || ""} loading="lazy" style={fit} />
          </>
        )}
      {media.length > 1 ? <span style={{ position: "absolute", top: 8, right: 8, fontSize: 11, fontWeight: 700, color: "#fff", background: "rgba(0,0,0,.55)", borderRadius: 99, padding: "2px 8px" }}>1/{media.length}</span> : null}
    </div>
  );
}

function bodyText(text, color) {
  return String(text || "").split(/(#\w+)/g).map((bit, i) => (bit.startsWith("#") ? <span key={i} style={{ color, fontWeight: 600 }}>{bit}</span> : bit));
}

// A post drawn the way the network shows it. Parts marked `data-part` are the person's own; the rest is the network's frame.
function NativePost({ p, brandName, handle, compact, onPart, branded }) {
  const n = net(p.channel);
  const when = `${dayLabel(p.date)} · ${p.time || "09:00"}`;
  // Same text height on every card; the open view shows a few more lines, the full caption is edited below it.
  const clamp = (lines) => {
    const n = compact ? lines : lines + 3;
    return { display: "-webkit-box", WebkitLineClamp: n, WebkitBoxOrient: "vertical", overflow: "hidden", whiteSpace: "pre-line",
      lineHeight: "1.45em", ...(compact ? { height: `${n * 1.45}em` } : { maxHeight: `${n * 1.45}em` }) };
  };
  const part = (name) => (compact || !onPart ? { "data-part": name } : {
    "data-part": name, role: "button", tabIndex: 0, title: "Your content — click to edit",
    onClick: (e) => { e.stopPropagation(); onPart(name); },
    onKeyDown: (e) => { if (e.key === "Enter") { e.preventDefault(); onPart(name); } },
  });
  const fixed = { "data-fixed": "" };
  // Blank lines would spend the few preview lines on nothing.
  const tidy = (t) => String(t || "").replace(/\n\s*\n+/g, "\n");
  const at = handle ? "@" + String(handle).replace(/^@/, "") : brandName;
  const avatar = (round) => (
    <span style={{ width: 34, height: 34, borderRadius: round ? 99 : 6, background: n.color, color: "#fff", fontWeight: 800, fontSize: 13, display: "grid", placeItems: "center", flexShrink: 0 }}>{n.mark}</span>
  );
  const headLine = (round, sub) => (
    <div {...fixed} style={{ display: "flex", alignItems: "center", gap: 9, padding: "10px 12px 6px" }}>
      {avatar(round)}
      <div style={{ minWidth: 0 }}>
        <div style={{ fontWeight: 700, fontSize: 13, color: "#111", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{handle || brandName}</div>
        <div style={{ fontSize: 11, color: "#666" }}>{sub}</div>
      </div>
    </div>
  );
  const actions = (items) => (
    <div {...fixed} style={{ display: "flex", justifyContent: "space-around", borderTop: "1px solid #EAEAEA", padding: "6px 6px", fontSize: 11.5, fontWeight: 600, color: "#666" }}>
      {items.map((t) => <span key={t}>{t}</span>)}
    </div>
  );
  const caption = (lines, color) => (
    <div style={{ padding: "4px 12px 9px" }}><div {...part("copy")} style={{ fontSize: 12.5, color: "#1F2937", ...clamp(lines) }}>{bodyText(tidy(p.caption) || "Caption is being written…", color)}</div></div>
  );
  if (p.channel === "instagram") {
    return (
      <div className="sd-native">
        {headLine(true, "Scheduled · " + when)}
        <div {...part("picture")}><Picture p={p} tall compact={compact} branded={branded} /></div>
        {actions(["Like", "Comment", "Share", "Save"])}
        <div style={{ padding: "4px 12px 10px" }}><div {...part("copy")} style={{ fontSize: 12, color: "#111", ...clamp(2) }}>
          <b {...fixed}>{at.replace(/^@/, "")}</b> {bodyText(tidy(p.caption), "#00376B")}
        </div></div>
      </div>
    );
  }
  if (p.channel === "x" || p.channel === "threads") {
    return (
      <div className="sd-native" style={{ padding: "10px 12px" }}>
        <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
          <span {...fixed}>{avatar(true)}</span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div {...fixed} style={{ fontSize: 12, color: "#536471" }}><strong style={{ fontSize: 13, color: "#0F1419" }}>{brandName}</strong> {at} · {when}</div>
            <div {...part("copy")} style={{ marginTop: 4, fontSize: 12.5, lineHeight: 1.45, color: "#0F1419", ...clamp(3) }}>{bodyText(tidy(p.caption) || "Caption is being written…", "#1D9BF0")}</div>
            <div {...part("picture")} style={{ marginTop: 8, borderRadius: 12, overflow: "hidden", border: "1px solid #EFF3F4" }}><Picture p={p} compact={compact} branded={branded} /></div>
            {actions(p.channel === "x" ? ["Reply", "Repost", "Like", "Share"] : ["Like", "Reply", "Repost", "Share"])}
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="sd-native">
      {headLine(p.channel === "facebook" || p.channel === "reddit", when)}
      {caption(3, n.color)}
      <div {...part("picture")}><Picture p={p} compact={compact} branded={branded} /></div>
      <div {...part("headline")} style={{ padding: "6px 12px", background: "#F3F2EF", fontSize: 11.5, fontWeight: 600, color: "#333", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{p.headline}</div>
      {actions(p.channel === "reddit" ? ["Upvote", "Comment", "Share"] : ["Like", "Comment", "Share", "Send"])}
    </div>
  );
}

function BrandedPost({ active, brandKit, ...rest }) {
  return <NativePost {...rest} branded={useBrandedPicture(rest.p, brandKit, active).image} />;
}

// Oldest on the left, latest on the right. The row does not wrap round, so nothing is right of the latest post.
export function slot(i, ix) {
  if (i === ix) return { cls: "center", tr: "translateX(-50%) scale(1.02)" };
  const d = i - ix;
  if (d === -1) return { cls: "side", tr: "translateX(-105%) scale(0.86)" };
  if (d === 1) return { cls: "side", tr: "translateX(5%) scale(0.86)" };
  return { cls: "far", tr: `translateX(${d < 0 ? "-140%" : "40%"}) scale(0.75)` };
}

function progressOf(p, genProgress) {
  return (genProgress && genProgress[p.id]) || queueProgress(p);
}

function StatusPill({ p }) {
  const st = statusOf(p);
  return (
    <span style={{ fontSize: 10, fontWeight: 700, letterSpacing: ".03em", padding: "2px 7px", borderRadius: 99, background: st.bg, color: st.fg, whiteSpace: "nowrap" }}>
      {st.label}
    </span>
  );
}

// The network's own empty post, with the wait in its middle, until the whole post is there.
function LoadingPost({ p, prog }) {
  const n = net(p.channel);
  const square = p.channel === "instagram";
  return (
    <div className="sd-native sd-wait" role="status" aria-label={`Making your ${n.label} post. ${prog.label}`}>
      <div className="sd-wait-frame" aria-hidden="true">
        <div style={{ display: "flex", alignItems: "center", gap: 9, padding: "10px 12px 6px" }}>
          <span style={{ width: 34, height: 34, borderRadius: p.channel === "linkedin" ? 6 : 99, background: n.color, color: "#fff", fontWeight: 800, fontSize: 13, display: "grid", placeItems: "center" }}>{n.mark}</span>
          <span style={{ flex: 1, display: "grid", gap: 6 }}><i style={{ width: "38%" }} /><i style={{ width: "24%" }} /></span>
        </div>
        {square ? null : <div style={{ display: "grid", gap: 7, padding: "6px 12px 12px" }}><i /><i style={{ width: "92%" }} /><i style={{ width: "60%" }} /></div>}
        <div className="sd-wait-pic" />
        <div style={{ display: "flex", justifyContent: "space-around", padding: "11px 12px" }}>{[0, 1, 2, 3].map((k) => <i key={k} style={{ width: 42 }} />)}</div>
      </div>
      <div className="sd-wait-mid">
        <span className="sd-wait-spin" style={{ borderTopColor: n.color }} />
        <strong>Making your {n.label} post</strong>
        <span>{prog.label}</span>
        <span className="sd-wait-bar"><b style={{ width: `${prog.pct}%`, background: n.color }} /></span>
      </div>
    </div>
  );
}

function StuckPost({ p, onRetry }) {
  const paused = p.genState === "paused";
  return (
    <div role="alert" className="sd-stuck">
      <span style={{ flex: 1, minWidth: 0 }}>{paused ? "Waiting for Social credits. It carries on when you top up." : `This post could not be finished. ${p.genError || "Try again."}`}</span>
      {!paused && onRetry ? <button type="button" className="sd-btn sd-btn--xs" onClick={(e) => { e.stopPropagation(); onRetry([p.id]); }}><RefreshCw size={11} /> Try again</button> : null}
    </div>
  );
}

function ChannelCarousel({ made, onRetry, group, all, review, filter, onFilter, onFix, ix, setIx, brandName, handleFor, brandKit, genProgress, selection, busyId, onSelect, onOpen, onApprove, onApproveList, isBlocked, onHide }) {
  const { channel, posts } = group;
  const total = posts.length;
  const vpRef = useRef(null);
  const [height, setHeight] = useState(0);
  const move = (d) => { const to = ix + d; if (to >= 0 && to < total) setIx(to); };
  const moveRef = useRef(move);
  moveRef.current = move;
  const picked = selection && selection.channel === channel;

  useEffect(() => {
    const el = vpRef.current;
    if (!el || total < 2) return undefined;
    // A mouse wheel sends separate notches: each one turns once. A touchpad sends a stream of small deltas:
    // add them up, turn once past the threshold, then ignore its momentum tail until it goes quiet or a fresh, stronger swipe starts.
    let acc = 0;
    let lockedAt = 0;
    let lastAt = 0;
    let lastNotch = 0;
    let tailMin = Infinity;
    const onWheel = (e) => {
      const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
      if (!sideways && !e.shiftKey) return;
      e.preventDefault();
      const now = performance.now();
      const raw = sideways ? e.deltaX : e.deltaY;
      const d = e.deltaMode === 1 ? raw * 40 : raw;
      const mag = Math.abs(d);
      const gap = now - lastAt;
      lastAt = now;
      if (e.deltaMode === 1 || (mag >= 50 && Number.isInteger(raw) && gap > 40)) {
        if (now - lastNotch >= 180) { moveRef.current(d > 0 ? 1 : -1); lastNotch = now; }
        acc = 0;
        lockedAt = now;
        tailMin = Infinity;
        return;
      }
      const quiet = gap > 200;
      if (lockedAt) {
        const settled = now - lockedAt > 550;
        if (settled && (quiet || mag > tailMin * 3 + 10)) lockedAt = 0;
        else tailMin = Math.min(tailMin, mag);
      }
      if (quiet) acc = 0;
      if (lockedAt) return;
      acc += d;
      if (Math.abs(acc) >= 60) {
        moveRef.current(acc > 0 ? 1 : -1);
        acc = 0;
        lockedAt = now;
        tailMin = Infinity;
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [total]);

  useLayoutEffect(() => {
    const el = vpRef.current;
    if (!el) return undefined;
    const sync = () => {
      const cards = [...el.querySelectorAll(".sd-card")];
      const h = Math.max(0, ...cards.map((c) => c.offsetHeight));
      if (h) setHeight(Math.ceil(h * 1.02 + 24));
    };
    sync();
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(sync);
    el.querySelectorAll(".sd-card").forEach((c) => ro.observe(c));
    return () => ro.disconnect();
  }, [posts]);

  return (
    <section className={"sd-channel" + (picked ? " is-picked" : "")} aria-label={net(channel).label + " posts"} onClick={() => onSelect({ type: "channel", channel })}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <strong style={{ fontSize: 13.5, color: C.ink }}>{net(channel).label}</strong>
          <span className="sd-count">{all} {all === 1 ? "post" : "posts"}</span>
          {total > 1 ? <span style={{ fontSize: 11.5, color: C.slate }}>{ix + 1} of {total}</span> : null}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }} onClick={(e) => e.stopPropagation()}>
          {total > 1 ? (
            <>
              <span className="sd-dots">
                {dotWindow(total, ix).map(({ i, small }) => <button key={i} type="button" className={"sd-dot" + (i === ix ? " on" : "") + (small ? " small" : "")} aria-label={`Post ${i + 1} of ${total}`} aria-current={i === ix || undefined} onClick={() => setIx(i)} />)}
              </span>
              <button type="button" className="sd-btn sd-btn--icon" aria-label="Previous post" disabled={ix === 0} onClick={() => move(-1)}><ChevronLeft size={14} /></button>
              <button type="button" className="sd-btn sd-btn--icon" aria-label="Next post" disabled={ix === total - 1} onClick={() => move(1)}><ChevronRight size={14} /></button>
            </>
          ) : null}
          <PostFilter label={`Show ${net(channel).label} posts`} total={all} groups={review} value={filter} onChange={onFilter} />
        </div>
      </div>
      {filter ? (
        <div onClick={(e) => e.stopPropagation()}>
          <FilterBar filter={filter} posts={posts} front={posts[ix]} isBlocked={isBlocked} disabled={!!busyId} onApprove={onApproveList} onFix={onFix} />
        </div>
      ) : null}
      <div ref={vpRef} className="sd-viewport" style={{ height: height || 300 }}
        tabIndex={total > 1 ? 0 : undefined}
        onKeyDown={(e) => { if (e.key === "ArrowLeft") { e.preventDefault(); move(-1); } else if (e.key === "ArrowRight") { e.preventDefault(); move(1); } }}>
        {posts.map((p, i) => {
          const { cls, tr } = slot(i, ix);
          const prog = progressOf(p, genProgress);
          const loading = !!prog && isLoading(p, made);
          const label = madeLabel(p, made);
          const sel = selection && selection.type === "post" && selection.postId === p.id;
          return (
            <div key={p.id} className={"sd-slide is-" + cls} style={{ transform: tr }} aria-hidden={cls === "far" ? true : undefined}
              onClick={(e) => {
                e.stopPropagation();
                if (cls === "center") onOpen(p, "post");
                else setIx(i);
              }}>
              <div className={"sd-card" + (sel ? " is-sel" : "") + (label ? " is-new" : "")} style={{ borderLeftColor: label ? C.teal : loading ? "#CBD5E1" : statusOf(p).edge }}>
                <div className="sd-strip" onClick={(e) => { if (cls === "center") { e.stopPropagation(); onOpen(p, "schedule"); } }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>{label ? <span className="sd-new"><Sparkles size={10} aria-hidden="true" /> {label}</span> : null}{loading ? <span style={{ fontSize: 10, fontWeight: 700, color: C.slate }}>BEING MADE</span> : <StatusPill p={p} />}</span>
                  <span style={{ display: "flex", alignItems: "center", gap: 5 }}>
                    <span style={{ color: C.slate }}>{dayLabel(p.date)} · {p.time || "09:00"}</span>
                    {isWaiting(p) && cls === "center" && !prog ? (
                      <button type="button" className="sd-btn sd-btn--primary sd-btn--xs" disabled={busyId === p.id} onClick={(e) => { e.stopPropagation(); onApprove(p); }}>
                        <Check size={11} /> {busyId === p.id ? "Approving…" : "Approve"}
                      </button>
                    ) : null}
                    {cls === "center" ? (
                      <button type="button" className="sd-btn sd-btn--icon sd-btn--xs sd-hide" title="Remove from the carousel (it stays in Posts to approve)" aria-label="Remove from the carousel"
                        onClick={(e) => { e.stopPropagation(); onHide(p); }}><X size={12} /></button>
                    ) : null}
                  </span>
                </div>
                {p.genState === "failed" || p.genState === "paused" ? <StuckPost p={p} onRetry={onRetry} /> : null}
                {prog && !loading ? <div style={{ padding: "6px 10px" }}><GenProgressBar pct={prog.pct} label={prog.label} compact /></div> : null}
                {loading ? <LoadingPost p={p} prog={prog} /> : <BrandedPost p={p} brandName={brandName} handle={handleFor(p)} compact brandKit={brandKit} active={cls !== "far"} />}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

// What stopped this post, with the way to put it right in the same line.
function ProblemBar({ p, busy, blocked, noAccount, onApproveList, onFix }) {
  const [when, setWhen] = useState(() => ({ date: nextDay(todayIso()), time: p.time || "09:00" }));
  const missed = p.status === "missed";
  const past = missed && (!when.date || !when.time || isPastSlot(when.date, when.time));
  const why = missed && noAccount ? `Its time passed with no ${net(p.channel).label} account connected, so it did not go out. Connect one under Accounts, then pick a new time.`
    : missed ? `Nobody approved it before ${dayLabel(p.date)} at ${p.time || "09:00"}, so it did not go out. Pick a new time.`
    : p.status === "failed" ? `${net(p.channel).label} did not accept it${p.lastError ? `: ${p.lastError}` : "."}`
    : p.reviewNote ? `Approver's note: ${p.reviewNote}` : "The approver said no, so it will not go out. Change it, then send it for approval again.";
  return (
    <div className="sd-problem" role="group" aria-label="What stopped this post">
      <span className="sd-problem-why"><StatusPill p={p} /> <span>{why}{past ? <b role="alert"> That time has passed.</b> : null}</span></span>
      <span className="sd-problem-fix">
        {missed ? (
          <>
            <input type="date" className="sd-input" aria-label="New date" min={todayIso()} value={when.date} onChange={(e) => setWhen((w) => ({ ...w, date: e.target.value }))} />
            <input type="time" className="sd-input" aria-label="New time" value={when.time} onChange={(e) => setWhen((w) => ({ ...w, time: e.target.value }))} />
            <button type="button" className="sd-btn sd-btn--primary" disabled={busy || past || blocked} title={blocked ? "Fix its text first" : undefined} onClick={() => onApproveList([{ id: p.id, ...when }])}><Check size={13} /> Approve for this time</button>
          </>
        ) : <button type="button" className="sd-btn sd-btn--primary" onClick={() => onFix(p)}>Fix this post <ChevronRight size={13} /></button>}
      </span>
    </div>
  );
}

function OpenPost({ p, brandName, handle, accounts, testMode, brandKit, genProgress, busyId, imageBusy, onBack, onPart, onEdit, onReschedule, onApprove, onApproveList, isBlocked = () => false, onPostNow, onFix, onRedraw, onDelete, onBrandToggle, onBrandLook, onLogoPlace }) {
  const stopped = needsFix(p);
  const [moving, setMoving] = useState(false);
  useEffect(() => { setMoving(false); }, [p.id]);
  const ownSpot = !!((p.channelOptions || {})._brand || {}).logo;
  const networkSpot = !!((brandKit && brandKit.networks) || {})[p.channel];
  const [zones, setZones] = useState(true);
  const branded = useBrandedPicture(p, brandKit, true);
  const [when, setWhen] = useState({ date: p.date || "", time: p.time || "09:00" });
  const [whenErr, setWhenErr] = useState("");
  useEffect(() => {
    setWhen({ date: p.date || "", time: p.time || "09:00" });
    setWhenErr("");
  }, [p.id, p.date, p.time]);
  const whenChanged = when.date !== (p.date || "") || when.time !== (p.time || "09:00");
  const saveWhen = () => {
    if (!when.date || !when.time) return;
    if (isPastSlot(when.date, when.time)) {
      setWhenErr("That time has passed. Pick a later time" + (isWaiting(p) ? "." : ", or use Post now."));
      return;
    }
    setWhenErr("");
    onReschedule(p.id, { date: when.date, time: when.time });
  };
  const prog = progressOf(p, genProgress);
  const done = isDone(p);
  const frozen = !!prog || !!p.syncError || done;
  const headRef = useRef(null);
  const copyRef = useRef(null);
  const focusPart = (part) => {
    onPart(part);
    const box = part === "headline" ? headRef.current : part === "copy" ? copyRef.current : null;
    const field = box && box.querySelector("input,textarea");
    if (field) { field.focus(); field.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
  };
  return (
    <div className="sd-open">
      <div className="sd-head">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <button type="button" className="sd-btn" onClick={onBack}><ChevronLeft size={14} /> Back</button>
          <span style={{ fontSize: 12.5, fontWeight: 700, color: C.ink }}>{net(p.channel).label}</span>
          {stopped ? null : <StatusPill p={p} />}
        </div>
        {stopped ? null : <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }} onClick={() => onPart("schedule")}>
          <input type="date" className="sd-input" aria-label="Date" value={when.date} disabled={frozen}
            onChange={(e) => { setWhenErr(""); setWhen((w) => ({ ...w, date: e.target.value })); }} />
          <input type="time" className="sd-input" aria-label="Time" value={when.time} disabled={frozen}
            onChange={(e) => { setWhenErr(""); setWhen((w) => ({ ...w, time: e.target.value })); }} />
          {whenChanged ? <button type="button" className="sd-btn" disabled={frozen} onClick={(e) => { e.stopPropagation(); saveWhen(); }}>Save time</button> : null}
          {done ? null : isWaiting(p)
            ? <button type="button" className="sd-btn sd-btn--primary" disabled={frozen || busyId === p.id} onClick={(e) => { e.stopPropagation(); onApprove(p); }}><Check size={13} /> {busyId === p.id ? "Approving…" : "Approve & schedule"}</button>
            : <button type="button" className="sd-btn sd-btn--primary" disabled={frozen || busyId === p.id} onClick={(e) => { e.stopPropagation(); onPostNow(p); }}><Send size={13} /> {busyId === p.id ? "Posting…" : "Post now"}</button>}
        </div>}
      </div>
      {stopped ? <ProblemBar key={p.id} p={p} busy={!!prog || !!p.syncError || busyId === p.id} blocked={isBlocked(p)} noAccount={noAccountFor(p, connectedNetworks(accounts, testMode))} onApproveList={onApproveList} onFix={onFix} /> : null}
      <div className="sd-open-body">
        {whenErr ? <div role="alert" style={{ fontSize: 12.5, color: C.red, fontWeight: 600 }}>{whenErr}</div> : null}
        {prog ? <GenProgressBar pct={prog.pct} label={prog.label} /> : null}
        <AccountPick post={p} accounts={accounts} testMode={testMode} canEdit={!frozen} onSave={(v) => onEdit(p.id, v)} />
        {done ? <div style={{ fontSize: 12.5, color: C.slate }}>This post has gone out, so it can no longer be changed.</div> : null}
        <div className="sd-legend">
          <span style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}><i className="sd-key sd-key--yours" /> <b style={{ color: C.teal }}>Your content</b> (click to edit)</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}><i className="sd-key sd-key--fixed" /> {net(p.channel).label}'s own layout</span>
          </span>
          <button type="button" className="sd-btn sd-btn--xs" onClick={() => setZones((z) => !z)}>{zones ? "Hide highlights" : "Show highlights"}</button>
        </div>
        {moving && !frozen ? (
          <LogoMover postId={p.id} network={net(p.channel).label} custom={ownSpot ? "post" : networkSpot ? "network" : ""}
            onSavePost={(place) => onLogoPlace(p, place, "post")} onSaveNetwork={(place) => onLogoPlace(p, place, "network")}
            onReset={() => onLogoPlace(p, null, ownSpot ? "post" : "network")} onClose={() => setMoving(false)} />
        ) : (
          <div className={"sd-preview" + (zones ? " show-zones" : "")}>
            <NativePost p={p} brandName={brandName} handle={handle} onPart={frozen ? null : focusPart} branded={branded.image} />
          </div>
        )}
        {firstImage(p) && !done ? (
          <div style={{ maxWidth: 500, width: "100%", alignSelf: "center" }}>
            <BrandRow state={brandState(brandKit, p)} disabled={frozen} onToggle={() => onBrandToggle(p)} onLook={onBrandLook} onMove={brandKit && brandKit.logoUrl && !moving ? () => setMoving(true) : null} />
            {branded.busy ? <div style={{ fontSize: 11.5, color: C.slate, marginTop: 4 }}>Putting your branding on the preview…</div> : null}
          </div>
        ) : null}
        <div ref={headRef} onClick={() => onPart("headline")}>
          <div className="sd-label">Headline</div>
          <EditableText label="Headline" value={p.headline} disabled={frozen} onSave={(v) => onEdit(p.id, { headline: v })}
            textStyle={{ fontSize: 14, fontWeight: 700, color: C.ink }} />
        </div>
        <div ref={copyRef} onClick={() => onPart("copy")}>
          <div className="sd-label">Caption</div>
          <EditableText label="Caption" multiline value={p.caption} disabled={frozen} onSave={(v) => onEdit(p.id, { caption: v })}
            textStyle={{ fontSize: 13, lineHeight: 1.5, color: C.ink }} />
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap", paddingTop: 10, borderTop: `1px solid ${C.border}` }}>
          <button type="button" className="sd-btn" disabled={frozen || !!imageBusy} onClick={() => { onPart("picture"); onRedraw(p); }}>
            <RefreshCw size={13} /> {imageBusy === p.id ? "Drawing…" : "Redraw picture"}
          </button>
          {done ? null : <button type="button" className="sd-btn sd-btn--danger" disabled={busyId === p.id} onClick={() => onDelete(p.id)}><Trash2 size={13} /> Delete post</button>}
        </div>
      </div>
    </div>
  );
}

const VIEW_TABS = [["calendar", "Calendar", CalendarDays], ["carousel", "Carousel", LayoutGrid]];
export const ViewTabs = ({ value, onChange }) => <HeadTabs items={VIEW_TABS} value={value} onChange={onChange} label="Show posts as" />;

export function ViewSwitch({ value, onChange }) {
  return (
    <div className="sd-switch" role="group" aria-label="View">
      <style>{SWITCH_CSS}</style>
      <button type="button" aria-pressed={value === "calendar"} onClick={() => onChange("calendar")}><CalendarDays size={13} aria-hidden="true" /> Calendar</button>
      <button type="button" aria-pressed={value === "carousel"} onClick={() => onChange("carousel")}><LayoutGrid size={13} aria-hidden="true" /> Carousel</button>
    </div>
  );
}

const SWITCH_CSS = `
.sd-switch{display:inline-flex;padding:3px;gap:2px;border:1px solid ${C.border};border-radius:10px;background:var(--ui-sunken,#F1F5F9);flex-shrink:0}
.sd-switch button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:5px;height:26px;padding:0 10px;border-radius:7px;font:600 12px ${FONT_BODY};color:${C.slate}}
.sd-switch button[aria-pressed="true"]{background:${C.surface};color:${C.ink};box-shadow:0 1px 2px rgba(15,23,42,.12)}
.sd-switch button:focus-visible{outline:2px solid ${C.teal};outline-offset:1px}
`;

// Every network with posts here, and every connected one, so a network without posts can still be opened.
export function networkTabs(groups, accounts) {
  const ids = new Set(groups.map((g) => g.channel));
  (accounts || []).forEach((a) => { const id = String(a.platform || "").toLowerCase(); if (NETWORKS[id]) ids.add(id); });
  const at = (id) => (ORDER.indexOf(id) < 0 ? 99 : ORDER.indexOf(id));
  return [...ids].sort((a, b) => at(a) - at(b)).map((id) => ({ id, count: (groups.find((g) => g.channel === id) || { posts: [] }).posts.length }));
}

function NetworkTabs({ tabs, total, value, onChange }) {
  return (
    <div className="sd-tabs" role="group" aria-label="Show posts for">
      <button type="button" aria-pressed={!value} onClick={() => onChange("")}>All networks <span className="sd-tab-n">{total}</span></button>
      {tabs.map((t) => (
        <button key={t.id} type="button" aria-pressed={value === t.id} onClick={() => onChange(t.id)}>
          <i aria-hidden="true" style={{ background: net(t.id).color }}>{net(t.id).mark}</i>{net(t.id).label} <span className="sd-tab-n">{t.count}</span>
        </button>
      ))}
    </div>
  );
}

function startIndex(list) {
  const now = Date.now();
  const i = list.findIndex((p) => postDueMs(p) >= now);
  return i < 0 ? Math.max(0, list.length - 1) : i;
}

export function SocialCarousel({ frontRef, pins, onUnpin, onUnpinAll, made = NO_MADE, onSeen, onRetry, posts, hidden, viewSwitch, brandName, brandKit, onBrandToggle, onBrandLook, accounts, testMode = false, handleFor = () => "", genProgress, busyId, imageBusy, selection, onSelect, openId, onOpenChange, onCalendar, onAskAi, onApproveList, isBlocked, onLogoPlace, onApprove, onPostNow, onFix, onHide, onShowHidden, onEdit, onReschedule, onRedraw, onDelete }) {
  const groups = madeFirst(deckGroups(posts, hidden), made);
  const ready = madeReady(posts || [], made);
  const scrollRef = useRef(null);
  const [ixBy, setIxBy] = useState({});
  const open = openId ? (posts || []).find((p) => p.id === openId) : null;
  const shown = groups.flatMap((g) => g.posts);
  const [filters, setFilters] = useState({});
  const [picked, setPicked] = useState("");
  const tabs = networkTabs(groups, accounts);
  const tab = tabs.length > 1 && tabs.some((t) => t.id === picked) ? picked : "";
  const pickTab = (id) => {
    setPicked(id);
    onSelect(id ? { type: "channel", channel: id } : null);
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  };
  const review = (list) => approvalGroups(list, { isPast: (p) => isPastSlot(p.date, p.time), isBusy: (p) => !!progressOf(p, genProgress) });
  const allReview = review(shown);
  const everyFilter = filters.every && allReview[filters.every].length ? filters.every : "";
  const rows = groups.filter((g) => !tab || g.channel === tab).map((g) => {
    const mine = review(g.posts);
    const own = filters[g.channel];
    const want = own ?? everyFilter;
    const list = want ? mine[want] : g.posts;
    if (list.length) return { ...g, posts: list, all: g.posts.length, review: mine, filter: want };
    return own || tab ? { ...g, all: g.posts.length, review: mine, filter: "" } : null;
  }).filter(Boolean);
  const hiddenCount = (hidden || []).filter((id) => (posts || []).some((p) => p.id === id)).length;
  const loaded = (posts || []).length > 0;

  useEffect(() => {
    if (openId && !open && loaded) onOpenChange("");
  }, [openId, open, loaded, onOpenChange]);

  // New posts come to the front of their network, and the page goes up to them.
  useEffect(() => {
    if (!made.key) return;
    setFilters({});
    setPicked("");
    setIxBy((m) => {
      const next = { ...m };
      groups.forEach((g) => { const p = g.posts.find((x) => made.ids.includes(x.id)); if (p) next[g.channel] = p.id; });
      return next;
    });
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  }, [made.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const frontOf = (g) => {
    const at = g.posts.findIndex((p) => p.id === ixBy[g.channel]); // kept by post, so a refresh that reorders the row does not swap the front one
    return at >= 0 ? at : startIndex(g.posts);
  };
  const frontIds = open ? "" : rows.map((g) => g.posts[frontOf(g)]?.id).filter(Boolean).join(" ");
  useEffect(() => {
    if (!frontRef) return undefined;
    frontRef.current = frontIds ? frontIds.split(" ") : [];
    return () => { frontRef.current = []; };
  }, [frontRef, frontIds]);

  const openPost = (p, element) => {
    if (onSeen) onSeen(p.id);
    onSelect({ type: "post", element, channel: p.channel, postId: p.id });
    onOpenChange(p.id);
  };

  return (
    <div className="sd-root">
      <style>{DECK_CSS + BRAND_CSS}</style>
      {open ? (
        <OpenPost p={open} brandName={brandName} handle={handleFor(open)} accounts={accounts} testMode={testMode} brandKit={brandKit} onBrandToggle={onBrandToggle} onBrandLook={onBrandLook} onLogoPlace={onLogoPlace} genProgress={genProgress} busyId={busyId} imageBusy={imageBusy}
          onBack={() => { onOpenChange(""); onSelect({ type: "channel", channel: open.channel }); }}
          onPart={(element) => onSelect({ type: "post", element, channel: open.channel, postId: open.id })}
          onEdit={onEdit} onReschedule={onReschedule} onApprove={onApprove} onApproveList={onApproveList} isBlocked={isBlocked} onPostNow={onPostNow} onFix={onFix} onRedraw={onRedraw}
          onDelete={onDelete} />
      ) : (
        <>
          <div className="sd-head">
            <div style={{ minWidth: 0, flex: "1 1 280px" }}>
              <strong style={{ fontSize: 14, color: C.ink }}>Your posts ({shown.length})</strong>
              <div style={{ fontSize: 12, color: C.slate }}>
                Earlier posts are on the left, later ones on the right. Click the front post to open it.
                {hiddenCount ? <> · <button type="button" className="sd-link" onClick={onShowHidden}>Show {hiddenCount} removed</button></> : null}
              </div>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
              {shown.length && !tab ? <PostFilter label="Show posts on every network" total={shown.length} groups={allReview} value={everyFilter} onChange={(v) => setFilters({ every: v })} /> : null}
              {viewSwitch}
            </div>
          </div>
          {tabs.length > 1 ? <NetworkTabs tabs={tabs} total={shown.length} value={tab} onChange={pickTab} /> : null}
          <PinStrip days={pins} onUnpin={onUnpin} onClear={onUnpinAll} />
          {ready ? <div role="status" className="sd-made"><Sparkles size={14} aria-hidden="true" /> {ready}</div> : null}
          <div className="sd-scroll" ref={scrollRef}>
            {rows.length ? rows.map((g) => {
              const ix = frontOf(g);
              return (
                <ChannelCarousel key={g.channel} made={made} onRetry={onRetry} group={g} all={g.all} review={g.review} filter={g.filter} onFilter={(v) => setFilters((m) => ({ ...m, [g.channel]: v }))} onFix={onFix} ix={ix} setIx={(i) => setIxBy((m) => ({ ...m, [g.channel]: g.posts[i].id }))}
                  brandName={brandName} handleFor={handleFor} brandKit={brandKit} genProgress={genProgress} selection={selection} busyId={busyId}
                  onSelect={onSelect} onOpen={openPost} onApprove={onApprove} onApproveList={onApproveList} isBlocked={isBlocked} onHide={onHide} />
              );
            }) : (
              <div className="sd-empty">
                <Sparkles size={22} color={C.teal} aria-hidden="true" />
                <strong style={{ fontSize: 14, color: C.ink }}>{tab ? `No ${net(tab).label} posts here` : hiddenCount ? "All your posts are removed from here" : "No posts yet"}</strong>
                <span style={{ fontSize: 12.5, color: C.slate, maxWidth: 360 }}>Ask the AI on the right to plan some. They appear here, one row per network, ready to edit and approve.</span>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
                  <button type="button" className="sd-btn sd-btn--primary" onClick={() => onAskAi(tab ? `Plan a week of posts for ${net(tab).label}` : "Plan a week of posts")}><Sparkles size={13} /> Plan a week of posts</button>
                  <button type="button" className="sd-btn" onClick={onCalendar}><CalendarDays size={13} /> Calendar</button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

const DECK_CSS = `
.sd-root{container-type:inline-size;flex:1;min-height:0;min-width:0;display:flex;flex-direction:column;background:var(--hub-paper,#F4F6F9);font-family:${FONT_BODY}}
.sd-head{padding:12px 20px;border-bottom:1px solid ${C.border};background:${C.surface};display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;flex-shrink:0}
.sd-tabs{display:flex;gap:6px;padding:8px 20px;border-bottom:1px solid ${C.border};background:${C.surface};overflow-x:auto;flex-shrink:0}
.sd-tabs button{all:unset;box-sizing:border-box;cursor:pointer;flex:none;display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 11px;border:1px solid ${C.border};border-radius:9px;font:600 12px ${FONT_BODY};color:${C.slate}}
.sd-tabs button:hover{color:${C.ink};background:${C.paperSoft}}
.sd-tabs button[aria-pressed="true"]{border-color:${C.teal};background:${C.tealSoft};color:${C.teal}}
.sd-tabs button:focus-visible{outline:2px solid ${C.teal};outline-offset:1px}
.sd-tabs i{width:18px;height:18px;border-radius:5px;display:grid;place-items:center;font:700 9.5px ${FONT_BODY};color:${C.onAccent}}
.sd-tab-n{font-weight:500;opacity:.8}
.sd-problem{display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;padding:10px 20px;border-bottom:1px solid ${C.border};background:${C.dangerBg};font-size:12.5px;line-height:1.4;color:${C.dangerInk};flex-shrink:0}
.sd-problem-why{display:flex;align-items:center;gap:8px;min-width:0;overflow-wrap:anywhere}
.sd-problem-fix{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.sd-scroll{flex:1;min-height:0;overflow-y:auto;padding:16px 20px;display:flex;flex-direction:column;gap:12px}
.sd-channel{background:${C.surface};border:1px solid ${C.border};border-radius:14px;padding:12px 14px;display:flex;flex-direction:column;gap:6px;cursor:pointer}
.sd-channel.is-picked{border-color:${C.teal};box-shadow:0 0 0 2px rgba(13,148,136,.2)}
.sd-count{font-size:11.5px;font-weight:600;padding:2px 9px;border-radius:99px;background:${C.tealSoft};color:${C.teal}}
.sd-viewport{position:relative;width:100%;overflow:hidden;transition:height .2s ease;outline:none}
.sd-viewport:focus-visible{box-shadow:inset 0 0 0 2px ${C.teal};border-radius:10px}
.sd-slide{position:absolute;top:12px;left:50%;width:min(62%,500px);transition:transform .55s cubic-bezier(.25,.8,.25,1),opacity .45s ease;will-change:transform,opacity}
.sd-slide.is-center{z-index:6;opacity:1;cursor:pointer}
.sd-slide.is-side{z-index:4;opacity:.82;cursor:pointer}
.sd-slide.is-side:hover{opacity:.96}
.sd-slide.is-far{z-index:1;opacity:0;pointer-events:none}
.sd-card{background:${C.surface};border:1px solid ${C.border};border-radius:14px;overflow:hidden;box-shadow:0 1px 3px rgba(15,23,42,.04)}
.sd-card{border-left-width:4px;border-left-style:solid}
.sd-hide{width:24px;color:${C.slate}}
.sd-hide:hover:not(:disabled){color:${C.red}}
.sd-link{all:unset;cursor:pointer;color:${C.teal};font-weight:600}
.sd-link:hover{text-decoration:underline}
.sd-slide.is-center .sd-card{box-shadow:0 18px 40px rgba(15,23,42,.18),0 4px 14px rgba(13,148,136,.16)}
.sd-card.is-sel{border-color:${C.teal}}
.sd-card.is-new,.sd-slide.is-center .sd-card.is-new{border-color:${C.teal};box-shadow:0 0 0 3px rgba(13,148,136,.22),0 18px 40px rgba(15,23,42,.16);animation:sd-in .5s ease both}
.sd-new{display:inline-flex;align-items:center;gap:3px;font-size:10px;font-weight:700;padding:2px 7px;border-radius:99px;background:${C.teal};color:#fff;white-space:nowrap}
@keyframes sd-in{from{opacity:.2}to{opacity:1}}
.sd-made{display:flex;align-items:center;gap:8px;margin:12px 20px 0;padding:9px 12px;border-radius:10px;border:1px solid ${C.teal};background:${C.tealSoft};font-size:12.5px;font-weight:600;color:${C.teal}}
.sd-wait{position:relative}
.sd-wait-frame i{display:block;height:9px;border-radius:99px;background:#DFE4EC}
.sd-wait-pic{aspect-ratio:16/9;background:#E9EDF3}
.sd-wait-frame{animation:sd-pulse 1.8s ease-in-out infinite}
@keyframes sd-pulse{50%{opacity:.55}}
.sd-wait-mid{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:7px;text-align:center;padding:16px;font-size:12px;color:${C.slate};background:rgba(255,255,255,.35)}
.sd-wait-mid strong{font-size:14px;color:${C.ink}}
.sd-wait-spin{width:38px;height:38px;border-radius:99px;border:3px solid #DCE2EA;border-top-color:${C.teal};animation:sd-spin .9s linear infinite;flex:none}
@keyframes sd-spin{to{transform:rotate(360deg)}}
.sd-wait-bar{width:min(200px,70%);height:5px;border-radius:99px;background:#E3E8EF;overflow:hidden}
.sd-wait-bar b{display:block;height:100%;border-radius:99px;transition:width .6s ease}
.sd-stuck{display:flex;align-items:center;gap:8px;padding:8px 10px;font-size:12px;line-height:1.4;color:#991B1B;background:#FEF2F2}
@media (prefers-reduced-motion:reduce){.sd-wait-frame,.sd-card.is-new{animation:none!important}.sd-wait-spin{animation:sd-spin 3s linear infinite!important}}
.sd-strip{display:flex;justify-content:space-between;align-items:center;gap:6px;padding:6px 10px;background:var(--ui-sunken,#F8FAFC);border-bottom:1px solid ${C.border};font-size:11px}
.sd-native{background:#fff}
.sd-pic{position:relative;overflow:hidden;background:#0f1115}
.sd-pic-fill{position:absolute;inset:-20px;width:calc(100% + 40px);height:calc(100% + 40px);object-fit:cover;filter:blur(18px) brightness(.75);display:block}
.sd-dot{all:unset;width:7px;height:7px;border-radius:99px;background:#CBD5E1;cursor:pointer;transition:all .2s}
.sd-dot.on{width:18px;background:${C.teal}}
.sd-dot.small{width:5px;height:5px;opacity:.7}
.sd-dot:focus-visible{outline:2px solid ${C.teal};outline-offset:2px}
.sd-dots{display:inline-flex;align-items:center;gap:6px}
.sd-btn{height:30px;padding:0 10px;border-radius:9px;border:1px solid ${C.border};background:${C.surface};color:${C.ink};font:600 12px ${FONT_BODY};cursor:pointer;display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
.sd-btn:hover:not(:disabled){background:var(--ui-sunken,#F8FAFC)}
.sd-btn:disabled{opacity:.6;cursor:default}
.sd-btn--primary{background:${C.teal};border-color:${C.teal};color:#fff}
.sd-btn--primary:hover:not(:disabled){background:${C.teal};filter:brightness(.92)}
.sd-btn--danger{color:${C.red}}
.sd-btn--icon{width:30px;padding:0;justify-content:center}
.sd-btn--xs{height:24px;padding:0 8px;font-size:11px}
.sd-input{height:30px;border:1px solid ${C.border};border-radius:8px;padding:0 8px;font:12px ${FONT_BODY};color:${C.ink};background:var(--ui-sunken,#F8FAFC)}
.sd-open{flex:1;min-height:0;display:flex;flex-direction:column;background:${C.surface}}
.sd-open-body{flex:1;overflow-y:auto;padding:18px 24px;display:flex;flex-direction:column;gap:14px}
.sd-open-body>*{flex-shrink:0}
.sd-legend{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:11.5px;color:${C.slate};padding:6px 10px;border-radius:8px;background:var(--ui-sunken,#F8FAFC);border:1px solid ${C.border}}
.sd-key{width:12px;height:12px;border-radius:3px;display:inline-block}
.sd-key--yours{border:1.5px dashed ${C.teal}}
.sd-key--fixed{border:1px dotted #94A3B8;background:#E2E8F0}
.sd-preview{max-width:500px;width:100%;align-self:center;border:1px solid ${C.border};border-radius:12px;overflow:hidden}
.sd-preview.show-zones [data-part]{outline:1.5px dashed rgba(13,148,136,.55);outline-offset:-2px;cursor:pointer}
.sd-preview.show-zones [data-part]:hover,.sd-preview.show-zones [data-part]:focus-visible{outline:2px solid ${C.teal}}
.sd-preview.show-zones [data-fixed]{opacity:.62;filter:saturate(.5);cursor:default}
.sd-label{font-size:12px;font-weight:600;color:${C.slate};margin-bottom:8px}
@container (max-width:560px){
  .sd-head{padding:10px 12px}
  .sd-scroll{padding:12px}
  .sd-tabs{padding:8px 12px}
  .sd-problem{padding:10px 12px}
  .sd-open-body{padding:14px 12px}
  .sd-slide{width:min(84%,500px)}
  .sd-strip{flex-wrap:wrap}
}
.sd-empty{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;text-align:center;padding:40px 20px}
`;
