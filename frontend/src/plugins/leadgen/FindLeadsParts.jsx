import { addressTip } from "./addressLogic";
import { NewTag } from "./accounts/accountParts";
import { PersonEmail, companyEmail } from "./find/PersonPanel";
import { personKey } from "./find/findLogic";
import React, { useEffect, useRef, useState } from "react";
import { GridTools } from "../../components/GridTools";
import { openPhone } from "../../utils/humanCall";
import { BadgeCheck, Briefcase, Check, ChevronDown, ChevronLeft, ChevronRight, ExternalLink, Globe, Info, Link2, Mail, MoreHorizontal, Phone, PhoneCall, Plus, Search, SlidersHorizontal, X, XCircle } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { domainOf } from "./AccountsViews";
import { useLookupPrice, useRatePrice } from "./CreditsChip";
import { NotesButton } from "./Notes";
import { FitBadge, SignalTags } from "./FitParts";
import { FieldMark } from "./SourceMark";
import { SourceBadge } from "./SourceBadge";
import { displayName, legalTag } from "./companyLogic";
import { CARDS_CSS, useNarrow } from "./cardsLayout";
import { SearchedMark } from "./SearchedMark";
import { searchedLabel, searchedOf } from "./searchedLogic";

// "Enriched 13 Dec 2026" when your team has enriched this company (the row's mark), else "".
const enrichedWord = (c) => searchedLabel(searchedOf(c));
import { MoreContacts, otherValues } from "./MoreContacts";
import { regNumberLabel } from "./regNumber";

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

export const SIZE_LABEL = { micro: "Micro", small: "Small", medium_large: "Medium / large", dormant: "Dormant" };

// What each group of results means, in the words shown above it. The tier counts six things (business_records.filled_parts).
const SIX = "website, phone, email, description, directors, research";
export const PROFILE = {
  full: { label: "Full profiles", short: "Full", note: `4 or more of these on file: ${SIX}`, fg: C.green, bg: C.greenSoft },
  partial: { label: "Partial profiles", short: "Partial", note: `2 or 3 of these on file: ${SIX}`, fg: C.amber, bg: C.amberSoft },
  basic: { label: "Basic records", short: "Basic", note: `0 or 1 of these on file: ${SIX}`, fg: C.slate, bg: C.paperSoft },
};
export const PROFILE_PARTS = [["website", "Website"], ["phone", "Phone"], ["email", "Email"], ["description", "Description"], ["directors", "Directors"], ["research", "Research"]];

// The tier from the six parts the server sent (complete), so the badge and the list under it always agree; else the stored tier.
export function profileOf(co) {
  const parts = co?.complete;
  if (!parts) return co?.profile || "basic";
  const n = PROFILE_PARTS.filter(([k]) => parts[k]).length;
  return n >= 4 ? "full" : n >= 2 ? "partial" : "basic";
}

// "How complete" on a company: the tier, which of the six things are on file, and what the tiers mean.
export function HowComplete({ co }) {
  const parts = co?.complete;
  const profile = profileOf(co);
  const have = parts ? PROFILE_PARTS.filter(([k]) => parts[k]).length : null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <ProfileBadge profile={profile} />
        <span style={{ ...muted, fontSize: 12.5 }}>{have === null ? PROFILE[profile].note : `${have} of the 6 things we look for ${have === 1 ? "is" : "are"} on file.`}</span>
      </div>
      {parts ? (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "4px 12px" }}>
          {PROFILE_PARTS.map(([k, label]) => (
            <span key={k} aria-label={`${label}: ${parts[k] ? "on file" : "missing"}`} style={{ ...text, fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 5, color: parts[k] ? C.ink : C.slateLight }}>
              {parts[k] ? <Check size={13} aria-hidden="true" style={{ color: C.green }} /> : <X size={13} aria-hidden="true" />}
              <span aria-hidden="true">{label}</span>
            </span>
          ))}
        </div>
      ) : null}
      <div style={{ ...muted, fontSize: 12 }}>
        Full means 4 or more of these are on file, Partial 2 or 3, Basic 0 or 1. Details shown live from Google aren't kept, so they don't count here.
        Enrich contact looks for a missing website, phone or email.
      </div>
    </div>
  );
}

// "47110 - Retail sale in non-specialised stores" reads better in a table as the words alone.
export const plainSector = (v) => String(v || "").replace(/^\d{4,5}\s*-\s*/, "");

export function ProfileBadge({ profile }) {
  const p = PROFILE[profile] || PROFILE.basic;
  return <span title={p.note} style={{ ...text, fontSize: 11, fontWeight: 600, padding: "2px 7px", borderRadius: 999, background: p.bg, color: p.fg, whiteSpace: "nowrap" }}>{p.short}</span>;
}

// The company's own logo, read from its website by our server (the browser never contacts the company's site), a few at a time.
const logoCache = new Map(); // "kind:id" -> object URL, or "" when there is none. kind is "company" (a register company) or "account" (a saved one)
const logoQueue = [];
let logoRunning = 0;
const LOGO_FETCH = { company: (id) => api.companyLogo(id), account: (id) => api.accountLogo(id) };
function nextLogo() {
  while (logoRunning < 4 && logoQueue.length) {
    const { key, kind, id, done } = logoQueue.shift();
    logoRunning += 1;
    LOGO_FETCH[kind](id)
      .then((blob) => { const url = blob && blob.size ? URL.createObjectURL(blob) : ""; logoCache.set(key, url); done(url); })
      .catch(() => { logoCache.set(key, ""); done(""); })
      .finally(() => { logoRunning -= 1; nextLogo(); });
  }
}
function useLogo(id, hasSite, kind = "company") {
  const key = `${kind}:${id}`;
  const [src, setSrc] = useState(() => (id && logoCache.get(key)) || "");
  useEffect(() => {
    if (!id || !hasSite) { setSrc(""); return undefined; }
    if (logoCache.has(key)) { setSrc(logoCache.get(key)); return undefined; }
    let live = true;
    logoQueue.push({ key, kind, id, done: (url) => { if (live) setSrc(url); } });
    nextLogo();
    return () => { live = false; };
  }, [key, hasSite]); // eslint-disable-line react-hooks/exhaustive-deps
  return src;
}

// A saved company's logo, from the website it has saved; its initials in a coloured tile when it has no website or the site has no icon.
export function AccountAvatar({ a, size = 28 }) {
  const logo = useLogo(a && a.id, Boolean(a && (a.website || a.domain)), "account");
  return <Avatar name={a ? a.name : ""} size={size} logo={logo} />;
}

// The logo when there is one, otherwise a coloured tile with the company's initials.
export function CompanyAvatar({ c, size = 32 }) {
  const logo = useLogo(c && c.id, Boolean(c && (c.website || c.web_website)));
  return <Avatar name={c ? c.name : ""} size={size} logo={logo} />;
}

export function Avatar({ name, size = 32, logo = "" }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => { setBroken(false); }, [logo]);
  if (logo && !broken) {
    return <img src={logo} alt="" onError={() => setBroken(true)} style={{ width: size, height: size, borderRadius: 6, flexShrink: 0, objectFit: "contain", background: C.surface, border: `1px solid ${C.borderLight}`, boxSizing: "border-box", padding: 2 }} />;
  }
  const words = String(name || "?").replace(/\b(ltd|limited|plc|llp|the)\b/gi, "").trim().split(/\s+/).filter(Boolean);
  const initials = ((words[0] || "?")[0] + (words[1] ? words[1][0] : "")).toUpperCase();
  let h = 0;
  for (const ch of String(name || "")) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return (
    <span aria-hidden="true" style={{ width: size, height: size, borderRadius: 6, flexShrink: 0, display: "inline-flex", alignItems: "center", justifyContent: "center", background: `hsl(${h} 55% 92%)`, color: `hsl(${h} 45% 30%)`, fontSize: size * 0.38, fontWeight: 700, ...text }}>
      {initials}
    </span>
  );
}

// All / New to you / Saved as underlined tabs: pick one to show only those.
// The first of website, phone and email this row has nothing for (and nothing held back behind Reveal), or "".
const firstMissing = (c) => ["website", "phone", "email"].find((k) => !c[k] && !(c.closed || {})[k] && !c[`web_${k}`] && !c[`confirmed_${k}`] && !(k === "website" && c.listing_page?.url)) || "";

// A count for the results: the exact number, "Counting…" while the real total is on its way, or "over N" when it could not be worked out.
export const countText = (n, capped, counting) => (!capped ? Number(n).toLocaleString() : counting ? (Number(n) > 10000 ? `${Number(n).toLocaleString()} so far…` : "counting…") : `over ${Number(n).toLocaleString()}`);

export function CountTiles({ total, capped, counting = false, saved, filter, onPick, notesOn = false, onNotes, busy }) {
  const plus = capped ? "+" : "";
  const known = saved != null; // the saved count arrives a moment after the page: until then a dash, never a wrong 0
  const net = Math.max(total - (saved || 0), 0);
  const tiles = [
    ["", "All", total, plus, "Every match"],
    ["exclude", "New to you", known ? net : null, plus, "Not in any of your lists yet"],
    ["only", "Saved", known ? saved : null, "", "Already in one of your lists"],
  ];
  return (
    <div role="group" aria-label="Show" style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
      {tiles.map(([id, label, n, extra, tip]) => {
        const on = (filter || "") === id;
        return (
          <button key={label} type="button" title={tip} aria-pressed={on} disabled={busy} onClick={() => onPick(id)}
            style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", height: 32, padding: "0 12px", display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap", borderRadius: 8, margin: "6px 0", background: on ? "var(--ui-hover)" : "transparent", ...text, fontSize: 13.5, opacity: busy ? 0.6 : 1 }}>
            <span style={{ color: on ? C.ink : C.slate, fontWeight: on ? 600 : 500 }}>{label}</span>
            <span style={{ color: on ? C.ink : C.slate, fontVariantNumeric: "tabular-nums" }}>{n == null ? "…" : extra && counting ? (Number(n) > 10000 ? `${Number(n).toLocaleString()} so far…` : "Counting…") : extra ? `Over ${Number(n).toLocaleString()}` : Number(n).toLocaleString()}</span>
          </button>
        );
      })}
      {onNotes ? (
        <button type="button" title="Only companies someone in your team has written a note on" aria-pressed={notesOn} disabled={busy} onClick={onNotes}
          style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", height: 32, padding: "0 12px", display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap", borderRadius: 8, margin: "6px 0", background: notesOn ? "var(--ui-hover)" : "transparent", ...text, fontSize: 13.5, opacity: busy ? 0.6 : 1 }}>
          <span style={{ color: notesOn ? C.ink : C.slate, fontWeight: notesOn ? 600 : 500 }}>With notes</span>
        </button>
      ) : null}
    </div>
  );
}

// The results' "⋯" menu (plan 13, step 6): the things you do now and then, such as Import, kept out of the toolbar.
// items: [{ id, label, icon, onClick, title }]
export function MoreMenu({ items, label = "More" }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const shown = (items || []).filter(Boolean);
  if (!shown.length) return null;
  return (
    <div ref={box} style={{ position: "relative" }}>
      <button type="button" aria-haspopup="true" aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen((v) => !v)}
        style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", width: 34, height: 34, display: "inline-flex", alignItems: "center", justifyContent: "center", border: `1px solid ${C.border}`, borderRadius: 8, background: C.surface, color: C.ink }}>
        <MoreHorizontal size={16} aria-hidden="true" />
      </button>
      {open ? (
        <div role="menu" style={{ position: "absolute", right: 0, top: 40, zIndex: 20, minWidth: 220, padding: 6, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 10, boxShadow: "0 8px 24px rgba(15,23,42,0.12)" }}>
          {shown.map((it) => {
            const Icon = it.icon;
            return (
              <button key={it.id} type="button" role="menuitem" title={it.title} onClick={() => { setOpen(false); it.onClick(); }}
                style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", width: "100%", display: "flex", alignItems: "center", gap: 8, padding: "8px 10px", borderRadius: 6, ...text, fontSize: 13, color: C.ink }}
                onMouseEnter={(e) => { e.currentTarget.style.background = C.paperSoft; }} onMouseLeave={(e) => { e.currentTarget.style.background = "transparent"; }}>
                {Icon ? <Icon size={14} aria-hidden="true" color={C.slate} /> : null}{it.label}
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

// A field's help as a small ⓘ beside its name (plan 13, step 6), instead of a paragraph under the field. Hover or focus shows it.
export function LabelTip({ children, tip, style }) {
  return (
    <span style={{ ...style, display: "inline-flex", alignItems: "center", gap: 4 }}>
      {children}
      <span tabIndex={0} role="img" aria-label={tip} title={tip} style={{ display: "inline-flex", color: C.slateLight, cursor: "help" }}><Info size={12} aria-hidden="true" /></span>
    </span>
  );
}

// "View · Best match" button; opens the sort order and results-per-page choices.
export function ViewMenu({ sortLabel, sortValue, sortOptions, onSort, pageSize, pageSizes, onPageSize, busy }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const row = (on) => ({ all: "unset", cursor: "pointer", boxSizing: "border-box", width: "100%", display: "flex", alignItems: "center", gap: 8, padding: "7px 10px", borderRadius: 6, ...text, fontSize: 13, color: C.ink, fontWeight: on ? 600 : 400, background: on ? C.paperSoft : "transparent" });
  return (
    <div ref={box} style={{ position: "relative" }}>
      <button type="button" aria-haspopup="true" aria-expanded={open} disabled={busy} onClick={() => setOpen((v) => !v)}
        style={{ all: "unset", cursor: busy ? "default" : "pointer", boxSizing: "border-box", height: 34, padding: "0 12px", display: "inline-flex", alignItems: "center", gap: 7, border: `1px solid ${C.border}`, borderRadius: 8, background: C.surface, ...text, fontSize: 13, color: C.ink, whiteSpace: "nowrap", opacity: busy ? 0.6 : 1 }}>
        <SlidersHorizontal size={14} aria-hidden="true" />
        View · {sortLabel}
      </button>
      {open ? (
        <div role="menu" style={{ position: "absolute", right: 0, top: 40, zIndex: 20, width: 220, padding: 6, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 10, boxShadow: "0 8px 24px rgba(15,23,42,0.12)" }}>
          <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, padding: "6px 10px 4px", textTransform: "uppercase", letterSpacing: 0.4 }}>Sort</div>
          {sortOptions.map(([v, l]) => (
            <button key={v} type="button" role="menuitemradio" aria-checked={sortValue === v} style={row(sortValue === v)} onClick={() => { onSort(v); setOpen(false); }}>
              <span style={{ width: 14, display: "inline-flex" }}>{sortValue === v ? <Check size={13} aria-hidden="true" /> : null}</span>{l}
            </button>
          ))}
          <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, padding: "10px 10px 4px", textTransform: "uppercase", letterSpacing: 0.4 }}>Per page</div>
          {pageSizes.map((n) => (
            <button key={n} type="button" role="menuitemradio" aria-checked={pageSize === n} style={row(pageSize === n)} onClick={() => { onPageSize(n); setOpen(false); }}>
              <span style={{ width: 14, display: "inline-flex" }}>{pageSize === n ? <Check size={13} aria-hidden="true" /> : null}</span>{n}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// One collapsible group in the filters column, with how many of its filters are on and a × to clear them.
// chips: [{ id, text, onRemove }], shown under the name only while the group is closed, so a closed group still says what it is filtering on.
export function FilterGroup({ title, active = 0, onClear, open, onToggle, children, chips = [] }) {
  const shown = chips.slice(0, 3);
  return (
    <section style={{ borderBottom: `1px solid ${C.lineStrong}` }}>{/* darker than the panel's own grey so the groups read as separate */}
      {/* One whole-row button, like Apollo's: the name, how many filters are on, and the arrow all open and close the group. */}
      <button type="button" aria-expanded={open} aria-label={open ? `Hide ${title}` : `Show ${title}`} onClick={onToggle}
        style={{ all: "unset", boxSizing: "border-box", cursor: "pointer", width: "100%", display: "flex", alignItems: "center", gap: 8, padding: "11px 4px 11px 2px", ...text, fontSize: 13, fontWeight: 500, color: C.ink }}>
        {active ? <span aria-hidden="true" style={{ width: 6, height: 6, borderRadius: 3, background: C.cobalt, flex: "none" }} /> : null}
        <span style={{ flex: 1, minWidth: 0 }}>{title}</span>
        {active ? (
          <span role="button" tabIndex={0} title={`Clear ${title}`} aria-label={`Clear ${title}`}
            onClick={(e) => { e.stopPropagation(); onClear(); }}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); onClear(); } }}
            style={{ display: "inline-flex", alignItems: "center", gap: 3, fontSize: 11.5, fontWeight: 500, color: C.slate, background: C.paperSoft, borderRadius: 999, padding: "1px 7px" }}>
            {active} <X size={11} />
          </span>
        ) : null}
        <ChevronDown size={15} aria-hidden="true" color={C.slate} style={{ flex: "none", transform: open ? "rotate(180deg)" : "none", transition: "transform .15s" }} />
      </button>
      {!open && shown.length ? (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, padding: "0 2px 12px" }}>
          {shown.map((c) => (
            <button key={c.id} type="button" title={`Remove ${c.text}`} aria-label={`Remove ${c.text}`} onClick={c.onRemove}
              style={{ all: "unset", cursor: "pointer", boxSizing: "border-box", maxWidth: "100%", display: "inline-flex", alignItems: "center", gap: 4, ...text, fontSize: 12, color: C.ink, background: C.paperSoft, borderRadius: 999, padding: "2px 8px" }}>
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.text}</span> <X size={11} aria-hidden="true" style={{ flex: "none" }} />
            </button>
          ))}
          {chips.length > shown.length ? <button type="button" onClick={onToggle} style={{ all: "unset", cursor: "pointer", ...text, fontSize: 12, color: C.slate, padding: "2px 4px" }}>+{chips.length - shown.length} more</button> : null}
        </div>
      ) : null}
      {open ? <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: "0 2px 14px" }}>{children}</div> : null}
    </section>
  );
}

const th = { ...text, fontSize: 11.5, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".04em", textAlign: "left", padding: "7px 12px", background: C.neutralBg, borderBottom: `1px solid ${C.border}`, position: "sticky", top: 0, zIndex: 3, whiteSpace: "nowrap" };
const td = { ...text, fontSize: 13, color: C.textInk, padding: "5px 12px", borderBottom: `1px solid ${C.borderLight}`, verticalAlign: "middle" };
const pinned = (left, z = 2) => ({ position: "sticky", left, zIndex: z, background: C.surface });
// Pinned by default through GridTools, so the person can unpin them and the unpin is remembered.
const COMPANY_PIN = ["Company"];
const NAME_PIN = ["Name"];
const HIDDEN_COLUMNS = ["Age", "Size (accounts)"]; // one click away under Columns
const COLUMN_NAMES = { industry: "Industry", location: "Location", website: "Website", phone: "Phone", email: "Email", links: "Links", size: "Size (accounts)", employees: "Employees", age: "Age", distance: "Distance" };
const COLUMN_STORE = "aivhub_column_order_find-companies";
export const DEFAULT_COLUMNS = ["industry", "location", "website", "phone", "email", "links", "size", "employees", "age", "distance"];

// The saved order, kept in this browser;a column added later joins at the end.
export function columnOrder(saved) {
  const known = Array.isArray(saved) ? saved.filter((k) => DEFAULT_COLUMNS.includes(k)) : [];
  const out = [...new Set(known)];
  return [...out, ...DEFAULT_COLUMNS.filter((k) => !out.includes(k))];
}

function useColumnOrder(hasDistance) {
  const [saved, setSaved] = useState(() => { try { return JSON.parse(localStorage.getItem(COLUMN_STORE) || "null"); } catch { return null; } });
  const set = (next) => { setSaved(next); try { localStorage.setItem(COLUMN_STORE, JSON.stringify(next)); } catch { /* the order just isn't remembered */ } };
  return [columnOrder(saved).filter((k) => k !== "distance" || hasDistance), set];
}

export function ageOf(date) {
  const m = String(date || "").match(/(\d{4})/);
  if (!m) return "–";
  const years = new Date().getFullYear() - Number(m[1]);
  return years < 1 ? "New" : `${years} yr${years === 1 ? "" : "s"}`;
}

function ColumnOrder({ order, setOrder }) {
  const [open, setOpen] = useState(false);
  const move = (k, d) => { const i = order.indexOf(k), j = i + d; if (j < 0 || j >= order.length) return; const next = [...order]; [next[i], next[j]] = [next[j], next[i]]; setOrder(next); };
  return (
    <div style={{ position: "relative", display: "flex", justifyContent: "flex-end", padding: "4px 12px 0" }}>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-expanded={open} onClick={() => setOpen(!open)} title="Change the order of the columns. It is remembered for you">Column order</button>
      {open ? (
        <div role="dialog" aria-label="Column order" style={{ position: "absolute", right: 12, top: 30, zIndex: 20, background: C.surface, border: `1px solid ${C.border}`, borderRadius: 8, padding: 8, minWidth: 220, boxShadow: "0 6px 20px rgba(0,0,0,.12)" }}>
          {order.map((k, i) => (
            <div key={k} style={{ display: "flex", alignItems: "center", gap: 6, padding: "2px 0", ...text, fontSize: 13 }}>
              <span style={{ flex: 1 }}>{COLUMN_NAMES[k]}</span>
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={`Move ${COLUMN_NAMES[k]} left`} disabled={i === 0} onClick={() => move(k, -1)}>←</button>
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={`Move ${COLUMN_NAMES[k]} right`} disabled={i === order.length - 1} onClick={() => move(k, 1)}>→</button>
            </div>
          ))}
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ marginTop: 6 }} onClick={() => setOrder(null)}>Reset order</button>
        </div>
      ) : null}
    </div>
  );
}

function HeaderFilter({ label, on, onClick, tip }) {
  if (!onClick) return label;
  return <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>{label}
    <button type="button" className={`ui-chip${on ? " is-active" : ""}`} aria-pressed={on} aria-label={`Has ${label.toLowerCase()}`} title={on ? `Showing only companies with a ${label.toLowerCase()}. Click to show all` : tip}
      onClick={(e) => { e.stopPropagation(); onClick(); }} style={{ fontSize: 10.5, padding: "1px 6px", ...(on ? { background: "var(--ui-accent-soft)", color: "var(--ui-accent-ink)" } : null) }}>Has {label.toLowerCase()}</button></span>;
}

export function AddressNote({ c }) {
  return c?.address_note ? <div title={c.address_why || undefined} style={{ ...text, fontSize: 10.5, color: C.warningInk, whiteSpace: "normal", maxWidth: 190, lineHeight: 1.35 }}>{c.address_note}</div> : null;
}

function Cell({ children, style, title, onClick }) {
  return <td style={{ ...td, ...style }} title={title || undefined} onClick={onClick}>{children}</td>;
}

function link(url) {
  const d = domainOf(url);
  if (!d) return null;
  return <a className="fl-quiet-link" href={String(url).startsWith("http") ? url : `https://${url}`} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>{d} <ExternalLink size={11} className="fl-row-extra" /></a>;
}

// Where the contact is on file: shown as-is when we hold it, otherwise a button that opens the profile to look for it.
export function Reach({ value, kind, onFind, web, state, missed, closed, onOpen, confirmed, who, listing, quiet, first, onGet, note, source, picks = 0, onChoose = null, enriched = "" }) {
  const price = useLookupPrice();
  // Enrich found several and couldn't tell which is this company's, so none was saved: say so and list them right here. No new search.
  if (!value && picks && onChoose) {
    return <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={(e) => { e.stopPropagation(); onChoose(); }}
      title={`Enrich found ${picks} different ${kind === "phone" ? "numbers" : "addresses"} and couldn't tell which is this company's, so none was saved. Click to choose. Free.`}>
      {picks} found · choose</button>;
  }
  if (value && kind === "phone" && note && note.startsWith("On the TPS")) return <span title={`${note}. ${source ? `From ${source}.` : ""}`} style={{ whiteSpace: "nowrap" }}><span style={{ color: C.slateLight, fontVariantNumeric: "tabular-nums", textDecoration: "line-through" }}>{value}</span> <span style={{ ...text, fontSize: 10.5, color: C.red }}>TPS</span></span>;
  if (value && source && kind !== "website" && !note) return <span title={`From ${source}`} style={{ whiteSpace: "nowrap" }}><Reach value={value} kind={kind} who={who} quiet={quiet} /></span>;
  if (value && note && kind !== "website") return <span title={note} style={{ whiteSpace: "nowrap" }}><Reach value={value} kind={kind} who={who} quiet={quiet} /> <span style={{ ...text, fontSize: 10.5, color: C.red }}>{note.startsWith("On the TPS") ? "TPS" : "Ask first"}</span></span>;
  // No website of its own, but the company's exact page on a directory or social site: shown as that, with the site's name.
  if (!value && !web && kind === "website" && listing && listing.url) {
    return <span style={{ whiteSpace: "nowrap" }} title={`${listing.why || ""}. This is the company's page on ${listing.site}, not a website of its own.`}>
      <a href={listing.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} style={{ color: C.cobalt, display: "inline-flex", alignItems: "center", gap: 3 }}>Listed on {listing.site} <ExternalLink size={11} /></a>{" "}
      <span style={{ ...text, fontSize: 10.5, color: listing.confirmed ? C.green : C.slate }}>{listing.confirmed ? "page confirmed" : "unconfirmed"}</span></span>;
  }
  if (!value && closed) return <span style={{ color: C.slateLight }} title="We hold this. Use Reveal on the row">Held</span>;
  if (!value && web) {
    return <span title={confirmed ? "Confirmed by the business, through a form we emailed it" : "Found by a web search for this company"} style={{ whiteSpace: "nowrap" }}>{kind === "website" ? link(web) : kind === "phone" ? <a href={`tel:${String(web).replace(/\s+/g, "")}`} onClick={(e) => e.stopPropagation()} style={{ color: C.textInk, fontVariantNumeric: "tabular-nums" }}>{web}</a> : web} <span style={{ ...text, fontSize: 10.5, color: C.slate }}>web</span></span>;
  }
  const busyHere = state === "busy"; // this cell's own lookup; the other cell in the row is never touched by it
  if (!value && busyHere) return <span style={{ ...muted, fontSize: 12 }}>Looking…</span>;
  // The search found close matches and the person has not chosen yet: reopen them, no new search.
  if (!value && state === "options") return <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" title="Check the closest matches and choose the right one" onClick={(e) => { e.stopPropagation(); onFind(); }}><Search size={13} /> Check matches</button>;
  // A lookup that ran and found nothing is shown as that, also after a refresh. It stays a button: not finding it is not proof it is not there.
  if (!value && (state === "none" || missed)) {
    const on = missed ? new Date(missed) : null;
    const date = on && !Number.isNaN(on.getTime()) ? ` on ${on.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })}` : "";
    return (
      <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={(e) => { e.stopPropagation(); onFind(); }}
        title={`We looked${date} and nothing confirmed turned up for the ${kind}. That doesn't mean there isn't one. Search again.`}>
        <XCircle size={13} color={C.red} aria-hidden="true" /> Nothing confirmed · search again
      </button>
    );
  }
  if (value && kind === "website") return <span title={source ? `From ${source}` : undefined} style={{ whiteSpace: "nowrap" }}>{link(value)}</span>;
  if (value) return kind === "phone" ? <><a href={`tel:${value.replace(/\s+/g, "")}`} onClick={(e) => e.stopPropagation()} style={{ color: C.textInk, fontVariantNumeric: "tabular-nums" }}>{value}</a> <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Call this number from your browser" aria-label={`Call ${who || value} in the browser`} onClick={(e) => { e.stopPropagation(); openPhone({ number: value, name: who || "" }); }}><PhoneCall size={13} /></button></> : <a href={`mailto:${value}`} onClick={(e) => e.stopPropagation()} style={{ color: C.textInk }}>{value}</a>;
  const cost = price || "credits";
  // One quiet "Enrich contact" per row, in the first empty cell; the other empty cells stay plain. The most it can cost shows on hover.
  if (quiet && onGet) {
    if (!first) return <span style={{ color: C.slateLight }} aria-hidden="true">–</span>;
    // Already enriched: the button says so, and searches again only for what is still missing (tester, 13 Dec: an enriched row still said "Enrich contact").
    if (enriched) return <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title={`${enriched}. Search again for what is still missing. ${cost} at most, only charged for what is found. You see the price before anything is charged`} onClick={(e) => { e.stopPropagation(); onGet(); }}><Search size={13} /> Enrich again</button>;
    return <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title={`Look for the website, phone and email this company is missing. ${cost} at most, only charged for what is found. You see the price before anything is charged`} onClick={(e) => { e.stopPropagation(); onGet(); }}><Search size={13} /> Enrich contact</button>;
  }
  const tip = kind === "email" ? `Look for this company's email. ${cost} if found. Nothing is charged for a miss` : `Look for this company's ${kind}. ${cost} if found, the same whether the web search or the deep web search finds it. We search the web first, and run the deep web search only if that finds nothing. Nothing is charged for a miss`;
  const Icon = kind === "phone" ? Phone : kind === "website" ? Globe : Mail;
  return <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title={tip} onClick={(e) => { e.stopPropagation(); onFind(); }}><Icon size={13} /> {kind === "phone" ? "Find phone" : kind === "website" ? "Find website" : "Find email"}<span style={{ ...muted, fontSize: 11, marginLeft: 4 }}>· {price ? `${price} if found` : "charged if found"}</span></button>;
}

const FbIcon = ({ size = 16 }) => <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><path d="M13.5 21v-7.5h2.6l.4-3h-3V8.6c0-.9.3-1.5 1.5-1.5h1.6V4.4c-.3 0-1.2-.1-2.3-.1-2.3 0-3.9 1.4-3.9 4v2.2H7.8v3h2.6V21h3.1z" /></svg>;
const XIcon = ({ size = 16 }) => <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><path d="M17.8 3h3.1l-6.8 7.7L22 21h-6.3l-4.9-6.4L5.2 21H2.1l7.3-8.3L2 3h6.4l4.4 5.9L17.8 3zm-1.1 16.2h1.7L7.3 4.7H5.5l11.2 14.5z" /></svg>;

const IgIcon = ({ size = 16 }) => <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3.5" y="3.5" width="17" height="17" rx="5" /><circle cx="12" cy="12" r="4" /><circle cx="17.2" cy="6.8" r="0.8" fill="currentColor" /></svg>;

const NETWORKS = [
  { k: "website", label: "Website", Icon: Link2 },
  { k: "linkedin", label: "LinkedIn page", Icon: Briefcase },
  { k: "facebook", label: "Facebook page", Icon: FbIcon },
  { k: "x", label: "X profile", Icon: XIcon },
  { k: "instagram", label: "Instagram profile", Icon: IgIcon },
];

// Every public page we hold for the company, as icons: a link when we have it, a faint button that looks for just that page when we do not.
// Each icon works on its own: the website never searches for LinkedIn, and LinkedIn never searches for Facebook.
function LinksCell({ c, onFind, onReveal, lookups }) {
  const socialPrice = useRatePrice("lead_social");
  const siteLookup = useLookupPrice();
  return (
    <span style={{ display: "inline-flex", gap: 9, alignItems: "center" }}>
      {NETWORKS.map(({ k, label, Icon }) => {
        const url = k === "website" ? c.website || c.web_website : (c.links || {})[k];
        const state = (lookups || {})[`${c.id}:${k}`];
        const href = url && (/^https?:/i.test(url) ? url : `https://${url}`);
        const wrap = { display: "inline-flex", alignItems: "center" };
        const anchor = k === "website" ? {} : { "data-reach": `${c.id}:${k}` };
        if (href) return <span key={k} {...anchor} style={wrap}><a href={href} target="_blank" rel="noreferrer" title={label} aria-label={label} onClick={(e) => e.stopPropagation()} style={{ color: C.ink, display: "inline-flex" }}><Icon size={17} /></a></span>;
        if (k === "website" && (c.closed || {}).website) return <span key={k} style={wrap} title="We hold this. Use Reveal on the row"><span style={{ color: C.slateLight, opacity: 0.5, display: "inline-flex" }}><Icon size={17} /></span></span>;
        const pending = state === "options";
        const tip = state === "busy" ? "Looking…" : pending ? "Check the closest matches and choose the right one" : state === "none" || (c.missed || {})[k] ? `Not found right now. Try again later` : `Find the ${label.toLowerCase()}${(k === "website" ? siteLookup : socialPrice) ? ` · ${k === "website" ? siteLookup : socialPrice} if found` : ""}`;
        return (
          <span key={k} {...anchor} style={wrap}>
            <button type="button" title={tip} aria-label={pending ? `Check matches for the ${label}` : `Find the ${label}`} disabled={state === "busy"} onClick={(e) => { e.stopPropagation(); onFind(c, k); }}
              style={{ all: "unset", cursor: "pointer", display: "inline-flex", color: pending ? C.cobalt : C.slate, opacity: pending ? 1 : state === "busy" ? 0.6 : 0.35, borderBottom: pending ? `2px solid ${C.cobalt}` : "2px solid transparent" }}>
              <Icon size={17} />
            </button>
          </span>
        );
      })}
    </span>
  );
}

function SaveCell({ saved, onSave }) {
  return saved
    ? <span style={{ ...text, fontSize: 12.5, color: C.green, display: "inline-flex", alignItems: "center", gap: 4, whiteSpace: "nowrap" }}><Check size={14} /> Saved</span>
    : <button type="button" title="Save this company to your Unsorted list" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={(e) => { e.stopPropagation(); onSave(); }}><Plus size={14} /> Save</button>;
}

// Results in "Best match" order come in three groups; a header marks where each begins.
function Divider({ profile, count, cols }) {
  const p = PROFILE[profile] || PROFILE.basic;
  return (
    <tr>
      {/* A quiet group header (plan 13): grey like the table's own header, with the group's colour only in its dot. */}
      <td colSpan={cols} style={{ ...text, padding: "8px 12px", background: C.paperSoft, color: C.textInk, fontSize: 12.5, fontWeight: 600, borderBottom: `1px solid ${C.border}`, borderTop: `1px solid ${C.border}` }}>
        <span aria-hidden="true" style={{ display: "inline-block", width: 7, height: 7, borderRadius: 999, background: p.fg, marginRight: 8, verticalAlign: "middle" }} />
        {p.label}{count != null ? <span style={{ color: C.slate, fontWeight: 500 }}> · {count.plus ? "over " : ""}{Number(count.n).toLocaleString()}</span> : ""} <span style={{ fontWeight: 400, color: C.slate }}>· {p.note}</span>
      </td>
    </tr>
  );
}

function CompanyCards({ rows, picked, onPick, onOpen, onChoose = null, isSaved, onSave, tiers, grouped, activeId, showFit, onFindSite, onReveal, onGetContacts, lookups, busy }) {
  let last = null;
  const seen = new Set();
  return (
    <div className="fl-cards" aria-busy={busy || undefined} style={{ opacity: busy ? 0.55 : 1 }}>
      <style>{CARDS_CSS}</style>
      {rows.map((c) => {
        const head = grouped && c.profile !== last ? c.profile : null;
        last = c.profile;
        const first = head && !seen.has(head);
        if (head) seen.add(head);
        const count = first && tiers && tiers[head] != null ? ` · ${tiers.capped && tiers[head] >= 10000 ? "over " : ""}${Number(tiers[head]).toLocaleString()}` : "";
        const p = head ? PROFILE[head] || PROFILE.basic : null;
        const on = picked.has(c.id);
        const where = [c.region, c.postcode].filter(Boolean).join(" ");
        const meta = [plainSector(c.industry), where].filter(Boolean).join(" · ");
        return (
          <React.Fragment key={c.id}>
            {head ? <div className="fl-cards-group" style={{ background: p.bg, color: p.fg }}>{p.label}{count}</div> : null}
            <article className="fl-co" data-on={on} data-active={activeId === c.id} data-company-row={c.id} onClick={() => onOpen(c)}>
              <label className="row-tick" title="Select this company" onClick={(e) => e.stopPropagation()}>
                <input type="checkbox" aria-label={`Select ${c.name}`} checked={on} onChange={() => onPick(c.id)} />
              </label>
              <div className="fl-co-body">
                <div className="fl-co-top">
                  <CompanyAvatar c={c} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <button type="button" className="fl-co-name" onClick={(e) => { e.stopPropagation(); onOpen(c); }}>{displayName(c.name)}</button>
                    {c.registration_number || legalTag(c.company_category, c.registration_number) ? <div className="fl-co-sub">{[legalTag(c.company_category, c.registration_number), c.registration_number ? regNumberLabel(c.registration_number) : ""].filter(Boolean).join(" · ")}</div> : null}
                    <div onClick={(e) => e.stopPropagation()} style={{ marginTop: 1, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><SourceBadge account={c} /><SearchedMark company={c} /></div>
                  </div>
                  <SaveCell saved={isSaved(c)} onSave={() => onSave(c)} />
                </div>
                {meta ? <div className="fl-co-meta">{meta}</div> : null}<AddressNote c={c} />
                {showFit ? <FitBadge fit={c.fit} /> : null}
                {c.signals?.length ? <SignalTags signals={c.signals} /> : null}
                <div className="fl-co-reach" onClick={(e) => e.stopPropagation()}>
                  <span data-reach={`${c.id}:phone`}><Reach source={(c.field_sources || {}).phone} note={(c.contact_notes || {}).phone} value={c.phone} who={c.name} kind="phone" picks={(c.picks || {}).phone} onChoose={() => (onChoose ? onChoose(c, "phone") : onOpen(c))} quiet enriched={enrichedWord(c)} first={firstMissing(c) === "phone"} onGet={() => onGetContacts?.([c])} web={c.confirmed_phone || c.web_phone} confirmed={Boolean(c.confirmed_phone)} closed={(c.closed || {}).phone} onOpen={() => onReveal(c, "phone")} state={(lookups || {})[`${c.id}:phone`]} missed={(c.missed || {}).phone} onFind={() => onFindSite(c, "phone")} /><FieldMark flags={c.restricted} field="phone" /></span>
                  <span data-reach={`${c.id}:email`}><Reach source={(c.field_sources || {}).email} note={(c.contact_notes || {}).email} value={c.email} kind="email" picks={(c.picks || {}).email} onChoose={() => (onChoose ? onChoose(c, "email") : onOpen(c))} quiet enriched={enrichedWord(c)} first={firstMissing(c) === "email"} onGet={() => onGetContacts?.([c])} web={c.web_email} closed={(c.closed || {}).email} onOpen={() => onReveal(c, "email")} state={(lookups || {})[`${c.id}:email`]} missed={(c.missed || {}).email} onFind={() => onFindSite(c, "email")} /><FieldMark flags={c.restricted} field="email" /></span>
                  {c.website ? <span>{link(c.website)}<FieldMark flags={c.restricted} field="website" /></span> : null}
                </div>
                <div className="fl-co-links" onClick={(e) => e.stopPropagation()} style={{ marginTop: 6 }}><LinksCell c={c} onFind={onFindSite} onReveal={onReveal} lookups={lookups} /></div>
              </div>
            </article>
          </React.Fragment>
        );
      })}
    </div>
  );
}

// How an enriched row looks while and after Enrich contact runs: it keeps its place and takes a colour for what happened to it.
export const ROW_TONE = {
  enriching: { bg: C.cobaltSoft, chipBg: C.infoSoft, ink: C.cobaltDeep, label: "Enriching" },
  done: { bg: C.greenSoft, chipBg: C.tealSoft, ink: C.successInk, label: "Checked" },
  problem: { bg: C.dangerBg, chipBg: C.pillBadBg, ink: C.dangerInk, label: "Dissolved" },
};
const ROW_CSS = `
.fl-row--enriching td:first-child{box-shadow:inset 3px 0 0 ${C.cobalt}}
.fl-row--done td:first-child{box-shadow:inset 3px 0 0 ${C.green}}
.fl-row--problem td:first-child{box-shadow:inset 3px 0 0 ${C.redSolid}}
.fl-name-live{background:linear-gradient(90deg,currentColor 0%,currentColor 35%,${C.cobalt} 50%,currentColor 65%,currentColor 100%);background-size:250% 100%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;animation:flNameSweep 1.6s linear infinite}
.fl-row--enriching .fl-state{animation:flStatePulse 1.4s ease-in-out infinite}
@keyframes flNameSweep{from{background-position:100% 0}to{background-position:-100% 0}}
@keyframes flStatePulse{50%{opacity:.55}}
@media (prefers-reduced-motion:reduce){.fl-name-live,.fl-row--enriching .fl-state{animation:none}.fl-name-live{-webkit-text-fill-color:currentColor}}
`;

export function CompaniesTable({ contactOn = {}, onToggleContact, rowStates = {}, newOn = {}, onGetContacts, rows, picked, onPick, onPickAll, onChoose = null, onOpen, isSaved, onSave, tiers, capped, grouped, activeId, onFindSite, onReveal, onRevealRow, lookups, busy, showFit = false, fitSorted = false, onSortFit, sortKey = "", onSortBy }) {
  const narrow = useNarrow();
  const hasDistance = rows.some((c) => c.distance_miles != null);
  const [order, setOrder] = useColumnOrder(hasDistance);
  if (narrow) return <CompanyCards rows={rows} picked={picked} onPick={onPick} onOpen={onOpen} onChoose={onChoose} isSaved={isSaved} onSave={onSave} tiers={tiers} grouped={grouped} activeId={activeId} showFit={showFit} onFindSite={onFindSite} onReveal={onReveal} onGetContacts={onGetContacts} lookups={lookups} busy={busy} />;
  const allOn = rows.length > 0 && rows.every((c) => picked.has(c.id));
  const cols = (showFit ? 3 : 2) + order.length + 1;
  const sortHead = (label, key, tip) => (
    <th style={th} aria-sort={sortKey === key ? (key === "age" || key === "distance" ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => onSortBy?.(key)} disabled={busy || sortKey === key || !onSortBy} title={sortKey === key ? tip : `Sort: ${tip.toLowerCase()}`}
        style={{ all: "unset", cursor: sortKey === key || !onSortBy ? "default" : "pointer" }}>{label}{sortKey === key ? " ↓" : ""}</button>
    </th>
  );
  const heads = {
          industry: <th style={th}>Industry</th>,
          location: <th style={th}>Location</th>,
          website: <th style={th}>Website</th>,
          phone: <th style={th} aria-sort="none"><HeaderFilter label="Phone" on={contactOn.has_phone} onClick={onToggleContact ? () => onToggleContact("hasPhone") : null} tip="Only companies with a phone number we hold" /></th>,
          email: <th style={th} aria-sort="none"><HeaderFilter label="Email" on={contactOn.has_email} onClick={onToggleContact ? () => onToggleContact("hasEmail") : null} tip="Only companies with an email we hold" /></th>,
          links: <th style={th} title="Website, LinkedIn, Facebook and X. A faint icon means we have not found that page yet: click it to look.">Links</th>,
          size: <th style={th} title="From the company's filed accounts, not headcount">Size (accounts)</th>,
          employees: sortHead("Employees", "employees", "Most employees first"),
          age: sortHead("Age", "age", "Oldest first"),
          distance: sortHead("Distance", "distance", "Nearest first"),
        };
  const seen = new Set();
  let last = null; // a divider is drawn whenever the group changes, so no row ever sits under the wrong heading
  return (
    <>
    <GridTools id="find-companies" pinned={COMPANY_PIN} hiddenByDefault={HIDDEN_COLUMNS} into="fl-grid-tools" />
    <ColumnOrder order={order} setOrder={setOrder} />
    <style>{ROW_CSS}</style>
    <div className="ui-scroll fl-table" aria-busy={busy || undefined} style={{ opacity: busy ? 0.55 : 1, transition: "opacity .15s" }}>
      <table style={{ borderCollapse: "separate", borderSpacing: 0, width: "100%", minWidth: showFit ? 1200 : 1020 }}>
        <thead>
          <tr>
            <th style={{ ...th, ...pinned(0, 4), width: 48, padding: 0, background: C.neutralBg }}><label className="row-tick" title="Select every company shown"><input type="checkbox" aria-label="Select every company shown" checked={allOn} onChange={(e) => onPickAll(e.target.checked)} /></label></th>
            <th style={{ ...th, background: C.neutralBg, minWidth: 260, maxWidth: 320 }}>Company</th>
            {showFit ? (
              <th style={th} aria-sort={fitSorted ? "descending" : "none"}>
                <button type="button" onClick={onSortFit} disabled={busy || fitSorted || !onSortFit} title={fitSorted ? "Sorted by best fit" : "Sort by best fit"}
                  style={{ all: "unset", cursor: fitSorted ? "default" : "pointer" }}>Fit{fitSorted ? " ↓" : ""}</button>
              </th>
            ) : null}
            {order.map((k) => <React.Fragment key={k}>{heads[k]}</React.Fragment>)}
            <th style={{ ...th, textAlign: "right" }} aria-label="Actions" />
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => {
            const head = grouped && c.profile !== last ? c.profile : null;
            last = c.profile;
            const firstOfGroup = head && !seen.has(head);
            if (head) seen.add(head);
            const groupCount = head && tiers ? tiers[head] : null; // null when it can't be known (past the 10,000 counted)
            const tier = firstOfGroup && groupCount != null ? { n: groupCount, plus: tiers.capped && groupCount >= 10000 ? "over" : "" } : null;
            const on = picked.has(c.id);
            const state = rowStates[c.id];
            const bg = state ? ROW_TONE[state].bg : activeId === c.id ? C.cobaltSoft : on ? C.cobaltSoft : C.surface;
            const cells = {
              industry: <Cell style={{ maxWidth: 210, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }} title={c.why ? `Why it matched: ${c.why}` : plainSector(c.industry)}>{plainSector(c.industry) || "–"}</Cell>,
              location: <Cell style={{ whiteSpace: "nowrap" }} title={addressTip(c) || undefined}>{[c.region, c.postcode].filter(Boolean).join(" ") || "–"}{c.address_kind && !c.address_note ? <span style={{ ...text, fontSize: 10.5, color: C.slate, marginLeft: 6 }}>{c.address_kind === "Trading address" ? "Trading" : "Reg. office"}</span> : null}<AddressNote c={c} /></Cell>,
              website: <Cell style={{ whiteSpace: "nowrap" }}><span data-reach={`${c.id}:website`}>{link(c.website) || <Reach value="" kind="website" quiet enriched={enrichedWord(c)} first={firstMissing(c) === "website"} onGet={() => onGetContacts?.([c])} listing={c.listing_page} web={c.confirmed_website || c.web_website} confirmed={Boolean(c.confirmed_website)} closed={(c.closed || {}).website} onOpen={() => onReveal(c, "website")} state={(lookups || {})[`${c.id}:website`]} missed={(c.missed || {}).website} onFind={() => onFindSite(c, "website")} />}<FieldMark flags={c.restricted} field="website" /></span>{(newOn[c.id] || []).includes("website") ? <NewTag /> : null}</Cell>,
              phone: <Cell style={{ whiteSpace: "nowrap" }}><span data-reach={`${c.id}:phone`}><Reach source={(c.field_sources || {}).phone} note={(c.contact_notes || {}).phone} value={c.phone} who={c.name} kind="phone" picks={(c.picks || {}).phone} onChoose={() => (onChoose ? onChoose(c, "phone") : onOpen(c))} quiet enriched={enrichedWord(c)} first={firstMissing(c) === "phone"} onGet={() => onGetContacts?.([c])} web={c.confirmed_phone || c.web_phone} confirmed={Boolean(c.confirmed_phone)} closed={(c.closed || {}).phone} onOpen={() => onReveal(c, "phone")} state={(lookups || {})[`${c.id}:phone`]} missed={(c.missed || {}).phone} onFind={() => onFindSite(c, "phone")} /><FieldMark flags={c.restricted} field="phone" />{c.restricted?.phone ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm fl-row-extra" title="Google numbers are not stored: opens the company and shows it live from Google" onClick={(e) => { e.stopPropagation(); onOpen(c); }} style={{ marginLeft: 4 }}>Google · view</button> : null}</span>{(newOn[c.id] || []).includes("phone") ? <NewTag /> : null}<MoreContacts kind="phone" values={otherValues(c.more_phones, c.phone || c.confirmed_phone || c.web_phone, "phone")} /></Cell>,
              email: <Cell style={{ whiteSpace: "nowrap" }}><span data-reach={`${c.id}:email`}><Reach source={(c.field_sources || {}).email} note={(c.contact_notes || {}).email} value={c.email} kind="email" picks={(c.picks || {}).email} onChoose={() => (onChoose ? onChoose(c, "email") : onOpen(c))} quiet enriched={enrichedWord(c)} first={firstMissing(c) === "email"} onGet={() => onGetContacts?.([c])} web={c.web_email} closed={(c.closed || {}).email} onOpen={() => onReveal(c, "email")} state={(lookups || {})[`${c.id}:email`]} missed={(c.missed || {}).email} onFind={() => onFindSite(c, "email")} /><FieldMark flags={c.restricted} field="email" /></span>{(newOn[c.id] || []).includes("email") ? <NewTag /> : null}<MoreContacts kind="email" values={otherValues(c.more_emails, c.email || c.web_email, "email")} /></Cell>,
              links: <Cell style={{ whiteSpace: "nowrap" }}><LinksCell c={c} onFind={onFindSite} onReveal={onReveal} lookups={lookups} /></Cell>,
              size: <Cell>{c.size_band && c.size_band !== "unknown" ? SIZE_LABEL[c.size_band] || c.size_band : "–"}</Cell>,
              employees: <Cell style={{ whiteSpace: "nowrap" }} title={c.employees_source === "estimate" ? "An estimate" : c.employees_on ? `From accounts to ${c.employees_on}` : undefined}>{c.employees != null ? Number(c.employees).toLocaleString() : "–"}</Cell>,
              age: <Cell style={{ whiteSpace: "nowrap" }} title={c.incorporation_date || undefined}>{ageOf(c.incorporation_date)}</Cell>,
              distance: <Cell style={{ whiteSpace: "nowrap" }}>{c.distance_miles != null ? `${c.distance_miles} mi` : "–"}</Cell>,
            };
            return (
              <React.Fragment key={c.id}>
                {head ? <Divider profile={head} count={tier} cols={cols} /> : null}
                <tr className={`fl-row${state ? ` fl-row--${state}` : ""}`} onClick={() => onOpen(c)} tabIndex={0} title="Click or press Enter to open this company" onKeyDown={(e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onOpen(c); } }} style={{ cursor: "pointer", background: bg, "--gt-bg": bg }} data-company-row={c.id} data-state={state || undefined}>
                  <Cell style={{ ...pinned(0), width: 48, padding: 0, background: bg }} onClick={(e) => e.stopPropagation()}>
                    <label className="row-tick" title="Select this company"><input type="checkbox" aria-label={`Select ${c.name}`} checked={on} onChange={() => onPick(c.id)} /></label>
                  </Cell>
                  <Cell style={{ background: bg, minWidth: 260, maxWidth: 320 }} title={`${c.name} · Click to open`}>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <CompanyAvatar c={c} size={28} />
                      <div style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", lineHeight: 1.3 }}>
                        <div style={{ fontWeight: 600, color: C.ink, display: "flex", gap: 6, alignItems: "center", whiteSpace: "nowrap" }}>
                          <span title={`${c.name} · Click to open`} className={state === "enriching" ? "fl-name-live" : undefined} style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{displayName(c.name)}</span>{state ? <span className="fl-state" style={{ ...text, fontSize: 10.5, fontWeight: 600, borderRadius: 999, padding: "1px 7px", background: ROW_TONE[state].chipBg, color: ROW_TONE[state].ink, whiteSpace: "nowrap" }}>{ROW_TONE[state].label}</span> : null}
                          {c.favourite || c.pinned ? <span title="Pinned favourite" style={{ color: C.warningBright, marginLeft: 4 }}>★</span> : null}
                          {c.registration_number ? <span title="Verified registration" style={{ color: C.success, marginLeft: 4, fontWeight: 700 }}>✓</span> : null}
                          {legalTag(c.company_category, c.registration_number) ? <span className="fl-row-extra" style={{ ...text, fontSize: 10.5, fontWeight: 600, color: C.slate, background: C.paperSoft, borderRadius: 4, padding: "1px 5px" }}>{legalTag(c.company_category, c.registration_number)}</span> : null}
                          <NotesButton companyId={c.id} name={c.name} />
                          {c.tier === "premises_listing" ? <span title="Listed as a premises (for example a food register), not matched to a company number" style={{ ...text, fontSize: 11, color: C.slate }}>Premises listing</span> : c.tier !== "verified_registry" ? <span title="Found on the web, not read from the official registry" style={{ ...text, fontSize: 11, color: C.slate }}>Web</span> : null}
                          {grouped ? null : <span className="fl-row-extra"><ProfileBadge profile={c.profile} /></span>}
                        </div>
                        {/* The company number and where its details came from share one line, so a row is two lines, not three. */}
                        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0, marginTop: 1 }}>
                          {c.registration_number || c.register ? <span data-register title={c.register ? `Listed on the ${c.register}` : undefined} style={{ ...muted, fontSize: 11, lineHeight: 1.25, whiteSpace: "nowrap" }}>{c.registration_number ? regNumberLabel(c.registration_number) : c.register}</span> : null}
                          <span className="fl-row-extra" onClick={(e) => e.stopPropagation()} style={{ display: "inline-flex", minWidth: 0, gap: 8, alignItems: "center" }}><SourceBadge account={c} /><SearchedMark company={c} /></span>
                        </div>
                        {c.why ? <div title={c.why_sources || c.why} data-why-matched style={{ ...muted, fontSize: 11, lineHeight: 1.25, marginTop: 1, whiteSpace: "normal", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical" }}>Matched: {c.why}</div> : null}
                        {c.signals?.length ? <div style={{ marginTop: 3 }}><SignalTags signals={c.signals} /></div> : null}
                      </div>
                    </div>
                  </Cell>
                  {showFit ? <Cell style={{ maxWidth: 240 }}><FitBadge fit={c.fit} /></Cell> : null}
                  {order.map((k) => <React.Fragment key={k}>{cells[k]}</React.Fragment>)}
                  <Cell style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    {Object.keys(c.closed || {}).length && onRevealRow ? (
                      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Show the website, phone and email we hold for this company. Free."
                        onClick={(e) => { e.stopPropagation(); onRevealRow(c); }}>Reveal</button>
                    ) : null}{" "}
                    <SaveCell saved={isSaved(c)} onSave={() => onSave(c)} />
                  </Cell>
                </tr>
              </React.Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
}

// A person's own email (or the button to find it), with the company's shared address under it, labelled.
function EmailCell({ p, state, onFind }) {
  const own = state || (p.work_email ? { email: p.work_email, status: p.work_email_status || "" } : null);
  const shared = companyEmail(p.company);
  return (
    <div style={{ display: "grid", gap: 3, justifyItems: "start" }}>
      <PersonEmail state={own} onFind={() => onFind?.(p)} />
      {shared && !own?.email ? <span title="The company's shared address, not this person's own" style={{ ...muted, fontSize: 11.5 }}>Company email: {shared}</span> : null}
    </div>
  );
}

function MorePeople({ company, count, onMore }) {
  return <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={(e) => { e.stopPropagation(); onMore(company.id); }}>Show {count.toLocaleString()} more at {company.name}</button>;
}

function PersonCards({ more = {}, onMore, rows, onOpen, isSaved, onSave, picked, onPick, found = {}, onFindEmail }) {
  return (
    <div className="fl-cards">
      <style>{CARDS_CSS}</style>
      {rows.map((p, i) => {
        const c = p.company;
        const extra = rows[i + 1]?.company.id !== c.id ? more[c.id] : 0;
        const name = p.first_name || p.last_name ? `${p.first_name} ${p.last_name}`.trim() : p.name;
        const where = [c.region, c.postcode].filter(Boolean).join(" ");
        return (
          <React.Fragment key={p.id}>
          <article className="fl-co fl-co--person" onClick={() => onOpen(c, p)} data-person-row={p.id}>
            <div className="fl-co-body" style={{ gridColumn: "1 / -1", padding: "10px 12px 12px" }}>
              <div className="fl-co-top">
                {onPick ? <label className="row-tick" title="Select this person" onClick={(e) => e.stopPropagation()}><input type="checkbox" aria-label={`Select ${name}`} checked={picked.has(p.id)} onChange={() => onPick(p.id)} /></label> : null}
                <Avatar name={name} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <button type="button" className="fl-co-name" onClick={(e) => { e.stopPropagation(); onOpen(c, p); }}>{name}</button>
                  <div className="fl-co-sub">{p.role || "Officer"}{p.appointed_on ? ` · on the register since ${p.appointed_on}` : ""}</div>
                </div>
                <SaveCell saved={isSaved(p)} onSave={() => onSave(p)} />
              </div>
              <div className="fl-co-meta" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>{c.name}</div>
              {where ? <div className="fl-co-sub">{where}</div> : null}<AddressNote c={c} />
              <div className="fl-co-reach" onClick={(e) => e.stopPropagation()}>
                <EmailCell p={p} state={found[personKey(p)]} onFind={onFindEmail} />
                {c.phone ? <Reach source={(c.field_sources || {}).phone} note={(c.contact_notes || {}).phone} value={c.phone} who={c.name} kind="phone" onFind={() => onOpen(c, p)} /> : null}
              </div>
            </div>
          </article>
          {extra ? <MorePeople company={c} count={extra} onMore={onMore} /> : null}
          </React.Fragment>
        );
      })}
    </div>
  );
}

export function PeopleTable({ more = {}, onMore, rows, onOpen, onChoose = null, isSaved, onSave, picked = new Set(), onPick, onPickAll, found = {}, onFindEmail, onGetContacts, onReveal, onFindSite, lookups = {}, rowStates = {} }) {
  if (useNarrow()) return <PersonCards more={more} onMore={onMore} rows={rows} onOpen={onOpen} isSaved={isSaved} onSave={onSave} picked={picked} onPick={onPick} found={found} onFindEmail={onFindEmail} />;
  const allOn = rows.length > 0 && rows.every((p) => picked.has(p.id));
  return (
    <>
    <GridTools id="find-people" pinned={NAME_PIN} into="fl-grid-tools" />
    <style>{ROW_CSS}</style>
    <div className="ui-scroll fl-table">
      <table style={{ borderCollapse: "separate", borderSpacing: 0, width: "100%", minWidth: 960 }}>
        <thead>
          <tr>
            {onPick ? <th style={{ ...th, ...pinned(0, 4), width: 48, padding: 0, background: C.neutralBg }}><label className="row-tick" title="Select every person shown"><input type="checkbox" aria-label="Select every person shown" checked={allOn} onChange={(e) => onPickAll(e.target.checked)} /></label></th> : null}
            <th style={{ ...th, background: C.neutralBg, minWidth: 230 }}>Name</th>
            <th style={th}>Role</th>
            <th style={th}>Company</th>
            <th style={th}>Location</th>
            <th style={th}>Email</th>
            <th style={th}>Company phone</th>
            <th style={th}>On the register since</th>
            <th style={{ ...th, textAlign: "right" }} aria-label="Actions" />
          </tr>
        </thead>
        <tbody>
          {rows.map((p, i) => {
            const c = p.company;
            const extra = rows[i + 1]?.company.id !== c.id ? more[c.id] : 0;
            const name = p.first_name || p.last_name ? `${p.first_name} ${p.last_name}`.trim() : p.name;
            const on = picked.has(p.id);
            const state = rowStates[c.id]; // enriching | done | problem: the same colours as the company row
            const bg = state ? ROW_TONE[state].bg : on ? C.cobaltSoft : C.surface;
            return (
              <React.Fragment key={p.id}>
              <tr className={`fl-row${state ? ` fl-row--${state}` : ""}`} data-state={state || undefined} onClick={() => onOpen(c, p)} style={{ cursor: "pointer", background: bg, "--gt-bg": bg }} data-person-row={p.id}>
                {onPick ? (
                  <Cell style={{ ...pinned(0), width: 48, padding: 0, background: bg }} onClick={(e) => e.stopPropagation()}>
                    <label className="row-tick" title="Select this person"><input type="checkbox" aria-label={`Select ${name}`} checked={on} onChange={() => onPick(p.id)} /></label>
                  </Cell>
                ) : null}
                <Cell style={{ minWidth: 230 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <Avatar name={name} />
                    <div style={{ fontWeight: 600, color: C.ink }}>{name}</div>
                    <NotesButton companyId={c.id} person={p.name || name} name={name} />
                  </div>
                </Cell>
                <Cell style={{ whiteSpace: "nowrap" }}>{p.role || "Officer"}</Cell>
                <Cell style={{ whiteSpace: "nowrap" }}><span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>{c.name}{state ? <span className="fl-state" style={{ ...text, fontSize: 10.5, fontWeight: 600, borderRadius: 999, padding: "1px 7px", background: ROW_TONE[state].chipBg, color: ROW_TONE[state].ink, whiteSpace: "nowrap" }}>{ROW_TONE[state].label}</span> : null}</span></Cell>
                <Cell style={{ whiteSpace: "nowrap" }} title={addressTip(c) || undefined}>{[c.region, c.postcode].filter(Boolean).join(" ") || "–"}<AddressNote c={c} /></Cell>
                <Cell style={{ whiteSpace: "nowrap" }}><EmailCell p={p} state={found[personKey(p)]} onFind={onFindEmail} /></Cell>
                <Cell style={{ whiteSpace: "nowrap" }}><span data-reach={`${p.id}:phone`}><Reach source={(c.field_sources || {}).phone} note={(c.contact_notes || {}).phone} value={c.phone} who={c.name} kind="phone" picks={(c.picks || {}).phone} onChoose={() => (onChoose ? onChoose(c, "phone", `${p.id}:phone`) : onOpen(c))} quiet onGet={() => onGetContacts?.([c])} web={c.confirmed_phone || c.web_phone} confirmed={Boolean(c.confirmed_phone)} closed={(c.closed || {}).phone} onOpen={() => onReveal?.(c, "phone")} state={(lookups || {})[`${c.id}:phone`]} missed={(c.missed || {}).phone} onFind={() => onFindSite?.(c, "phone")} /></span></Cell>
                <Cell>{p.appointed_on || "–"}</Cell>
                <Cell style={{ textAlign: "right" }}><SaveCell saved={isSaved(p)} onSave={() => onSave(p)} /></Cell>
              </tr>
              {extra ? <tr><td colSpan={onPick ? 9 : 8} style={{ padding: "4px 12px 4px 56px", borderBottom: `1px solid ${C.borderLight}` }}><MorePeople company={c} count={extra} onMore={onMore} /></td></tr> : null}
              </React.Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
}

export { Pager } from "../../components/Pager";

// What shows when rows are ticked: one bar with the things to do with them.
export function SelectionBar({ count, label, onClear, children, noun = "companies" }) {
  if (!count) return null;
  return (
    <div role="toolbar" aria-label={`Selected ${noun}`} style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", padding: "6px 12px", background: C.cobaltSoft, borderBottom: `1px solid ${C.border}` }}>
      <span style={{ ...text, fontSize: 13, fontWeight: 600, color: C.cobaltDeep }}>{label || `${count.toLocaleString()} selected`}</span>
      {children}
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ marginLeft: "auto" }} onClick={onClear}>Clear</button>
    </div>
  );
}

// The profile of one company, sliding in from the right.
export function Drawer({ open, title, sub, onClose, actions, avatar, children, footer, corner = null }) {
  const ref = useRef(null);
  // The parent passes a new onClose on every render, and it re-renders on a timer. Depending on it here re-ran this effect and
  // pulled focus back to the drawer in the middle of typing, so the text box stopped taking input. Read it through a ref instead.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === "Escape") closeRef.current(); };
    window.addEventListener("keydown", esc);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", esc);
  }, [open]);
  if (!open) return null;
  return (
    <>
      <div onClick={onClose} aria-hidden="true" style={{ position: "fixed", inset: 0, background: "rgba(16,20,32,.28)", zIndex: 400 }} />
      <aside ref={ref} tabIndex={-1} role="dialog" aria-label={title} className="fl-drawer"
        style={{ position: "fixed", top: 0, right: 0, bottom: 0, width: "min(480px, 100vw)", background: C.surface, zIndex: 401, boxShadow: "-12px 0 32px rgba(20,24,40,.18)", display: "flex", flexDirection: "column", outline: "none" }}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 10, padding: "14px 16px", borderBottom: `1px solid ${C.border}` }}>
          {avatar || <Avatar name={title} size={40} />}
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ ...text, fontSize: 16, fontWeight: 700, color: C.ink, overflowWrap: "anywhere" }}>{title}</div>
            {sub ? <div style={{ ...muted, fontSize: 12.5, minWidth: 0 }}>{sub}</div> : null}
          </div>
          {corner}
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label="Close profile" title="Close the profile" onClick={onClose}><X size={16} /></button>
        </div>
        {actions ? <div style={{ display: "flex", gap: 8, flexWrap: "wrap", padding: "10px 16px", borderBottom: `1px solid ${C.borderLight}` }}>{actions}</div> : null}
        <div className="ui-scroll" style={{ flex: 1, overflowY: "auto", padding: footer ? "0 16px 20px" : "4px 16px 20px" }}>{children}</div>
        {footer}
      </aside>
    </>
  );
}

export function Fact({ label, children }) {
  if (children == null || children === "") return null;
  return (
    <div style={{ display: "flex", gap: 10, ...text, fontSize: 13, padding: "5px 0" }}>
      <span style={{ width: 118, flexShrink: 0, color: C.slate }}>{label}</span>
      <span style={{ minWidth: 0, overflowWrap: "anywhere", color: C.textInk }}>{children}</span>
    </div>
  );
}

