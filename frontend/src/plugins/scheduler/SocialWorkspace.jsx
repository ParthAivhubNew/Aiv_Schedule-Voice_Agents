import React, { cloneElement, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ProfileTabs } from "../../components/ProfileTabs";
import { Loader } from "../../app/Loader";
import { useBrand } from "../../brand/BrandContext";
import { aiImagesOff, allowedChannels, connectedNetworks, networkOptions, networksLimited, RULE_NOTES } from "./socialRulesUi";
import { AssistantButton, AssistantPanel, assistantHasChat, usePanelOpen } from "../leadgen/AssistantPanel";
import { WORKFLOWS_HEADER, openWorkflows, workflowsOpenNow } from "../../workflows/openWorkflows";
import { createPortal } from "react-dom";
import {
  CalendarClock,
  CalendarDays,
  Check,
  ChevronLeft,
  ChevronRight,
  BarChart3,
  Home,
  CreditCard,
  History,
  Clock,
  Image as ImageIcon,
  Lock,
  LogOut,
  Maximize2,
  Plus,
  Plug,
  Send,
  Settings2,
  Sparkles,
  Trash2,
  BookOpen,
  Globe,
  Users,
  X,
  Ear,
  Palette,
  FileText,
  Film,
  FlaskConical,
  Upload,
  Wallet,
  Workflow,
} from "lucide-react";
import { AppChrome, Toast } from "../../app/ui";
import { toneOf } from "../../app/notify";
import { PluginHeader, PluginSidebar, useAutoFoldSidebar } from "../../hub/PluginShell";
import { api } from "../../api/apiClient";
import { NAV_TEXT,
  C,
  FONT_BODY,
  FONT_DISPLAY,
  HUB_PAPER,
} from "../../tokens";
import { ScheduleWindow } from "./ScheduleWindow";
import { useEscapeLayer } from "./escapeLayers";
import { announceOrgUpdated, formatOrgTime, orgDateTime, orgInstant, orgToday, tzLabel, useOrg } from "../../org/orgSettings";
import { PluginCredits } from "../../team/PluginCredits";
import { AppSwitcher } from "../../hub/AppSwitcher";
import { PaneSwitch } from "../../components/PaneSwitch";
import { usePhone } from "../../components/usePhone";
import { MobileNavBackdrop, MobileTopBar, useMobileNav } from "../../components/MobileNav";
import { onRouteChange, routeHash } from "../../utils/route";
import { SubscriptionPage } from "../../team/SubscriptionPage";
import { usePluginAccess } from "../../components/PluginAccessGate";
import { SocialConnect } from "./SocialConnect";
import { InsightsPage, OverviewPage, plainError } from "./SocialResults";
import { DayAgenda, OtherAppsMarks, useMonthAgenda } from "../../components/DayAgenda";
import { buildMonthCells, weekdayHeaders } from "../../utils/calendarGrid";
import { MediaLibraryPage, MediaPicker, MediaThumb, VideoMaker } from "./SocialMedia";
import { ImportPage } from "./SocialImport";
import { PictureSettings } from "./SocialPictures";
import { VideoPanel } from "./SocialVideoPanel";
import { ReportsPage } from "./SocialReports";
import { ListeningPage } from "./SocialListening";
import { ThemePage } from "./SocialTheme";
import { NO_MADE, nextMade } from "./madePosts";
import { approvalBatch, approvalQuestion } from "./approveAll";
import { NOTICE_EVENT, notice } from "../../utils/notice";
import { creditWord, priceWord, useRate } from "../../app/usePrice";
import { AccountPick } from "./AccountPick";
import { LinkedinPagePicker } from "./LinkedinPagePicker";
import { accountFor, savedNotice, sentAs } from "./savedNotice";
import { DeckChatIntro, DeckSuggestions, SocialCarousel, ViewSwitch, brandOffFor, deckSuggestions, useBrandKit } from "./SocialCarousel";

const LS_POSTS = "aivhub_social_v2_posts";
const LS_PLAN = "aivhub_social_v2_plan";
const LS_PINS = "aivhub_social_v2_pins";


const CHANNELS = [
  { id: "linkedin", label: "LinkedIn", color: "#0A66C2", soft: "#E8F1FA", mark: "in" },
  { id: "x", label: "X", color: C.uiInk, soft: "#EFEFEF", mark: "X" },
  { id: "facebook", label: "Facebook", color: "#1877F2", soft: "#E7F0FE", mark: "f" },
  { id: "instagram", label: "Instagram", color: "#E4405F", soft: "#FDECEE", mark: "Ig" },
  { id: "threads", label: "Threads", color: "#000000", soft: "#F4F4F5", mark: "@" },
  { id: "reddit", label: "Reddit", color: "#D93A00", soft: "#FFF0E8", mark: "r/" },
  { id: "telegram", label: "Telegram", color: "#229ED9", soft: "#E8F5FC", mark: "tg" },
];

function useElementWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver((entries) => setWidth(entries[0].contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width];
}

// Progress shown for posts the server-side AI queue is working on.
export function queueProgress(p) {
  if (!p) return null;
  if (p.genState === "queued") return { pct: 8, label: "Queued: waiting for a free writer" };
  if (p.genState === "writing") return { pct: 45, label: "Writing the caption…" };
  if (p.genState === "imaging") return { pct: 80, label: "Creating the image…" };
  return null;
}

// The AI queue paused because Post scheduler credits ran out. Nothing paused was charged.
function CreditsPaused({ count, reason, busy, onContinue, onStartNew, onTopUp }) {
  if (!count) return null;
  const b = (primary) => ({ height: 30, padding: "0 12px", borderRadius: 8, border: `1px solid ${C.red}`, background: primary ? C.red : C.surface, color: primary ? C.onAccent : C.red, fontWeight: 700, fontSize: 12, cursor: busy ? "wait" : "pointer" });
  return (
    <div role="alert" style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", margin: "10px 16px 0", padding: "10px 12px", borderRadius: 10, border: `1px solid ${C.red}`, background: "#FFF5F5", fontSize: 12.5, color: C.red }}>
      <span style={{ flex: "1 1 260px", minWidth: 0 }}>
        <b>AI writing paused.</b> {reason || "Out of Social credits."} {count} post{count === 1 ? "" : "s"} waiting; nothing was charged for them.
      </span>
      {onTopUp ? <button type="button" style={b(false)} onClick={onTopUp}>Top up</button> : <span>Ask your admin to top up.</span>}
      <button type="button" style={b(true)} disabled={busy} onClick={onContinue}>Continue where it stopped</button>
      <button type="button" style={b(false)} disabled={busy} onClick={onStartNew}>Start new</button>
    </div>
  );
}

const etaText = (secs) => {
  if (!secs) return "";
  if (secs < 60) return "under a minute left";
  const m = Math.round(secs / 60);
  return `about ${m} minute${m === 1 ? "" : "s"} left`;
};

// What the AI writer is doing for each batch the user asked for: stage, place in the queue,
// time left and a rotating tip. Writing carries on if the user leaves the page.
function BatchProgress({ batches, tips }) {
  const [tip, setTip] = useState(0);
  const live = (batches || []).filter((b) => b.active && !b.paused);
  useEffect(() => {
    if (!live.length || !(tips || []).length) return undefined;
    const t = window.setInterval(() => setTip((n) => n + 1), 7000);
    return () => window.clearInterval(t);
  }, [live.length, tips]);
  if (!live.length) return null;
  return (
    <div role="status" aria-live="polite" style={{ margin: "10px 16px 0", padding: "10px 12px", borderRadius: 10, border: `1px solid ${C.border}`, background: C.surface, fontSize: 12.5, display: "grid", gap: 8 }}>
      {live.map((b) => {
        const pct = b.total ? Math.round(((b.written + b.done) / (2 * b.total)) * 100) : 0;
        return (
          <div key={b.batch} style={{ display: "grid", gap: 5 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
              <b style={{ color: C.textInk }}>{b.stage}</b>
              <span style={{ color: C.slate }}>
                {[b.queuePosition ? `Place in queue: ${b.queuePosition}` : "", etaText(b.etaSeconds)].filter(Boolean).join(" · ")}
              </span>
            </div>
            <div style={{ height: 6, borderRadius: 99, background: C.paperSoft, overflow: "hidden" }}>
              <div style={{ width: `${Math.max(4, pct)}%`, height: "100%", background: "var(--ui-accent)", transition: "width .6s ease" }} />
            </div>
          </div>
        );
      })}
      {(tips || []).length ? <div style={{ color: C.slate, fontSize: 11.5 }}>Tip: {tips[tip % tips.length]}</div> : null}
    </div>
  );
}

function GenFailed({ post, onRetry }) {
  if (!post || post.genState !== "failed") return null;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 6, fontSize: 11.5, color: C.red }}>
      <span style={{ flex: 1, minWidth: 0 }}>AI could not finish this post: {post.genError || "unknown error"}</span>
      {onRetry ? (
        <button type="button" onClick={(e) => { e.stopPropagation(); onRetry([post.id]); }} style={{ height: 26, padding: "0 10px", borderRadius: 7, border: `1px solid ${C.red}`, background: C.surface, color: C.red, fontWeight: 700, fontSize: 11, cursor: "pointer" }}>
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function GenProgressBar({ pct, label, compact }) {
  const n = Math.max(0, Math.min(100, Math.round(Number(pct) || 0)));
  if (!n && !label) return null;
  return (
    <div style={{ width: "100%", marginTop: compact ? 4 : 8 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: compact ? 3 : 6, gap: 8 }}>
        <div style={{ fontSize: compact ? 10 : 12, color: C.slate, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {label || "Generating…"}
        </div>
        <div style={{ fontSize: compact ? 11 : 13, fontWeight: 800, color: C.teal, fontVariantNumeric: "tabular-nums", flexShrink: 0 }}>
          {n}%
        </div>
      </div>
      <div style={{ height: compact ? 4 : 6, borderRadius: 99, background: C.paperSoft || C.paperSoft, overflow: "hidden" }}>
        <div style={{
          height: "100%",
          width: n + "%",
          borderRadius: 99,
          background: C.teal,
          transition: "width 0.35s ease",
        }} />
      </div>
    </div>
  );
}

function packageProgressLabel(pct, skipImage) {
  if (skipImage) {
    if (pct < 35) return "Writing caption…";
    if (pct < 75) return "Polishing copy…";
    return "Finishing caption…";
  }
  if (pct < 28) return "Writing caption…";
  if (pct < 52) return "Caption ready — starting image…";
  if (pct < 82) return "Generating image…";
  return "Finishing post…";
}

function imageProgressLabel(pct) {
  if (pct < 25) return "Preparing image…";
  if (pct < 70) return "Generating image…";
  return "Rendering image…";
}

// How the company's posts should sound. Saved per company; Plan AI and the writer both use it.
function BrandVoicePanel({ onClose, onSaved, modal = false }) {
  const [v, setV] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.getBrandVoice().then((d) => setV({ tone: "", audience: "", always: "", never: "", ...d, samples: [...(d.samples || []), "", "", ""].slice(0, 3) }))
      .catch((e) => setErr(e.message || "Could not load the brand voice."));
  }, []);
  const field = { width: "100%", boxSizing: "border-box", border: `1px solid ${C.border}`, borderRadius: 8, padding: "6px 8px", fontFamily: FONT_BODY, fontSize: 12, marginTop: 3 };
  const label = { fontSize: 11, fontWeight: 700, color: C.slate, display: "block", marginTop: 8 };
  const set = (k, val) => setV((o) => ({ ...o, [k]: val }));
  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.saveBrandVoice({ ...v, samples: v.samples.filter((s) => s.trim()) });
      onSaved && onSaved();
      onClose();
    } catch (e) {
      setErr(e.message || "Could not save.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div style={{ position: "absolute", top: modal ? 0 : 52, left: modal ? 0 : 10, right: modal ? 0 : 10, bottom: modal ? 0 : 10, zIndex: 9, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, padding: 12, overflowY: "auto", boxShadow: "0 8px 24px rgba(18,20,28,0.12)", fontFamily: FONT_BODY }}>
      <div style={{ display: "flex", alignItems: "center" }}>
        <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 14, flex: 1 }}>Brand voice</div>
        <button type="button" onClick={onClose} title="Close" style={{ border: "none", background: "none", cursor: "pointer", color: C.slate }}><X size={15} /></button>
      </div>
      <div style={{ fontSize: 11.5, color: C.slate, marginTop: 2 }}>How your posts should sound. The assistant and every new post use this.</div>
      {err && <div style={{ fontSize: 12, color: C.red, marginTop: 8 }}>{err}</div>}
      {!v ? err ? null : <Loader compact label="Loading" /> : (
        <>
          <label style={label}>Tone<input style={field} value={v.tone} maxLength={600} placeholder="e.g. Warm, plain-spoken, a little witty" onChange={(e) => set("tone", e.target.value)} /></label>
          <label style={label}>Who you write for<input style={field} value={v.audience} maxLength={600} placeholder="e.g. Owners of small UK accounting firms" onChange={(e) => set("audience", e.target.value)} /></label>
          <label style={label}>Always<input style={field} value={v.always} maxLength={600} placeholder="e.g. British spelling, one practical tip per post" onChange={(e) => set("always", e.target.value)} /></label>
          <label style={label}>Never<input style={field} value={v.never} maxLength={600} placeholder="e.g. Emojis, prices, competitor names" onChange={(e) => set("never", e.target.value)} /></label>
          <div style={label}>Posts you like (up to 3, to match the style)</div>
          {v.samples.map((s, i) => (
            <textarea key={i} style={{ ...field, minHeight: 60, resize: "vertical" }} value={s} maxLength={1500} placeholder={`Example post ${i + 1}`}
              onChange={(e) => set("samples", v.samples.map((x, j) => (j === i ? e.target.value : x)))} />
          ))}
          <button type="button" disabled={busy} onClick={save} style={{ marginTop: 10, width: "100%", height: 34, border: "none", borderRadius: 8, background: C.ink, color: C.onAccent, fontWeight: 700, cursor: "pointer" }}>
            {busy ? "Saving…" : "Save brand voice"}
          </button>
          <LearnedStyle learned={v.learned} onChange={(l) => set("learned", l)} />
        </>
      )}
    </div>
  );
}

// Style rules learned from how the team edits AI drafts, the best posts and approvers' notes.
// They join the brand voice in every prompt while switched on; any rule can be removed.
function LearnedStyle({ learned, onChange }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const learn = async () => {
    setBusy(true);
    setErr("");
    try {
      onChange((await api.learnBrandStyle()).learned);
      notice("Style rules updated.");
    } catch (e) {
      setErr(e.message || "Could not learn right now. Try again later.");
    } finally {
      setBusy(false);
    }
  };
  const update = async (body) => {
    setErr("");
    try {
      onChange((await api.saveLearnedStyle(body)).learned);
      notice("Saved.");
    } catch (e) {
      setErr(e.message || "Could not save.");
    }
  };
  const based = learned && learned.basedOn;
  return (
    <div style={{ marginTop: 14, paddingTop: 12, borderTop: `1px solid ${C.border}` }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{ fontWeight: 700, fontSize: 12.5, flex: 1 }}>Learned from your edits and results</div>
        {learned ? (
          <label style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11.5, cursor: "pointer" }}>
            <input type="checkbox" checked={!!learned.on} onChange={(e) => update({ on: e.target.checked })} /> Use
          </label>
        ) : null}
      </div>
      <div style={{ fontSize: 11.5, color: C.slate, marginTop: 2, lineHeight: 1.45 }}>
        How your team rewrites AI drafts, which posts did best and why approvers rejected posts. Refreshed weekly when there is more to go on.
      </div>
      {learned && (learned.rules || []).length ? (
        <ul style={{ listStyle: "none", padding: 0, margin: "8px 0 0", display: "flex", flexDirection: "column", gap: 4 }}>
          {learned.rules.map((r, i) => (
            <li key={r} style={{ display: "flex", gap: 6, alignItems: "flex-start", fontSize: 12, color: learned.on ? C.ink : C.slate, background: HUB_PAPER, borderRadius: 8, padding: "6px 8px" }}>
              <span style={{ flex: 1 }}>{r}</span>
              <button type="button" aria-label={`Remove rule: ${r}`} onClick={() => update({ rules: learned.rules.filter((_, j) => j !== i) })}
                style={{ border: "none", background: "none", cursor: "pointer", color: C.slate, padding: 2 }}><X size={12} /></button>
            </li>
          ))}
        </ul>
      ) : null}
      {based ? (
        <div style={{ fontSize: 11, color: C.slate, marginTop: 6 }}>
          From {based.edits} edit{based.edits === 1 ? "" : "s"}, {based.top} top post{based.top === 1 ? "" : "s"} and {based.notes} approver note{based.notes === 1 ? "" : "s"}
          {learned.updatedAt ? " · " + new Date(learned.updatedAt).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : ""}
        </div>
      ) : null}
      {err ? <div style={{ fontSize: 12, color: C.red, marginTop: 6 }}>{err}</div> : null}
      <button type="button" onClick={learn} disabled={busy} style={{ ...secBtn, width: "100%", justifyContent: "center", marginTop: 8 }}>
        <Sparkles size={13} /> {busy ? "Learning…" : learned ? "Learn again" : "Learn my style"}
      </button>
    </div>
  );
}

function MiniChat({ messages, busyLabel, value, onChange, onSubmit, disabled, placeholder }) {
  const list = messages || [];
  const scrollerRef = useRef(null);
  const hasThread = list.length > 0 || !!busyLabel;
  useEffect(() => {
    const el = scrollerRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [list.length, busyLabel]);
  return (
    <div style={{
      display: "flex",
      flexDirection: "column",
      gap: 8,
      flexShrink: 0,
      width: "100%",
    }}>
      {hasThread ? (
        <div
          ref={scrollerRef}
          style={{
            maxHeight: "min(520px, 55vh)",
            overflowY: "auto",
            padding: "10px 12px",
            borderRadius: 10,
            border: `1px solid ${C.border}`,
            background: HUB_PAPER,
          }}
        >
          {list.map((m) => (
            <div key={m.id} style={{ marginBottom: 8, display: "flex", justifyContent: m.who === "user" ? "flex-end" : "flex-start" }}>
              <div style={{
                maxWidth: "88%",
                padding: "10px 13px",
                borderRadius: m.who === "user" ? "12px 12px 4px 12px" : "12px 12px 12px 4px",
                background: m.who === "user" ? C.ink : C.surface,
                color: m.who === "user" ? C.onAccent : C.textInk,
                fontSize: 14,
                lineHeight: 1.45,
                border: m.who === "user" ? "none" : `1px solid ${C.border}`,
              }}>
                {m.text}
              </div>
            </div>
          ))}
          {busyLabel ? <div style={{ fontSize: 12, color: C.teal, padding: "4px 2px" }}>{busyLabel}</div> : null}
        </div>
      ) : null}
      <form onSubmit={(e) => { e.preventDefault(); onSubmit(); }} style={{ display: "flex", gap: 6, flexShrink: 0 }}>
        <input
          value={value || ""}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          disabled={disabled}
          style={{ flex: 1, height: 44, borderRadius: 10, border: `1px solid ${C.border}`, padding: "0 14px", fontFamily: FONT_BODY, fontSize: 14, background: C.surface, boxSizing: "border-box" }}
        />
        <button type="submit" aria-label="Send" disabled={disabled || !(value || "").trim()}
          style={{ ...priBtn, height: 44, width: 44, flexShrink: 0, padding: 0, justifyContent: "center", background: C.teal, opacity: disabled || !(value || "").trim() ? 0.5 : 1, cursor: disabled || !(value || "").trim() ? "default" : "pointer" }}>
          <Send size={15} aria-hidden="true" />
        </button>
      </form>
    </div>
  );
}

// Text the user can change in place. Saves by itself a moment after typing stops and when
// the field loses focus; Esc puts back the saved text.
export function EditableText({ value, onSave, disabled, placeholder, multiline, textStyle, label }) {
  const [draft, setDraftState] = useState(value || "");
  // Blur can fire inside the same event as a change (Esc), before React re-renders.
  const draftRef = useRef(value || "");
  const setDraft = (text) => {
    draftRef.current = text;
    setDraftState(text);
  };
  const [state, setState] = useState(""); // "" | saving | saved | error
  const [look, setLook] = useState(""); // "" | hover | focus
  const focused = useRef(false);
  const timer = useRef(null);
  const saved = useRef(value || "");
  const boxRef = useRef(null);

  useEffect(() => {
    saved.current = value || "";
    if (!focused.current) setDraft(value || "");
  }, [value]);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  useEffect(() => {
    const el = boxRef.current;
    if (!el || !multiline) return;
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
  }, [draft, multiline]);

  const save = async (text) => {
    window.clearTimeout(timer.current);
    if (text === saved.current) return;
    if (!multiline && !text.trim()) {
      setDraft(saved.current);
      return;
    }
    setState("saving");
    const ok = await onSave(text);
    if (ok) saved.current = text;
    setState(ok ? "saved" : "error");
    if (ok) timer.current = window.setTimeout(() => setState(""), 1800);
  };

  const onChange = (e) => {
    const text = e.target.value;
    setDraft(text);
    setState("");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => save(text), 1200);
  };

  const Tag = multiline ? "textarea" : "input";
  return (
    <div style={{ position: "relative" }}>
      <Tag
        ref={boxRef}
        aria-label={label}
        value={draft}
        disabled={disabled}
        placeholder={placeholder}
        rows={multiline ? 3 : undefined}
        onFocus={() => { focused.current = true; setLook("focus"); }}
        onBlur={() => { focused.current = false; setLook(""); save(draftRef.current); }}
        onMouseEnter={() => { if (!disabled && !focused.current) setLook("hover"); }}
        onMouseLeave={() => { if (!focused.current) setLook(""); }}
        onChange={onChange}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            window.clearTimeout(timer.current);
            setDraft(saved.current);
            setState("");
            e.currentTarget.blur();
          } else if (e.key === "Enter" && !multiline) {
            e.preventDefault();
            e.currentTarget.blur();
          }
        }}
        style={{
          width: "calc(100% + 14px)",
          boxSizing: "border-box",
          border: `1px solid ${look === "focus" ? C.teal : look === "hover" ? C.border : "transparent"}`,
          borderRadius: 8,
          padding: "4px 6px",
          margin: "-5px -7px",
          background: look === "focus" ? C.surface : "transparent",
          resize: "none",
          overflow: "hidden",
          fontFamily: FONT_BODY,
          outline: "none",
          cursor: disabled ? "default" : "text",
          ...textStyle,
        }}
      />
      {state ? (
        <div style={{ position: "absolute", right: 0, top: -18, fontSize: 10.5, fontWeight: 700, color: state === "error" ? C.red : state === "saved" ? C.teal : C.slate }}>
          {state === "saving" ? "Saving…" : state === "saved" ? "Saved ✓" : "Not saved"}
        </div>
      ) : null}
    </div>
  );
}

const VERSION_LABELS = { original: "Original", you: "Edited by you", ai: "Written by AI", restore: "Restored", update: "Updated" };

// A server timestamp shown in the organisation's timezone and time format.
function versionTime(iso) {
  const ms = Date.parse(iso || "");
  if (!ms) return "";
  const at = orgDateTime(ms, orgTz);
  return dayLabel(at.date) + ", " + formatOrgTime(at.time, orgTimeFormat);
}

// Last 10 versions of a post's text and image. Newest first; the top one is what is live now.
function VersionHistory({ post, reloadKey, onRestore, onClose }) {
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const boxRef = useRef(null);
  useEffect(() => {
    if (boxRef.current && boxRef.current.scrollIntoView) boxRef.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [rows]);
  useEffect(() => {
    let alive = true;
    setError("");
    api.listPostVersions(post.id)
      .then((res) => { if (alive) setRows((res && res.versions) || []); })
      .catch((e) => { if (alive) { setRows([]); setError(e.message || "Could not load versions."); } });
    return () => { alive = false; };
  }, [post.id, reloadKey]);

  const restore = async (v) => {
    setBusy(v.id);
    await onRestore(post.id, v.id);
    setBusy("");
  };

  return (
    <div ref={boxRef} style={{ marginTop: 12, padding: 12, borderRadius: 12, border: `1px solid ${C.border}`, background: C.surface }}>
      <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <History size={14} color={C.teal} />
        <div style={{ fontWeight: 700, fontSize: 13, flex: 1 }}>Versions</div>
        <button type="button" onClick={onClose} style={{ border: "none", background: "transparent", cursor: "pointer", padding: 2 }} title="Close versions">
          <X size={14} color={C.slate} />
        </button>
      </div>
      {error ? <div style={{ fontSize: 12, color: C.red }}>{error}</div> : null}
      {rows === null ? <Loader compact label="Loading" /> : null}
      {rows && rows.length > 1 ? (
        <button type="button" disabled={!!busy} onClick={() => restore(rows[1])} style={{ ...secBtn, height: 30, fontSize: 11.5, marginBottom: 6 }}>
          {busy === rows[1].id ? "Undoing…" : "Undo last change"}
        </button>
      ) : null}
      {rows && !rows.length && !error ? (
        <div style={{ fontSize: 12, color: C.slate }}>No earlier versions yet. Every change from now on is kept (last 10).</div>
      ) : null}
      {(rows || []).map((v, i) => (
        <div key={v.id} style={{ display: "flex", gap: 10, alignItems: "center", padding: "8px 0", borderTop: i ? `1px solid ${C.border}` : "none" }}>
          {v.imageUrl ? (
            <img src={v.imageUrl} alt="" style={{ width: 40, height: 40, borderRadius: 6, objectFit: "cover", flexShrink: 0, background: HUB_PAPER }} />
          ) : (
            <div style={{ width: 40, height: 40, borderRadius: 6, background: HUB_PAPER, flexShrink: 0 }} />
          )}
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 11.5, fontWeight: 700, color: C.ink }}>
              {VERSION_LABELS[v.source] || "Updated"} · <span style={{ color: C.slate, fontWeight: 600 }}>{versionTime(v.createdAt)}</span>
            </div>
            <div style={{ fontSize: 11.5, color: C.slate, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {v.title ? v.title + " — " : ""}{(v.copy || "").split("\n")[0]}
            </div>
          </div>
          {i === 0 ? (
            <span style={{ fontSize: 11, fontWeight: 700, color: C.teal }}>Current</span>
          ) : (
            <button type="button" disabled={!!busy} onClick={() => restore(v)} style={{ ...secBtn, height: 28, fontSize: 11 }}>
              {busy === v.id ? "Restoring…" : "Restore"}
            </button>
          )}
        </div>
      ))}
    </div>
  );
}

// Who gets the approval emails (the organisation's approvers, also in Company Profile),
// and whether the last email went out.
function ApprovalMailLine() {
  const [info, setInfo] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api.getApprovalStatus().then(setInfo).catch(() => setInfo(null));
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!info) return null;
  const line = { fontSize: 11.5, marginTop: 3, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" };
  const linkBtn = { border: "none", background: "transparent", padding: 0, color: C.teal, fontWeight: 700, fontSize: 11.5, cursor: "pointer", fontFamily: FONT_BODY };
  const approvers = info.approvers || [];

  const saveApprovers = async () => {
    setError("");
    const list = draft.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);
    const bad = list.filter((x) => !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x));
    if (bad.length) {
      setError("Not an email: " + bad.join(", "));
      return;
    }
    setBusy(true);
    try {
      await api.saveOrgSettings({ approverEmails: list });
      announceOrgUpdated();
      notice(list.length ? "Approvers saved." : "Approvers removed. Approval emails are off.");
      setEditing(false);
      load();
    } catch (e) {
      setError(e.message || "Could not save.");
    } finally {
      setBusy(false);
    }
  };

  if (editing) {
    return (
      <div style={{ ...line, color: C.slate }} onMouseDown={(e) => e.stopPropagation()}>
        <input
          autoFocus
          aria-label="Approver emails"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") saveApprovers(); }}
          placeholder="name@company.com, other@company.com"
          style={{ height: 28, minWidth: 280, borderRadius: 7, border: `1px solid ${C.border}`, padding: "0 8px", fontFamily: FONT_BODY, fontSize: 12 }}
        />
        <button type="button" onClick={saveApprovers} disabled={busy} style={linkBtn}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" onClick={() => { setEditing(false); setError(""); }} style={{ ...linkBtn, color: C.slate }}>Cancel</button>
        {error ? <span style={{ color: C.red }}>{error}</span> : null}
      </div>
    );
  }
  const edit = (
    <button type="button" onClick={() => { setDraft(approvers.join(", ")); setEditing(true); }} style={linkBtn}>
      {approvers.length ? "Change" : "Add approvers"}
    </button>
  );
  if (!approvers.length) {
    return (
      <div style={{ ...line, color: C.slate }}>
        Approval emails are off: no approver emails set. Approve posts here instead.
        {edit}
      </div>
    );
  }
  const resend = async () => {
    setBusy(true);
    try {
      await api.resendApprovalEmails();
      notice("Approval emails sent again.");
    } catch (e) {
      notice(e.message || "The approval emails were not sent.");
    }
    setBusy(false);
    load();
  };
  const failed = info.failed || [];
  return (
    <div style={{ ...line, color: failed.length ? C.red : C.slate }}>
      {failed.length
        ? "Approval email not sent to " + failed.map((f) => f.to).join(", ") + ": " + failed[0].error
        : "Approval emails go to " + approvers.join(", ") + (info.lastSentAt ? " · last sent " + versionTime(info.lastSentAt) : "")}
      {edit}
      <button type="button" onClick={resend} disabled={busy} style={linkBtn} title="Email the approvers again about every post still waiting">
        {busy ? "Sending…" : "Send again"}
      </button>
    </div>
  );
}

// Longest post each network accepts (same numbers the server checks before publishing).
const TEXT_LIMITS = { x: 280, threads: 500, instagram: 2200, linkedin: 3000, facebook: 63206, reddit: 40000 };
// Most pictures (or pictures and videos) each network takes in one post.
const MEDIA_MAX = { x: 4, instagram: 10, threads: 20, facebook: 10, linkedin: 9, reddit: 20 };

function channelTitle(id) {
  const ch = CHANNELS.find((c) => c.id === String(id || "").toLowerCase());
  return ch ? ch.label : id;
}

function overLimit(post) {
  const limit = TEXT_LIMITS[String((post && post.channel) || "").toLowerCase()];
  return !!limit && String(post.caption || "").length > limit;
}

// Problems the server found that stop the post going out (pictures/video the network refuses, a missing
// subreddit). Length is checked live from the caption instead, so typing clears it at once.
function serverProblems(post) {
  if (!post) return [];
  const out = (post.issues || []).filter((i) => i.kind === "media");
  // Checked here as well, so the message clears the moment the field is filled.
  if (String(post.channel || "").toLowerCase() === "reddit") {
    if (!((post.channelOptions || {}).reddit || {}).subreddit) out.push({ kind: "setup", problem: "Pick the subreddit to post in." });
    const len = String(post.headline || "").length;
    if (len > 300) out.push({ kind: "length", problem: `The Reddit title is ${len} characters; the limit is 300.` });
  }
  return out;
}

function blocked(post) {
  return overLimit(post) || serverProblems(post).length > 0;
}

function quickChanges(post) {
  const ch = channelTitle(post.channel);
  const limit = TEXT_LIMITS[String(post.channel || "").toLowerCase()];
  return [
    { label: "Shorten", ask: `Make the caption about half as long${limit ? ` and well under ${limit} characters` : ""}. Keep the main point and the call to action.` },
    { label: "Add hashtags", ask: `Add 3 to 5 relevant hashtags that suit ${ch}. Keep the caption text as it is.` },
    { label: `Rewrite for ${ch}`, ask: `Rewrite the caption so it reads like a strong ${ch} post: the length, line breaks and tone that work on ${ch}.` },
    { label: "Make it punchier", ask: "Make the opening line grab attention and cut filler words. Keep the facts the same." },
  ];
}

// Live length check for the post's channel, plus what the network needs before it can go out.
function ChannelFit({ post }) {
  const imagePrice = priceWord(useRate("ai_image", "scheduler"));
  const id = String(post.channel || "").toLowerCase();
  const limit = TEXT_LIMITS[id];
  const len = String(post.caption || "").length;
  const over = !!limit && len > limit;
  const needsPicture = id === "instagram" && !post.imageUrl && !(post.media || []).length;
  const problems = serverProblems(post);
  if (!limit && !needsPicture && !problems.length) return null;
  return (
    <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 4 }} aria-live="polite">
      {limit ? (
        <div style={{ fontSize: 11.5, fontWeight: 700, color: over ? C.red : C.slate }}>
          {channelTitle(id)}: {len.toLocaleString()} / {limit.toLocaleString()} characters
          {over ? ` · ${(len - limit).toLocaleString()} too many. Shorten it before approving.` : ""}
        </div>
      ) : null}
      {needsPicture ? (
        <div style={{ fontSize: 11.5, color: C.amberInk || C.warningInk }}>
          Instagram needs a picture. Add one, or one is drawn when it posts{imagePrice ? ` (${imagePrice})` : ""}.
        </div>
      ) : null}
      {problems.map((i) => (
        <div key={i.problem} style={{ fontSize: 11.5, fontWeight: 700, color: C.red }}>{i.problem}</div>
      ))}
    </div>
  );
}

// Sent with the post but not reviewed as content: alt text for the picture, and a first comment
// posted under it (links and extra hashtags often go there).
function PostExtras({ post, canEdit, onSave, trackDefault }) {
  const id = String(post.channel || "").toLowerCase();
  const showAlt = !!post.imageUrl && id !== "facebook";
  const hasLink = /https?:\/\//i.test(`${post.caption || ""} ${post.firstComment || ""}`);
  const tracking = post.trackLinks == null ? trackDefault !== false : !!post.trackLinks;
  const reddit = (post.channelOptions && post.channelOptions.reddit) || {};
  if (!canEdit && !post.altText && !post.firstComment && id !== "reddit") return null;
  return (
    <div style={{ marginTop: 12, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, padding: "12px 14px", display: "flex", flexDirection: "column", gap: 12 }}>
      {id === "reddit" ? (
        <div>
          <div style={labelStyle}>Subreddit</div>
          {canEdit ? (
            <EditableText
              label="Subreddit"
              value={reddit.subreddit ? "r/" + reddit.subreddit : ""}
              placeholder="Where to post, e.g. r/smallbusiness. Check its rules on self-promotion first."
              onSave={(v) => onSave({ channelOptions: { reddit: { ...reddit, subreddit: v } } })}
              textStyle={{ fontSize: 13, color: C.textInk }}
            />
          ) : (
            <div style={{ fontSize: 13, color: C.textInk }}>{reddit.subreddit ? "r/" + reddit.subreddit : "None picked"}</div>
          )}
          {canEdit ? (
            <>
              <div style={{ ...labelStyle, marginTop: 10 }}>Flair ID</div>
              <EditableText
                label="Flair ID"
                value={reddit.flair || ""}
                placeholder="Only if the subreddit requires a flair."
                onSave={(v) => onSave({ channelOptions: { reddit: { ...reddit, flair: v } } })}
                textStyle={{ fontSize: 13, color: C.textInk }}
              />
            </>
          ) : null}
          <div style={{ fontSize: 11.5, color: C.slate, marginTop: 6 }}>The headline is the Reddit title. Pictures go up as an image post with the text as your first comment.</div>
        </div>
      ) : null}
      {hasLink ? (
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 13, color: C.ink, cursor: canEdit ? "pointer" : "default" }}>
          <input type="checkbox" disabled={!canEdit} checked={tracking} onChange={(e) => onSave({ trackLinks: e.target.checked })} style={{ marginTop: 3 }} />
          <span>
            Track clicks on links
            <span style={{ display: "block", fontSize: 11.5, color: C.slate, lineHeight: 1.45 }}>
              Links go out as short links with UTM tags, so clicks show in Results and visits in your own analytics.
              {id === "instagram" ? " Instagram captions cannot hold clickable links, so they stay as written." : ""}
            </span>
          </span>
        </label>
      ) : null}
      <div>
        <div style={labelStyle}>First comment</div>
        {canEdit ? (
          <EditableText
            multiline
            label="First comment"
            value={post.firstComment || ""}
            placeholder="Optional. Posted as the first comment right after the post goes live."
            onSave={(v) => onSave({ firstComment: v })}
            textStyle={{ fontSize: 13, color: C.textInk, lineHeight: 1.5 }}
          />
        ) : (
          <div style={{ fontSize: 13, color: C.textInk, whiteSpace: "pre-wrap" }}>{post.firstComment}</div>
        )}
      </div>
      {showAlt ? (
        <div>
          <div style={labelStyle}>Picture description (alt text)</div>
          {canEdit ? (
            <EditableText
              label="Alt text"
              value={post.altText || ""}
              placeholder="What the picture shows, for people using screen readers."
              onSave={(v) => onSave({ altText: v })}
              textStyle={{ fontSize: 13, color: C.textInk }}
            />
          ) : (
            <div style={{ fontSize: 13, color: C.textInk }}>{post.altText}</div>
          )}
        </div>
      ) : null}
    </div>
  );
}

// Whether the theme goes on this post's picture, and how it will look. The theme itself is set on the Theme page.
function BrandOnPost({ post, canEdit, onSave, showToast }) {
  const [kit, setKit] = useState(null);
  const [shown, setShown] = useState({ key: "", image: "", busy: false });
  useEffect(() => {
    const read = () => api.getBrandKit().then((d) => setKit(d && d.kit && d.kit.enabled ? d.kit : null)).catch(() => {});
    read();
    window.addEventListener("aivhub:brand-kit", read);
    return () => window.removeEventListener("aivhub:brand-kit", read);
  }, []);
  const first = (post.media && post.media.length ? post.media : (post.imageUrl ? [{ url: post.imageUrl, kind: "image" }] : [])).find((m) => m.kind !== "video");
  if (!kit || !first) return null;
  const on = !((post.channelOptions || {})._brand || {}).off;
  const key = `${post.id}|${first.url}|${JSON.stringify(kit)}|${JSON.stringify((post.channelOptions || {})._brand || {})}`;
  const look = async () => {
    setShown({ key, image: "", busy: true });
    try { const r = await api.previewPostBrand(post.id); setShown({ key, image: r.image, busy: false }); }
    catch (err) { setShown({ key: "", image: "", busy: false }); showToast(err.message || "The preview could not be drawn."); }
  };
  return (
    <div style={{ marginTop: 12, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, padding: "12px 14px", display: "grid", gap: 8 }}>
      <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 13, fontWeight: 600, color: C.ink, cursor: canEdit ? "pointer" : "default" }}>
        <input type="checkbox" style={{ marginTop: 2, accentColor: C.teal }} checked={on} disabled={!canEdit}
          onChange={(e) => onSave({ channelOptions: { _brand: { off: !e.target.checked } } })} />
        <span>Theme on this picture
          <span style={{ display: "block", fontWeight: 400, fontSize: 12, color: C.slate, marginTop: 2 }}>
            {on ? "Your logo, colour and footer line are added just before it goes out. Your picture itself stays as it is." : "This post goes out with its picture as it is."}
          </span>
        </span>
      </label>
      {on ? <button type="button" style={{ ...secBtn, height: 32, fontSize: 12, justifySelf: "start" }} disabled={shown.busy} onClick={look}><Palette size={13} /> {shown.busy ? "Drawing…" : "Preview with theme"}</button> : null}
      {on && shown.image && shown.key === key ? <img src={shown.image} alt="This picture with your theme on it" style={{ width: "100%", maxWidth: 360, borderRadius: 8, border: `1px solid ${C.border}` }} /> : null}
    </div>
  );
}

// The post's pictures and videos in posting order: add from the media library, reorder, remove.
function MediaStrip({ post, canEdit, onSave, showToast, onRefresh }) {
  const [picker, setPicker] = useState(false);
  const [video, setVideo] = useState(false);
  const items = post.media && post.media.length ? post.media : (post.imageUrl ? [{ url: post.imageUrl, kind: "image", alt: post.altText || "" }] : []);
  const ch = String(post.channel || "").toLowerCase();
  const max = MEDIA_MAX[ch] || 10;
  if (!canEdit && items.length < 2) return null;
  const save = (next) => onSave({ media: next });
  const move = (i, d) => {
    const next = items.slice();
    const [x] = next.splice(i, 1);
    next.splice(i + d, 0, x);
    save(next);
  };
  return (
    <div style={{ marginTop: 12, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, padding: "12px 14px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: items.length ? 8 : 4, flexWrap: "wrap" }}>
        <div style={{ ...labelStyle, margin: 0, flex: 1 }}>{items.length > 1 ? `Carousel · ${items.length} files` : "Pictures and video"}</div>
        {canEdit ? (
          <>
            <button type="button" onClick={() => setVideo(true)} disabled={items.length >= max || ch === "reddit"} style={{ ...secBtn, height: 30, fontSize: 11.5 }}
              title={ch === "reddit" ? "Reddit posts from here can't include a video." : undefined}>
              <Film size={12} /> Make a video
            </button>
            <button type="button" onClick={() => setPicker(true)} disabled={items.length >= max} style={{ ...secBtn, height: 30, fontSize: 11.5 }}
              title={items.length >= max ? `${channelTitle(ch)} takes up to ${max} in one post.` : undefined}>
              <Plus size={12} /> Add from library
            </button>
          </>
        ) : null}
      </div>
      {items.length ? (
        <div style={{ display: "flex", gap: 8, overflowX: "auto", paddingBottom: 4 }} role="list" aria-label="Pictures and videos in this post">
          {items.map((m, i) => (
            <div key={(m.id || m.url) + ":" + i} role="listitem" style={{ width: 92, flexShrink: 0 }}>
              <MediaThumb item={m} height={92} order={items.length > 1 ? i + 1 : 0} />
              {canEdit ? (
                <div style={{ display: "flex", gap: 2, marginTop: 4, justifyContent: "center" }}>
                  <button type="button" aria-label={`Move file ${i + 1} earlier`} disabled={i === 0} onClick={() => move(i, -1)} style={iconMini}><ChevronLeft size={13} /></button>
                  <button type="button" aria-label={`Move file ${i + 1} later`} disabled={i === items.length - 1} onClick={() => move(i, 1)} style={iconMini}><ChevronRight size={13} /></button>
                  <button type="button" aria-label={`Remove file ${i + 1}`} onClick={() => save(items.filter((_, j) => j !== i))} style={{ ...iconMini, color: "#B42318" }}><X size={13} /></button>
                </div>
              ) : null}
            </div>
          ))}
        </div>
      ) : (
        <div style={{ fontSize: 12, color: C.slate, lineHeight: 1.45 }}>Add several pictures for a carousel, or a video. {channelTitle(ch)} takes up to {max}.</div>
      )}
      <MediaPicker open={picker} onClose={() => setPicker(false)} max={max} current={items} showToast={showToast}
        onPick={(picked) => save([...items, ...picked])} />
      <VideoMaker open={video} onClose={() => setVideo(false)} postId={post.id} showToast={showToast}
        defaultPrompt={`${post.headline || ""}. ${String(post.caption || "").slice(0, 280)}`.trim()}
        onDone={() => onRefresh && onRefresh()} />
    </div>
  );
}

const RESULT_FIELDS = [
  ["reach", "Reach"], ["impressions", "Views"], ["likes", "Likes"], ["comments", "Comments"],
  ["shares", "Shares"], ["saves", "Saves"], ["clicks", "Clicks"],
];

// What a published post achieved: the network's own numbers, plus leads and meetings it brought in.
function PostResults({ post }) {
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  useEffect(() => {
    let live = true;
    setState("loading");
    api.getPostResults(post.id)
      .then((d) => { if (live) { setData(d); setState("ok"); } })
      .catch(() => { if (live) setState("error"); });
    return () => { live = false; };
  }, [post.id]);
  const links = (data && data.links && data.links.length ? data.links : post.links || []).filter((l) => l.url);
  const totals = data && data.totals;
  const shown = totals ? RESULT_FIELDS.filter(([k]) => totals[k] != null) : [];
  const note = data && (data.channels || []).map((c) => c.error).find(Boolean);
  return (
    <div style={{ marginTop: 12, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, padding: "12px 14px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
        <div style={{ fontWeight: 700, fontSize: 13, color: C.ink, flex: 1 }}>Results</div>
        {links.map((l) => (
          <a key={l.platform + l.url} href={l.url} target="_blank" rel="noreferrer" className="ui-link" style={{ fontSize: 12, fontWeight: 700 }}>
            View on {channelTitle(l.platform)}
          </a>
        ))}
      </div>
      {state === "loading" ? <Loader compact label="Loading results" /> : null}
      {state === "error" ? <div style={{ fontSize: 12, color: C.slate }}>Results could not be loaded. Try again later.</div> : null}
      {state === "ok" && data.test ? (
        <div style={{ fontSize: 12, color: C.slate, lineHeight: 1.45 }}>
          Posted in test mode: it was not sent to any network, so it has no results.{data.linkClicks ? ` Tracked link clicks so far: ${data.linkClicks}.` : ""}
        </div>
      ) : null}
      {state === "ok" && !data.test ? (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "8px 18px" }}>
            {shown.map(([k, label]) => (
              <div key={k}>
                <div style={{ fontSize: 16, fontWeight: 700, color: C.ink, fontVariantNumeric: "tabular-nums" }}>{Number(totals[k]).toLocaleString()}</div>
                <div style={{ fontSize: 11, color: C.slate }}>{label}</div>
              </div>
            ))}
            {[["linkClicks", "Tracked link clicks"], ["leads", "Leads"], ["meetings", "Meetings booked"]].map(([k, label]) => (data[k] ? (
              <div key={k}>
                <div style={{ fontSize: 16, fontWeight: 700, color: C.teal, fontVariantNumeric: "tabular-nums" }}>{data[k]}</div>
                <div style={{ fontSize: 11, color: C.slate }}>{label}</div>
              </div>
            ) : null))}
          </div>
          {(data.trackedLinks || []).length ? (
            <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 2 }}>
              {data.trackedLinks.map((l) => (
                <div key={l.code} style={{ fontSize: 11.5, color: C.slate, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={l.url}>
                  {channelTitle(l.platform)}: {l.clicks} click{l.clicks === 1 ? "" : "s"} · {l.url}
                </div>
              ))}
            </div>
          ) : null}
          {!shown.length && !data.linkClicks ? (
            <div style={{ fontSize: 12, color: C.slate, lineHeight: 1.45 }}>
              {note || "No numbers yet. They are read from the network every few hours after the post goes live."}
            </div>
          ) : note ? (
            <div style={{ fontSize: 11.5, color: C.slate, marginTop: 8 }}>{note}</div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

// "1 credit" for a button, "" until the price is known.
const creditOnly = (rate) => (rate ? creditWord(rate.credits).toLowerCase() : "");

function ApprovalsBoard({
  waitingList,
  doneList,
  expandedId,
  setExpandedId,
  statusColor,
  statusLabel,
  imageBusy,
  imageNote,
  setImageNote,
  sendImageChat,
  regenImage,
  applyImageToBatch,
  copyBusy,
  copyNote,
  setCopyNote,
  sendCopyChat,
  fillPackages,
  approveOne,
  publishing,
  revertTouched,
  updateSchedule,
  editPostFields,
  restoreVersion,
  deletePost,
  initialDate,
  requestedScope,
  genProgress,
  retryGeneration,
  scheduleNames,
  showToast,
  onReconnect,
  trackDefault,
  onRefresh,
  connectedTo = null,
  accounts = null,
  asPage = false,
}) {
  const { social } = useBrand(); // the company's Social rules: networks and AI pictures (socialRulesUi.js)
  const imagePrice = creditOnly(useRate("ai_image", "scheduler")); // prices from the rate card, shown on the buttons that spend them
  const postPrice = creditOnly(useRate("ai_post", "scheduler"));
  const allPosts = useMemo(() => [...(waitingList || []), ...(doneList || [])], [waitingList, doneList]);
  const dateTabs = useMemo(() => {
    const map = {};
    allPosts.forEach((p) => {
      const d = p.date || "undated";
      if (!map[d]) map[d] = { date: d, waiting: 0, approved: 0, posted: 0, total: 0 };
      map[d].total += 1;
      if (needsAction(p.status)) map[d].waiting += 1;
      if (p.status === "approved" || p.status === "scheduled" || p.status === "publishing") map[d].approved += 1;
      if (p.status === "posted") map[d].posted += 1;
    });
    return Object.keys(map).sort().map((d) => map[d]);
  }, [allPosts]);

  const [dateTab, setDateTab] = useState("");
  const [scope, setScope] = useState("waiting"); // waiting | approved | posted | all
  const visibleDateTabs = useMemo(() => (scope === "all" ? dateTabs : dateTabs.filter((t) => t[scope] > 0)), [dateTabs, scope]);
  const [editMode, setEditMode] = useState(false);
  const [editTab, setEditTab] = useState("copy"); // copy | image | video
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [schedDraft, setSchedDraft] = useState({ date: "", time: "" });
  const [lightbox, setLightbox] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [versionsKey, setVersionsKey] = useState(0);
  const [promptDraft, setPromptDraft] = useState("");
  const handEditAt = useRef(0);
  const uploadRef = useRef(null);
  const [flash, setFlash] = useState({ caption: false, headline: false, image: false });
  const [previewPos, setPreviewPos] = useState({ x: 0, y: 0 });
  const [previewDragging, setPreviewDragging] = useState(false);
  const previewDragRef = useRef({ x: 0, y: 0, posX: 0, posY: 0 });
  const userPickedDate = useRef(false);
  const lastSyncedInitial = useRef("");
  const snapRef = useRef({});
  const org = useOrg();
  const [bodyRef, bodyWidth] = useElementWidth();
  // Wide window: list on the left, the open post beside it instead of on top of the list.
  // As a page the list takes the whole width and the open post is a pop-up over it.
  const wide = !asPage && bodyWidth >= 820;
  // A phone opens the post over the whole screen: inside the list area it got a strip too short
  // to read the post or reach its buttons.
  const fullScreen = usePhone() && !wide;

  useEffect(() => {
    if (requestedScope && requestedScope.scope) setScope(requestedScope.scope);
  }, [requestedScope]);

  useEffect(() => {
    if (!visibleDateTabs.length) {
      setDateTab("");
      return;
    }
    if (initialDate && initialDate !== lastSyncedInitial.current && visibleDateTabs.some((t) => t.date === initialDate)) {
      lastSyncedInitial.current = initialDate;
      userPickedDate.current = false;
      setDateTab(initialDate);
      return;
    }
    setDateTab((cur) => {
      if (cur && visibleDateTabs.some((t) => t.date === cur)) return cur;
      if (userPickedDate.current && cur && visibleDateTabs.some((t) => t.date === cur)) return cur;
      // Open on today; otherwise the next day with posts, else the most recent one.
      const now = new Date();
      const today = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0") + "-" + String(now.getDate()).padStart(2, "0");
      const dated = visibleDateTabs.filter((t) => t.date !== "undated");
      const pick = dated.find((t) => t.date === today)
        || dated.find((t) => t.date > today)
        || dated[dated.length - 1]
        || visibleDateTabs[0];
      return pick.date;
    });
  }, [visibleDateTabs, initialDate]);

  const activePosts = useMemo(() => {
    const day = allPosts.filter((p) => (p.date || "undated") === dateTab);
    if (scope === "waiting") return day.filter((p) => needsAction(p.status));
    if (scope === "approved") return day.filter((p) => p.status === "approved" || p.status === "scheduled" || p.status === "publishing");
    if (scope === "posted") return day.filter((p) => p.status === "posted");
    return day;
  }, [allPosts, dateTab, scope]);

  const channels = useMemo(() => {
    const byCh = {};
    activePosts.forEach((p) => {
      const ch = String(p.channel || "linkedin").toLowerCase();
      if (!byCh[ch]) byCh[ch] = [];
      byCh[ch].push(p);
    });
    const ordered = CHANNELS.map((c) => ({ ...c, posts: byCh[c.id] || [] })).filter((c) => c.posts.length);
    Object.keys(byCh).forEach((id) => {
      if (!CHANNELS.some((c) => c.id === id)) {
        ordered.push({ id, label: id, color: C.ink, soft: HUB_PAPER, mark: id.slice(0, 2), posts: byCh[id] });
      }
    });
    return ordered;
  }, [activePosts]);

  const expandedPost = expandedId ? allPosts.find((p) => p.id === expandedId) : null;
  const expandedDone = expandedPost && !needsAction(expandedPost.status);
  const canEdit = expandedPost && !isLocked(expandedPost.status);
  // While the AI queue is (re)writing the post its text is about to be replaced.
  const aiWriting = expandedPost && (expandedPost.genState === "queued" || expandedPost.genState === "writing");
  const canType = canEdit && !aiWriting;
  const expandedProg = expandedPost ? ((genProgress && genProgress[expandedPost.id]) || queueProgress(expandedPost)) : null;
  const firstMedia = expandedPost && expandedPost.media && expandedPost.media[0];
  const showVideo = !!firstMedia && firstMedia.kind === "video";
  const mediaCount = expandedPost && expandedPost.media ? expandedPost.media.length : 0;
  const chMeta = expandedPost
    ? (CHANNELS.find((c) => c.id === String(expandedPost.channel || "").toLowerCase()) || { label: expandedPost.channel, color: C.ink, soft: HUB_PAPER, mark: "?" })
    : null;

  useEffect(() => {
    setEditMode(false);
    setScheduleOpen(false);
    setLightbox(false);
    setHistoryOpen(false);
    setPromptDraft(expandedPost ? expandedPost.imagePrompt || "" : "");
    setEditTab("copy");
    setFlash({ caption: false, headline: false, image: false });
    setPreviewPos({ x: 0, y: 0 });
    if (expandedPost) {
      setSchedDraft({ date: expandedPost.date || "", time: expandedPost.time || "09:00" });
      snapRef.current = {
        id: expandedPost.id,
        caption: expandedPost.caption,
        headline: expandedPost.headline,
        imageUrl: expandedPost.imageUrl,
      };
    }
  }, [expandedId]);

  const expandedPrompt = expandedPost ? expandedPost.imagePrompt || "" : "";
  useEffect(() => {
    setPromptDraft(expandedPrompt);
  }, [expandedPrompt]);

  useEffect(() => {
    if (!previewDragging) return undefined;
    const onMove = (e) => {
      setPreviewPos({
        x: previewDragRef.current.posX + (e.clientX - previewDragRef.current.x),
        y: previewDragRef.current.posY + (e.clientY - previewDragRef.current.y),
      });
    };
    const onUp = () => setPreviewDragging(false);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [previewDragging]);

  const onPreviewHeaderDown = (e) => {
    if (e.target.closest("button") || e.target.closest("input") || e.target.closest("a")) return;
    setPreviewDragging(true);
    previewDragRef.current = {
      x: e.clientX,
      y: e.clientY,
      posX: previewPos.x,
      posY: previewPos.y,
    };
  };

  useEffect(() => {
    if (!expandedPost) return;
    const snap = snapRef.current;
    if (!snap || snap.id !== expandedPost.id) {
      snapRef.current = {
        id: expandedPost.id,
        caption: expandedPost.caption,
        headline: expandedPost.headline,
        imageUrl: expandedPost.imageUrl,
      };
      return;
    }
    const next = {
      caption: snap.caption !== expandedPost.caption,
      headline: snap.headline !== expandedPost.headline,
      image: snap.imageUrl !== expandedPost.imageUrl,
    };
    snapRef.current = {
      id: expandedPost.id,
      caption: expandedPost.caption,
      headline: expandedPost.headline,
      imageUrl: expandedPost.imageUrl,
    };
    if (!next.caption && !next.headline && !next.image) return undefined;
    // Only highlight changes the AI made; the user can see what they typed.
    if (Date.now() - handEditAt.current < 4000) return undefined;
    setFlash(next);
    const t = window.setTimeout(() => setFlash({ caption: false, headline: false, image: false }), 2800);
    return () => window.clearTimeout(t);
  }, [expandedPost && expandedPost.caption, expandedPost && expandedPost.headline, expandedPost && expandedPost.imageUrl, expandedPost && expandedPost.id]);

  // Schedule and Versions open at the end of a long post; bring them into view so the tap visibly does something.
  const schedPanelRef = useRef(null);
  const historyPanelRef = useRef(null);
  useEffect(() => {
    if (scheduleOpen && schedPanelRef.current) schedPanelRef.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [scheduleOpen]);
  useEffect(() => {
    if (historyOpen && historyPanelRef.current) historyPanelRef.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [historyOpen]);

  const closePreview = () => {
    setExpandedId("");
    setEditMode(false);
    setScheduleOpen(false);
  };
  useEscapeLayer(!!expandedPost, 2, closePreview);
  useEscapeLayer(lightbox, 3, () => setLightbox(false));

  const switchDate = (d) => {
    userPickedDate.current = true;
    setDateTab(d);
    setExpandedId("");
  };

  const openPost = (id) => {
    setExpandedId(id);
  };

  const saveSched = () => {
    if (!expandedPost || !updateSchedule) return;
    const date = String(schedDraft.date || "").trim();
    const time = String(schedDraft.time || "09:00").trim() || "09:00";
    if (!date || date === "undated") return;
    updateSchedule(expandedPost.id, { date, time, postNow: isPastSlot(date, time) });
    setScheduleOpen(false);
  };

  const schedIsPast = isPastSlot(schedDraft.date, schedDraft.time);

  const saveField = async (changes) => {
    if (!expandedPost || !editPostFields) return false;
    handEditAt.current = Date.now();
    const ok = await editPostFields(expandedPost.id, changes);
    if (ok) setVersionsKey((k) => k + 1);
    return ok;
  };

  const onRestore = async (id, versionId) => {
    handEditAt.current = 0;
    const ok = await restoreVersion(id, versionId);
    if (ok) setVersionsKey((k) => k + 1);
    return ok;
  };

  const onUploadPicked = (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    if (!/^image\/(png|jpe?g|webp)$/i.test(file.type)) {
      showToast("Use a PNG, JPG or WebP picture.");
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      showToast("That picture is over 8 MB. Pick a smaller one.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => saveField({ imageUrl: String(reader.result || "") });
    reader.readAsDataURL(file);
  };

  const flashStyle = (on) => (on ? {
    boxShadow: "0 0 0 2px " + C.teal,
    background: "rgba(15, 118, 110, 0.08)",
    transition: "box-shadow 0.25s ease, background 0.25s ease",
    borderRadius: 10,
  } : { transition: "box-shadow 0.4s ease, background 0.4s ease" });

  return (
    <div style={{
      background: C.surface,
      border: `1px solid ${C.border}`,
      borderRadius: 16,
      display: "flex",
      flexDirection: "column",
      height: "100%",
      minHeight: 0,
      overflow: "hidden",
      boxShadow: "0 2px 10px rgba(18,20,28,0.04)",
    }}>
      <div style={{ padding: "14px 16px 0", flexShrink: 0 }}>
        <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 16, color: C.ink }}>
          Posts by publish date
        </div>
        <div style={{ fontSize: 12.5, color: C.slate, marginTop: 4, marginBottom: 12, lineHeight: 1.4 }}>
          Each tab is a publish day. Open a post to review and approve.
        </div>

        <div
          style={{
            display: "flex",
            gap: 0,
            borderBottom: `1px solid ${C.border}`,
            overflowX: "auto",
            overflowY: "hidden",
            scrollbarWidth: "none",
            msOverflowStyle: "none",
          }}
          className="aiv-hide-scrollbar"
        >
          {visibleDateTabs.length === 0 ? (
            <div style={{ padding: "10px 4px", fontSize: 13, color: C.slate }}>{dateTabs.length === 0 ? "No dates yet" : `Nothing in “${scope}”`}</div>
          ) : visibleDateTabs.map((t) => {
            const active = dateTab === t.date;
            return (
              <button
                key={t.date}
                type="button"
                onClick={() => switchDate(t.date)}
                style={{
                  border: "none",
                  padding: "10px 14px",
                  cursor: "pointer",
                  fontFamily: FONT_BODY,
                  fontSize: 13,
                  fontWeight: active ? 700 : 600,
                  color: active ? C.ink : C.slate,
                  borderRadius: 8,
                  margin: "6px 0",
                  background: active ? "var(--ui-hover)" : "transparent",
                  whiteSpace: "nowrap",
                  flexShrink: 0,
                }}
              >
                {t.date === "undated" ? "No date" : dayLabel(t.date)}
                {t.waiting ? (
                  <span style={{ marginLeft: 6, fontSize: 10, fontWeight: 700, color: C.onAccent, background: C.amber, borderRadius: 99, padding: "1px 6px" }}>
                    {t.waiting}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "10px 0 12px", flexWrap: "wrap" }}>
          <div style={{ fontSize: 12, color: C.slate, flex: 1, minWidth: 160 }}>
            {dateTab ? (dateTab === "undated" ? "No date" : dayLabel(dateTab)) : "—"}
            {" · "}click a post to preview, edit and approve it.
          </div>
          {[
            { id: "waiting", label: "Waiting" },
            { id: "approved", label: "Approved" },
            { id: "posted", label: "Posted" },
            { id: "all", label: "All" },
          ].map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => { setScope(s.id); setExpandedId(""); }}
              style={{
                height: 28,
                padding: "0 10px",
                borderRadius: 8,
                border: `1px solid ${scope === s.id ? C.ink : C.border}`,
                background: scope === s.id ? C.ink : C.surface,
                color: scope === s.id ? C.onAccent : C.ink,
                fontSize: 11,
                fontWeight: 700,
                cursor: "pointer",
              }}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>

      <div ref={bodyRef} style={{ flex: 1, minHeight: 0, position: "relative", padding: "0 16px 16px", display: wide ? "flex" : "block", gap: 16 }}>
        <div style={wide ? { flex: "0 0 28%", maxWidth: 420, minWidth: 280, minHeight: 0, height: "100%" } : { height: "100%" }}>
        {!dateTabs.length ? (
          <div style={{ padding: 28, color: C.slate, fontSize: 13, border: `1px dashed ${C.border}`, borderRadius: 12, textAlign: "center" }}>
            No posts yet. Generate a draft first.
          </div>
        ) : !visibleDateTabs.length ? (
          <div style={{ padding: 28, color: C.slate, fontSize: 13, border: `1px dashed ${C.border}`, borderRadius: 12, textAlign: "center" }}>
            Nothing in “{scope}” right now.
          </div>
        ) : !channels.length ? (
          <div style={{ padding: 28, color: C.slate, fontSize: 13, border: `1px dashed ${C.border}`, borderRadius: 12, textAlign: "center" }}>
            Nothing in “{scope}” for this date.
          </div>
        ) : (
          <div style={{ height: "100%", overflowY: expandedPost && !wide ? "hidden" : "auto", paddingRight: 4 }}>
            {channels.map((ch) => {
              const totalAmt = ch.posts.length;
              return (
                <div key={ch.id} style={{ marginBottom: 14 }}>
                  <div style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    padding: "8px 4px",
                    borderBottom: `1px solid ${C.border}`,
                    marginBottom: 8,
                  }}>
                    <div style={{ width: 24, height: 24, borderRadius: 6, background: ch.soft, color: ch.color, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 10, fontWeight: 800 }}>
                      {ch.mark}
                    </div>
                    <div style={{ fontWeight: 700, fontSize: 13, color: C.ink, flex: 1 }}>{ch.label}</div>
                    <div style={{ fontSize: 12, fontWeight: 700, color: C.slate }}>{totalAmt}</div>
                  </div>
                  {ch.posts.map((p) => {
                    const open = expandedId === p.id;
                    const dimmed = !wide && !!expandedId && !open;
                    const prog = (genProgress && genProgress[p.id]) || queueProgress(p);
                    const busy = !!(prog || p.enriching || imageBusy === p.id || copyBusy === p.id);
                    return (
                      <div
                        key={p.id}
                        id={"appr_" + p.id}
                        className="sw-post-row"
                        data-open={wide && open ? "true" : undefined}
                        onClick={() => { if (!dimmed) openPost(p.id); }}
                        style={{
                          cursor: dimmed ? "default" : "pointer",
                          width: "calc(100% - 8px)",
                          border: `1px solid ${busy || (wide && open) ? C.teal : C.border}`,
                          borderRadius: 10,
                          background: wide && open ? C.tealSoft : C.surface,
                          padding: "8px 10px",
                          display: "flex",
                          flexDirection: "column",
                          gap: 0,
                          marginBottom: 6,
                          marginLeft: 8,
                          opacity: dimmed ? 0.35 : 1,
                          transition: "opacity 0.15s ease",
                          boxSizing: "border-box",
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                          <button
                            type="button"
                            className="sw-post-main"
                            onClick={(e) => { e.stopPropagation(); openPost(p.id); }}
                            disabled={dimmed}
                            style={{
                              flex: 1,
                              minWidth: 0,
                              textAlign: "left",
                              border: "none",
                              boxShadow: "none",
                              background: "transparent",
                              cursor: dimmed ? "default" : "pointer",
                              display: "flex",
                              alignItems: "center",
                              gap: 10,
                              fontFamily: FONT_BODY,
                              padding: 0,
                            }}
                          >
                            <div style={{ width: 44, height: 44, borderRadius: 8, overflow: "hidden", background: ch.soft, flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
                              {p.imageUrl ? (
                                <img src={p.imageUrl} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                              ) : p.media && p.media[0] && p.media[0].kind === "video" ? (
                                <Film size={16} color={C.slate} aria-label="Video" />
                              ) : (
                                <span style={{ fontSize: 10, color: C.slate, fontWeight: 700 }}>
                                  {prog ? (Math.round(prog.pct) + "%") : (p.enriching ? "…" : "—")}
                                </span>
                              )}
                            </div>
                            <div style={{ flex: 1, minWidth: 0 }}>
                              <div style={{ fontWeight: 700, fontSize: 13, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                                {p.headline || "Draft post"}
                              </div>
                              <div style={{ fontSize: 11, color: p.status === "failed" ? C.red : C.slate, marginTop: 2 }}>
                                {formatOrgTime(p.time || "09:00", org.timeFormat)} · {statusLabel(p.status)}{p.test ? " (test)" : ""}
                                {p.syncError ? " · not saved to server" : ""}
                              </div>
                            </div>
                          </button>
                          {deletePost && !isLocked(p.status) ? (
                            <button
                              type="button"
                              disabled={dimmed}
                              onClick={(e) => {
                                e.stopPropagation();
                                if (window.confirm("Delete this post? It will leave the schedule.")) {
                                  deletePost(p.id);
                                }
                              }}
                              title="Delete post"
                              className="sw-post-del"
                              style={{ height: 30, width: 30, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0, color: "#B42318", border: "none", background: "transparent", borderRadius: 8, cursor: "pointer" }}
                            >
                              <Trash2 size={13} />
                            </button>
                          ) : null}
                        </div>
                        <div onClick={(e) => e.stopPropagation()}>
                          {prog ? <GenProgressBar pct={prog.pct} label={prog.label} compact /> : null}
                          <GenFailed post={p} onRetry={retryGeneration} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              );
            })}
          </div>
        )}
        </div>

        {wide && !expandedPost ? (
          <div style={{ flex: 1, minWidth: 0, border: `1px dashed ${C.border}`, borderRadius: 16, display: "flex", alignItems: "center", justifyContent: "center", color: C.slate, fontSize: 13, textAlign: "center", padding: 24 }}>
            Select a post on the left to preview, edit and approve it.
          </div>
        ) : null}

        {expandedPost ? (
          <OnTop when={fullScreen || asPage}>
          <div
            role="presentation"
            onClick={wide ? undefined : closePreview}
            style={wide ? { flex: 1, minWidth: 0, minHeight: 0, display: "flex" } : fullScreen ? {
              position: "fixed",
              inset: 0,
              zIndex: 400,
              background: C.surface,
              fontFamily: FONT_BODY,
              display: "flex",
              paddingTop: "env(safe-area-inset-top)",
              paddingBottom: "env(safe-area-inset-bottom)",
            } : asPage ? {
              position: "fixed",
              inset: "0 var(--as-w, 0px) 0 0",
              background: "rgba(18,20,28,0.4)",
              fontFamily: FONT_BODY,
              zIndex: 60,
              display: "flex",
              alignItems: "stretch",
              justifyContent: "center",
              padding: 16,
              cursor: "pointer",
            } : {
              position: "absolute",
              inset: 0,
              background: "rgba(248,247,244,0.78)",
              backdropFilter: "blur(2px)",
              zIndex: 8,
              display: "flex",
              alignItems: "stretch",
              justifyContent: "center",
              padding: "0 8px 8px",
              cursor: "pointer",
            }}
          >
            <div
              role="dialog"
              aria-label="Post preview"
              onClick={(e) => e.stopPropagation()}
              style={{
              width: "100%",
              maxWidth: wide ? "none" : asPage ? (editMode ? 1320 : 680) : (editMode ? 860 : 560),
              background: C.surface,
              border: `1px solid ${C.border}`,
              borderRadius: 16,
              boxShadow: wide ? "0 2px 10px rgba(18,20,28,0.06)" : "0 20px 48px rgba(18,20,28,0.22)",
              overflow: "hidden",
              display: "flex",
              flexDirection: "column",
              transition: previewDragging ? "none" : "max-width 0.2s ease",
              transform: wide ? "none" : `translate(${previewPos.x}px, ${previewPos.y}px)`,
              cursor: "default",
              ...(fullScreen ? { maxWidth: "none", border: "none", borderRadius: 0, boxShadow: "none", transform: "none" } : {}),
            }}>
              <div
                onMouseDown={wide || fullScreen ? undefined : onPreviewHeaderDown}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 10,
                  padding: "12px 14px",
                  borderBottom: `1px solid ${C.border}`,
                  alignItems: "center",
                  flexShrink: 0,
                  background: C.surface,
                  cursor: wide || fullScreen ? "default" : (previewDragging ? "grabbing" : "grab"),
                  userSelect: "none",
                }}
                title={wide || fullScreen ? undefined : "Drag to move"}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 12, color: C.slate, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <span style={{ width: 18, height: 18, borderRadius: 5, background: chMeta.soft, color: chMeta.color, display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 9, fontWeight: 800 }}>{chMeta.mark}</span>
                    {chMeta.label}
                    <span>·</span>
                    {dayLabel(expandedPost.date)} · {expandedPost.time || "09:00"}
                  </div>
                  <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 15, color: C.ink, marginTop: 2 }}>
                    Preview
                  </div>
                </div>
                <div style={{ display: "flex", gap: 6, alignItems: "center", flexShrink: 0 }}>
                  {expandedPost.editedByUser ? (
                    <span title="Changed by hand. Chat requests that change many posts leave it alone." style={{ fontSize: 10.5, fontWeight: 700, color: C.ink, background: HUB_PAPER, border: `1px solid ${C.border}`, borderRadius: 99, padding: "2px 8px" }}>
                      Edited by you
                    </span>
                  ) : null}
                  <span style={{ fontSize: 11, fontWeight: 700, color: statusColor(expandedPost.status) }}>{statusLabel(expandedPost.status)}</span>
                  <button type="button" onClick={closePreview} style={{ border: "none", background: "transparent", cursor: "pointer", padding: 4 }} title="Close">
                    <X size={16} color={C.slate} />
                  </button>
                </div>
              </div>

              <div style={{ flex: 1, minHeight: 0, display: "flex", overflow: "hidden" }}>
                {/* Live post preview only */}
                <div style={{ flex: 1, minWidth: 0, overflowY: "auto", padding: 14, background: HUB_PAPER, display: fullScreen && editMode && canEdit ? "none" : undefined }}>
                  {expandedPost.genState === "failed" ? (
                    <div style={{ marginBottom: 12, padding: "10px 12px", borderRadius: 10, background: C.redSoft || "#FDECEC", border: `1px solid ${C.red}` }}>
                      <GenFailed post={expandedPost} onRetry={retryGeneration} />
                    </div>
                  ) : null}
                  {expandedPost.retryAtMs && (expandedPost.status === "approved" || expandedPost.status === "scheduled") ? (
                    <div style={{ marginBottom: 12, padding: "10px 12px", borderRadius: 10, background: C.amberSoft || C.amberSoft, border: `1px solid ${C.amber}`, fontSize: 12.5, color: C.ink, lineHeight: 1.45 }}>
                      <strong>Publishing failed, trying again at {formatOrgTime(orgDateTime(expandedPost.retryAtMs, orgTz).time, orgTimeFormat)}.</strong> {expandedPost.lastError || ""}
                    </div>
                  ) : null}
                  {expandedPost.scheduleId ? (
                    <div style={{ marginBottom: 12, fontSize: 12, color: C.slate, display: "flex", alignItems: "center", gap: 6 }}>
                      <CalendarClock size={13} />
                      {expandedPost.detached
                        ? "Changed by hand, so its schedule" + (scheduleNames && scheduleNames[expandedPost.scheduleId] ? " “" + scheduleNames[expandedPost.scheduleId] + "”" : "") + " no longer replaces it."
                        : "From the schedule" + (scheduleNames && scheduleNames[expandedPost.scheduleId] ? " “" + scheduleNames[expandedPost.scheduleId] + "”" : "") + ". Editing it here keeps your changes."}
                    </div>
                  ) : null}
                  {expandedPost.status === "rejected" ? (
                    <div style={{ marginBottom: 12, padding: "10px 12px", borderRadius: 10, background: C.redSoft || "#FDECEC", border: `1px solid ${C.red}`, fontSize: 12.5, color: C.ink, lineHeight: 1.45 }}>
                      <strong>Rejected by the approver.</strong> {expandedPost.reviewNote || ""}
                      <div style={{ color: C.slate, marginTop: 4 }}>Change the post and it goes back for approval, or approve it yourself.</div>
                    </div>
                  ) : null}
                  {expandedPost.status === "missed" ? (
                    <div style={{ marginBottom: 12, padding: "10px 12px", borderRadius: 10, background: C.amberSoft || C.amberSoft, border: `1px solid ${C.amber}`, fontSize: 12.5, color: C.ink, lineHeight: 1.45 }}>
                      <strong>Not posted: nobody approved it before {expandedPost.time || "its time"}.</strong>
                      <div style={{ color: C.slate, marginTop: 4 }}>Pick a new time under Schedule (it goes back for approval), or approve and post it now.</div>
                    </div>
                  ) : null}
                  {expandedPost.status === "failed" ? (
                    <div style={{ marginBottom: 12, padding: "10px 12px", borderRadius: 10, background: C.redSoft || "#FDECEC", border: `1px solid ${C.red}`, fontSize: 12.5, color: C.ink, lineHeight: 1.45 }}>
                      <strong>Publishing failed.</strong> {expandedPost.lastError || "The network rejected the post."}
                      <div style={{ color: C.slate, marginTop: 4 }}>
                        {expandedPost.failKind === "login"
                          ? "The account needs reconnecting. Reconnect it, then press Retry now."
                          : expandedPost.failKind === "temporary"
                            ? "The network was busy or unreachable and the automatic retries ran out. Retry now usually works."
                            : "Change what the network refused, then press Retry now."}
                      </div>
                      {expandedPost.failKind === "login" && onReconnect ? (
                        <button type="button" onClick={onReconnect} style={{ ...secBtn, height: 30, fontSize: 12, marginTop: 8 }}>
                          <Plug size={13} /> Reconnect account
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                  <div style={{
                    background: C.surface,
                    borderRadius: 14,
                    border: `1px solid ${C.border}`,
                    overflow: "hidden",
                    boxShadow: "0 1px 3px rgba(18,20,28,0.04)",
                  }}>
                    <div style={{ padding: "12px 14px 8px", display: "flex", gap: 10, alignItems: "center" }}>
                      <div style={{ width: 36, height: 36, borderRadius: 99, background: chMeta.soft, color: chMeta.color, display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 800, fontSize: 12 }}>{chMeta.mark}</div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        {canEdit ? (
                          <select
                            aria-label="Channel"
                            value={String(expandedPost.channel || "linkedin").toLowerCase()}
                            onChange={(e) => saveField({ channel: e.target.value })}
                            style={{ fontWeight: 700, fontSize: 13, color: C.ink, border: "none", background: "transparent", padding: 0, fontFamily: FONT_BODY, cursor: "pointer" }}
                          >
                            {networkOptions(CHANNELS, social, connectedTo, [String(expandedPost.channel || "linkedin").toLowerCase()]).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                          </select>
                        ) : (
                          <div style={{ fontWeight: 700, fontSize: 13, color: C.ink }}>{chMeta.label}</div>
                        )}
                        <div style={{ fontSize: 11, color: C.slate }}>{dayLabel(expandedPost.date)} · {expandedPost.time || "09:00"}</div>
                        <AccountPick post={expandedPost} accounts={accounts} canEdit={canEdit && canType} onSave={saveField} />
                      </div>
                    </div>

                    <div style={{ padding: "0 14px 10px", ...flashStyle(flash.headline) }}>
                      {canEdit ? (
                        <EditableText
                          label="Headline"
                          value={expandedPost.headline || ""}
                          disabled={!canType}
                          placeholder="Headline"
                          onSave={(v) => saveField({ headline: v })}
                          textStyle={{ fontWeight: 700, fontSize: 15, color: C.ink, lineHeight: 1.35 }}
                        />
                      ) : (
                        <div style={{ fontWeight: 700, fontSize: 15, color: C.ink, lineHeight: 1.35 }}>
                          {expandedPost.headline || "Untitled"}
                        </div>
                      )}
                    </div>

                    <input ref={uploadRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={onUploadPicked} style={{ display: "none" }} />
                    <div style={{ position: "relative", background: "#0f1115", ...flashStyle(flash.image) }}>
                      {showVideo ? (
                        <video src={firstMedia.url} controls playsInline preload="metadata"
                          style={{ width: "100%", maxHeight: editMode ? 320 : 420, display: "block", background: "#0f1115" }} />
                      ) : expandedPost.imageUrl ? (
                        <>
                          {mediaCount > 1 ? (
                            <span style={{ position: "absolute", left: 10, top: 10, background: "rgba(0,0,0,0.72)", color: C.onAccent, fontSize: 11, fontWeight: 700, borderRadius: 8, padding: "3px 8px", zIndex: 1 }}>
                              1 of {mediaCount}
                            </span>
                          ) : null}
                          <img
                            src={expandedPost.imageUrl}
                            alt=""
                            style={{
                              width: "100%",
                              height: "auto",
                              maxHeight: editMode ? 320 : 420,
                              objectFit: "contain",
                              objectPosition: "center",
                              display: "block",
                              margin: "0 auto",
                              background: "#0f1115",
                              opacity: expandedProg && expandedProg.kind === "image" ? 0.55 : 1,
                            }}
                          />
                          <button
                            type="button"
                            onClick={() => setLightbox(true)}
                            title="Enlarge image"
                            style={{
                              position: "absolute",
                              right: 10,
                              bottom: 10,
                              height: 32,
                              padding: "0 10px",
                              borderRadius: 8,
                              border: "none",
                              background: "rgba(0,0,0,0.72)",
                              color: C.onAccent,
                              cursor: "pointer",
                              fontSize: 11,
                              fontWeight: 700,
                              display: "flex",
                              alignItems: "center",
                              gap: 5,
                            }}
                          >
                            <Maximize2 size={12} /> Enlarge
                          </button>
                          {canEdit ? (
                            <button
                              type="button"
                              onClick={() => uploadRef.current && uploadRef.current.click()}
                              title="Use your own picture"
                              style={{ position: "absolute", left: 10, bottom: 10, height: 32, padding: "0 10px", borderRadius: 8, border: "none", background: "rgba(0,0,0,0.72)", color: C.onAccent, cursor: "pointer", fontSize: 11, fontWeight: 700, display: "flex", alignItems: "center", gap: 5 }}
                            >
                              <ImageIcon size={12} /> Replace
                            </button>
                          ) : null}
                        </>
                      ) : (
                        <div style={{ height: 180, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: C.slateLight, fontSize: 13, padding: 16, gap: 10 }}>
                          {expandedProg || expandedPost.enriching || imageBusy === expandedPost.id ? (
                            <div style={{ width: "100%", maxWidth: 280 }}>
                              <div style={{ fontSize: 28, fontWeight: 800, color: C.onAccent, textAlign: "center", marginBottom: 8, fontVariantNumeric: "tabular-nums" }}>
                                {expandedProg ? Math.round(expandedProg.pct) : 8}%
                              </div>
                              <GenProgressBar
                                pct={expandedProg ? expandedProg.pct : 8}
                                label={expandedProg ? expandedProg.label : "Generating…"}
                              />
                            </div>
                          ) : (
                            <>
                              <span>No image yet</span>
                              {canEdit ? (
                                <button type="button" onClick={() => uploadRef.current && uploadRef.current.click()} style={{ ...secBtn, height: 30, fontSize: 11 }}>
                                  <ImageIcon size={12} /> Upload a picture
                                </button>
                              ) : null}
                            </>
                          )}
                        </div>
                      )}
                      {expandedProg && expandedPost.imageUrl ? (
                        <div style={{
                          position: "absolute",
                          left: 12,
                          right: 12,
                          bottom: 48,
                          padding: 10,
                          borderRadius: 10,
                          background: "rgba(8,10,14,0.82)",
                        }}>
                          <GenProgressBar pct={expandedProg.pct} label={expandedProg.label} />
                        </div>
                      ) : null}
                    </div>

                    <div style={{ padding: "12px 14px 16px", ...flashStyle(flash.caption) }}>
                      {expandedProg && !expandedPost.caption ? (
                        <div style={{ marginBottom: 10 }}>
                          <GenProgressBar pct={expandedProg.pct} label={expandedProg.label} />
                        </div>
                      ) : null}
                      {canEdit && (expandedPost.caption || !expandedProg) ? (
                        <EditableText
                          multiline
                          label="Caption"
                          value={expandedPost.caption || ""}
                          disabled={!canType}
                          placeholder="Write the caption…"
                          onSave={(v) => saveField({ caption: v })}
                          textStyle={{ fontSize: 13.5, color: C.textInk, lineHeight: 1.55 }}
                        />
                      ) : (
                        <div style={{ fontSize: 13.5, color: C.textInk, whiteSpace: "pre-wrap", lineHeight: 1.55 }}>
                          {expandedPost.caption || (expandedProg ? "" : "—")}
                        </div>
                      )}
                      {canEdit ? (
                        <div style={{ fontSize: 11, color: C.slateLight || C.slate, marginTop: 8 }}>
                          {aiWriting ? "The AI is writing this post. You can edit it when it finishes." : "Click the headline or caption to change it. Changes save by themselves."}
                        </div>
                      ) : null}
                      {canEdit ? <ChannelFit post={expandedPost} /> : null}
                    </div>
                  </div>

                  <MediaStrip post={expandedPost} canEdit={canType} onSave={saveField} showToast={showToast} onRefresh={onRefresh} />
                  <BrandOnPost post={expandedPost} canEdit={canType} onSave={saveField} showToast={showToast} />
                  <PostExtras post={expandedPost} canEdit={canType} onSave={saveField} trackDefault={trackDefault} />
                  {expandedPost.status === "posted" ? <PostResults post={expandedPost} /> : null}

                  {historyOpen ? (
                    <div ref={historyPanelRef}>
                    <VersionHistory
                      post={expandedPost}
                      reloadKey={versionsKey}
                      onRestore={onRestore}
                      onClose={() => setHistoryOpen(false)}
                    />
                    </div>
                  ) : null}

                  {scheduleOpen ? (
                    <div ref={schedPanelRef} style={{ marginTop: 12, padding: 12, borderRadius: 12, border: `1px solid ${schedIsPast ? C.amber : C.border}`, background: schedIsPast ? (C.amberSoft || "#FCEFDA") : C.surface }}>
                      <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 8, display: "flex", alignItems: "center", gap: 6 }}>
                        <Clock size={14} color={schedIsPast ? C.amber : C.teal} /> Change schedule
                      </div>
                      {schedIsPast ? (
                        <div style={{ fontSize: 12.5, color: C.ink, lineHeight: 1.4, marginBottom: 10, fontWeight: 600 }}>
                          That time already passed. Saving posts this live right away — not later.
                        </div>
                      ) : null}
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
                        <div style={{ flex: 1, minWidth: 140 }}>
                          <label style={labelStyle}>Publish date</label>
                          <input
                            type="date"
                            value={schedDraft.date || ""}
                            onChange={(e) => setSchedDraft((s) => ({ ...s, date: e.target.value }))}
                            style={{ width: "100%", height: 36, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 10px", fontFamily: FONT_BODY, fontSize: 13, boxSizing: "border-box", background: C.surface }}
                          />
                        </div>
                        <div style={{ flex: "1 1 110px", minWidth: 0 }}>
                          <label style={labelStyle}>Time</label>
                          <input
                            type="time"
                            value={schedDraft.time || "09:00"}
                            onChange={(e) => setSchedDraft((s) => ({ ...s, time: e.target.value }))}
                            style={{ width: "100%", height: 36, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 10px", fontFamily: FONT_BODY, fontSize: 13, boxSizing: "border-box", background: C.surface }}
                          />
                        </div>
                        <button type="button" onClick={saveSched} style={{ ...priBtn, height: 36, ...(schedIsPast ? { background: C.amber } : {}) }}>
                          {schedIsPast ? "Save & post now" : "Save"}
                        </button>
                        <button type="button" onClick={() => setScheduleOpen(false)} style={{ ...secBtn, height: 36 }}>Cancel</button>
                      </div>
                    </div>
                  ) : null}
                </div>

                {/* Edit chat — only when Edit pressed */}
                {editMode && canEdit ? (
                  <div style={{
                    width: fullScreen ? "100%" : "clamp(420px, 42%, 620px)",
                    flexShrink: 0,
                    overflowY: "auto",
                    borderLeft: fullScreen ? "none" : `1px solid ${C.border}`,
                    background: C.surface,
                    display: "flex",
                    flexDirection: "column",
                    padding: 12,
                    gap: 10,
                    minHeight: 0,
                  }}>
                    <div style={{ display: "flex", gap: 4, background: HUB_PAPER, borderRadius: 10, padding: 3 }}>
                      {[
                        { id: "copy", label: "Caption" },
                        { id: "image", label: "Image" },
                        { id: "video", label: "Video" },
                      ].map((t) => (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => setEditTab(t.id)}
                          style={{
                            flex: 1,
                            height: 38,
                            border: "none",
                            borderRadius: 8,
                            cursor: "pointer",
                            fontWeight: 700,
                            fontSize: 13,
                            background: editTab === t.id ? C.surface : "transparent",
                            color: editTab === t.id ? C.ink : C.slate,
                            boxShadow: editTab === t.id ? "0 1px 3px rgba(18,20,28,0.08)" : "none",
                          }}
                        >
                          {t.label}
                        </button>
                      ))}
                    </div>

                    {editTab === "copy" ? (
                      <div style={{ marginTop: "auto", display: "flex", flexDirection: "column", gap: 8 }}>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }} role="group" aria-label="Quick changes">
                          {quickChanges(expandedPost).map((q) => (
                            <button
                              key={q.label}
                              type="button"
                              disabled={copyBusy === expandedPost.id || expandedPost.enriching}
                              onClick={() => sendCopyChat(expandedPost, q.ask)}
                              style={{ ...chipBtn, height: 34, fontSize: 12.5, padding: "0 12px" }}
                            >
                              {q.label}
                            </button>
                          ))}
                        </div>
                        <MiniChat
                          messages={expandedPost.copyChat}
                          busyLabel={
                            (copyBusy === expandedPost.id || expandedPost.enriching)
                              ? ((expandedProg ? Math.round(expandedProg.pct) + "% · " : "") + (expandedProg ? expandedProg.label : "Updating…"))
                              : ""
                          }
                          value={copyNote[expandedPost.id] || ""}
                          onChange={(v) => setCopyNote((m) => ({ ...m, [expandedPost.id]: v }))}
                          onSubmit={() => sendCopyChat(expandedPost)}
                          disabled={copyBusy === expandedPost.id || expandedPost.enriching}
                          placeholder="What should change in the caption?"
                        />
                        <button type="button" onClick={() => fillPackages([expandedPost], { skipImage: true })} disabled={expandedPost.enriching} style={{ ...secBtn, width: "100%", justifyContent: "center", height: 42, fontSize: 14 }}>
                          <Sparkles size={15} /> Fresh rewrite{postPrice ? ` · ${postPrice}` : ""}
                        </button>
                      </div>
                    ) : editTab === "video" ? (
                      <VideoPanel post={expandedPost} canEdit={canEdit} Chat={MiniChat} showToast={showToast} onRefresh={onRefresh} />
                    ) : (
                      <div style={{ marginTop: "auto", display: "flex", flexDirection: "column", gap: 8 }}>
                        <MiniChat
                          messages={expandedPost.imageChat}
                          busyLabel={
                            imageBusy === expandedPost.id
                              ? ((expandedProg ? Math.round(expandedProg.pct) + "% · " : "") + (expandedProg ? expandedProg.label : "Redrawing…"))
                              : ""
                          }
                          value={imageNote[expandedPost.id] || ""}
                          onChange={(v) => setImageNote((m) => ({ ...m, [expandedPost.id]: v }))}
                          onSubmit={() => sendImageChat(expandedPost)}
                          disabled={imageBusy === expandedPost.id}
                          placeholder="Describe the image change…"
                        />
                        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                          <label style={labelStyle} htmlFor={"ip_" + expandedPost.id}>Image prompt</label>
                          <textarea
                            id={"ip_" + expandedPost.id}
                            value={promptDraft}
                            onChange={(e) => setPromptDraft(e.target.value)}
                            rows={4}
                            style={{ width: "100%", boxSizing: "border-box", borderRadius: 8, border: `1px solid ${C.border}`, padding: 8, fontFamily: FONT_BODY, fontSize: 12, resize: "vertical" }}
                          />
                          <div style={{ fontSize: 11, color: C.slate, lineHeight: 1.4, background: HUB_PAPER, borderRadius: 8, padding: "6px 8px" }}>
                            Say the look, shape or quality in the prompt, for example "cinematic", "square" or "high quality". Otherwise your picture settings apply.
                          </div>
                          {aiImagesOff(social) ? <div style={{ fontSize: 11.5, color: C.slate, lineHeight: 1.4 }}>{RULE_NOTES.images}</div> : null}
                          <button
                            type="button"
                            hidden={aiImagesOff(social)}
                            disabled={imageBusy === expandedPost.id || !promptDraft.trim()}
                            onClick={async () => {
                              if (promptDraft !== (expandedPost.imagePrompt || "") && !(await saveField({ imagePrompt: promptDraft }))) return;
                              regenImage({ ...expandedPost, imagePrompt: promptDraft });
                            }}
                            style={{ ...secBtn, width: "100%", justifyContent: "center" }}
                          >
                            <Sparkles size={14} /> Draw from this prompt{imagePrice ? ` · ${imagePrice}` : ""}
                          </button>
                          <button type="button" onClick={() => uploadRef.current && uploadRef.current.click()} style={{ ...secBtn, width: "100%", justifyContent: "center" }}>
                            <ImageIcon size={14} /> Upload my own picture
                          </button>
                          <button type="button" hidden={aiImagesOff(social)} onClick={() => regenImage(expandedPost)} disabled={imageBusy === expandedPost.id} style={{ ...secBtn, width: "100%", justifyContent: "center" }}>
                            <ImageIcon size={14} /> {imageBusy === expandedPost.id
                              ? (expandedProg ? ("Generating… " + Math.round(expandedProg.pct) + "%") : "Generating…")
                              : `${expandedPost.imageUrl ? "Regenerate" : "Generate image"}${imagePrice ? ` · ${imagePrice}` : ""}`}
                          </button>
                          {expandedPost.imageUrl && expandedPost.batchId && !expandedPost.uniqueForChannel ? (
                            <button type="button" onClick={() => applyImageToBatch(expandedPost)} style={{ ...secBtn, width: "100%", justifyContent: "center", fontSize: 11 }}>
                              Use on all channels
                            </button>
                          ) : null}
                        </div>
                      </div>
                    )}
                  </div>
                ) : null}
              </div>

              <div style={{
                padding: "10px 14px",
                borderTop: `1px solid ${C.border}`,
                display: "flex",
                gap: 8,
                flexWrap: "wrap",
                alignItems: "center",
                background: C.surface,
                flexShrink: 0,
              }}>
                {canEdit ? (
                  <button
                    type="button"
                    onClick={() => setEditMode((v) => !v)}
                    style={{
                      ...secBtn,
                      background: editMode ? C.ink : C.surface,
                      color: editMode ? C.onAccent : C.ink,
                      borderColor: editMode ? C.ink : C.border,
                    }}
                  >
                    <Sparkles size={13} /> {editMode ? "Close AI help" : "Change with AI"}
                  </button>
                ) : null}
                {canEdit ? (
                  <button type="button" aria-expanded={scheduleOpen} onClick={() => { setEditMode(false); setScheduleOpen((v) => !v); setSchedDraft({ date: expandedPost.date || "", time: expandedPost.time || "09:00" }); }} style={secBtn}>
                    <Clock size={13} /> Schedule
                  </button>
                ) : null}
                {expandedPost.synced ? (
                  <button type="button" aria-expanded={historyOpen} onClick={() => { setEditMode(false); setHistoryOpen((v) => !v); }} style={secBtn} title="Earlier versions of this post (last 10)">
                    <History size={13} /> Versions
                  </button>
                ) : null}
                {deletePost && !isLocked(expandedPost.status) ? (
                  <button
                    type="button"
                    onClick={() => {
                      if (window.confirm("Delete this post? It will leave the schedule.")) {
                        deletePost(expandedPost.id);
                        setExpandedId("");
                      }
                    }}
                    style={{ ...secBtn, color: "#B42318", borderColor: "#F3D1CD" }}
                    title="Delete post"
                  >
                    <Trash2 size={13} /> Delete
                  </button>
                ) : null}
                <div style={{ flex: 1 }} />
                {!expandedDone ? (
                  <button
                    type="button"
                    disabled={!!publishing || blocked(expandedPost)}
                    title={overLimit(expandedPost) ? "Shorten the caption to fit " + channelTitle(expandedPost.channel) + " first."
                      : blocked(expandedPost) ? serverProblems(expandedPost)[0].problem : undefined}
                    onClick={() => approveOne(expandedPost)}
                    style={{ ...priBtn, opacity: blocked(expandedPost) ? 0.5 : 1, cursor: blocked(expandedPost) ? "not-allowed" : "pointer" }}
                  >
                    <Check size={14} /> {publishing === expandedPost.id
                      ? "Posting…"
                      : expandedPost.status === "failed"
                        ? "Retry now"
                        : (isPastSlot(expandedPost.date, expandedPost.time) ? "Approve & post now" : "Approve & schedule")}
                  </button>
                ) : expandedPost.status === "publishing" ? (
                  <span style={{ fontSize: 12, fontWeight: 700, color: C.slate }}>Publishing…</span>
                ) : expandedPost.status === "posted" ? (
                  <span style={{ fontSize: 12, fontWeight: 700, color: C.teal }}>{expandedPost.test ? "Posted in test mode: not sent to any network" : "Posted — live on channel"}</span>
                ) : expandedPost.status === "scheduled" || expandedPost.status === "approved" ? (
                  <span style={{ fontSize: 12, color: C.slate }}>
                    {expandedPost.status === "scheduled" ? "Scheduled" : "Approved"}
                    {expandedPost.approvedBy && expandedPost.approvedBy !== "app" ? " by " + expandedPost.approvedBy : ""}
                    {" · changing it needs a new approval"}
                  </span>
                ) : null}
                {needsAction(expandedPost.status) && expandedPost.approvalMail ? (
                  <span style={{ fontSize: 12, color: C.slate }}>{mailRuleText(expandedPost.approvalMail)}</span>
                ) : null}
              </div>
            </div>

            {lightbox && expandedPost.imageUrl && typeof document !== "undefined"
              ? createPortal(
                <div
                  style={{ position: "fixed", inset: 0, zIndex: 2000, background: "rgba(8,10,14,0.92)", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}
                  onClick={(e) => {
                    // React bubbles portal clicks to the preview backdrop, which would close the post too.
                    e.stopPropagation();
                    setLightbox(false);
                  }}
                >
                  <button
                    type="button"
                    onClick={(e) => { e.stopPropagation(); setLightbox(false); }}
                    style={{ position: "absolute", top: 18, right: 18, border: "none", background: "rgba(255,255,255,0.14)", color: C.onAccent, width: 40, height: 40, borderRadius: 99, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 2 }}
                    title="Close"
                  >
                    <X size={20} />
                  </button>
                  <img
                    src={expandedPost.imageUrl}
                    alt=""
                    draggable={false}
                    onClick={(e) => e.stopPropagation()}
                    style={{
                      maxWidth: "min(1200px, 96vw)",
                      maxHeight: "92vh",
                      width: "auto",
                      height: "auto",
                      objectFit: "contain",
                      borderRadius: 10,
                      boxShadow: "0 24px 64px rgba(0,0,0,0.5)",
                      cursor: "default",
                      userSelect: "none",
                    }}
                  />
                </div>,
                document.body,
              )
              : null}
          </div>
          </OnTop>
        ) : null}
      </div>
    </div>
  );
}

// Renders the children on <body> when asked, so a full-screen layer is not clipped by the panel it opened from.
function OnTop({ when, children }) {
  return when && typeof document !== "undefined" ? createPortal(children, document.body) : children;
}



function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw);
  } catch (_) {
    return fallback;
  }
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch (_) {}
}

function isoDate(ms) {
  const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function parseIsoDate(s) {
  const m = String(s || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return Date.now();
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).getTime();
}

// Organisation timezone for the module-level date helpers below; SocialWorkspace sets it
// from useOrg() on every render so all scheduling uses the organisation clock.
let orgTz = "Europe/London";
let orgTimeFormat = "24h";
function setSchedulerTz(tz, timeFormat) {
  if (tz) orgTz = tz;
  if (timeFormat) orgTimeFormat = timeFormat;
}

export function todayIso() {
  return orgToday(orgTz);
}

export function postDueMs(p) {
  if (!p) return 0;
  const ms = orgInstant(p.date || todayIso(), p.time || "09:00", orgTz);
  return Number.isFinite(ms) ? ms : 0;
}

export function isPastSlot(date, time, graceMs = 15000) {
  return postDueMs({ date, time }) <= Date.now() + graceMs;
}

function monthLabel(year, month) {
  return new Date(year, month, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
}


function normPlan(text) {
  return String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().slice(0, 180);
}


function keepEditableStatus(status) {
  if (isLocked(status)) return status;
  if (status === "scheduled" || status === "approved") return status;
  return "draft";
}



function wantsPerChannelDiff(text) {
  const t = String(text || "").toLowerCase();
  if (!t.trim()) return false;
  if (/(each|every|per)\s+(channel|platform|network)|adapt per channel|channel-specific|different (for )?each|unique (for )?each/.test(t)) return true;
  if (/(different|unique|separate|own)\s+(image|caption|copy|visual|version|post)/.test(t)) return true;
  if (/(linkedin|instagram|facebook|threads|\bx\b|twitter).{0,48}(different|unique|own|separate)|(different|unique|own|separate).{0,48}(linkedin|instagram|facebook|threads|\bx\b|twitter)/.test(t)) return true;
  return false;
}

// Posts on different days get their own writing and image unless the user asks for the same one.
function wantsSameAcrossDays(text) {
  const t = String(text || "").toLowerCase();
  if (!t.trim()) return false;
  return /(same|identical)\s+(\w+\s+){0,2}(on|for|across|in)\s+(all|every|each)\s+(the\s+)?(day|date)s?/.test(t)
    || /(same|identical)\s+(post|image|picture|content|caption|copy|visual)\s+(on\s+)?(all|every|each)\s+(the\s+)?(day|date)s?/.test(t)
    || /repeat\s+(the\s+|this\s+)?(same|post|image)/.test(t)
    || /(all|every|each)\s+(the\s+)?(day|date)s?.{0,20}\b(same|identical)\b/.test(t);
}

function companyName(profile) {
  return (profile && (profile.name || profile.company)) || "your company";
}

function mapStatus(s) {
  if (s === "published") return "posted";
  if (s === "awaiting_approval") return "draft";
  if (s === "approval_missed") return "missed";
  if (s === "rejected") return "rejected";
  if (["approved", "scheduled", "draft", "posted", "publishing", "failed"].includes(s)) return s;
  return "draft";
}

// Posts the user has to act on: waiting for approval, rejected by an approver, slot missed
// before approval, or publishing failed.
function needsAction(status) {
  return !status || status === "draft" || status === "failed" || status === "rejected" || status === "missed";
}

// Live or going live: read-only in the UI (the server refuses edits too).
function isLocked(status) {
  return status === "posted" || status === "publishing";
}

// Fields that only exist in the browser (drafting context), kept when the server copy wins.
// A day cell shows this many posts; the rest sit behind "+N more" so a busy day cannot stretch the grid.
const DAY_POST_LIMIT = 2;

const LOCAL_ONLY_FIELDS = ["plan", "batchId", "uniqueForChannel", "copyChat", "imageChat", "hook", "hashtags", "imageConcept", "imageHeadline"];


function mailRuleText(rule) {
  if (!rule) return "";
  if (rule.atMs) { const at = orgDateTime(rule.atMs, orgTz); return "Approval email goes out " + at.date + " " + at.time; }
  if (rule.hoursBefore != null) return "Approval email goes out " + rule.hoursBefore + " hour" + (rule.hoursBefore === 1 ? "" : "s") + " before the post";
  if (rule.daysBefore != null) return "Approval email goes out " + rule.daysBefore + " day" + (rule.daysBefore === 1 ? "" : "s") + " before" + (rule.time ? " at " + rule.time : "");
  return "";
}

function fromServerPost(p, local) {
  const due = Number(p.dueAtMs) || 0;
  const at = due ? orgDateTime(due, orgTz) : null;
  const base = {
    id: p.id,
    date: at ? at.date : orgDateTime(p.dateMs || p.slotDateMs || Date.now(), orgTz).date,
    time: at ? at.time : (p.time || "09:00"),
    channel: (p.channels && p.channels[0]) || "linkedin",
    channels: p.channels || ["linkedin"],
    headline: p.topicHeadline || p.title || p.headline || "Post",
    caption: p.copy || p.linkedinCopy || p.caption || "",
    imageUrl: p.imageUrl || "",
    imagePrompt: p.imagePrompt || "",
    status: mapStatus(p.status),
    publishResults: p.publishResults || [],
    publishedAt: p.publishedAt || "",
    lastError: p.lastError || "",
    genState: p.genState || "",
    genError: p.genError || "",
    editedByUser: !!p.editedByUser,
    scheduleId: p.scheduleId || "",
    detached: !!p.detached,
    asap: !!p.asap,
    retryAtMs: Number(p.retryAtMs) || 0,
    publishAttempts: Number(p.publishAttempts) || 0,
    serverStatus: p.status || "",
    approvedBy: p.approvedBy || "",
    reviewNote: p.reviewNote || "",
    altText: p.altText || "",
    firstComment: p.firstComment || "",
    failKind: p.failKind || "",
    links: p.links || [],
    media: p.media || [],
    approvalMail: p.approvalMail || null,
    trackLinks: p.trackLinks == null ? null : !!p.trackLinks,
    channelOptions: p.channelOptions || {},
    test: !!p.test,
    issues: p.issues || [],
    synced: true,
    syncError: false,
    enriching: false,
  };
  if (local) LOCAL_ONLY_FIELDS.forEach((k) => { if (local[k] !== undefined) base[k] = local[k]; });
  return base;
}

// Server is the source of truth for Simple-edition posts (id prefix v2_).
// Local rows win only while they are being generated or saved, or never reached the server.
function mergeServerPosts(prev, serverList, busyIds, justSaved = () => false) {
  const server = (serverList || []).filter((p) => String(p.id || "").startsWith("v2_"));
  const serverIds = new Set(server.map((p) => p.id));
  const localById = {};
  (prev || []).forEach((p) => { localById[p.id] = p; });
  const out = [];
  server.forEach((sp) => {
    const local = localById[sp.id];
    const busy = local && (local.enriching || busyIds.has(sp.id) || local.syncError);
    out.push(busy && !isLocked(mapStatus(sp.status)) ? local : fromServerPost(sp, local));
  });
  (prev || []).forEach((p) => {
    if (serverIds.has(p.id)) return;
    // Saved before but gone from the server: deleted elsewhere. Never saved: keep and retry.
    if (p.synced && !p.syncError && !justSaved(p.id)) return;
    out.push(p);
  });
  return out;
}

function newPostId() {
  return "v2_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 8);
}


export function dayLabel(iso) {
  try {
    return new Date(parseIsoDate(iso)).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
  } catch (_) {
    return iso;
  }
}

// The outline shown to the user before anything is written: what, where, when, and the one thing they must press.


class SimpleBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { err: null };
  }
  static getDerivedStateFromError(err) {
    return { err };
  }
  componentDidCatch(err) {
    console.warn("SocialWorkspace crashed:", err);
  }
  render() {
    if (this.state.err) {
      return (
        <div style={{ padding: 32, fontFamily: FONT_BODY, color: C.ink }}>
          <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 20, marginBottom: 8 }}>Social hit an error</div>
          <div style={{ color: C.slate, marginBottom: 16 }}>{String(this.state.err.message || this.state.err)}</div>
          <button
            type="button"
            onClick={() => this.setState({ err: null })}
            style={{ height: 40, padding: "0 16px", border: "none", borderRadius: 10, background: C.ink, color: C.onAccent, fontWeight: 600, cursor: "pointer" }}
          >
            Try again
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function defaultPublicApiUrl() {
  try {
    const o = window.location.origin || "";
    if (o && !o.includes("localhost") && !o.includes("127.0.0.1")) return o.replace(/\/$/, "");
  } catch (_) {}
  return "";
}

function SimpleCompanyKnowledge({ profile, setProfile, knowledgeSources, setKnowledgeSources, showToast }) {
  const [draft, setDraft] = useState({
    name: (profile && profile.name) || "",
    pitch: (profile && profile.pitch) || "",
    industry: (profile && profile.industry) || "",
    website: (profile && profile.website) || "",
    social: (profile && profile.social) || "",
    tone: (profile && profile.tone) || "",
  });
  const [tab, setTab] = useState("about");
  const [saving, setSaving] = useState(false);
  const [adding, setAdding] = useState(false);
  const [newSrc, setNewSrc] = useState({ name: "", value: "" });
  const sources = Array.isArray(knowledgeSources) ? knowledgeSources : [];

  useEffect(() => {
    setDraft({
      name: (profile && profile.name) || "",
      pitch: (profile && profile.pitch) || "",
      industry: (profile && profile.industry) || "",
      website: (profile && profile.website) || "",
      social: (profile && profile.social) || "",
      tone: (profile && profile.tone) || "",
    });
  }, [profile]);

  useEffect(() => {
    api.getSources()
      .then((s) => { if (Array.isArray(s) && setKnowledgeSources) setKnowledgeSources(s); })
      .catch(() => {});
  }, [setKnowledgeSources]);

  const setField = (k, v) => setDraft((d) => ({ ...d, [k]: v }));

  const saveProfile = async () => {
    const next = { ...(profile || {}), ...draft };
    if (setProfile) setProfile(next);
    try { localStorage.setItem("aivhub_company_profile", JSON.stringify(next)); } catch (_) {}
    setSaving(true);
    try {
      await api.updateProfile(next);
      showToast("Company knowledge saved. Posts use this profile.");
    } catch (e) {
      showToast(e.message || "Saved locally only.");
    } finally {
      setSaving(false);
    }
  };

  const addSource = async () => {
    if (!newSrc.name.trim() || !newSrc.value.trim()) {
      showToast("Source title and URL/notes required.");
      return;
    }
    const item = { id: "k_" + Date.now(), name: newSrc.name.trim(), type: "Website URL", value: newSrc.value.trim(), status: "crawling", synced: "just now", chunkCount: 0 };
    if (setKnowledgeSources) {
      setKnowledgeSources((xs) => {
        const next = [item, ...(xs || [])];
        try { localStorage.setItem("aivhub_sources", JSON.stringify(next)); } catch (_) {}
        return next;
      });
    }
    setNewSrc({ name: "", value: "" });
    setAdding(false);
    try {
      await api.addSource(item);
      showToast("Indexing “" + item.name + "”.");
      window.setTimeout(async () => {
        try {
          const fresh = await api.getSources();
          if (Array.isArray(fresh) && setKnowledgeSources) setKnowledgeSources(fresh);
        } catch (_) {}
      }, 3500);
    } catch (e) {
      showToast(e.message || "Could not add source.");
    }
  };

  const removeSource = async (id) => {
    if (setKnowledgeSources) {
      setKnowledgeSources((xs) => {
        const next = (xs || []).filter((s) => s.id !== id);
        try { localStorage.setItem("aivhub_sources", JSON.stringify(next)); } catch (_) {}
        return next;
      });
    }
    try {
      await api.deleteSource(id);
      showToast("Source removed.");
    } catch (_) {
      showToast("Removed here, but the server copy could not be deleted.");
    }
  };

  const field = (label, key, extra) => (
    <div style={{ marginBottom: extra && extra.textarea ? 12 : 10 }}>
      <label style={labelStyle}>{label}</label>
      {extra && extra.textarea ? (
        <textarea
          value={draft[key] || ""}
          onChange={(e) => setField(key, e.target.value)}
          rows={3}
          placeholder={extra.placeholder || ""}
          style={{ width: "100%", boxSizing: "border-box", padding: 10, borderRadius: 8, border: `1px solid ${C.border}`, fontSize: 13, fontFamily: FONT_BODY, resize: "vertical" }}
        />
      ) : (
        <input
          value={draft[key] || ""}
          onChange={(e) => setField(key, e.target.value)}
          placeholder={(extra && extra.placeholder) || ""}
          style={{ width: "100%", boxSizing: "border-box", padding: "8px 10px", borderRadius: 8, border: `1px solid ${C.border}`, fontSize: 13, fontFamily: FONT_BODY }}
        />
      )}
    </div>
  );

  const aboutDone = Boolean((profile && profile.name) && (profile && profile.pitch));
  const sections = [
    { id: "about", title: "Basics", purpose: "Name, pitch and tone your posts are written from", state: { done: aboutDone, label: aboutDone ? "Done" : "To do" } },
    { id: "sources", title: "What the AI knows", purpose: "Websites it reads so posts match your business", state: sources.length ? { done: true, label: `${sources.length} ${sources.length === 1 ? "source" : "sources"}` } : { done: false, label: "To do" } },
  ];
  return (
    <div style={{ marginBottom: 22 }}>
      <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 16, marginBottom: 10 }}>Company profile</div>
      <ProfileTabs intro="The company details your posts are written from. Leads and Voice use the same details." sections={sections} active={tab} onChange={setTab} label="Social company profile sections">
      <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 16, padding: 20 }}>
      {tab === "about" ? (
        <>
      {field("Company name", "name", { placeholder: "Your company name" })}
      {field("Pitch", "pitch", { textarea: true, placeholder: "What you actually sell, in one short paragraph." })}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        {field("Industry", "industry", { placeholder: "Business intelligence" })}
        {field("Website", "website", { placeholder: "https://aivhub.com" })}
      </div>
      {field("LinkedIn / social", "social", { placeholder: "linkedin.com/company/…" })}
      {field("Tone", "tone", { placeholder: "Professional, concise, no slogans" })}
      <button type="button" onClick={saveProfile} disabled={saving} style={{ ...priBtn, background: C.teal, height: 38, marginBottom: 18 }}>
        {saving ? "Saving…" : "Save company knowledge"}
      </button>
        </>
      ) : (
        <>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 8 }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Knowledge sources ({sources.length})</div>
        {!adding ? (
          <button type="button" onClick={() => setAdding(true)} style={{ ...secBtn, height: 32 }}>
            <Plus size={13} /> Add source
          </button>
        ) : null}
      </div>
      {adding ? (
        <div style={{ background: HUB_PAPER, border: `1px solid ${C.border}`, borderRadius: 10, padding: 12, marginBottom: 10 }}>
          <input
            value={newSrc.name}
            onChange={(e) => setNewSrc((s) => ({ ...s, name: e.target.value }))}
            placeholder="Source title"
            style={{ width: "100%", boxSizing: "border-box", marginBottom: 8, padding: "8px 10px", borderRadius: 8, border: `1px solid ${C.border}`, fontSize: 13, fontFamily: FONT_BODY }}
          />
          <input
            value={newSrc.value}
            onChange={(e) => setNewSrc((s) => ({ ...s, value: e.target.value }))}
            placeholder="https://… or notes to index"
            style={{ width: "100%", boxSizing: "border-box", marginBottom: 8, padding: "8px 10px", borderRadius: 8, border: `1px solid ${C.border}`, fontSize: 13, fontFamily: FONT_BODY }}
          />
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" onClick={addSource} style={{ ...priBtn, height: 32, background: C.teal }}>Index</button>
            <button type="button" onClick={() => setAdding(false)} style={{ ...secBtn, height: 32 }}>Cancel</button>
          </div>
        </div>
      ) : null}
      {sources.length ? sources.map((s) => (
        <div key={s.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 0", borderTop: `1px solid ${C.border}` }}>
          <Globe size={14} color={C.teal} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontWeight: 700, fontSize: 13 }}>{s.name}</div>
            <div style={{ fontSize: 12, color: C.slate, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.value || s.type}</div>
          </div>
          <button type="button" onClick={() => removeSource(s.id)} style={{ ...secBtn, height: 30, width: 30, padding: 0, justifyContent: "center" }} title="Remove">
            <Trash2 size={13} />
          </button>
        </div>
      )) : (
        <div style={{ fontSize: 12.5, color: C.slate }}>No sources yet. Add the company site so posts ground in real pages.</div>
      )}
        </>
      )}
      </div>
      </ProfileTabs>
    </div>
  );
}

// Test mode (the whole flow, nothing posted) and the account-wide default for tracked links.
function SocialExtrasPanel({ extras, onChange, showToast }) {
  const [busy, setBusy] = useState(false);
  if (!extras) return null;
  const save = async (body) => {
    setBusy(true);
    try {
      onChange(await api.saveSocialExtras(body));
      if (body.testMode && "on" in body.testMode) showToast(body.testMode.on ? "Test mode on. Nothing is sent to any network." : "Test mode off. Approved posts go live.");
      else if ("trackLinks" in body) showToast(body.trackLinks ? "Links in new posts are tracked." : "Links in new posts are not tracked.");
      else showToast("Saved.");
    } catch (e) {
      showToast(e.message || "Could not save.");
    } finally {
      setBusy(false);
    }
  };
  const tm = extras.testMode || { on: false, outcome: "ok" };
  const box = { background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, padding: 16 };
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 12, marginBottom: 22 }}>
      <section style={{ ...box, borderColor: tm.on ? C.amber : C.border }} aria-labelledby="tm-h">
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, cursor: "pointer" }}>
          <input type="checkbox" checked={tm.on} disabled={busy} onChange={(e) => save({ testMode: { on: e.target.checked } })} style={{ marginTop: 3 }} />
          <span>
            <span id="tm-h" style={{ fontWeight: 700, fontSize: 14, display: "flex", alignItems: "center", gap: 6 }}><FlaskConical size={14} /> Test mode</span>
            <span style={{ display: "block", fontSize: 12, color: C.slate, lineHeight: 1.45, marginTop: 2 }}>
              Try the whole flow (approval, scheduling, publishing, alerts) without posting anything. No account needs to be connected, and test posts are left out of Insights.
            </span>
          </span>
        </label>
        {tm.on ? (
          <label style={{ display: "block", fontSize: 11.5, fontWeight: 700, color: C.slate, marginTop: 10 }}>
            When a post goes out
            <select value={tm.outcome} disabled={busy} onChange={(e) => save({ testMode: { outcome: e.target.value } })}
              style={{ display: "block", width: "100%", height: 34, marginTop: 4, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 8px", fontFamily: FONT_BODY, fontSize: 13, background: C.surface }}>
              <option value="ok">It posts (pretend)</option>
              <option value="login">The network refuses the login</option>
              <option value="busy">The network is busy (tests automatic retries)</option>
              <option value="refused">The network refuses the post</option>
            </select>
          </label>
        ) : null}
      </section>
      <section style={box} aria-labelledby="tl-h">
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, cursor: "pointer" }}>
          <input type="checkbox" checked={!!extras.trackLinks} disabled={busy} onChange={(e) => save({ trackLinks: e.target.checked })} style={{ marginTop: 3 }} />
          <span>
            <span id="tl-h" style={{ fontWeight: 700, fontSize: 14 }}>Track clicks on links</span>
            <span style={{ display: "block", fontSize: 12, color: C.slate, lineHeight: 1.45, marginTop: 2 }}>
              Links in posts go out as short links ({String(extras.shortLinkBase || "").replace(/^https?:\/\//, "")}/…) with UTM tags.
              Clicks show in Results; visits show in your own analytics. You can switch it off for any post.
            </span>
          </span>
        </label>
      </section>
    </div>
  );
}

function keptNote(res) {
  const n = (res && res.keptPosts) || 0;
  return n ? ` ${n} approved post${n === 1 ? " still goes" : "s still go"} out as ${res.keptOn || "the old default"}. Change "Post as" on a post to move it.` : "";
}

function SimpleAccountsPage({
  accounts,
  connecting,
  onConnect,
  onDisconnect,
  onMakeDefault,
  showToast,
  profile,
  setProfile,
  knowledgeSources,
  setKnowledgeSources,
  operator,
  extras,
  onExtrasChange,
  onOpenTheme,
  onAccountsChanged,
}) {
  const { social } = useBrand();
  const [telegramOpen, setTelegramOpen] = useState(false);
  const connect = (id) => (id === "telegram" ? setTelegramOpen(true) : onConnect(id));
  // Whether each network's shared app (Client ID/Secret) is set up -- read-only here. Staff set
  // that up once for the whole platform from the owner portal's Social OAuth Apps screen;
  // regular organisations only ever see this yes/no status, never the credentials themselves.
  const [oauthApps, setOauthApps] = useState([]);

  const loadApps = useCallback(() => {
    api.getSocialOauthApps()
      .then((data) => setOauthApps(data.apps || []))
      .catch(() => {});
  }, []);

  useEffect(() => { loadApps(); }, [loadApps]);

  const appFor = (plat) => oauthApps.find((a) => a.platform === plat) || {};

  const displayName = (a) => {
    const h = String((a && a.handle) || "").trim();
    const lab = String((a && a.label) || "").replace(/^(LinkedIn|X|Facebook|Instagram|Threads|Reddit|Telegram)\s*[·•-]\s*/i, "").trim();
    return h || lab;
  };

  const isPage = (a) => (a.extra || {}).authorType === "organization";
  const accountsFor = (id) => (accounts || []).filter((a) => String(a.platform || "").toLowerCase() === id);
  const statusLabel = (a) => {
    if (!a) return "";
    if (a.status === "connected") return "Live";
    if (a.status === "expired") return "Needs reconnect";
    if (a.status === "error") return a.lastError ? "Error" : "Needs reconnect";
    return a.status || "Saved";
  };

  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "22px 28px 48px", background: HUB_PAPER }}>
      <div style={{ maxWidth: 980, margin: "0 auto" }}>
        <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 22, color: C.ink, marginBottom: 4 }}>Accounts</div>
        <div style={{ fontSize: 13, color: C.slate, marginBottom: 20, lineHeight: 1.45 }}>
          1. Connect the networks you post to. 2. Choose the AI that writes and draws. 3. Tell it about your company.
          Everything here is saved on the server, so it works in any browser and posts go out even when this tab is closed.
        </div>

        <div style={{ fontWeight: 700, fontSize: 14, color: C.ink, marginBottom: 10 }}>Posting accounts</div>
        {networksLimited(social) ? <div style={{ fontSize: 12.5, color: C.slate, marginBottom: 10 }}>{RULE_NOTES.networks}</div> : null}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: 12, marginBottom: 22 }}>
          {allowedChannels(CHANNELS, social).map((ch) => {
            const app = appFor(ch.id);
            const rows = accountsFor(ch.id);
            const liveCount = rows.filter((a) => a.status === "connected").length;
            const hasAny = rows.length > 0;
            return (
              <div key={ch.id} style={{ background: C.surface, border: `1px solid ${liveCount ? C.teal : hasAny ? "#F59E0B" : C.border}`, borderRadius: 14, padding: 16 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: hasAny ? 12 : 10 }}>
                  <div style={{ width: 34, height: 34, borderRadius: 9, background: ch.soft, color: ch.color, display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 800, fontSize: 12 }}>
                    {ch.mark}
                  </div>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 14 }}>{ch.label}</div>
                    <div style={{ fontSize: 11, color: liveCount ? C.teal : hasAny ? "#B45309" : C.slate }}>
                      {liveCount
                        ? liveCount + " connected"
                        : hasAny
                          ? "Needs reconnect"
                          : app.configured ? "Ready to connect" : "App not set up"}
                    </div>
                  </div>
                </div>
                {hasAny ? (
                  <>
                    {rows.map((acc) => {
                      const live = acc.status === "connected";
                      return (
                        <div key={acc.id} style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ fontSize: 12.5, fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                              {displayName(acc) || ch.label}
                            </div>
                            <div style={{ fontSize: 10.5, color: live ? C.teal : C.warning }}>{ch.id === "linkedin" ? (isPage(acc) ? "Company page · " : "Personal profile · ") : ""}{statusLabel(acc)}{rows.length > 1 && acc.isDefault ? " · Default" : ""}</div>
                            {rows.length > 1 && !acc.isDefault ? (
                              <button type="button" onClick={() => onMakeDefault(acc.id)} title="Posts with no account picked go out from the default account"
                                style={{ border: "none", background: "none", padding: 0, fontSize: 11, fontWeight: 700, color: C.teal, cursor: "pointer", fontFamily: FONT_BODY }}>
                                Make default
                              </button>
                            ) : null}
                            {acc.followers != null ? (
                              <div style={{ fontSize: 10.5, color: C.slate }}>
                                {Number(acc.followers).toLocaleString()} followers
                                {acc.followersChange30d ? ` (${acc.followersChange30d > 0 ? "+" : ""}${acc.followersChange30d.toLocaleString()} in 30 days)` : ""}
                              </div>
                            ) : null}
                            {!live && acc.lastError ? (
                              <div style={{ fontSize: 10.5, color: C.slate, lineHeight: 1.35, marginTop: 2 }} title={acc.lastError}>
                                {plainError(acc.lastError)}
                              </div>
                            ) : null}
                          </div>
                          {!live ? (
                            <button
                              type="button"
                              onClick={() => connect(isPage(acc) ? "linkedin_page" : ch.id)}
                              disabled={connecting === ch.id}
                              style={{ ...priBtn, height: 30, padding: "0 10px", fontSize: 11, background: ch.color }}
                            >
                              {connecting === ch.id ? "…" : "Reconnect"}
                            </button>
                          ) : null}
                          <button type="button" onClick={() => onDisconnect(acc.id)} style={{ ...secBtn, height: 30, padding: "0 10px", fontSize: 11 }}>
                            Disconnect
                          </button>
                        </div>
                      );
                    })}
                    <button
                      type="button"
                      onClick={() => connect(ch.id)}
                      disabled={connecting === ch.id}
                      style={{ ...priBtn, width: "100%", justifyContent: "center", background: ch.color }}
                    >
                      {connecting === ch.id ? "Opening…" : ch.id === "linkedin" ? "Add personal profile" : "Add account"}
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    onClick={() => connect(ch.id)}
                    disabled={connecting === ch.id}
                    style={{ ...priBtn, width: "100%", justifyContent: "center", background: ch.color }}
                  >
                    {connecting === ch.id ? "Opening…" : ch.id === "linkedin" ? "Connect personal profile" : "Connect " + ch.label}
                  </button>
                )}
                {ch.id === "linkedin" ? (appFor("linkedin_page").configured ? (
                  <button type="button" onClick={() => connect("linkedin_page")} disabled={connecting === "linkedin_page"}
                    style={{ ...secBtn, width: "100%", justifyContent: "center", marginTop: 8 }}>
                    {connecting === "linkedin_page" ? "Opening…" : "Connect company pages"}
                  </button>
                ) : <div style={{ fontSize: 11.5, color: C.slate, marginTop: 8 }}>Company pages can't be connected yet.</div>) : null}
              </div>
            );
          })}
        </div>

        {telegramOpen ? (
          <TelegramConnect
            onClose={() => setTelegramOpen(false)}
            onConnected={() => { setTelegramOpen(false); showToast("Telegram channel connected."); if (onAccountsChanged) onAccountsChanged(); }}
          />
        ) : null}

        <PictureSettings showToast={showToast} onOpenTheme={onOpenTheme} />

        <div style={{ fontWeight: 700, fontSize: 14, color: C.ink, marginBottom: 10 }}>Testing and links</div>
        <SocialExtrasPanel extras={extras} onChange={onExtrasChange} showToast={showToast} />

        <SimpleCompanyKnowledge
          profile={profile}
          setProfile={setProfile}
          knowledgeSources={knowledgeSources}
          setKnowledgeSources={setKnowledgeSources}
          showToast={showToast}
        />

      </div>
    </div>
  );
}

function TelegramConnect({ onClose, onConnected }) {
  const [setup, setSetup] = useState(null);
  const [channel, setChannel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getTelegramSetup().then(setSetup).catch((e) => setError(e.message || "Could not load the Telegram setup."));
  }, []);

  const verify = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.connectTelegram(channel.trim());
      if (res && res.ok) onConnected();
      else setError((res && res.error) || "Could not connect this channel.");
    } catch (e) {
      setError(e.message || "Could not connect this channel.");
    } finally {
      setBusy(false);
    }
  };

  const bot = setup && setup.botUsername ? "@" + setup.botUsername : "our bot";
  const step = { fontSize: 12.5, color: C.ink, lineHeight: 1.5, marginBottom: 6 };
  return (
    <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, padding: 18, marginBottom: 22 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Connect a Telegram channel</div>
        <button type="button" onClick={onClose} style={{ ...secBtn, height: 28, padding: "0 10px", fontSize: 11 }}>Close</button>
      </div>
      {setup && !setup.configured ? (
        <div style={{ fontSize: 12.5, color: C.slate }}>Telegram is not set up on this platform yet. Ask your administrator.</div>
      ) : (
        <>
          <div style={step}>1. In Telegram, open your channel, go to Administrators, and add <b>{bot}</b> with permission to post messages.</div>
          <div style={step}>
            2. Put this code anywhere in the channel description and save: <b style={{ fontFamily: "monospace" }}>{setup ? setup.code : "…"}</b>.
            It proves the channel is yours; you can remove it after connecting.
          </div>
          <div style={step}>3. Type the channel's @username or t.me link (private channels: its numeric ID) and click Verify.</div>
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <input
              aria-label="Telegram channel"
              placeholder="@yourchannel"
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && channel.trim() && !busy) verify(); }}
              style={{ flex: 1, height: 36, border: `1px solid ${C.border}`, borderRadius: 8, padding: "0 10px", fontSize: 13 }}
            />
            <button type="button" onClick={verify} disabled={!channel.trim() || busy || !setup}
              style={{ ...priBtn, height: 36, background: "#229ED9" }}>
              {busy ? "Checking…" : "Verify"}
            </button>
          </div>
          {error ? <div style={{ fontSize: 12, color: C.warning, marginTop: 8, lineHeight: 1.45 }}>{error}</div> : null}
        </>
      )}
    </div>
  );
}

function looksLikeSlopPost(p) {
  const t = `${(p && p.headline) || ""} ${(p && p.caption) || ""}`;
  return /ERP dump|NetSuite export tab|Ops teams still close the week in spreadsheets|Friday close still lives|Scattered data in/i.test(t);
}

export function SocialWorkspace({
  operator,
  onBackToHub,
  onLogout,
  accountBar,
  profile,
  setProfile,
  knowledgeSources,
  setKnowledgeSources,
  commonAi,
}) {
  const org = useOrg();
  setSchedulerTz(org.timezone, org.timeFormat);
  const [posts, setPosts] = useState(() => {
    const saved = readJson(LS_POSTS, []);
    if (!Array.isArray(saved)) return [];
    return saved.filter((p) => p && (p.status === "posted" || !looksLikeSlopPost(p)));
  });
  const [plan, setPlan] = useState(() => readJson(LS_PLAN, { rangeLabel: "", channels: ["linkedin"] }));
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [approvalOpen, setApprovalOpen] = useState(false);
  const [schedulesOpen, setSchedulesOpen] = useState(false);
  const [scheduleNames, setScheduleNames] = useState({});
  const loadScheduleNames = useCallback(() => {
    api.listSchedules()
      .then((res) => {
        const map = {};
        ((res && res.schedules) || []).forEach((sc) => { map[sc.id] = sc.name; });
        setScheduleNames(map);
      })
      .catch(() => {});
  }, []);
  useEffect(() => { loadScheduleNames(); }, [loadScheduleNames]);
  const [expandedApprovalId, setExpandedApprovalId] = useState("");
  const [approvalTargetDate, setApprovalTargetDate] = useState("");
  const [approvalScope, setApprovalScope] = useState({ scope: "waiting" });
  const dayClickTimerRef = useRef({});
  const [pinnedDates, setPinnedDates] = useState(() => {
    const saved = readJson(LS_PINS, []);
    return Array.isArray(saved) ? saved.filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d) && d >= todayIso()) : [];
  });
  const [dateDraft, setDateDraft] = useState(todayIso());
  const [toast, setToast] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  // Stripe returns here with ?billing=... after a payment started on the Subscription page, and
  // Home links straight to /scheduler/subscription.
  // Settings → Social settings opens /scheduler/accounts, so the setup pages can be named in the address too.
  const routePage = () => { const m = routeHash().match(/^#\/scheduler\/(subscription|accounts|theme|plan|insights|audience|listening|library|media)\b/); return m ? m[1] : ""; };
  const [page, setPage] = useState(() => (new URLSearchParams(window.location.search).has("billing") ? "subscription" : routePage() || "plan"));
  const nav = useMobileNav(page);
  // Phones: a tap shows that day's posts under the month (no pinning, no double-tap).
  const phone = usePhone();
  const [phoneDay, setPhoneDay] = useState(() => todayIso());
  const { hasPlan: schedulerHasPlan, loading: schedulerPlanLoading } = usePluginAccess("scheduler");
  const pluginLocked = !schedulerPlanLoading && !schedulerHasPlan;
  const socialBar = accountBar ? cloneElement(accountBar, { wallet: pluginLocked ? null : "scheduler", app: "Social", onOpenPlan: () => { setApprovalOpen(false); setPage("subscription"); } }) : null;
  useEffect(() => onRouteChange(() => {
    const next = routePage();
    if (next) setPage(next);
  }), []);
  const [accounts, setAccounts] = useState([]);
  const [accountsLoaded, setAccountsLoaded] = useState(false);
  const [connecting, setConnecting] = useState("");
  const [publishing, setPublishing] = useState("");
  const [cal, setCal] = useState(() => {
    const [y, m] = todayIso().split("-").map(Number);
    return { year: y, month: m - 1 };
  });
  const enriching = useRef(new Set());
  const [focusDate, setFocusDate] = useState("");
  const [focusPostId, setFocusPostId] = useState("");
  const [imageBusy, setImageBusy] = useState("");
  const [imageNote, setImageNote] = useState({});
  const [copyBusy, setCopyBusy] = useState("");
  const [copyNote, setCopyNote] = useState({});
  const [genProgress, setGenProgress] = useState({});
  const genTimers = useRef({});

  const clearGenTimer = (id) => {
    if (genTimers.current[id]) {
      window.clearInterval(genTimers.current[id]);
      delete genTimers.current[id];
    }
  };

  const startGenProgress = (ids, opts = {}) => {
    const kind = opts.kind || "package"; // package | copy | image
    const skipImage = !!opts.skipImage;
    const list = (ids || []).filter(Boolean);
    list.forEach((id) => {
      clearGenTimer(id);
      const label0 = kind === "image"
        ? imageProgressLabel(6)
        : packageProgressLabel(6, skipImage || kind === "copy");
      setGenProgress((m) => ({ ...m, [id]: { pct: 6, kind, skipImage: skipImage || kind === "copy", label: label0 } }));
      genTimers.current[id] = window.setInterval(() => {
        setGenProgress((m) => {
          const cur = m[id];
          if (!cur) return m;
          const pct = cur.pct;
          // Ease toward 92 — fast early, slow near end
          const room = 92 - pct;
          const step = Math.max(0.4, room * 0.07);
          const nextPct = Math.min(92, pct + step);
          const label = cur.kind === "image"
            ? imageProgressLabel(nextPct)
            : packageProgressLabel(nextPct, cur.skipImage);
          return { ...m, [id]: { ...cur, pct: nextPct, label } };
        });
      }, 380);
    });
  };

  const finishGenProgress = (ids) => {
    const list = (ids || []).filter(Boolean);
    list.forEach((id) => {
      clearGenTimer(id);
      setGenProgress((m) => {
        const cur = m[id];
        if (!cur) return m;
        return { ...m, [id]: { ...cur, pct: 100, label: "Done" } };
      });
      window.setTimeout(() => {
        setGenProgress((m) => {
          if (!m[id]) return m;
          const next = { ...m };
          delete next[id];
          return next;
        });
      }, 700);
    });
  };

  const failGenProgress = (ids) => {
    const list = (ids || []).filter(Boolean);
    list.forEach((id) => {
      clearGenTimer(id);
      setGenProgress((m) => {
        if (!m[id]) return m;
        const next = { ...m };
        delete next[id];
        return next;
      });
    });
  };

  useEffect(() => () => {
    Object.keys(genTimers.current).forEach((id) => clearGenTimer(id));
  }, []);

  const toastTimer = useRef(null);
  const showToast = (msg) => {
    setToast(msg);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(""), Math.min(8000, 3200 + String(msg || "").length * 25));
  };
  // Shared parts (column tools, copy buttons) report through notice(); show those here too.
  useEffect(() => {
    const onNotice = (e) => showToast(e.detail);
    window.addEventListener(NOTICE_EVENT, onNotice);
    return () => { window.removeEventListener(NOTICE_EVENT, onNotice); window.clearTimeout(toastTimer.current); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps


  useEffect(() => { writeJson(LS_POSTS, posts); }, [posts]);
  useEffect(() => { writeJson(LS_PLAN, plan); }, [plan]);
  useEffect(() => { writeJson(LS_PINS, pinnedDates); }, [pinnedDates]);

  const [extras, setExtras] = useState(null);
  useEffect(() => { api.getSocialExtras().then(setExtras).catch(() => {}); }, []);

  const [pageChoice, setPageChoice] = useState("");
  const refreshAccounts = useCallback((syncNames = false) => {
    api.getSocialAccounts(syncNames)
      .then((data) => { if (Array.isArray(data)) { setAccounts(data); setAccountsLoaded(true); } })
      .catch(() => {});
  }, []);

  useEffect(() => {
    refreshAccounts(true);
    const onMsg = (e) => {
      const d = e && e.data;
      if (!d || d.type !== "aivhub-social-oauth") return;
      if (d.ok && d.choose) {
        setApprovalOpen(false);
        setPage("accounts");
        setPageChoice(d.choose);
        return;
      }
      const name = d.platform === "linkedin_page" ? "LinkedIn pages" : d.platform ? channelTitle(d.platform) : "The account";
      showToast(d.ok ? `${name} connected${d.handle ? " as @" + String(d.handle).replace(/^@/, "") : ""}.` : `${name} did not connect${d.error ? ": " + d.error : "."}`);
      refreshAccounts(true);
    };
    window.addEventListener("message", onMsg);
    // With pop-ups blocked the sign-in comes back as a whole page: /scheduler/accounts?oauth=ok&platform=...
    const back = new URLSearchParams(window.location.search);
    if (back.get("oauth")) {
      onMsg({ data: { type: "aivhub-social-oauth", ok: back.get("oauth") === "ok", platform: back.get("platform") || "", handle: back.get("handle") || "", error: back.get("error") || "", choose: back.get("choose") || "" } });
      try { window.history.replaceState(null, "", window.location.pathname); } catch (_) { /* the toast just shows again on reload */ }
    }
    return () => window.removeEventListener("message", onMsg);
  }, [refreshAccounts]);

  const pendingSaves = useRef(new Set());
  const savedAt = useRef({}); // a list asked for before a new post was saved does not have it yet: keep the post on screen
  const savedStatus = useRef({});
  const refreshedOnce = useRef(false);
  const postsRef = useRef(posts);
  postsRef.current = posts;
  const [serverDown, setServerDown] = useState(false);

  const refreshPosts = useCallback(async () => {
    let data;
    try {
      data = await api.getPosts();
    } catch (_) {
      setServerDown(true);
      return null;
    }
    setServerDown(false);
    if (!Array.isArray(data)) return null;
    const before = {};
    (postsRef.current || []).forEach((p) => { before[p.id] = p.status; });
    const changed = data
      .map((sp) => ({ id: sp.id, status: mapStatus(sp.status) }))
      .filter((p) => before[p.id] && before[p.id] !== p.status && (p.status === "posted" || p.status === "failed"));
    setPosts((prev) => mergeServerPosts(prev, data, pendingSaves.current, (id) => Date.now() - (savedAt.current[id] || 0) < 15000));
    refreshedOnce.current = true;
    return changed;
  }, []);

  const connected = useMemo(
    () => (accounts || []).filter((a) => a.status === "connected"),
    [accounts]
  );

  const testOn = Boolean(extras?.testMode?.on);
  const connectedTo = useMemo(() => connectedNetworks(accountsLoaded ? accounts : null, testOn), [accounts, accountsLoaded, testOn]);

  const selected = posts.find((p) => p.id === selectedId) || null;
  const drafts = posts.filter((p) => needsAction(p.status));
  const approved = posts.filter((p) => p.status === "approved");
  const readyToSend = posts.filter((p) => p.status === "approved" || p.status === "scheduled");
  const planReady = posts.length > 0 && drafts.length === 0 && approved.length > 0;
  const channelsNeeded = [...new Set(posts.map((p) => p.channel).filter(Boolean))];
  const missingAccounts = channelsNeeded.filter(
    (ch) => !connected.some((a) => String(a.platform || "").toLowerCase() === ch)
  );

  const cells = useMemo(() => buildMonthCells(cal.year, cal.month, org.weekStart), [cal.year, cal.month, org.weekStart]);
  const monthAgenda = useMonthAgenda(cal.year, cal.month);
  const postsByDay = useMemo(() => {
    const map = {};
    posts.forEach((p) => {
      const k = p.date;
      if (!k) return;
      if (!map[k]) map[k] = [];
      map[k].push(p);
    });
    return map;
  }, [posts]);

  // Save one post to the server. Resolves true/false; never throws. On failure the row is
  // flagged "not saved to server" and retried by the sync loop.
  // editSource "ai": the content in this save came from the AI (image redraw), for the version list.
  const persistPost = async (np, editSource) => {
    if (!np || !np.id || isLocked(np.status)) return true;
    // The background publisher only picks up "approved" posts once they are due.
    // Simple "scheduled" = approved and waiting for its slot.
    const apiStatus = needsAction(np.status) && np.status !== "failed"
      ? "awaiting_approval"
      : (np.status === "scheduled" || np.status === "approved")
        ? "approved"
        : np.status;
    const dueAtMs = postDueMs(np);
    pendingSaves.current.add(np.id);
    try {
      const res = await api.createPost({
        id: np.id,
        title: np.headline,
        copy: np.caption,
        channels: np.channels || [np.channel],
        status: apiStatus,
        date: np.date,
        slotDateMs: dueAtMs,
        dueAtMs,
        time: np.time || "09:00",
        theme: np.headline,
        imageUrl: np.imageUrl,
        imagePrompt: np.imagePrompt,
        ...(editSource === "ai" ? { editSource } : {}),
        ...(np.pendingMedia ? { media: np.pendingMedia.map((m) => ({ id: m.id })) } : {}),
        ...(np.pendingMail !== undefined ? { approvalMail: np.pendingMail } : {}),
        // What this browser last saw on the server: if the status moved on since (approved or
        // rejected by email, slot missed), the server keeps its status and we adopt it.
        ...(np.serverStatus ? { knownStatus: np.serverStatus } : {}),
      });
      const serverPost = res && res.post;
      savedAt.current[np.id] = Date.now();
      savedStatus.current[np.id] = serverPost ? serverPost.status : "";
      setPosts((ps) => ps.map((row) => {
        if (row.id !== np.id) return row;
        if (res && res.locked && serverPost) return fromServerPost(serverPost, row);
        if (!serverPost) return { ...row, synced: true, syncError: false };
        const kept = serverPost.status === apiStatus && (row.status === "scheduled" || row.status === "approved");
        const sent = { pendingMedia: undefined, pendingMail: undefined,
          ...(np.pendingMedia ? { media: serverPost.media || [], imageUrl: serverPost.imageUrl || row.imageUrl } : {}),
          ...(np.pendingMail !== undefined ? { approvalMail: serverPost.approvalMail || null } : {}) };
        return {
          ...row,
          ...sent,
          synced: true,
          syncError: false,
          serverStatus: serverPost.status,
          status: kept ? row.status : mapStatus(serverPost.status),
          approvedBy: serverPost.approvedBy || "",
          reviewNote: serverPost.reviewNote || "",
        };
      }));
      return true;
    } catch (_) {
      setPosts((ps) => ps.map((row) => (row.id === np.id ? { ...row, syncError: true } : row)));
      return false;
    } finally {
      pendingSaves.current.delete(np.id);
    }
  };

  const syncBatchImage = (batchId, imageUrl, imagePrompt, exceptId, altText) => {
    if (!batchId || !imageUrl) return;
    setPosts((ps) => ps.map((row) => {
      if (row.id === exceptId) return row;
      if (row.batchId !== batchId || row.uniqueForChannel || row.status === "posted") return row;
      if (row.imageUrl === imageUrl) return row;
      const shared = { ...row, imageUrl, imagePrompt: imagePrompt || row.imagePrompt, altText: altText ?? row.altText };
      persistPost(shared, "ai");
      return shared;
    }));
  };

  // Apply a Plan AI outline: new posts are created and queued for writing; existing posts
  // get only the fields the AI changed (and a queued rewrite when it asked for one); posts it
  // did not mention are never touched.
  const applyPlan = (incoming, share = true, sameDays = false, ask = "") => {
    if (!incoming) return { created: [], updated: [], deleted: [] };
    const pinFallback = pinnedDates[pinnedDates.length - 1] || dateDraft || todayIso();
    const stamp = "b_" + Date.now();
    const created = [];
    const updated = [];
    const revisions = [];
    const mail = incoming.approvalEmail || null;
    (incoming.posts || []).forEach((raw) => {
      if (raw.existing) {
        const ex = postsRef.current.find((p) => p.id === raw.id);
        if (!ex || isLocked(ex.status)) return;
        const next = {
          ...ex,
          ...(raw.date ? { date: raw.date } : {}),
          ...(raw.time ? { time: raw.time } : {}),
          ...(raw.channel ? { channel: raw.channel, channels: [raw.channel] } : {}),
          ...(raw.headline ? { headline: raw.headline } : {}),
          ...(raw.plan ? { plan: raw.plan } : {}),
          ...(mail ? { pendingMail: mail } : {}),
          status: keepEditableStatus(ex.status),
        };
        updated.push(next);
        if (raw.revision) revisions.push({ post: next, note: raw.revision });
        return;
      }
      const channel = String(raw.channel || (incoming.channels && incoming.channels[0]) || "linkedin").toLowerCase();
      const day = raw.date || pinFallback;
      const key = share ? normPlan((raw.headline || "") + " " + (raw.plan || "")) + (sameDays ? "" : "_" + day) : raw.id;
      const own = (raw.media || []).filter((m) => m && m.id);
      created.push({
        ...(own.length ? { pendingMedia: own, media: own.map((m) => ({ id: m.id, url: m.url, kind: "image" })) } : {}),
        ...(mail ? { pendingMail: mail } : {}),
        id: raw.id && String(raw.id).startsWith("v2_") ? raw.id : newPostId(),
        date: raw.date || pinFallback,
        time: raw.time || "09:00",
        channel,
        channels: [channel],
        headline: raw.headline || "Draft post",
        plan: raw.plan || raw.headline || "",
        caption: "",
        imagePrompt: own.length ? "" : raw.headline || "",
        imageUrl: own.length ? own[0].url || "" : "",
        batchId: stamp + "_" + key + (own.length ? "_" + own.map((m) => m.id).join("_") : ""),
        uniqueForChannel: !share,
        status: "draft",
        genState: "queued",
      });
    });
    const deleted = (incoming.deleteIds || []).filter((id) => postsRef.current.some((p) => p.id === id && !isLocked(p.status)));
    setPosts((prev) => {
      const byId = {};
      prev.forEach((p) => { byId[p.id] = p; });
      updated.forEach((u) => { byId[u.id] = u; });
      created.forEach((c) => { byId[c.id] = c; });
      return Object.values(byId);
    });
    deleted.forEach((id) => deletePost(id));
    if (incoming.rangeLabel || created.length) {
      setPlan({
        rangeLabel: incoming.rangeLabel || monthLabel(cal.year, cal.month),
        channels: incoming.channels || [...new Set(created.map((p) => p.channel))],
      });
    }
    const first = created[0] || updated[0];
    if (first && first.date) {
      const d = new Date(parseIsoDate(first.date));
      setCal({ year: d.getFullYear(), month: d.getMonth() });
      setDateDraft(first.date);
    }
    updated.filter((u) => !revisions.some((r) => r.post.id === u.id)).forEach(persistPost);
    if (created.length) fillPackages(created, { share, sameDays, ask });
    revisions.forEach((r) => fillPackages([r.post], { skipImage: true, revisionNote: r.note, share: false }));
    if (first) {
      setSelectedId(first.id);
      showMade(created, updated);
    }
    return { created, updated, deleted };
  };

  // Queue AI writing on the server (at most 2 AI calls at once, 5 posts per call, organisation-wide).
  // Posts sharing a batch (same content on several channels/days) are written once.
  const fillPackages = async (items, opts = {}) => {
    const skipImage = !!opts.skipImage;
    const revisionNote = String(opts.revisionNote || "").trim();
    const shareOpt = opts.share !== false;
    const sameDays = !!opts.sameDays;
    const seeds = (items || []).map((item) => (typeof item === "string" ? { id: item } : item)).filter((p) => p && p.id);
    if (!seeds.length) return;
    const groups = [];
    const used = new Set();
    seeds.forEach((p) => {
      if (used.has(p.id)) return;
      const pool = [...seeds, ...postsRef.current.filter((q) => !seeds.some((sd) => sd.id === q.id))];
      const mates = shareOpt && p.batchId && !p.uniqueForChannel
        ? pool.filter((q) => q.batchId === p.batchId && !q.uniqueForChannel && !isLocked(q.status))
        : [p];
      const ids = [...new Set([p.id, ...mates.map((m) => m.id)])];
      ids.forEach((id) => used.add(id));
      groups.push({ lead: p, ids });
    });
    // Several days on one brief: each day's writer is told it is one of a series, so the angle,
    // hook and image differ from the other days (unless the user asked for the same post).
    const dayVariedPlan = (lead) => {
      const base = lead.plan || lead.headline || "";
      if (sameDays || revisionNote || !lead.date) return base;
      const key = normPlan(base);
      const days = [...new Set(seeds.filter((s) => normPlan(s.plan || s.headline || "") === key && s.date).map((s) => s.date))].sort();
      if (days.length < 2) return base;
      return base + "\n\n[Series note: this brief is posted on " + days.length + " different days; this is day "
        + (days.indexOf(lead.date) + 1) + " of " + days.length + ". Take a fresh angle, hook and example, and a clearly different image concept from the other days.]";
    };
    const allIds = groups.flatMap((g) => g.ids);
    try {  // so we can tell them when a long batch is done while they are elsewhere
      if (allIds.length > 1 && "Notification" in window && window.Notification.permission === "default") window.Notification.requestPermission();
    } catch (_) { /* not supported */ }
    setPosts((ps) => ps.map((row) => (allIds.includes(row.id) ? { ...row, enriching: false, genState: "queued", genError: "" } : row)));
    const rows = allIds.map((id) => postsRef.current.find((r) => r.id === id) || seeds.find((r) => r.id === id)).filter(Boolean);
    await Promise.all(rows.map((r) => persistPost({ ...r, genState: "queued" })));
    try {
      await api.queueGeneration({
        interactive: !!revisionNote || seeds.length === 1,
        linkedinDirective: (commonAi && commonAi.channelDirectives && commonAi.channelDirectives.linkedin) || "",
        groups: groups.map(({ lead, ids }) => ({
          postIds: ids,
          plan: dayVariedPlan(lead),
          headline: lead.headline || "",
          channel: lead.channel || "linkedin",
          date: lead.date || "",
          revisionNote,
          existingCopy: revisionNote ? [lead.headline, lead.caption].filter(Boolean).join("\n\n") : "",
          skipImage: skipImage || !!(lead.pendingMedia && lead.pendingMedia.length),
          ask: opts.ask || "",
        })),
      });
      if (revisionNote) {
        setPosts((ps) => ps.map((row) => (row.id === seeds[0].id
          ? { ...row, copyChat: [...(row.copyChat || []), { id: "cpa_" + Date.now(), who: "ai", text: "Rewriting now. The caption updates here in a few seconds." }] }
          : row)));
      }
      refreshPosts();
    } catch (e) {
      const msg = e.message || "Could not queue the writer.";
      showToast(msg);
      if (/key saved|Accounts/i.test(msg)) setPage("accounts");
      setPosts((ps) => ps.map((row) => (allIds.includes(row.id) ? { ...row, genState: "failed", genError: msg } : row)));
    } finally {
      setCopyBusy((cur) => (allIds.includes(cur) ? "" : cur));
    }
  };

  const retryGeneration = async (ids) => {
    try {
      await api.retryGeneration({ postIds: ids });
      setPosts((ps) => ps.map((row) => (ids.includes(row.id) ? { ...row, genState: "queued", genError: "" } : row)));
      refreshPosts();
    } catch (e) {
      showToast(e.message || "Could not retry.");
    }
  };

  const pausedPosts = posts.filter((p) => p.genState === "paused");
  const [resumeBusy, setResumeBusy] = useState(false);
  const resumeGeneration = async (action) => {
    setResumeBusy(true);
    try {
      const r = await api.resumeGeneration(action);
      showToast(action === "new" ? `Cleared ${r.dropped} waiting job${r.dropped === 1 ? "" : "s"}. Start a new plan when ready.` : "Carrying on where it stopped.");
      refreshPosts();
    } catch (e) {
      showToast(e.message || "Could not continue.");
    } finally {
      setResumeBusy(false);
    }
  };

  // While anything is queued or being written, pull fresh copies from the server.
  const genActive = posts.some((p) => ["queued", "writing", "imaging"].includes(p.genState));
  useEffect(() => {
    if (!genActive) return undefined;
    const t = window.setInterval(() => { refreshPosts(); }, 2500);
    return () => window.clearInterval(t);
  }, [genActive, refreshPosts]);

  // Progress of each batch, and a pop-up (plus a browser notification when the tab is hidden)
  // when one finishes. Batches that finished before this page opened are not announced.
  const [batchProgress, setBatchProgress] = useState({ batches: [], tips: [] });
  const announcedRef = useRef(null);
  useEffect(() => {
    let stop = false;
    const load = async () => {
      try {
        const r = await api.generationProgress();
        if (stop || !r) return;
        const batches = r.batches || [];
        if (announcedRef.current === null) {
          announcedRef.current = new Set(batches.filter((b) => !b.active).map((b) => b.batch));
        }
        batches.filter((b) => !b.active && !announcedRef.current.has(b.batch)).forEach((b) => {
          announcedRef.current.add(b.batch);
          const text = `AI writing finished: ${b.done} of ${b.total} post${b.total === 1 ? "" : "s"} ready`
            + (b.failed ? `, ${b.failed} failed (${(b.codes || []).join(", ") || "see the posts"})` : "") + ".";
          showToast(text);
          try {
            if (typeof window !== "undefined" && "Notification" in window && window.Notification.permission === "granted" && document.hidden) {
              new window.Notification("Outreach Social", { body: text });
            }
          } catch (_) { /* browser notifications are a bonus */ }
        });
        setBatchProgress({ batches, tips: r.tips || [] });
      } catch (_) { /* progress is a convenience; the posts still update */ }
    };
    load();
    if (!genActive) return () => { stop = true; };
    const t = window.setInterval(load, 3000);
    return () => { stop = true; window.clearInterval(t); };
  }, [genActive]);

  const unpinDate = (key, e) => {
    if (e) {
      if (e.preventDefault) e.preventDefault();
      if (e.stopPropagation) e.stopPropagation();
    }
    if (!key) return;
    setFocusPostId("");
    setPinnedDates((prev) => {
      if (!prev.includes(key)) return prev;
      const next = prev.filter((d) => d !== key);
      setDateDraft(next[next.length - 1] || todayIso());
      setFocusDate((fd) => (fd === key ? (next[next.length - 1] || "") : fd));
      showToast("Unpinned " + dayLabel(key));
      return next;
    });
  };

  const pinDay = (key) => {
    if (!key) return;
    setFocusPostId("");
    setPinnedDates((prev) => {
      if (prev.includes(key)) {
        const next = prev.filter((d) => d !== key);
        setDateDraft(next[next.length - 1] || todayIso());
        setFocusDate((fd) => (fd === key ? (next[next.length - 1] || "") : fd));
        showToast("Unpinned " + dayLabel(key));
        return next;
      }
      setDateDraft(key);
      const d = new Date(parseIsoDate(key));
      setCal({ year: d.getFullYear(), month: d.getMonth() });
      showToast("Pinned " + dayLabel(key) + ". Write the post plan, then Generate.");
      return [...prev, key];
    });
  };

  const unpinDay = (key, e) => unpinDate(key, e);

  const handleDayOrPostClick = (key, postId, e) => {
    if (e && e.defaultPrevented) return;
    if (e && e.target && e.target.closest && e.target.closest("button[title='Delete post'], button[title='Click to unpin']")) {
      return;
    }
    if (dayClickTimerRef.current[key]) {
      clearTimeout(dayClickTimerRef.current[key]);
      delete dayClickTimerRef.current[key];
    }
    dayClickTimerRef.current[key] = setTimeout(() => {
      delete dayClickTimerRef.current[key];
      if (postId) setSelectedId(postId);
      if (pinnedDates.includes(key)) {
        unpinDate(key);
      } else {
        pinDay(key);
      }
    }, 220);
  };

  const handleDayOrPostDoubleClick = (key, postId, e) => {
    if (e) {
      if (e.preventDefault) e.preventDefault();
      if (e.stopPropagation) e.stopPropagation();
    }
    if (dayClickTimerRef.current[key]) {
      clearTimeout(dayClickTimerRef.current[key]);
      delete dayClickTimerRef.current[key];
    }
    openDayList(key);
  };

  const regenImage = async (p, note, look) => {
    if (!p || imageBusy) return;
    setImageBusy(p.id);
    startGenProgress([p.id], { kind: "image" });
    const change = String(note || "").trim();
    const prompt = [
      (p.imagePrompt || p.caption || p.headline || "").trim(),
      change ? ("Change requested: " + change + ". Keep the same people and place. No fake UI text, no invented logos.") : "",
    ].filter(Boolean).join(" ");
    try {
      const res = await api.generateImage({
        prompt,
        title: p.headline,
        theme: p.headline,
        ...(!p.imagePrompt || p.imagePrompt === p.headline ? { fromPost: true, caption: p.caption || "", channel: p.channel, change } : {}),
        ...(look && look.style ? { style: look.style } : {}),
        ...(look && look.quality ? { quality: look.quality } : {}),
        ...(look && look.aspectRatio ? { aspectRatio: look.aspectRatio } : {}),
        ...(look && typeof look.logo === "boolean" ? { logo: look.logo } : {}),
      });
      if (res && res.imageUrl) {
        if (res.warning) showToast(res.warning);
        const aiTurn = change
          ? { id: "ima_" + Date.now(), who: "ai", text: "Done — new image is in the preview." }
          : null;
        const next = {
          ...p,
          imageUrl: res.imageUrl,
          imagePrompt: res.imagePrompt || res.prompt || prompt,
          altText: res.altText ?? p.altText,
          imageChat: aiTurn ? [...(p.imageChat || []), aiTurn] : (p.imageChat || []),
          status: keepEditableStatus(p.status),
        };
        setPosts((ps) => ps.map((row) => {
          if (row.id === p.id) return next;
          if (!p.uniqueForChannel && !wantsPerChannelDiff(change) && p.batchId && row.batchId === p.batchId && !row.uniqueForChannel && row.status !== "posted") {
            const shared = { ...row, imageUrl: next.imageUrl, imagePrompt: next.imagePrompt, altText: next.altText, status: keepEditableStatus(row.status) };
            persistPost(shared, "ai");
            return shared;
          }
          return row;
        }));
        persistPost(next, "ai");
        finishGenProgress([p.id]);
        if (!res.warning) showToast("New picture ready.");
        if (p.batchId && !p.uniqueForChannel && !wantsPerChannelDiff(change)) {
          syncBatchImage(p.batchId, next.imageUrl, next.imagePrompt, p.id, next.altText);
        }
      } else {
        failGenProgress([p.id]);
        showToast((res && res.warning) || "Image generation failed.");
      }
    } catch (e) {
      failGenProgress([p.id]);
      showToast(e.message || "Image generation failed.");
    } finally {
      setImageBusy("");
    }
  };

  const sendImageChat = async (p) => {
    const text = String((imageNote && imageNote[p.id]) || "").trim();
    if (!text || !p || imageBusy === p.id) return;
    setImageNote((m) => ({ ...m, [p.id]: "" }));
    const split = wantsPerChannelDiff(text);
    const userTurn = { id: "im_" + Date.now(), who: "user", text };
    const nextChat = [...(p.imageChat || []), userTurn];
    const seeded = { ...p, imageChat: nextChat, uniqueForChannel: p.uniqueForChannel || split, status: keepEditableStatus(p.status) };
    setPosts((ps) => ps.map((row) => (row.id === p.id ? seeded : row)));
    await regenImage(seeded, text);
  };

  // preset: one of the one-click changes (Shorten, Add hashtags...) instead of the typed request.
  const sendCopyChat = (p, preset) => {
    const text = String(preset || (copyNote && copyNote[p.id]) || "").trim();
    if (!text || !p || copyBusy === p.id || p.enriching) return;
    if (!preset) setCopyNote((m) => ({ ...m, [p.id]: "" }));
    const split = wantsPerChannelDiff(text);
    const userTurn = { id: "cp_" + Date.now(), who: "user", text };
    const nextChat = [...(p.copyChat || []), userTurn];
    const seeded = { ...p, copyChat: nextChat, uniqueForChannel: p.uniqueForChannel || split, status: keepEditableStatus(p.status) };
    setCopyBusy(p.id);
    setPosts((ps) => ps.map((row) => (row.id === p.id ? seeded : row)));
    fillPackages([seeded], { skipImage: true, revisionNote: text, share: !split && !p.uniqueForChannel });
  };

  // Hand edits go straight to the server (PATCH), which keeps a version for undo and marks
  // the post "edited by you". A content edit also takes the post out of its shared batch, so
  // later changes to the other channels' copy leave this one alone.
  const editPostFields = async (id, changes) => {
    const row = postsRef.current.find((p) => p.id === id);
    if (!row || isLocked(row.status)) return false;
    const contentEdit = ["headline", "caption", "imageUrl", "imagePrompt", "media"].some((k) => k in changes);
    const body = {};
    if ("headline" in changes) body.title = changes.headline;
    if ("caption" in changes) body.copy = changes.caption;
    if ("imageUrl" in changes) body.imageUrl = changes.imageUrl;
    if ("imagePrompt" in changes) body.imagePrompt = changes.imagePrompt;
    if ("channel" in changes) body.channel = changes.channel;
    if ("altText" in changes) body.altText = changes.altText;
    if ("firstComment" in changes) body.firstComment = changes.firstComment;
    if ("media" in changes) body.media = (changes.media || []).map((m) => (m.id ? { id: m.id, alt: m.alt } : { url: m.url, alt: m.alt }));
    if ("trackLinks" in changes) body.trackLinks = changes.trackLinks;
    if ("channelOptions" in changes) body.channelOptions = changes.channelOptions;
    if ("date" in changes || "time" in changes) {
      body.date = changes.date || row.date;
      body.time = changes.time || row.time || "09:00";
    }
    const local = { ...changes };
    if (typeof local.imageUrl === "string" && local.imageUrl.startsWith("data:")) delete local.imageUrl;
    if ("channel" in changes) local.channels = [changes.channel];
    if ("media" in changes) {
      const first = (changes.media || []).find((m) => m.kind === "image");
      local.imageUrl = first ? first.url : "";
    }
    setPosts((ps) => ps.map((p) => (p.id === id
      ? { ...p, ...local, ...(contentEdit ? { uniqueForChannel: true, editedByUser: true } : {}) }
      : p)));
    if (!row.synced || row.syncError) {
      if (!(await persistPost(row))) {
        showToast("Not saved: the server is not reachable. Try again in a moment.");
        return false;
      }
    }
    pendingSaves.current.add(id);
    try {
      const res = await api.editPost(id, body);
      if (res && res.post && (row.status === "scheduled" || row.status === "approved") && res.post.status === "awaiting_approval") {
        showToast("Changed after approval, so it needs approving again.");
      } else {
        showToast(savedNotice(changes, { accounts, post: { ...row, ...(res?.post || {}) }, testMode: Boolean(extras?.testMode?.on) }));
      }
      if (res && res.post) {
        setPosts((ps) => ps.map((p) => (p.id === id
          ? { ...fromServerPost(res.post, p), ...(contentEdit ? { uniqueForChannel: true } : {}) }
          : p)));
      }
      return true;
    } catch (e) {
      showToast(e.message || "Could not save the change.");
      // Put the server copy back (the row must not count as mid-save for that refresh).
      pendingSaves.current.delete(id);
      refreshPosts();
      return false;
    } finally {
      pendingSaves.current.delete(id);
    }
  };

  const restoreVersion = async (id, versionId) => {
    pendingSaves.current.add(id);
    try {
      const res = await api.restorePostVersion(id, versionId);
      if (res && res.post) setPosts((ps) => ps.map((p) => (p.id === id ? { ...fromServerPost(res.post, p), uniqueForChannel: true } : p)));
      showToast("Earlier version restored.");
      return true;
    } catch (e) {
      showToast(e.message || "Could not restore that version.");
      return false;
    } finally {
      pendingSaves.current.delete(id);
    }
  };

  const revertTouched = (id, patch) => {
    setPosts((ps) => ps.map((p) => (p.id === id ? { ...p, ...patch, status: keepEditableStatus(p.status) } : p)));
  };

  const deletePost = async (id) => {
    if (!id) return;
    const removed = posts.find((p) => p.id === id);
    setPosts((ps) => ps.filter((p) => p.id !== id));
    setSelectedId((cur) => (cur === id ? "" : cur));
    setExpandedApprovalId((cur) => (cur === id ? "" : cur));
    setFocusPostId((cur) => (cur === id ? "" : cur));
    try {
      await api.deletePost(id);
      showToast("Post deleted.");
    } catch (e) {
      if (/not found/i.test(e.message || "")) {
        showToast("Post deleted.");
        return;
      }
      if (removed) setPosts((ps) => (ps.some((p) => p.id === id) ? ps : [...ps, removed]));
      showToast("Could not delete on the server: " + (e.message || "error"));
    }
  };

  const approveOne = async (p, opts = {}) => {
    if (!p || isLocked(p.status)) return { ok: false, reason: "posted" };
    if (!opts.batch && publishing) return { ok: false, reason: "busy" };
    const ch = String(p.channel || "linkedin").toLowerCase();
    if (!connected.some((a) => String(a.platform || "").toLowerCase() === ch)) {
      if (!opts.quiet) {
        setPage("accounts");
        showToast("Connect " + ch + " first.");
      }
      return { ok: false, reason: "connect", channel: ch };
    }
    if (!opts.batch) setPublishing(p.id);
    try {
      const dueMs = postDueMs(p);
      const nowMs = Date.now();
      // Future slot: store as approved; the server publishes it at the due time,
      // even with this tab closed.
      if (dueMs > nowMs + 60000) {
        const next = { ...p, status: "scheduled", lastError: "" };
        setPosts((ps) => ps.map((row) => (row.id === p.id ? next : row)));
        const saved = await persistPost(next);
        if (!saved) {
          setPosts((ps) => ps.map((row) => (row.id === p.id ? { ...row, status: p.status } : row)));
          if (!opts.quiet) showToast("Could not schedule — the server did not save it. Try again.");
          return { ok: false, reason: "save" };
        }
        if (savedStatus.current[p.id] === "awaiting_approval") {
          if (!opts.quiet) showToast("This post changed while it was being approved. Check it and approve it again.");
          return { ok: false, reason: "review" };
        }
        if (!opts.quiet) showToast("Approved. Goes live " + dayLabel(p.date) + " " + (p.time || "09:00") + ".");
        return { ok: true, status: "scheduled" };
      }
      if (!(await persistPost({ ...p, status: "approved" }))) {
        if (!opts.quiet) showToast("Could not reach the server. Nothing was posted.");
        return { ok: false, reason: "save" };
      }
      setPosts((ps) => ps.map((row) => (row.id === p.id ? { ...row, status: "publishing" } : row)));
      const res = await api.publishPost(p.id, {
        title: p.headline,
        copy: p.caption,
        channels: p.channels || [p.channel],
        imageUrl: p.imageUrl,
      });
      const ok = !!(res && res.status === "ok");
      setPosts((ps) => ps.map((row) => (row.id === p.id
        ? (res && res.post ? fromServerPost(res.post, row) : { ...row, status: ok ? "posted" : "failed" })
        : row)));
      if (!opts.quiet) {
        if (res && res.alreadyPublished) showToast("Already posted.");
        else if (ok && res.allOk === false) showToast("Posted, but some channels failed: " + (res.error || "see the post"));
        else showToast(ok ? "Posted." : "Publish failed: " + ((res && res.error) || "check Accounts"));
      }
      return { ok, status: ok ? "posted" : "failed", reason: ok ? undefined : "publish" };
    } catch (e) {
      // 409: someone else (the background publisher or another tab) is posting it right now.
      refreshPosts();
      if (!opts.quiet) showToast(/already being published|just published/i.test(e.message || "") ? "Already posting — refreshing." : "Publish failed: " + (e.message || "error"));
      return { ok: false, reason: "error", message: e.message };
    } finally {
      if (!opts.batch) setPublishing("");
    }
  };

  const updateSchedule = async (id, { date, time, postNow }) => {
    const nextDate = String(date || "").trim();
    const nextTime = String(time || "09:00").trim() || "09:00";
    if (!id || !nextDate) return;
    const row = posts.find((p) => p.id === id);
    if (!row || isLocked(row.status)) return;

    if (postNow || isPastSlot(nextDate, nextTime)) {
      const next = { ...row, date: nextDate, time: nextTime, status: keepEditableStatus(row.status) };
      setPosts((ps) => ps.map((p) => (p.id === id ? next : p)));
      await persistPost(next);
      showToast("Time already passed — posting now…");
      await approveOne(next, { quiet: false });
      return;
    }

    // Moving a draft only changes its date; approving is a separate, explicit step.
    const next = { ...row, date: nextDate, time: nextTime, status: row.status === "failed" ? "draft" : row.status };
    setPosts((ps) => ps.map((p) => (p.id === id ? next : p)));
    const saved = await persistPost(next);
    showToast(saved
      ? "Moved to " + dayLabel(nextDate) + " " + nextTime + (needsAction(next.status) ? " — approve it to schedule."
        : (row.status === "approved" || row.status === "scheduled") && (row.date !== nextDate || row.time !== nextTime) ? " — it needs approving again." : ".")
      : "Moved here, but the server did not save it yet. Will retry.");
  };

  // Publishing happens on the server (background loop, every minute) so it works with no
  // tab open. This loop only pulls fresh status and retries rows that failed to save.
  useEffect(() => {
    let busy = false;
    const tick = async () => {
      if (busy) return;
      busy = true;
      try {
        // Rows the server has never confirmed. Only after one refresh, so rows that already
        // exist on the server are adopted from it instead of overwriting it.
        const unsynced = refreshedOnce.current
          ? (postsRef.current || []).filter((p) => p && (p.syncError || !p.synced) && !p.enriching
            && !isLocked(p.status) && !pendingSaves.current.has(p.id))
          : [];
        for (const p of unsynced) {
          await persistPost(p);
        }
        const changed = await refreshPosts();
        if (changed && changed.length) {
          const posted = changed.filter((p) => p.status === "posted").length;
          const failed = changed.filter((p) => p.status === "failed").length;
          const bits = [];
          if (posted) bits.push(posted + " post" + (posted === 1 ? "" : "s") + " went live");
          if (failed) bits.push(failed + " failed — open Post approve");
          showToast(bits.join(" · ") + ".");
        }
      } finally {
        busy = false;
      }
    };
    tick();
    const id = window.setInterval(tick, 30000);
    const onFocus = () => tick();
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("focus", onFocus);
    };
  }, [refreshPosts]);

  const approveAllDrafts = async (onlyChannel) => {
    const pool = typeof onlyChannel === "string" ? posts.filter((p) => p.channel === onlyChannel) : posts;
    const batch = approvalBatch(pool.filter((p) => !queueProgress(p)), { isBlocked: blocked, dueMs: postDueMs });
    const list = batch.ready;
    if (!list.length) {
      showToast(batch.skipped ? "No draft can be approved yet. Fix the text on each one first." : "No drafts to approve.");
      return;
    }
    if (!window.confirm(approvalQuestion(batch, Boolean(extras && extras.testMode && extras.testMode.on)))) return;
    await approveEach(list, batch.skipped);
  };
  // The approve menu's choice: missed posts come with their new date and time.
  const approvePicked = (picked) => approveEach(picked.map(({ id, date, time }) => {
    const p = posts.find((x) => x.id === id);
    return p && date ? { ...p, date, time, status: "draft" } : p;
  }).filter(Boolean));
  const approveEach = async (list, skipped = 0) => {
    setPublishing("all");
    const missing = [];
    let okCount = 0;
    let failCount = 0;
    for (const p of list) {
      const res = await approveOne(p, { batch: true, quiet: true });
      if (res && res.ok) okCount += 1;
      else if (res && res.reason === "connect") {
        if (!missing.includes(res.channel)) missing.push(res.channel);
      } else failCount += 1;
    }
    setPublishing("");
    if (missing.length) {
      setPage("accounts");
      showToast("Approved " + okCount + ". Connect " + missing.join(", ") + " for the rest.");
    } else if (failCount) {
      showToast("Approved " + okCount + ". " + failCount + " failed — check Accounts or try again.");
    } else {
      showToast(okCount + " draft" + (okCount === 1 ? "" : "s") + " approved." + (skipped ? " " + skipped + " left out: fix the text first." : ""));
    }
  };
  const bulkReady = approvalBatch(posts.filter((p) => !queueProgress(p)), { isBlocked: blocked }).ready.length;

  // What the open screen shows, sent with every question to the assistant so it plans on the real calendar.
  const workspaceNow = () => {
    const live = (accounts || []).filter((a) => a && a.status === "connected").map((a) => String(a.platform || "").toLowerCase()).filter((c) => CHANNELS.some((x) => x.id === c));
    return {
      screen: workflowsOpenNow() ? WORKFLOWS_HEADER[0] : (topTitle?.[0] || ""),
      posts: posts.map((p) => ({ id: p.id, date: p.date, time: p.time, channel: p.channel, headline: p.headline, caption: p.id === focusPostId ? p.caption : "", status: p.status, editedByUser: !!p.editedByUser })),
      pinnedDates,
      channels: [...new Set(live)].length === 1 ? [...new Set(live)] : [], // with several networks connected the AI picks, and the card shows which
      focusPostId: focusPostId || "",
    };
  };

  // The person pressed "Write these posts" on the assistant's outline: put it on the calendar and start the writing.
  const applyOutline = async (incoming, text = "") => {
    const result = applyPlan(incoming, !wantsPerChannelDiff(text), wantsSameAcrossDays(text), incoming.ask || text);
    const bits = [];
    const nets = [...new Set(result.created.map((p) => p.channel))];
    const each = nets.length > 1 ? " (" + nets.map((c) => result.created.filter((p) => p.channel === c).length + " on " + channelTitle(c)).join(", ") + ")" : "";
    if (result.created.length) bits.push("Added " + result.created.length + " post" + (result.created.length === 1 ? "" : "s") + each + (incoming.cappedAt ? " (the first " + incoming.cappedAt + "; ask again for the rest)" : "") + ". The captions and images are being written a few at a time, and each post waits for your approval.");
    if (result.updated.length) bits.push("Updated " + result.updated.length + " post" + (result.updated.length === 1 ? "" : "s") + ".");
    if (result.deleted.length) bits.push("Removed " + result.deleted.length + " post" + (result.deleted.length === 1 ? "" : "s") + ".");
    return bits.join(" ") || "Nothing needed changing.";
  };


  const closeApprovals = () => {
    setApprovalOpen(false);
    setExpandedApprovalId("");
    setApprovalTargetDate("");
  };

  // Day list: the whole day, every channel and status, nothing opened yet.
  const openDayList = (targetDate) => {
    setApprovalTargetDate(targetDate);
    setExpandedApprovalId("");
    setApprovalScope({ scope: "all" });
    setApprovalOpen(true);
  };

  const openApprovals = (id, targetDate) => {
    if (pluginLocked) {
      showToast("Choose a plan or buy a top-up to unlock Social.");
      return;
    }
    const target = id ? posts.find((p) => p.id === id) : null;
    setApprovalScope({ scope: target && !needsAction(target.status) ? "all" : "waiting" });
    if (id) {
      setSelectedId(id);
      setExpandedApprovalId(id);
      const post = posts.find((p) => p.id === id);
      if (post && post.date) {
        setApprovalTargetDate(post.date);
      } else if (targetDate) {
        setApprovalTargetDate(targetDate);
      }
    } else if (targetDate) {
      setApprovalTargetDate(targetDate);
      const firstPostOnDate = posts.find((p) => p.date === targetDate);
      if (firstPostOnDate) {
        setSelectedId(firstPostOnDate.id);
        setExpandedApprovalId(firstPostOnDate.id);
      }
    }
    setApprovalOpen(true);
  };

  const cta = (() => {
    if (drafts.length) return { label: drafts.length + " need" + (drafts.length === 1 ? "s" : "") + " review", disabled: false, action: () => openApprovals(selectedId), tone: "approve" };
    if (readyToSend.length) {
      return { label: publishing ? "Posting…" : "Post scheduled", disabled: !!publishing, action: () => openApprovals(readyToSend[0].id), tone: "go" };
    }
    return { label: "Generate a draft", disabled: true, action: null, tone: "idle" };
  })();

  const statusColor = (s) => {
    if (s === "posted") return C.teal;
    if (s === "failed" || s === "rejected" || s === "missed") return C.red;
    if (s === "approved" || s === "scheduled" || s === "publishing") return C.green;
    return C.amber;
  };

  const statusLabel = (s) => {
    if (s === "posted") return "Posted";
    if (s === "publishing") return "Publishing…";
    if (s === "failed") return "Failed";
    if (s === "rejected") return "Rejected";
    if (s === "missed") return "Approval missed";
    if (s === "scheduled") return "Scheduled";
    if (s === "approved") return "Approved";
    return "Waiting";
  };

  const reviewList = posts.slice().sort((a, b) => {
    const rank = (s) => (s === "posted" ? 2 : (s === "scheduled" || s === "approved" || s === "publishing" ? 1 : 0));
    const d = rank(a.status) - rank(b.status);
    if (d) return d;
    return String(a.date || "").localeCompare(String(b.date || ""));
  });
  const waitingList = reviewList.filter((p) => needsAction(p.status));
  const doneList = reviewList.filter((p) => !needsAction(p.status));

  const applyImageToBatch = (p) => {
    if (!p || !p.imageUrl || !p.batchId) {
      showToast("Generate an image on this draft first.");
      return;
    }
    syncBatchImage(p.batchId, p.imageUrl, p.imagePrompt, null, p.altText);
    showToast("Same image applied to every channel in this set.");
  };

  const connectOauth = async (plat) => {
    setConnecting(plat);
    try {
      const res = await api.startSocialOauth(plat, window.location.origin);
      if (!res?.authUrl) {
        const err = res?.error || "";
        setPage("accounts");
        showToast(
          err.includes("not configured") || err.includes("Client ID")
            ? "Paste Client ID + Secret in OAuth app below, Save app, then Connect."
            : err || "Connect failed. Save Client ID + Secret first."
        );
        return;
      }
      const popup = window.open(res.authUrl, "aivhub-oauth-" + plat, "width=620,height=780");
      if (!popup) window.location.href = res.authUrl;
    } catch (e) {
      setPage("accounts");
      showToast(e.message || "Connect failed");
    } finally {
      setConnecting("");
    }
  };

  const disconnectAccount = async (id) => {
    try {
      const res = await api.deleteSocialAccount(id);
      const n = (res && res.keptPosts) || 0;
      showToast(n ? `Account disconnected. ${n} approved post${n === 1 ? " was" : "s were"} set to go out from it: pick another account on ${n === 1 ? "it" : "them"}.` : "Account disconnected.");
      refreshAccounts();
      if (n) refreshPosts();
    } catch (e) {
      showToast(e.message || "Remove failed");
    }
  };

  const makeDefaultAccount = async (id) => {
    try {
      const res = await api.makeDefaultSocialAccount(id);
      showToast("Default account changed." + keptNote(res));
      refreshAccounts();
      if (res && res.keptPosts) refreshPosts();
    } catch (e) {
      showToast(e.message || "Could not change the default account.");
    }
  };

  // Calendar holds the Overview above it, and Insights holds the Reports panel: both open at the top.
  useEffect(() => {
    const target = { overview: "ov-anchor", plan: "ov-anchor", insights: "insights-main", reports: "insights-main" }[page];
    if (!target) return undefined;
    const t = window.setTimeout(() => { const el = document.getElementById(target); if (el && el.scrollIntoView) el.scrollIntoView({ block: "start" }); }, 80);
    return () => window.clearTimeout(t);
  }, [page, approvalOpen]);
  const goPage = (id) => {
    if (pluginLocked && id !== "subscription") { showToast("Choose a plan or buy a top-up to unlock Social."); return; }
    setApprovalOpen(false);
    setPage(id);
  };
  const shellRef = useRef(null);
  useAutoFoldSidebar("(min-width: 821px) and (max-width: 1180px)");
  useLayoutEffect(() => {
    const root = shellRef.current;
    if (!root) return undefined;
    const hdr = root.querySelector("[data-wf-anchor]");
    if (!hdr) return undefined;
    const sync = () => {
      const h = hdr.getBoundingClientRect().height;
      if (h > 0) root.style.setProperty("--social-head-h", `${h}px`);
      root.toggleAttribute("data-tight", hdr.clientWidth < 640);
    };
    sync();
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(sync);
    ro.observe(hdr);
    return () => ro.disconnect();
  }, []);
  const [assistantOpen, setAssistantOpen] = usePanelOpen("social", () => (typeof window !== "undefined" ? window.innerWidth > 820 : true)); // the AI assistant panel beside the page; stays as it was over a refresh
  const [assistantSeed, setAssistantSeed] = useState(null);
  const openAiWithPrompt = (text) => {
    setAssistantSeed({ id: Date.now(), text });
    setAssistantOpen(true);
  };
  const [planView, setPlanView] = useState(() => (assistantOpen ? "carousel" : "calendar"));
  const [deckCtx, setDeckCtx] = useState(null);
  const brandKit = useBrandKit();
  const [deckOpenId, setDeckOpenId] = useState("");
  useEffect(() => {
    if (assistantOpen) setPlanView("carousel");
  }, [assistantOpen]);
  // Closing the chat keeps the carousel (and an open post) where it is; only the Calendar switch leaves it.
  const [phoneDeck, setPhoneDeck] = useState(false); // on a phone the carousel opens only to show posts the chat just made
  const showDeck = !pluginLocked && !approvalOpen && (!phone || phoneDeck) && planView === "carousel" && (page === "plan" || page === "overview");
  useEffect(() => {
    if (showDeck) return;
    setDeckCtx(null);
    setDeckOpenId("");
    setFocusPostId("");
  }, [showDeck]);
  const pickDeck = useCallback((ctx) => {
    setDeckCtx(ctx);
    setFocusPostId(ctx && ctx.type === "post" ? ctx.postId : "");
  }, []);
  const madeKey = "aivhub.social.made." + (operator?.org_id || "");
  const [made, setMade] = useState(() => {
    try { return { ...NO_MADE, ...JSON.parse(sessionStorage.getItem(madeKey) || "{}") }; } catch (_) { return NO_MADE; }
  });
  const saveMade = (next) => {
    setMade(next);
    try { sessionStorage.setItem(madeKey, JSON.stringify(next)); } catch (_) { /* the highlight is lost on a refresh */ }
  };
  const markSeen = (id) => { if (made.ids.includes(id) && !made.seen.includes(id)) saveMade({ ...made, seen: [...made.seen, id] }); };
  // The chat's posts are watched being made in the carousel. A post already open there stays open while it is rewritten.
  const showMade = (created, updated) => {
    const next = nextMade(made, { created, updated }, postsRef.current);
    const stay = showDeck && !created.length && updated.some((p) => p.id === deckOpenId);
    saveMade(stay ? { ...next, seen: [deckOpenId] } : next);
    if (stay) return;
    if (deckHidden.some((id) => next.ids.includes(id))) saveHidden(deckHidden.filter((id) => !next.ids.includes(id)));
    const nets = [...new Set([...created, ...updated].map((p) => p.channel))];
    setDeckOpenId("");
    pickDeck(nets.length === 1 ? { type: "channel", channel: nets[0] } : null);
    setApprovalOpen(false);
    setPlanView("carousel");
    setPhoneDeck(true);
    setPage("plan");
    if (window.innerWidth <= 820) setAssistantOpen(false); // there the chat covers the page
  };
  const deckOpenPost = deckOpenId ? posts.find((x) => x.id === deckOpenId) || null : null;
  const hiddenKey = "aivhub.social.deckHidden." + (operator?.org_id || "") + ":" + (operator?.id || operator?.username || "me");
  const [deckHidden, setDeckHidden] = useState(() => {
    try { return JSON.parse(localStorage.getItem(hiddenKey) || "[]"); } catch (_) { return []; }
  });
  const saveHidden = (next) => {
    setDeckHidden(next);
    try { localStorage.setItem(hiddenKey, JSON.stringify(next)); } catch (_) { /* storage full or blocked */ }
  };
  const hideFromDeck = (p) => {
    saveHidden([...deckHidden.filter((id) => id !== p.id), p.id]);
    if (deckCtx && deckCtx.postId === p.id) pickDeck({ type: "channel", channel: p.channel });
  };
  const switchView = (v) => {
    if (v === "calendar") { setPlanView("calendar"); setPhoneDeck(false); return; }
    setPlanView("carousel");
    if (!assistantOpen) setAssistantOpen(true);
    if (page !== "plan" && page !== "overview") goPage("plan");
  };
  const viewSwitch = phone && !showDeck ? null : <ViewSwitch value={showDeck ? "carousel" : "calendar"} onChange={switchView} />;
  const [pendingOpen, setPendingOpen] = useState(() => {
    const id = window.__aivhubOpenPost || "";
    window.__aivhubOpenPost = "";
    return id;
  });
  useEffect(() => {
    const on = (e) => { window.__aivhubOpenPost = ""; setPendingOpen(String((e.detail && e.detail.id) || "")); };
    window.addEventListener("aivhub:social-open-post", on);
    return () => window.removeEventListener("aivhub:social-open-post", on);
  }, []);
  useEffect(() => {
    if (!pendingOpen || phone) return;
    const p = posts.find((x) => x.id === pendingOpen);
    if (!p) return;
    setPendingOpen("");
    if (deckHidden.includes(p.id)) saveHidden(deckHidden.filter((id) => id !== p.id));
    setApprovalOpen(false);
    switchView("carousel");
    pickDeck({ type: "post", element: "post", channel: p.channel, postId: p.id });
    setDeckOpenId(p.id);
  });
  const deckHandleFor = (p) => (sentAs(p, String(p.channel || "").toLowerCase()) || accountFor(accounts, p.channel, p) || {}).handle;
  const postNowFromDeck = (p) => {
    if (!window.confirm("Post this now? It goes out straight away instead of at " + dayLabel(p.date) + " " + (p.time || "09:00") + ".")) return;
    updateSchedule(p.id, { date: p.date, time: p.time, postNow: true });
  };
  const deleteFromDeck = (id) => {
    if (!window.confirm("Delete this post? It will leave the schedule.")) return;
    setDeckOpenId("");
    setDeckCtx(null);
    deletePost(id);
  };
  const toggleBrand = (p) => {
    if (!brandKit || !brandKit.enabled) { goPage("theme"); return; }
    editPostFields(p.id, { channelOptions: { ...(p.channelOptions || {}), _brand: { off: !brandOffFor(p) } } });
  };
  const placeLogo = async (p, place, scope) => {
    const own = ((p.channelOptions || {})._brand || {}).logo;
    if (scope === "post") return editPostFields(p.id, { channelOptions: { ...(p.channelOptions || {}), _brand: { logo: place } } });
    await api.saveNetworkLogo(p.channel, place);
    window.dispatchEvent(new Event("aivhub:brand-kit"));
    if (own && !(await editPostFields(p.id, { channelOptions: { ...(p.channelOptions || {}), _brand: { logo: null } } }))) return false;
    showToast(place ? `Logo saved for all ${channelTitle(p.channel)} posts.` : `${channelTitle(p.channel)} posts use your usual logo spot again.`);
    return true;
  };
  const runDeckAction = (a, send) => {
    if (a.ask && a.fresh) {
      pickDeck(deckCtx ? { type: "channel", channel: deckCtx.channel } : null);
      openAiWithPrompt(a.ask);
      return;
    }
    if (a.ask) { send(a.ask); return; }
    const p = deckCtx && deckCtx.postId ? posts.find((x) => x.id === deckCtx.postId) : null;
    if (a.run === "approve" && p) approveOne(p);
    else if (a.run === "redraw" && p) regenImage(p);
    else if (a.run === "approveChannel" && deckCtx) approveAllDrafts(deckCtx.channel);
    else if (a.run === "brandToggle" && p) toggleBrand(p);
    else if (a.run === "brandLook") goPage("theme");
  };
  // Leaving the full-screen assistant for another page docks it in the right corner, so the chat carries on beside the page.
  const lastPage = useRef(page);
  useEffect(() => {
    if (lastPage.current === "assistant" && page !== "assistant" && assistantHasChat("social") && window.innerWidth > 820) setAssistantOpen(true);
    lastPage.current = page;
  }, [page]);
  // The Social assistant's buttons: open a page.
  useEffect(() => {
    const on = (e) => {
      const d = e.detail || {};
      if (d.page) goPage(d.page);
    };
    window.addEventListener("aivhub:social-goto", on);
    return () => window.removeEventListener("aivhub:social-goto", on);
  });
  const retryFromOverview = async (id) => {
    const row = posts.find((p) => p.id === id);
    if (row) {
      await approveOne(row);
      return;
    }
    setPublishing(id);
    try {
      const res = await api.publishPost(id, {});
      showToast(res && res.status === "ok" ? "Posted." : "Publish failed: " + ((res && res.error) || "check Accounts"));
    } catch (e) {
      showToast("Publish failed: " + (e.message || "error"));
    } finally {
      setPublishing("");
      refreshPosts();
    }
  };
  const navGroups = [
    { label: "Posts", items: [
      { id: "plan", label: "Post calendar", short: "Calendar", icon: CalendarDays, active: (page === "plan" || page === "overview") && !approvalOpen, locked: pluginLocked, onClick: () => goPage("plan") },
      { id: "approvals", label: "Posts to approve", icon: Check, active: approvalOpen, locked: pluginLocked, count: drafts.length || null, onClick: () => openApprovals() },
      { id: "insights", label: "Results & ideas", short: "Results", icon: BarChart3, active: (page === "insights" || page === "reports" || page === "audience" || page === "listening") && !approvalOpen, locked: pluginLocked, onClick: () => goPage("insights"),
        children: [
          { id: "insights", label: "Post results", icon: BarChart3, title: "How your published posts did, and reports to share", active: (page === "insights" || page === "reports") && !approvalOpen, onClick: () => goPage("insights") },
          { id: "audience", label: "Audience & ideas", icon: Users, title: "Who you are talking to, and what to post about", active: page === "audience" && !approvalOpen, onClick: () => goPage("audience") },
          { id: "listening", label: "Mentions", icon: Ear, title: "Public posts that mention your brand, products or competitors", active: page === "listening" && !approvalOpen, onClick: () => goPage("listening") },
        ] },
      { id: "library", label: "Library", icon: ImageIcon, active: (page === "media" || page === "import") && !approvalOpen, locked: pluginLocked, onClick: () => goPage("media"),
        children: [
          { id: "media", label: "Pictures & videos", icon: ImageIcon, title: "Your saved pictures and videos, ready to use in posts", active: page === "media" && !approvalOpen, onClick: () => goPage("media") },
          { id: "import", label: "Import posts", icon: Upload, title: "Add many posts at once from a CSV or Excel file", active: page === "import" && !approvalOpen, onClick: () => goPage("import") },
        ] },
    ] },
  ];
  // Plan 13: the setup pages sit under one Settings entry at the bottom of the menu; the AI Assistant is the header's button.
  const settingsItems = [
    { id: "accounts", label: "Social accounts", icon: Plug, title: "The social accounts your posts go out on", active: page === "accounts" && !approvalOpen, locked: pluginLocked, onClick: () => goPage("accounts") },
    { id: "theme", label: "Brand look", icon: Palette, title: "Your logo, colours and what your business does, used in every post", active: page === "theme" && !approvalOpen, locked: pluginLocked, onClick: () => goPage("theme") },
    { id: "workflows", label: "Workflows", icon: Workflow, title: "When a post goes live or something else happens, do something automatically", locked: pluginLocked,
      onClick: () => { if (pluginLocked) { showToast("Choose a plan or buy a top-up to unlock Social."); return; } openWorkflows({ from: "social", event: "post.published" }); } },
    { id: "subscription", label: "Plan & credits", icon: Wallet, title: "Your Social plan and credits", active: page === "subscription" && !approvalOpen, onClick: () => { setApprovalOpen(false); setPage("subscription"); } },
  ];
  const topTitles = {
    overview: ["Post calendar", "Plan posts with the AI, see what needs you and what goes out next, and publish."],
    insights: ["Post results", "How your published posts did, and reports to share with clients or your manager."],
    reports: ["Post results", "How your published posts did, and reports to share with clients or your manager."],
    listening: ["Mentions", "Public posts that mention your brand, products or competitors."],
    media: ["Pictures & videos", "Pictures and videos to reuse in posts."],
    import: ["Import posts", "Add many posts at once from a CSV or Excel file."],
    assistant: ["AI Assistant", "Ask in plain words. It reads your posts, results and accounts, and plans, rewrites and moves posts for you to confirm, and nothing is added until you press the button."],
    plan: ["Post calendar", "Plan posts with the AI, see what needs you and what goes out next, and publish."],
    approvals: ["Posts to approve", "Posts waiting for your yes before they go out."],
    accounts: ["Social accounts", "The social accounts your posts go to."],
    theme: ["Brand look", "Your logo, colours and what your business does, used in every post."],
    audience: ["Audience & ideas", "Who you are talking to, and what to post about."],
    subscription: ["Plan & credits", "Your Social plan, credits and top-ups."],
  };
  const topTitle = topTitles[approvalOpen ? "approvals" : page] || ["Social", ""];
  return (
    <div ref={shellRef} className={nav.open ? "app-shell is-nav-open" : "app-shell"} style={{ display: "flex", height: "100vh", background: C.paper, fontFamily: FONT_BODY, "--ui-accent": "#0C8C7D", "--ui-accent-hover": "#0A7468", "--ui-accent-soft": "#E4F5F2", "--ui-accent-ink": "#065F54", "--ui-ring": "rgba(12, 140, 125, 0.22)", "--ui-side-active-icon": "#5FD3C3" }}>
      <MobileNavBackdrop nav={nav} />
      <AppChrome />
      <PluginSidebar appId="scheduler" name="Social" icon={CalendarDays} accent={C.teal} groups={navGroups} settings={settingsItems} wallet="scheduler" operator={operator}
        onOpenPlan={() => { setApprovalOpen(false); setPage("subscription"); }} onHome={onBackToHub} onLogout={onLogout} refreshKey={page} nav={nav} tabs={["plan", "approvals", "insights", "accounts"]} />

      <div className="app-main" style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
        <PluginHeader assistant={false} assistantPlugin="social" nav={nav} title={topTitle[0]} sub={topTitle[1]} accountBar={socialBar} onBack={page === "assistant" ? () => goPage("plan") : null}>
          {page !== "assistant" && !pluginLocked ? <span className="social-hdr-ai-btn"><AssistantButton label="AI Assistant" open={assistantOpen} onClick={() => setAssistantOpen((o) => !o)} /></span> : null}
        </PluginHeader>
        <CreditsPaused count={pausedPosts.length} reason={pausedPosts[0] && pausedPosts[0].genError} busy={resumeBusy}
          onContinue={() => resumeGeneration("continue")} onStartNew={() => resumeGeneration("new")}
          onTopUp={operator?.is_admin ? () => { setApprovalOpen(false); setPage("subscription"); } : null} />
        <BatchProgress batches={batchProgress.batches} tips={batchProgress.tips} />
        {extras && extras.testMode && extras.testMode.on && !pluginLocked ? (
          <div role="status" style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", margin: "10px 16px 0", padding: "8px 12px", borderRadius: 10, border: `1px solid ${C.amber}`, background: C.amberSoft || C.amberSoft, fontSize: 12.5, color: C.ink }}>
            <FlaskConical size={14} aria-hidden="true" />
            <span style={{ flex: "1 1 240px", minWidth: 0 }}><b>Test mode is on.</b> Posts go through approval and publishing, but nothing is sent to any network.</span>
            <button type="button" style={{ ...secBtn, height: 28, fontSize: 11.5 }} onClick={() => goPage("accounts")}>Change</button>
          </div>
        ) : null}
        {approvalOpen && !pluginLocked ? (
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", background: HUB_PAPER }}>
            <div style={{ padding: "14px 20px", borderBottom: `1px solid ${C.border}`, background: C.surface, display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 12.5, color: C.slate }}>
                  {drafts.length ? drafts.length + " post" + (drafts.length === 1 ? "" : "s") + " need you. Open one to read it, edit it and approve." : "Nothing waiting"}
                </div>
                <ApprovalMailLine />
              </div>
              {bulkReady > 1 ? (
                <button type="button" onClick={approveAllDrafts} disabled={!!publishing} style={priBtn} title="Approve every draft that is waiting and ready">
                  <Check size={14} /> {publishing === "all" ? "Approving…" : `Approve all ${bulkReady} drafts`}
                </button>
              ) : null}
            </div>
            <div style={{ flex: 1, minHeight: 0, padding: 14, display: "flex", flexDirection: "column", overflow: "hidden" }}>
              <ApprovalsBoard
                asPage
                connectedTo={connectedTo}
                accounts={accountsLoaded ? accounts : null}
                waitingList={waitingList}
                doneList={doneList}
                expandedId={expandedApprovalId}
                setExpandedId={(id) => {
                  setExpandedApprovalId(id);
                  if (id) setSelectedId(id);
                }}
                initialDate={approvalTargetDate || (posts.find((p) => p.id === selectedId) || {}).date || ""}
                requestedScope={approvalScope}
                statusColor={statusColor}
                statusLabel={statusLabel}
                imageBusy={imageBusy}
                imageNote={imageNote}
                setImageNote={setImageNote}
                sendImageChat={sendImageChat}
                regenImage={regenImage}
                applyImageToBatch={applyImageToBatch}
                copyBusy={copyBusy}
                copyNote={copyNote}
                setCopyNote={setCopyNote}
                sendCopyChat={sendCopyChat}
                fillPackages={fillPackages}
                approveOne={approveOne}
                publishing={publishing}
                revertTouched={revertTouched}
                updateSchedule={updateSchedule}
                editPostFields={editPostFields}
                restoreVersion={restoreVersion}
                deletePost={deletePost}
                genProgress={genProgress}
                scheduleNames={scheduleNames}
                retryGeneration={retryGeneration}
                showToast={showToast}
                onReconnect={() => { closeApprovals(); setPage("accounts"); }}
                trackDefault={extras ? extras.trackLinks : true}
                onRefresh={refreshPosts}
              />
            </div>
          </div>
        ) : null}
        {approvalOpen && !pluginLocked ? null : pluginLocked && page !== "subscription" ? (
          <div style={{ flex: 1, overflowY: "auto", padding: "22px 28px 48px", background: HUB_PAPER }}>
            <div
              style={{
                background: "linear-gradient(135deg, rgba(12,140,125,0.10), rgba(12,140,125,0.03))",
                border: "1px solid rgba(12,140,125,0.28)",
                borderRadius: 14,
                padding: "18px 22px",
                marginBottom: 16,
                display: "flex",
                alignItems: "center",
                gap: 10,
              }}
            >
              <div style={{ width: 32, height: 32, borderRadius: 8, background: C.teal, color: C.onAccent, display: "flex", alignItems: "center", justifyContent: "center" }}>
                <Lock size={16} />
              </div>
              <div>
                <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 15, color: "#065F54" }}>Subscription Required</div>
                <div style={{ fontSize: 12.5, color: C.slate }}>Choose a plan or buy a top-up below to unlock Social.</div>
              </div>
            </div>
            <SubscriptionPage wallet="scheduler" back="/scheduler" />
          </div>
        ) : page === "assistant" && !pluginLocked ? (
          <div style={{ flex: 1, minHeight: 0, display: "flex", overflow: "hidden" }}>
            <AssistantPanel page plugin="social" workspace={workspaceNow} onPlanOutline={applyOutline} open onClose={() => goPage("plan")} />
          </div>
        ) : page === "accounts" ? (
          <>
          {pageChoice ? (
            <LinkedinPagePicker key={pageChoice} choice={pageChoice} onClose={() => setPageChoice("")}
              onDone={(res) => { setPageChoice(""); showToast(`${res.connected} LinkedIn page${res.connected === 1 ? "" : "s"} connected.${keptNote(res)}`); refreshAccounts(); refreshPosts(); }} />
          ) : null}
          <SimpleAccountsPage
            accounts={accounts}
            connecting={connecting}
            onConnect={connectOauth}
            onAccountsChanged={() => refreshAccounts()}
            onDisconnect={disconnectAccount}
            onMakeDefault={makeDefaultAccount}
            showToast={showToast}
            profile={profile}
            setProfile={setProfile}
            knowledgeSources={knowledgeSources}
            setKnowledgeSources={setKnowledgeSources}
            operator={operator}
            extras={extras}
            onExtrasChange={setExtras}
            onOpenTheme={() => goPage("theme")}
          />
          </>
        ) : page === "theme" ? (
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto", background: HUB_PAPER }}>
            <ThemePage showToast={showToast} onOpenVoice={() => setVoiceOpen(true)} />
          </div>
        ) : page === "media" || page === "import" ? (
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto", background: HUB_PAPER }}>
            {page === "media" ? (
              <MediaLibraryPage showToast={showToast} />
            ) : (
              <ImportPage showToast={showToast} onOpenApprovals={() => { refreshPosts(); openApprovals(); }} onOpenCalendar={() => { refreshPosts(); goPage("plan"); }} />
            )}
          </div>
        ) : page === "listening" ? (
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto", background: HUB_PAPER }}>
            <ListeningPage showToast={showToast} />
          </div>
        ) : page === "audience" ? (
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto", background: HUB_PAPER }}>
            <SocialConnect showToast={showToast} onDrafted={refreshPosts} onOpenApprovals={() => openApprovals()} />
          </div>
        ) : page === "insights" || page === "reports" ? (
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto", background: HUB_PAPER }}>
            <InsightsPage onOpenPost={(id) => openApprovals(id)} showToast={showToast} side={<ReportsPage embedded showToast={showToast} />} />
          </div>
        ) : page === "subscription" ? (
          <div style={{ flex: 1, overflowY: "auto", padding: "20px 24px 24px", background: HUB_PAPER }}>
            <SubscriptionPage wallet="scheduler" back="/scheduler" />
          </div>
        ) : showDeck ? (
          <>
            {serverDown || posts.some((p) => p.syncError) ? (
              <div style={{ padding: "8px 20px", background: C.amberSoft, borderBottom: `1px solid ${C.border}`, fontSize: 12.5, color: C.ink }}>
                {serverDown ? "Can't reach the server. Changes stay in this browser and are saved once it is back." : "Some changes are not saved to the server yet. Retrying automatically."}
              </div>
            ) : null}
            <SocialCarousel made={made} onSeen={markSeen} onRetry={retryGeneration} posts={posts} hidden={deckHidden} viewSwitch={viewSwitch} onHide={hideFromDeck} onShowHidden={() => saveHidden([])}
              onFix={(p) => openApprovals(p.id)} brandName={companyName(profile)} brandKit={brandKit} onBrandToggle={toggleBrand} onBrandLook={() => goPage("theme")} accounts={accountsLoaded ? accounts : null} handleFor={deckHandleFor} genProgress={genProgress}
              busyId={publishing} imageBusy={imageBusy} selection={deckCtx} onSelect={pickDeck}
              openId={deckOpenId} onOpenChange={setDeckOpenId} onCalendar={() => setPlanView("calendar")} onAskAi={openAiWithPrompt}
              onApproveList={approvePicked} isBlocked={blocked} onLogoPlace={placeLogo} onApprove={(p) => approveOne(p)}
              onPostNow={postNowFromDeck} onEdit={editPostFields} onReschedule={updateSchedule} onRedraw={(p) => regenImage(p)} onDelete={deleteFromDeck} />
          </>
        ) : (
        <>
        <div style={{ padding: "14px 20px", borderBottom: `1px solid ${C.border}`, background: C.surface, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
          <section id="ov-anchor" aria-label="Overview" style={{ flex: 1, minWidth: 0, scrollMarginTop: 12 }}>
            <OverviewPage embedded
              onOpenPost={(id) => openApprovals(id)}
              onRetry={retryFromOverview}
              retrying={publishing}
              onReconnect={() => goPage("accounts")}
              onOpenApprovals={() => openApprovals()}
              onOpenInsights={() => goPage("insights")}
            />
          </section>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
            {cta.tone === "go" ? <button
              type="button"
              disabled={cta.disabled}
              onClick={() => cta.action && cta.action()}
              style={{
                height: 36,
                padding: "0 14px",
                borderRadius: 10,
                border: "none",
                background: cta.tone === "go" ? C.teal : cta.tone === "approve" ? C.ink : C.paperSoft,
                color: cta.tone === "idle" ? C.slate : C.onAccent,
                fontWeight: 700,
                fontSize: 13,
                cursor: cta.disabled ? "default" : "pointer",
                opacity: cta.disabled ? 0.7 : 1,
                whiteSpace: "nowrap",
              }}
            >
              {cta.label}
            </button> : null}
          </div>
        </div>

        {serverDown || posts.some((p) => p.syncError) ? (
          <div style={{ padding: "8px 20px", background: C.amberSoft || C.amberSoft, borderBottom: `1px solid ${C.border}`, fontSize: 12.5, color: C.ink }}>
            {serverDown
              ? "Can't reach the server. Changes stay in this browser and are saved once it is back."
              : "Some changes are not saved to the server yet. Retrying automatically."}
          </div>
        ) : null}
        <div className="split-view pane-root" data-active="main" style={{ flex: 1, display: "flex", minHeight: 0, overflow: "hidden" }}>
          <div data-pane="main" className="split-main" style={{ flex: 1, minWidth: 0, overflowY: "auto", padding: 18, background: HUB_PAPER, display: "flex", flexDirection: "column", gap: 14 }}>
            <div id="cal-anchor" style={{ flexShrink: 0, scrollMarginTop: 12 }} />
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <div style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                  <button type="button" onClick={() => setCal((c) => (c.month === 0 ? { year: c.year - 1, month: 11 } : { year: c.year, month: c.month - 1 }))} style={navBtn} className="cal-nav" aria-label="Previous month">
                    <ChevronLeft size={16} />
                  </button>
                  <button type="button" onClick={() => { const n = new Date(); setCal({ year: n.getFullYear(), month: n.getMonth() }); }} style={{ ...secBtn, height: 32, padding: "0 10px", fontSize: 12 }} title="Jump to current month">
                    Today
                  </button>
                  <button type="button" onClick={() => setCal((c) => (c.month === 11 ? { year: c.year + 1, month: 0 } : { year: c.year, month: c.month + 1 }))} style={navBtn} className="cal-nav" aria-label="Next month">
                    <ChevronRight size={16} />
                  </button>
                </div>
                <div>
                  <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 16, color: C.ink }}>{plan.rangeLabel || monthLabel(cal.year, cal.month)}</div>
                  <div style={{ fontSize: 11.5, color: C.slate, marginTop: 1 }}>{companyName(profile)} · Times in {tzLabel(org.timezone)}</div>
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <button type="button" onClick={() => setVoiceOpen(true)} title="How your posts should sound" style={{ ...secBtn, height: 32, fontSize: 12 }}>
                  <BookOpen size={14} /> Brand voice
                </button>
                <button type="button" onClick={() => goPage("theme")} title="Your logo, colours and what your business does, used in every post" style={{ ...secBtn, height: 32, fontSize: 12 }}>
                  <Palette size={14} /> Theme
                </button>
                <button type="button" onClick={() => setSchedulesOpen(true)} title="Post right now, once, or on a repeating schedule" style={{ ...secBtn, height: 32, fontSize: 12 }}>
                  <CalendarClock size={14} /> Schedule
                </button>
                {viewSwitch}
              </div>
            </div>
            {pinnedDates.length ? (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                <span style={{ fontSize: 11, fontWeight: 700, color: C.slateLight }}>PINNED</span>
                {pinnedDates.map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={(e) => unpinDate(d, e)}
                    onDoubleClick={(e) => { e.stopPropagation(); openDayList(d); }}
                    style={{ ...secBtn, height: 28, fontSize: 11, background: C.tealSoft, borderColor: C.teal }}
                    title="Click to unpin · Double-click to see all posts that day"
                  >
                    {dayLabel(d)} <X size={11} />
                  </button>
                ))}
                <button type="button" onClick={() => { setPinnedDates([]); setFocusDate(""); setDateDraft(todayIso()); }} style={{ ...secBtn, height: 28, fontSize: 11 }}>
                  Unpin all
                </button>
              </div>
            ) : (
              <div style={{ fontSize: 12, color: C.slate }}>
                <span className="phone-hide">Click a day to pin it · Double-click to view all posts for that day.</span>
                <span className="phone-only">Tap a day to see its posts.</span>
              </div>
            )}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: 6 }}>
              {weekdayHeaders(org.weekStart).map((d) => (
                <div key={d} style={{ fontSize: 11, fontWeight: 700, color: C.slateLight, textAlign: "center", padding: "4px 0", minWidth: 0, overflow: "hidden" }}>{d}</div>
              ))}
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: 6 }}>
              {cells.map((day, i) => {
                if (!day) return <div key={"e" + i} className="cal-day" style={{ minHeight: 84, minWidth: 0 }} />;
                const key = isoDate(day.getTime());
                const dayPosts = postsByDay[key] || [];
                const isToday = todayIso() === key;
                const pinned = pinnedDates.includes(key);
                return (
                  <div
                    key={key}
                    className="cal-day"
                    role="button"
                    tabIndex={0}
                    aria-pressed={phone ? phoneDay === key : undefined}
                    aria-label={phone ? `${dayLabel(key)}, ${dayPosts.length ? `${dayPosts.length} post${dayPosts.length === 1 ? "" : "s"}` : "no posts"}` : undefined}
                    onClick={(e) => (phone ? setPhoneDay(key) : handleDayOrPostClick(key, null, e))}
                    onDoubleClick={(e) => handleDayOrPostDoubleClick(key, null, e)}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pinned ? unpinDate(key) : pinDay(key); } }}
                    title={pinned ? "Single-click to unpin · Double-click to see all posts that day" : "Single-click to pin · Double-click to see all posts that day"}
                    style={{
                      minHeight: 84,
                      minWidth: 0,
                      width: "100%",
                      boxSizing: "border-box",
                      overflow: "hidden",
                      background: pinned ? C.tealSoft : C.surface,
                      border: `1px solid ${pinned ? C.teal : isToday ? C.teal : C.border}`,
                      borderRadius: 10,
                      padding: 8,
                      cursor: "pointer",
                      display: "flex",
                      flexDirection: "column",
                      userSelect: "none",
                    }}
                  >
                    <div style={{ fontSize: 12, fontWeight: 700, color: C.ink, marginBottom: 6, display: "flex", justifyContent: "space-between", minWidth: 0 }}>
                      <span>{day.getDate()}</span>
                      {phone && dayPosts.length ? (
                        <span className="cal-dots" aria-hidden="true">
                          {dayPosts.slice(0, 4).map((p) => <i key={p.id} style={{ background: statusColor(p.status) }} />)}
                        </span>
                      ) : null}
                      {pinned ? (
                        <button type="button" className="phone-gone" onClick={(e) => unpinDate(key, e)} title="Click to unpin" style={{ fontSize: 9, fontWeight: 700, color: C.teal, border: "none", background: "transparent", cursor: "pointer", flexShrink: 0 }}>
                          PINNED ×
                        </button>
                      ) : null}
                    </div>
                    {dayPosts.length === 0 ? (
                      pinned ? <div className="phone-gone" style={{ fontSize: 10.5, color: C.teal, fontWeight: 600, lineHeight: 1.35 }}>Pinned</div> : null
                    ) : dayPosts.slice(0, DAY_POST_LIMIT).map((p) => (
                      <div
                        key={p.id}
                        className="cal-post"
                        role="button"
                        tabIndex={0}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDayOrPostClick(key, p.id, e);
                        }}
                        onDoubleClick={(e) => {
                          e.stopPropagation();
                          handleDayOrPostDoubleClick(key, p.id, e);
                        }}
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 2,
                          marginBottom: 4,
                          background: selectedId === p.id ? C.tealSoft : C.paperSoft,
                          borderRadius: 6,
                          overflow: "hidden",
                          width: "100%",
                          minWidth: 0,
                          boxSizing: "border-box",
                          cursor: "pointer",
                        }}
                      >
                        <div
                          style={{
                            flex: 1,
                            minWidth: 0,
                            maxWidth: "100%",
                            textAlign: "left",
                            padding: "5px 6px",
                            overflow: "hidden",
                            display: "block",
                            boxSizing: "border-box",
                          }}
                          title={(p.headline || "Scheduled post") + " · Single-click to pin · Double-click to see all posts that day"}
                        >
                          <div style={{ display: "flex", alignItems: "center", gap: 4, minWidth: 0, overflow: "hidden" }}>
                            <span style={{ width: 6, height: 6, borderRadius: 99, background: statusColor(p.status), flexShrink: 0 }} />
                            <span style={{ fontSize: 10, fontWeight: 700, color: C.slate, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>
                              {formatOrgTime(p.time, org.timeFormat)} · {p.channel}{queueProgress(p) ? " · writing…" : p.genState === "failed" ? " · AI failed" : ""}
                            </span>
                          </div>
                          <div
                            style={{
                              fontSize: 11.5,
                              color: C.ink,
                              fontWeight: 600,
                              marginTop: 2,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                              display: "block",
                              width: "100%",
                              minWidth: 0,
                            }}
                          >
                            {p.enriching ? "Writing…" : p.headline}
                          </div>
                        </div>
                        {!isLocked(p.status) ? (
                          <button
                            type="button"
                            title="Delete post"
                            onClick={(e) => {
                              e.stopPropagation();
                              if (window.confirm("Delete this post from the schedule?")) deletePost(p.id);
                            }}
                            style={{
                              border: "none",
                              background: "transparent",
                              color: C.slate,
                              cursor: "pointer",
                              padding: "0 6px",
                              flexShrink: 0,
                              display: "flex",
                              alignItems: "center",
                            }}
                          >
                            <Trash2 size={11} />
                          </button>
                        ) : null}
                      </div>
                    ))}
                    {dayPosts.length > DAY_POST_LIMIT ? (
                      <button
                        type="button"
                        className="cal-post"
                        onClick={(e) => { e.stopPropagation(); handleDayOrPostDoubleClick(key, null, e); }}
                        style={{ border: "none", background: "transparent", color: C.teal, fontWeight: 700, fontSize: 11, cursor: "pointer", padding: "2px 0", textAlign: "left", fontFamily: FONT_BODY }}
                      >
                        +{dayPosts.length - DAY_POST_LIMIT} more
                      </button>
                    ) : null}
                    <OtherAppsMarks counts={monthAgenda[key]} own="social" />
                  </div>
                );
              })}
            </div>

            {phone ? (() => {
              const list = (postsByDay[phoneDay] || []).slice().sort((a, b) => String(a.time || "").localeCompare(String(b.time || "")));
              return (
                <section aria-label="Posts on the chosen day" style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, padding: 14, display: "grid", gap: 10, flexShrink: 0 }}>
                  <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
                    <strong style={{ fontFamily: FONT_DISPLAY, fontSize: 16, color: C.ink, marginRight: "auto" }}>{phoneDay === todayIso() ? "Today" : dayLabel(phoneDay)}</strong>
                    <span style={{ fontSize: 12.5, color: C.slate }}>{list.length ? `${list.length} post${list.length === 1 ? "" : "s"}` : ""}</span>
                  </div>
                  {list.length ? list.map((p) => {
                    const ch = CHANNELS.find((c) => c.id === String(p.channel || "").toLowerCase()) || { label: p.channel, color: C.ink, soft: HUB_PAPER, mark: "?" };
                    return (
                      <button key={p.id} type="button" onClick={() => openApprovals(p.id, p.date)}
                        style={{ display: "flex", alignItems: "center", gap: 10, width: "100%", minHeight: 56, padding: "10px 12px", textAlign: "left", border: `1px solid ${C.border}`, borderRadius: 10, background: C.surface, cursor: "pointer", fontFamily: FONT_BODY }}>
                        <span aria-label={ch.label} style={{ width: 32, height: 32, borderRadius: 8, flexShrink: 0, display: "grid", placeItems: "center", background: ch.soft, color: ch.color, fontSize: 11, fontWeight: 800 }}>{ch.mark}</span>
                        <span style={{ flex: 1, minWidth: 0 }}>
                          <span style={{ display: "block", fontSize: 14, fontWeight: 600, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{p.enriching ? "Writing…" : p.headline || "Draft post"}</span>
                          <span style={{ display: "block", fontSize: 12.5, color: C.slate, marginTop: 2 }}>
                            {formatOrgTime(p.time || "09:00", org.timeFormat)} · <span style={{ color: statusColor(p.status), fontWeight: 600 }}>{statusLabel(p.status)}</span>
                          </span>
                        </span>
                        <ChevronRight size={16} color={C.slate} style={{ flexShrink: 0 }} />
                      </button>
                    );
                  }) : <div style={{ fontSize: 13, color: C.slate }}>Nothing planned for this day.</div>}
                  <button type="button" onClick={() => { if (!pinnedDates.includes(phoneDay)) pinDay(phoneDay); setAssistantOpen(true); }}
                    style={{ ...secBtn, justifyContent: "center", width: "100%", minHeight: 44 }}>
                    <Sparkles size={14} /> Plan a post for this day
                  </button>
                </section>
              );
            })() : null}

            <section aria-label="The rest of the chosen day" style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, padding: 14, flexShrink: 0 }}>
              <DayAgenda date={phone ? phoneDay : dateDraft} focus="social" hideKinds={["post"]}
                heading={`The rest of ${(phone ? phoneDay : dateDraft) === todayIso() ? "today" : dayLabel(phone ? phoneDay : dateDraft)}`} />
            </section>
          </div>
        </div>
        </>
        )}
      </div>

      {voiceOpen ? (
        <div role="dialog" aria-label="Brand voice" onClick={() => setVoiceOpen(false)} style={{ position: "fixed", inset: "0 var(--as-w, 0px) 0 0", zIndex: 70, background: "rgba(18,20,28,0.35)", display: "grid", placeItems: "center", padding: 16 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ position: "relative", width: "min(480px, 100%)", height: "min(640px, 88vh)" }}>
            <BrandVoicePanel modal onClose={() => setVoiceOpen(false)} onSaved={() => showToast("Brand voice saved. New posts and the assistant use it.")} />
          </div>
        </div>
      ) : null}
      {!pluginLocked && page !== "assistant" ? <AssistantPanel plugin="social" workspace={workspaceNow} seed={assistantSeed} onPlanOutline={applyOutline} open={assistantOpen}
        wide={showDeck && !!deckOpenPost} intro={showDeck && deckOpenPost ? ({ busy, send }) => <DeckChatIntro post={deckOpenPost} busy={busy} onAsk={send} onFix={() => openApprovals(deckOpenPost.id)} /> : null}
        footerTop={showDeck ? ({ busy, send }) => <DeckSuggestions rec={deckSuggestions(deckCtx, posts, brandKit)} busy={busy} onPick={(a) => runDeckAction(a, send)} onReset={deckCtx ? () => pickDeck(null) : null} /> : null} onClose={() => setAssistantOpen(false)} onExpand={() => { setAssistantOpen(false); goPage("assistant"); }} /> : null}
      {!pluginLocked && page !== "assistant" && !assistantOpen ? (
        <aside
          className="social-ai-rail"
          aria-label="Create posts with AI chat"
        >
          <div
            style={{
              width: 248,
              height: "100vh",
              boxSizing: "border-box",
              borderLeft: `1px solid ${C.border}`,
              background: C.surface,
              display: "flex",
              flexDirection: "column",
            }}
          >
            <div style={{ height: "var(--social-head-h, 56px)", boxSizing: "border-box", flex: "none", padding: "0 10px 0 16px", borderBottom: `1px solid ${C.border}`, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 7, fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 13.5, color: C.ink }}>
                <Sparkles size={15} color={C.teal} aria-hidden="true" /> AI Assistant
              </span>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 2 }}>
                <button
                  type="button"
                  className="social-rail-btn"
                  aria-label="Open full-screen AI"
                  title="Open full-screen AI"
                  onClick={() => goPage("assistant")}
                >
                  <Maximize2 size={14} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="social-rail-btn"
                  aria-label="Open AI chat"
                  title="Open AI chat"
                  onClick={() => setAssistantOpen(true)}
                >
                  <ChevronLeft size={16} aria-hidden="true" />
                </button>
              </span>
            </div>
            <div style={{ flex: 1, overflowY: "auto", padding: "16px 16px 76px", display: "flex", flexDirection: "column", gap: 18 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 9, padding: "2px 2px" }}>
                <div style={{ fontFamily: FONT_BODY, fontSize: 11, fontWeight: 600, letterSpacing: "0.04em", textTransform: "uppercase", color: C.slate }}>
                  How a post is made
                </div>
                {[
                  ["1", "AI Chat", "Plan, write, and edit your post", true],
                  ["2", "Approve", "Review drafts before they go out", false],
                  ["3", "Publish", "Scheduled to your accounts", false],
                ].map(([num, title, desc, active]) => (
                  <div key={num} style={{ display: "flex", alignItems: "flex-start", gap: 9 }}>
                    <span style={{
                      width: 20,
                      height: 20,
                      borderRadius: 999,
                      flex: "none",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontSize: 11,
                      fontWeight: 700,
                      background: active ? C.teal : C.paper,
                      color: active ? C.onAccent : C.slate,
                      border: active ? "none" : `1px solid ${C.border}`,
                      marginTop: 1,
                    }}>{num}</span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontFamily: FONT_BODY, fontSize: 12.5, fontWeight: 600, color: active ? C.ink : C.slate }}>{title}</div>
                      <div style={{ fontFamily: FONT_BODY, fontSize: 11.5, lineHeight: 1.4, color: C.slate }}>{desc}</div>
                    </div>
                  </div>
                ))}
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <div style={{ fontFamily: FONT_BODY, fontSize: 11, fontWeight: 600, letterSpacing: "0.04em", textTransform: "uppercase", color: C.slate, padding: "0 2px" }}>
                  Quick start
                </div>
                {[
                  "Plan posts for this week",
                  "Write a post from my brand voice",
                  "What is scheduled to go out?",
                  "Suggest post ideas for my audience",
                ].map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="social-rail-prompt"
                    onClick={() => openAiWithPrompt(prompt)}
                  >
                    <Sparkles size={12} color={C.teal} aria-hidden="true" style={{ flexShrink: 0 }} />
                    <span>{prompt}</span>
                  </button>
                ))}
              </div>
              <div style={{ padding: "14px", borderRadius: 12, border: `1px solid ${C.border}`, background: C.paper, display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ display: "inline-flex", alignItems: "center", gap: 6, alignSelf: "flex-start", padding: "3px 9px", borderRadius: 999, background: "var(--ui-accent-soft)", color: "var(--ui-accent-ink)", fontSize: 11, fontWeight: 600 }}>
                  <Sparkles size={12} aria-hidden="true" /> Stage 1 · Start here
                </div>
                <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 15, lineHeight: 1.3, color: C.ink }}>
                  Want to make a post?
                </div>
                <div style={{ fontFamily: FONT_BODY, fontSize: 12.5, lineHeight: 1.5, color: C.slate }}>
                  Use the AI chat to get started. Every post begins here before it is reviewed and scheduled.
                </div>
                <button
                  type="button"
                  onClick={() => setAssistantOpen(true)}
                  style={{ ...priBtn, background: C.teal, borderColor: C.teal, color: C.onAccent, width: "100%", justifyContent: "center", marginTop: 2 }}
                >
                  <Sparkles size={14} aria-hidden="true" /> Open AI chat
                </button>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, paddingTop: 14, borderTop: `1px solid ${C.border}` }}>
                <button
                  type="button"
                  className="social-rail-prompt"
                  onClick={() => (drafts.length ? openApprovals() : setAssistantOpen(true))}
                  style={{ flexDirection: "column", alignItems: "flex-start", gap: 2, padding: "10px 12px" }}
                >
                  <strong style={{ fontFamily: FONT_DISPLAY, fontSize: 16, fontWeight: 700, color: drafts.length ? C.teal : C.ink }}>{drafts.length}</strong>
                  <span style={{ fontSize: 11.5, color: C.slate }}>Draft{drafts.length === 1 ? "" : "s"} waiting</span>
                </button>
                <button
                  type="button"
                  className="social-rail-prompt"
                  onClick={() => goPage("accounts")}
                  style={{ flexDirection: "column", alignItems: "flex-start", gap: 2, padding: "10px 12px" }}
                >
                  <strong style={{ fontFamily: FONT_DISPLAY, fontSize: 16, fontWeight: 700, color: C.ink }}>{accounts.length}</strong>
                  <span style={{ fontSize: 11.5, color: C.slate }}>Account{accounts.length === 1 ? "" : "s"}</span>
                </button>
              </div>
            </div>
          </div>
        </aside>
      ) : null}
      <ScheduleWindow
        open={schedulesOpen}
        connected={connectedTo}
        onClose={() => setSchedulesOpen(false)}
        onChanged={(msg) => {
          if (msg) showToast(msg);
          refreshPosts();
          loadScheduleNames();
        }}
      />
      <style>{`.aiv-hide-scrollbar::-webkit-scrollbar{display:none;height:0;width:0}.cal-day:hover{border-color:var(--ui-accent) !important}.sw-post-row{transition:border-color .12s,background-color .12s}.sw-post-row:hover:not([data-open]){border-color:var(--ui-accent) !important;background:var(--ui-hover,#F5F7FB) !important}.sw-post-row button,.sw-post-row button:hover{box-shadow:none !important;transform:none !important}.sw-post-main,.sw-post-main:hover,.sw-post-main:focus{background:transparent !important}.sw-post-del:hover{background:#FDECEA !important}.social-ai-rail{flex:0 0 248px;width:248px;height:100vh;overflow:hidden;animation:social-rail-in .22s var(--mo-ease,cubic-bezier(.2,.8,.2,1)) both}@keyframes social-rail-in{from{flex-basis:0;width:0;opacity:0}to{flex-basis:248px;width:248px;opacity:1}}.social-rail-btn{all:unset;cursor:pointer;width:30px;height:30px;border-radius:8px;display:inline-flex;align-items:center;justify-content:center;color:var(--ui-muted);transition:background-color .12s,color .12s}.social-rail-btn:hover,.social-rail-btn:focus-visible{background:var(--ui-hover);color:var(--ui-ink)}.social-rail-prompt{all:unset;box-sizing:border-box;width:100%;cursor:pointer;display:flex;align-items:center;gap:8px;padding:8px 10px;border-radius:9px;border:1px solid var(--ui-line);background:var(--ui-surface);font-size:12px;line-height:1.35;color:var(--ui-ink);transition:border-color .15s,background-color .15s}.social-rail-prompt:hover,.social-rail-prompt:focus-visible{border-color:var(--ui-accent);background:var(--ui-accent-soft)}@media (min-width:1181px){.social-hdr-ai-btn{display:none}}@media (max-width:1180px){.social-ai-rail{display:none !important}}.app-shell[data-tight] .hdr-search{min-width:0 !important;width:36px;padding:0;justify-content:center !important}.app-shell[data-tight] .hdr-search>:not(svg){display:none}.app-shell[data-tight] [data-wf-anchor]{padding-left:14px !important;padding-right:10px !important;gap:8px !important}.app-shell[data-tight] [data-wf-anchor]>h1{overflow:hidden;text-overflow:ellipsis;min-width:0}@media (prefers-reduced-motion:reduce){.social-ai-rail{animation:none}}`}</style>

      <Toast message={toast} tone={toneOf(toast)} onClose={() => setToast("")} />
    </div>
  );
}

const chipBtn = {
  display: "inline-flex",
  alignItems: "center",
  gap: 4,
  height: 28,
  padding: "0 9px",
  borderRadius: 999,
  border: `1px solid ${C.border}`,
  background: C.surface,
  color: C.ink,
  fontWeight: 600,
  fontSize: 11,
  cursor: "pointer",
  fontFamily: FONT_BODY,
};

const navBtn = {
  width: 32,
  height: 32,
  borderRadius: 8,
  border: `1px solid ${C.border}`,
  background: C.surface,
  cursor: "pointer",
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
};

const labelStyle = { display: "block", fontSize: 11, fontWeight: 700, color: C.slateLight, marginBottom: 6, letterSpacing: "0.04em" };

const secBtn = {
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
  height: 36,
  padding: "0 12px",
  borderRadius: 9,
  border: `1px solid ${C.border}`,
  background: C.surface,
  color: C.ink,
  fontWeight: 600,
  fontSize: 12.5,
  cursor: "pointer",
  fontFamily: FONT_BODY,
};

const iconMini = {
  width: 26,
  height: 26,
  borderRadius: 7,
  border: "1px solid transparent",
  background: "transparent",
  color: "inherit",
  cursor: "pointer",
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  opacity: 0.7,
};

const priBtn = {
  ...secBtn,
  border: "none",
  background: C.ink,
  color: C.onAccent,
};

export function SocialWorkspaceGate(props) {
  return (
    <SimpleBoundary>
      <SocialWorkspace {...props} />
    </SimpleBoundary>
  );
}
