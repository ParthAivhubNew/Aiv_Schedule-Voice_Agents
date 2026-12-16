import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { CalendarDays, Check, ChevronLeft, ChevronRight, LayoutGrid, RefreshCw, Send, Sparkles, Trash2, X } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { EditableText, GenProgressBar, dayLabel, isPastSlot, postDueMs, queueProgress } from "./SocialWorkspace";

const NETWORKS = {
  linkedin: { label: "LinkedIn", color: "#0A66C2", mark: "in" },
  x: { label: "X", color: "#0F1419", mark: "X" },
  facebook: { label: "Facebook", color: "#1877F2", mark: "f" },
  instagram: { label: "Instagram", color: "#E4405F", mark: "Ig" },
  threads: { label: "Threads", color: "#000000", mark: "@" },
  reddit: { label: "Reddit", color: "#D93A00", mark: "r/" },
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
export function deckSuggestions(ctx, posts) {
  if (!ctx) {
    return {
      title: "Your posts",
      tip: "Click a post, its caption, its picture, its time or a network on the left to get suggestions for it here.",
      actions: [
        { label: "Plan a week of posts", ask: "Plan a week of posts for my connected networks" },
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
  if (!p) return deckSuggestions(null, posts);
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
    tip: isWaiting(p) ? "This draft is waiting for you. Polish it or approve it." : isDone(p) ? "This post has gone out. Write a follow-up or reuse the idea." : needsFix(p) ? "This post did not go out. Fix it in Posts to approve, or polish it here first." : "This post is scheduled. You can still change it or write a follow-up.",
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

export function DeckChatIntro({ post }) {
  const n = net(String(post.channel || "").toLowerCase());
  const head = String(post.headline || "this post");
  return (
    <div style={{ fontFamily: FONT_BODY, padding: "8px 2px", display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <span aria-hidden="true" style={{ width: 30, height: 30, borderRadius: 8, background: n.color, color: "#fff", display: "inline-flex", alignItems: "center", justifyContent: "center", fontWeight: 700, fontSize: 12, flex: "none" }}>{n.mark}</span>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 14, fontWeight: 600, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>Working on "{head}"</div>
          <div style={{ fontSize: 12, color: C.slate }}>{n.label} · {statusOf(post).label.toLowerCase()} · {dayLabel(post.date)} {post.time || ""}</div>
        </div>
      </div>
      <div style={{ fontSize: 13, color: C.slate, lineHeight: 1.5 }}>
        Tell me what to change and I will update this post in place: the wording, the picture or the hashtags. You can also edit it directly on the left.
      </div>
    </div>
  );
}

const REC_CSS = `
.sd-rec{font-family:${FONT_BODY};margin:0 0 8px;padding:9px 11px;border-radius:10px;background:var(--ui-sunken,#F8FAFC);border:1px solid var(--ui-line,#E3E6EF);border-left:3px solid ${C.teal};display:flex;flex-direction:column;gap:7px}
.sd-rec-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.sd-rec-btn{all:unset;box-sizing:border-box;display:flex;align-items:flex-start;gap:6px;padding:7px 9px;border:1px solid var(--ui-line,#E3E6EF);border-radius:8px;background:${C.surface};font:600 11.5px/1.35 ${FONT_BODY};color:${C.ink};cursor:pointer}
.sd-rec-btn:hover:not(:disabled),.sd-rec-btn:focus-visible{border-color:${C.teal};color:${C.teal}}
.sd-rec-btn:disabled{opacity:.55;cursor:default}
.sd-rec-reset{all:unset;cursor:pointer;font:600 11px ${FONT_BODY};color:${C.slate};padding:2px 7px;border:1px solid var(--ui-line,#E3E6EF);border-radius:6px;background:${C.surface}}
`;

// Fixed frame per place, whole picture always shown (blurred fill behind), so nothing is cut or oversized.
function Picture({ p, tall, compact }) {
  const media = (p.media && p.media.length ? p.media : p.imageUrl ? [{ url: p.imageUrl, kind: "image" }] : []);
  const first = media[0];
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
function NativePost({ p, brandName, handle, compact, onPart }) {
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
  const at = handle ? "@" + String(handle).replace(/^@/, "") : brandName;
  const avatar = (round) => (
    <span style={{ width: 34, height: 34, borderRadius: round ? 99 : 6, background: n.color, color: "#fff", fontWeight: 800, fontSize: 13, display: "grid", placeItems: "center", flexShrink: 0 }}>{n.mark}</span>
  );
  const headLine = (round, sub) => (
    <div {...fixed} style={{ display: "flex", alignItems: "center", gap: 9, padding: "10px 12px 6px" }}>
      {avatar(round)}
      <div style={{ minWidth: 0 }}>
        <div style={{ fontWeight: 700, fontSize: 13, color: "#111", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{brandName}</div>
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
    <div style={{ padding: "4px 12px 9px" }}><div {...part("copy")} style={{ fontSize: 12.5, color: "#1F2937", ...clamp(lines) }}>{bodyText(p.caption || "Caption is being written…", color)}</div></div>
  );
  if (p.channel === "instagram") {
    return (
      <div className="sd-native">
        {headLine(true, "Scheduled · " + when)}
        <div {...part("picture")}><Picture p={p} tall compact={compact} /></div>
        {actions(["Like", "Comment", "Share", "Save"])}
        <div style={{ padding: "4px 12px 10px" }}><div {...part("copy")} style={{ fontSize: 12, color: "#111", ...clamp(2) }}>
          <b {...fixed}>{at.replace(/^@/, "")}</b> {bodyText(p.caption, "#00376B")}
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
            <div {...part("copy")} style={{ marginTop: 4, fontSize: 12.5, lineHeight: 1.45, color: "#0F1419", ...clamp(3) }}>{bodyText(p.caption || "Caption is being written…", "#1D9BF0")}</div>
            <div {...part("picture")} style={{ marginTop: 8, borderRadius: 12, overflow: "hidden", border: "1px solid #EFF3F4" }}><Picture p={p} compact={compact} /></div>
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
      <div {...part("picture")}><Picture p={p} compact={compact} /></div>
      <div {...part("headline")} style={{ padding: "6px 12px", background: "#F3F2EF", fontSize: 11.5, fontWeight: 600, color: "#333", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{p.headline}</div>
      {actions(p.channel === "reddit" ? ["Upvote", "Comment", "Share"] : ["Like", "Comment", "Share", "Send"])}
    </div>
  );
}

function slot(i, ix, total) {
  if (total === 1 || i === ix) return { cls: "center", tr: "translateX(-50%) scale(1.02)" };
  let d = i - ix;
  if (total === 2) return { cls: "side", tr: "translateX(5%) scale(0.86)" };
  if (d > total / 2) d -= total;
  if (d < -total / 2) d += total;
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

function ChannelCarousel({ group, ix, setIx, brandName, handle, genProgress, selection, busyId, onSelect, onOpen, onApprove, onApproveChannel, onHide }) {
  const { channel, posts } = group;
  const total = posts.length;
  const vpRef = useRef(null);
  const [height, setHeight] = useState(0);
  const move = (d) => setIx((ix + d + total) % total);
  const moveRef = useRef(move);
  moveRef.current = move;
  const waiting = posts.filter(isWaiting).length;
  const picked = selection && selection.channel === channel;

  useEffect(() => {
    const el = vpRef.current;
    if (!el || total < 2) return undefined;
    // One swipe = one turn: add up the deltas, turn once past the threshold, then ignore the
    // trackpad's momentum tail until it goes quiet or a fresh, stronger swipe starts.
    let acc = 0;
    let lockedAt = 0;
    let lastAt = 0;
    let tailMin = Infinity;
    const onWheel = (e) => {
      const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
      if (!sideways && !e.shiftKey) return;
      e.preventDefault();
      const now = performance.now();
      const raw = sideways ? e.deltaX : e.deltaY;
      const d = e.deltaMode === 1 ? raw * 40 : raw;
      const mag = Math.abs(d);
      const quiet = now - lastAt > 200;
      if (lockedAt) {
        const settled = now - lockedAt > 550;
        if (settled && (quiet || mag > tailMin * 3 + 10)) lockedAt = 0;
        else tailMin = Math.min(tailMin, mag);
      }
      if (quiet) acc = 0;
      lastAt = now;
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
          <span className="sd-count">{total} {total === 1 ? "post" : "posts"}</span>
          {total > 1 ? <span style={{ fontSize: 11.5, color: C.slate }}>{ix + 1} of {total}</span> : null}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }} onClick={(e) => e.stopPropagation()}>
          {total > 1 ? (
            <>
              <span style={{ display: "inline-flex", gap: 5 }}>
                {posts.map((p, i) => <button key={p.id} type="button" className={"sd-dot" + (i === ix ? " on" : "")} aria-label={`Post ${i + 1}`} onClick={() => setIx(i)} />)}
              </span>
              <button type="button" className="sd-btn sd-btn--icon" aria-label="Previous post" onClick={() => move(-1)}><ChevronLeft size={14} /></button>
              <button type="button" className="sd-btn sd-btn--icon" aria-label="Next post" onClick={() => move(1)}><ChevronRight size={14} /></button>
            </>
          ) : null}
          {waiting ? <button type="button" className="sd-btn sd-btn--primary" disabled={!!busyId} onClick={() => onApproveChannel(channel)}><Check size={13} /> Approve {net(channel).label} ({waiting})</button> : null}
        </div>
      </div>
      <div ref={vpRef} className="sd-viewport" style={{ height: height || 300 }}
        tabIndex={total > 1 ? 0 : undefined}
        onKeyDown={(e) => { if (e.key === "ArrowLeft") { e.preventDefault(); move(-1); } else if (e.key === "ArrowRight") { e.preventDefault(); move(1); } }}>
        {posts.map((p, i) => {
          const { cls, tr } = slot(i, ix, total);
          const prog = progressOf(p, genProgress);
          const sel = selection && selection.type === "post" && selection.postId === p.id;
          return (
            <div key={p.id} className={"sd-slide is-" + cls} style={{ transform: tr }} aria-hidden={cls === "far" ? true : undefined}
              onClick={(e) => {
                e.stopPropagation();
                if (cls === "center") onOpen(p, "post");
                else setIx(i);
              }}>
              <div className={"sd-card" + (sel ? " is-sel" : "")} style={{ borderLeftColor: statusOf(p).edge }}>
                <div className="sd-strip" onClick={(e) => { if (cls === "center") { e.stopPropagation(); onOpen(p, "schedule"); } }}>
                  <StatusPill p={p} />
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
                {prog ? <div style={{ padding: "6px 10px" }}><GenProgressBar pct={prog.pct} label={prog.label} compact /></div> : null}
                <NativePost p={p} brandName={brandName} handle={handle} compact />
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function OpenPost({ p, brandName, handle, genProgress, busyId, imageBusy, onBack, onPart, onEdit, onReschedule, onApprove, onPostNow, onFix, onRedraw, onDelete }) {
  const [zones, setZones] = useState(true);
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
          <StatusPill p={p} />
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }} onClick={() => onPart("schedule")}>
          <input type="date" className="sd-input" aria-label="Date" value={when.date} disabled={frozen || needsFix(p)}
            onChange={(e) => { setWhenErr(""); setWhen((w) => ({ ...w, date: e.target.value })); }} />
          <input type="time" className="sd-input" aria-label="Time" value={when.time} disabled={frozen || needsFix(p)}
            onChange={(e) => { setWhenErr(""); setWhen((w) => ({ ...w, time: e.target.value })); }} />
          {whenChanged && !needsFix(p) ? <button type="button" className="sd-btn" disabled={frozen} onClick={(e) => { e.stopPropagation(); saveWhen(); }}>Save time</button> : null}
          {done ? null : needsFix(p)
            ? <button type="button" className="sd-btn sd-btn--primary" onClick={(e) => { e.stopPropagation(); onFix(p); }}>Fix in Posts to approve <ChevronRight size={13} /></button>
            : isWaiting(p)
            ? <button type="button" className="sd-btn sd-btn--primary" disabled={frozen || busyId === p.id} onClick={(e) => { e.stopPropagation(); onApprove(p); }}><Check size={13} /> {busyId === p.id ? "Approving…" : "Approve & schedule"}</button>
            : <button type="button" className="sd-btn sd-btn--primary" disabled={frozen || busyId === p.id} onClick={(e) => { e.stopPropagation(); onPostNow(p); }}><Send size={13} /> {busyId === p.id ? "Posting…" : "Post now"}</button>}
        </div>
      </div>
      <div className="sd-open-body">
        {whenErr ? <div role="alert" style={{ fontSize: 12.5, color: C.red, fontWeight: 600 }}>{whenErr}</div> : null}
        {prog ? <GenProgressBar pct={prog.pct} label={prog.label} /> : null}
        {done ? <div style={{ fontSize: 12.5, color: C.slate }}>This post has gone out, so it can no longer be changed.</div> : null}
        <div className="sd-legend">
          <span style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}><i className="sd-key sd-key--yours" /> <b style={{ color: C.teal }}>Your content</b> (click to edit)</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}><i className="sd-key sd-key--fixed" /> {net(p.channel).label}'s own layout</span>
          </span>
          <button type="button" className="sd-btn sd-btn--xs" onClick={() => setZones((z) => !z)}>{zones ? "Hide highlights" : "Show highlights"}</button>
        </div>
        <div className={"sd-preview" + (zones ? " show-zones" : "")}>
          <NativePost p={p} brandName={brandName} handle={handle} onPart={frozen ? null : focusPart} />
        </div>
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

function startIndex(list) {
  const now = Date.now();
  const i = list.findIndex((p) => postDueMs(p) >= now);
  return i < 0 ? Math.max(0, list.length - 1) : i;
}

export function SocialCarousel({ posts, hidden, viewSwitch, brandName, handles, genProgress, busyId, imageBusy, selection, onSelect, openId, onOpenChange, onCalendar, onAskAi, onApproveAll, onApproveChannel, onApprove, onPostNow, onFix, onHide, onShowHidden, onEdit, onReschedule, onRedraw, onDelete }) {
  const groups = deckGroups(posts, hidden);
  const [ixBy, setIxBy] = useState({});
  const open = openId ? (posts || []).find((p) => p.id === openId) : null;
  const waitingTotal = groups.reduce((n, g) => n + g.posts.filter(isWaiting).length, 0);
  const hiddenCount = (hidden || []).filter((id) => (posts || []).some((p) => p.id === id)).length;
  const loaded = (posts || []).length > 0;

  useEffect(() => {
    if (openId && !open && loaded) onOpenChange("");
  }, [openId, open, loaded, onOpenChange]);

  const openPost = (p, element) => {
    onSelect({ type: "post", element, channel: p.channel, postId: p.id });
    onOpenChange(p.id);
  };

  return (
    <div className="sd-root">
      <style>{DECK_CSS}</style>
      {open ? (
        <OpenPost p={open} brandName={brandName} handle={handles[open.channel]} genProgress={genProgress} busyId={busyId} imageBusy={imageBusy}
          onBack={() => { onOpenChange(""); onSelect({ type: "channel", channel: open.channel }); }}
          onPart={(element) => onSelect({ type: "post", element, channel: open.channel, postId: open.id })}
          onEdit={onEdit} onReschedule={onReschedule} onApprove={onApprove} onPostNow={onPostNow} onFix={onFix} onRedraw={onRedraw}
          onDelete={onDelete} />
      ) : (
        <>
          <div className="sd-head">
            <div style={{ minWidth: 0, flex: "1 1 280px" }}>
              <strong style={{ fontSize: 14, color: C.ink }}>Your posts ({groups.reduce((n, g) => n + g.posts.length, 0)} on {groups.length} {groups.length === 1 ? "network" : "networks"})</strong>
              <div style={{ fontSize: 12, color: C.slate }}>
                Use the arrows or scroll sideways to move through a network. Click the front post to open it.
                {hiddenCount ? <> · <button type="button" className="sd-link" onClick={onShowHidden}>Show {hiddenCount} removed</button></> : null}
              </div>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
              {waitingTotal ? <button type="button" className="sd-btn sd-btn--primary" disabled={!!busyId} onClick={onApproveAll}><Check size={13} /> Approve all</button> : null}
              {viewSwitch}
            </div>
          </div>
          <div className="sd-scroll">
            {groups.length ? groups.map((g) => {
              const ix = Math.min(ixBy[g.channel] ?? startIndex(g.posts), g.posts.length - 1);
              return (
                <ChannelCarousel key={g.channel} group={g} ix={ix} setIx={(i) => setIxBy((m) => ({ ...m, [g.channel]: i }))}
                  brandName={brandName} handle={handles[g.channel]} genProgress={genProgress} selection={selection} busyId={busyId}
                  onSelect={onSelect} onOpen={openPost} onApprove={onApprove} onApproveChannel={onApproveChannel} onHide={onHide} />
              );
            }) : (
              <div className="sd-empty">
                <Sparkles size={22} color={C.teal} aria-hidden="true" />
                <strong style={{ fontSize: 14, color: C.ink }}>{hiddenCount ? "All your posts are removed from here" : "No posts yet"}</strong>
                <span style={{ fontSize: 12.5, color: C.slate, maxWidth: 360 }}>Ask the AI on the right to plan some. They appear here, one row per network, ready to edit and approve.</span>
                <div style={{ display: "flex", gap: 8 }}>
                  <button type="button" className="sd-btn sd-btn--primary" onClick={() => onAskAi("Plan a week of posts for my connected networks")}><Sparkles size={13} /> Plan a week of posts</button>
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
.sd-root{flex:1;min-height:0;display:flex;flex-direction:column;background:var(--hub-paper,#F4F6F9);font-family:${FONT_BODY}}
.sd-head{padding:12px 20px;border-bottom:1px solid ${C.border};background:${C.surface};display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;flex-shrink:0}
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
.sd-strip{display:flex;justify-content:space-between;align-items:center;gap:6px;padding:6px 10px;background:var(--ui-sunken,#F8FAFC);border-bottom:1px solid ${C.border};font-size:11px}
.sd-native{background:#fff}
.sd-pic{position:relative;overflow:hidden;background:#0f1115}
.sd-pic-fill{position:absolute;inset:-20px;width:calc(100% + 40px);height:calc(100% + 40px);object-fit:cover;filter:blur(18px) brightness(.75);display:block}
.sd-dot{all:unset;width:7px;height:7px;border-radius:99px;background:#CBD5E1;cursor:pointer;transition:all .2s}
.sd-dot.on{width:18px;background:${C.teal}}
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
.sd-legend{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:11.5px;color:${C.slate};padding:6px 10px;border-radius:8px;background:var(--ui-sunken,#F8FAFC);border:1px solid ${C.border}}
.sd-key{width:12px;height:12px;border-radius:3px;display:inline-block}
.sd-key--yours{border:1.5px dashed ${C.teal}}
.sd-key--fixed{border:1px dotted #94A3B8;background:#E2E8F0}
.sd-preview{max-width:500px;width:100%;align-self:center;border:1px solid ${C.border};border-radius:12px;overflow:hidden}
.sd-preview.show-zones [data-part]{outline:1.5px dashed rgba(13,148,136,.55);outline-offset:-2px;cursor:pointer}
.sd-preview.show-zones [data-part]:hover,.sd-preview.show-zones [data-part]:focus-visible{outline:2px solid ${C.teal}}
.sd-preview.show-zones [data-fixed]{opacity:.62;filter:saturate(.5);cursor:default}
.sd-label{font-size:12px;font-weight:600;color:${C.slate};margin-bottom:8px}
.sd-empty{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;text-align:center;padding:40px 20px}
`;
