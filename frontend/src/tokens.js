// The colour values themselves, for code that needs a real colour (a colour picker, a canvas, an e-mail, a contrast check).
// Screens use C, which reads the same values from CSS variables (app/global.css), so a brand or a theme can change them in one place.
export const HEX = {
  ink: "#12141C",
  inkSoft: "#1B1E29",
  inkLine: "#2A2D3A",
  paper: "#F5F6F8",
  bg: "#F5F6F8",
  paperCard: "#FFFFFF",
  paperSoft: "#F0F2F5",
  border: "#E3E6EB",
  borderLight: "#EDEFF2",
  borderHover: "#0E6652",
  cobalt: "#0E6652", // the app's accent: green since the Dec 2026 redesign (the name is kept, as every screen uses it)
  cobaltSoft: "#E6F4EF", // the shared --ui-accent-soft (was #EAEEFC, a near-identical second pale blue)
  cobaltDeep: "#0A4C3D",
  teal: "#0A6F63",
  tealSoft: "#E4F5F2",
  amber: "#B8760A",
  amberSoft: "#FCEFDA",
  red: "#B73B0B",
  redSolid: "#DC2626",
  redSoft: "#FBEAE8",
  green: "#13732F",
  greenSoft: "#E7F5EB",
  slate: "#5A6270",
  slateLight: "#6A7280",
  textInk: "#1B1D24",
  uiInk: "#111827", // the shared --ui-ink
  // Status colours: a strong ink, the colour itself, a soft fill and a pale background, as the screens already used them.
  successInk: "#166534",
  success: "#16A34A",
  successSoft: "#DCFCE7",
  successBg: "#F0FDF4",
  warningInk: "#92400E",
  warning: "#B45309",
  warningBright: "#F59E0B",
  warningSoft: "#FEF3C7",
  warningBg: "#FFFBEB",
  dangerInk: "#B91C1C",
  dangerBg: "#FEF2F2",
  infoInk: "#1D4ED8",
  info: "#2563EB",
  infoSoft: "#DBEAFE",
  infoBg: "#EFF6FF",
  neutralInk: "#475569",
  neutralSoft: "#F1F5F9",
  neutralBg: "#F8FAFC",
  lineCool: "#E3E6EF",
  surfaceCool: "#F1F3F8",
  lineStrong: "#CBD1D9", // the shared --ui-line-strong: a line that has to show (chart lines, a pinned column's edge)
  limeSoft: "#E9F6CF", // the "likely" / org-chart green highlight
  limeInk: "#2F4A0C",
  surface: "#FFFFFF", // the shared --ui-surface: cards, panels, tables, inputs (a dark colour in dark mode)
  onAccent: "#FFFFFF", // text and icons on a coloured fill: a filled button, a badge, a dark tooltip (stays light in dark mode)
  // Deliberate colour sets, named so dark mode can give each its own dark value. Each is a set of colours meant to go together, kept
  // exactly as it was (plan 10, Phase 4): merging them into the status colours above would change the look.
  // The filter cards' counts (Find Leads, Lists): the amber and orange marks; ready / new use success / info.
  filterAmber: "#D97706",
  filterOrange: "#EA580C",
  // The emerald filter chips (Lists' filter bar).
  chipEmerald: "#047857",
  chipEmeraldLine: "#86C5A8",
  chipEmeraldInk: "#065F46",
  // The connector status pills (Connectors).
  pillGoodLine: "#BBEBDC",
  pillWarnLine: "#FDE68A",
  pillBadBg: "#FEE2E2",
  pillBadInk: "#991B1B",
  pillBadLine: "#FECACA",
  pillSoonBg: "#EEF2FF",
  pillSoonInk: "#3730A3",
  pillSoonLine: "#E0E7FF",
  // The TPS check's tones (Leads, Voice).
  tpsOkInk: "#176B3F",
  tpsMuteInk: "#5B6573",
  tpsWarnInk: "#8A5A00",
  tpsWarnBg: "#FFF1D2",
  // The org chart's levels (company page): a tint, a bar and an ink for each, and the top card.
  orgGreenBar: "#6AA621",
  orgBlueBg: "#DCECFB",
  orgBlueBar: "#2F7FD1",
  orgBlueInk: "#12395F",
  orgOrangeBg: "#FBE3D8",
  orgOrangeBar: "#D9622B",
  orgOrangeInk: "#6A2A0C",
  orgRootBg: "#FBEAA0",
  orgRootLine: "#E3CF6F",
  // The Meetings & availability calendar: the other apps, open hours, the booked ring and days gone by.
  calVoice: "#0E87AE",
  calLeads: "#8B5CF6",
  calOpen: "#BFE6CC",
  calOpenDeep: "#9FD8B4",
  calRing: "#2F9E5B",
  calRingRest: "#E3EEE7",
  calWarn: "#F0A72B",
  calPast: "#E1E5EA",
  calDots: "#D5DAE1",
  calOff: "#7A828F",
};

// The CSS variable each colour lives in. The accent ones are the shared --ui-accent variables, which hold the same colours.
const ACCENT_VARS = { cobalt: "--ui-accent", cobaltSoft: "--ui-accent-soft", cobaltDeep: "--ui-accent-ink", borderHover: "--ui-accent", uiInk: "--ui-ink",
  lineStrong: "--ui-line-strong", surface: "--ui-surface" };
export const CSS_VARS = Object.fromEntries(Object.keys(HEX).map((k) => [k, ACCENT_VARS[k] || "--c-" + k.replace(/[A-Z]/g, (m) => "-" + m.toLowerCase())]));

export const C = {
  ...Object.fromEntries(Object.entries(HEX).map(([k, v]) => [k, `var(${CSS_VARS[k]}, ${v})`])),
  // Gradients & Accents for clean modern polish
  gradientPrimary: "linear-gradient(135deg, var(--ui-accent, #0E6652) 0%, var(--ui-accent-ink, #0A4C3D) 100%)",
  gradientTeal: "linear-gradient(135deg, var(--c-teal, #0C8C7D) 0%, var(--c-green, #15803D) 100%)",
  shadowCard: "0 1px 3px rgba(0,0,0,0.05), 0 1px 2px rgba(0,0,0,0.03)",
  shadowCardHover: "0 4px 12px rgba(0,0,0,0.08)",
};

export const FONT_DISPLAY = "'Inter', sans-serif";
export const FONT_BODY = "'Inter', sans-serif";
export const FONT_MONO = "'JetBrains Mono', monospace";
export const HUB_PAPER = "#F8F9FB";
// The text of every navigation option (Home, and the pages in each app's sidebar).
export const NAV_TEXT = { fontFamily: FONT_BODY, fontSize: 13, fontWeight: 500 };

export const STATUS_MAP = {
  active: { label: "Active", fg: "#3457D5", bg: "#EAEEFC" },
  completed: { label: "Completed", fg: "#15803D", bg: "#E7F5EB" },
  paused: { label: "Paused", fg: "#6B7280", bg: "#EFEDE8" },
  needs_attention: { label: "Needs attention", fg: "#B8760A", bg: "#FCEFDA" },
  calling: { label: "Calling", fg: "#3457D5", bg: "#EAEEFC" },
  dialing: { label: "Dialing", fg: "#3457D5", bg: "#EAEEFC" },
  engaged: { label: "Live Call", fg: "#3457D5", bg: "#EAEEFC" },
  queued: { label: "Queued", fg: "#6B7280", bg: "#EFEDE8" },
  retry: { label: "Callback set", fg: "#B8760A", bg: "#FCEFDA" },
  meeting_booked: { label: "Meeting booked", fg: "#0C8C7D", bg: "#E4F5F2" },
  callback_requested: { label: "Callback requested", fg: "#B8760A", bg: "#FCEFDA" },
  human_review: { label: "Needs human review", fg: "#B8760A", bg: "#FCEFDA" },
  rejected: { label: "Do not call", fg: "#C2410C", bg: "#FBEAE8" },
  do_not_call: { label: "Do not call", fg: "#C2410C", bg: "#FBEAE8" },
  contacted: { label: "Contacted", fg: "#6B7280", bg: "#EFEDE8" },
  cold: { label: "Not contacted", fg: "#6B7280", bg: "#EFEDE8" },
  interested: { label: "Interested", fg: "#0C8C7D", bg: "#E4F5F2" },
  converted: { label: "Converted", fg: "#15803D", bg: "#E7F5EB" },
  upcoming: { label: "Upcoming", fg: "#3457D5", bg: "#EAEEFC" },
};

export function initialsFromName(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export const TIMEZONES = [
  { id: "Europe/London", label: "UK — London (GMT/BST)" },
  { id: "America/New_York", label: "US — Eastern (EST/EDT)" },
  { id: "America/Chicago", label: "US — Central (CST/CDT)" },
  { id: "America/Denver", label: "US — Mountain (MST/MDT)" },
  { id: "America/Los_Angeles", label: "US — Pacific (PST/PDT)" },
  { id: "Europe/Paris", label: "Europe — Central (CET/CEST)" },
  { id: "Asia/Dubai", label: "UAE — Gulf (GST)" },
  { id: "Asia/Kolkata", label: "India — IST" },
  { id: "Asia/Singapore", label: "Singapore / HK (SGT/HKT)" },
  { id: "Australia/Sydney", label: "Australia — Sydney (AEST/AEDT)" },
];

export function timezoneLabel(tzId) {
  const found = TIMEZONES.find((t) => t.id === tzId);
  return found ? found.label : tzId || "UK — London (GMT/BST)";
}

export function timezoneShort(tzId) {
  const map = {
    "Europe/London": "UK",
    "Europe/Paris": "Paris",
    "Europe/Berlin": "Berlin",
    "Europe/Madrid": "Madrid",
    "Europe/Dublin": "Ireland",
    "Asia/Kolkata": "IST",
    "Asia/Dubai": "GST",
    "Asia/Singapore": "SGT",
    "America/New_York": "ET",
    "America/Chicago": "CT",
    "America/Denver": "MT",
    "America/Los_Angeles": "PT",
    "Australia/Sydney": "AEST",
    UTC: "UTC",
  };
  if (!tzId) return "UK";
  return map[tzId] || String(tzId).split("/").pop().replace(/_/g, " ");
}

const GENERIC_LOG_NAMES = /^(valued prospect|prospect|caller|unknown|unknown caller|there|n\/a|na|none)$/i;

const NOT_NAMES = new Set(["calling", "just", "from", "with", "here", "sorry", "not", "interested", "busy", "looking", "wondering", "returning", "ringing", "after", "about", "the", "an", "good", "fine", "great", "well", "okay", "sure", "afraid", "glad", "happy", "trying", "still", "going", "very", "really", "yes", "no", "hi", "hello", "hey", "please", "thanks", "thank", "there", "this", "everyone", "all", "valued",
  "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "today", "tomorrow", "morning",
  "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]);
const TITLE = String.raw`(?:[Mm]r|[Mm]rs|[Mm]s|[Mm]iss|[Dd]r)\.?\s+`;
const WORD = "[A-Z][a-zA-Z'’-]{1,30}";
// "my name is Priya Shah", "this is Tom", "I'm Dana", "it's Raj", "call me Sam", "you're speaking to Lee": the keywords match in any
// case, but the name after them must be written with capitals, so "this is regarding" or "I'm calling" never match.
const KEY = /\b(?:my name(?:'s|’s| is)|name is|this is|it(?:'s|’s| is)|i am|i'm|i’m|call me|you(?:'re|’re| are) (?:speaking|talking) (?:to|with)|speaking (?:to|with))\s+/gi;
const AFTER_KEY = new RegExp(String.raw`^(?:${TITLE})?(${WORD})(?:\s+(${WORD}))?`);
const SPEAKING = new RegExp(String.raw`^\s*(?:${TITLE})?(${WORD})(?:\s+(${WORD}))?\s+(?:speaking|here)\b`);
const CALLER_WHO = /^(them|prospect|caller|user|human|customer)$/i;

function tidyName(first, last) {
  const f = String(first || "").replace(/['’]s$/, "");
  let l = String(last || "").replace(/['’]s$/, "");
  if (!f || NOT_NAMES.has(f.toLowerCase())) return "";
  if (l && NOT_NAMES.has(l.toLowerCase())) l = "";
  return `${f} ${l}`.trim();
}

// [{ who: "caller" | "ai" | "system", text }] from a transcript of {who, text} objects or "AI: ..." / "Prospect: ..." strings.
function turnsOf(transcript) {
  const out = [];
  (Array.isArray(transcript) ? transcript : []).forEach((item) => {
    let who = "ai";
    let text = "";
    if (item && typeof item === "object") {
      const w = String(item.who || "");
      who = CALLER_WHO.test(w) ? "caller" : /^system$/i.test(w) ? "system" : "ai";
      text = String(item.text || "");
    } else {
      text = String(item || "");
      const m = text.match(/^(them|prospect|caller|user|human|customer|system|ai)\s*:\s*/i);
      if (m) {
        who = /^system$/i.test(m[1]) ? "system" : /^ai$/i.test(m[1]) ? "ai" : "caller";
        text = text.slice(m[0].length);
      }
    }
    if (text.trim()) out.push({ who, text: text.trim() });
  });
  return out;
}

// The name the other person gave on the call. Only their own lines count.
export function nameStatedByCaller(transcript) {
  for (const { who, text } of turnsOf(transcript)) {
    if (who !== "caller") continue;
    for (const k of text.matchAll(KEY)) {
      const m = AFTER_KEY.exec(text.slice(k.index + k[0].length));
      const name = m ? tidyName(m[1], m[2]) : "";
      if (name) return name;
    }
    const sp = SPEAKING.exec(text);
    const name = sp ? tidyName(sp[1], sp[2]) : "";
    if (name) return name;
  }
  return "";
}

// The name the AI greeted them with (Hi Howard): a weaker source than what the caller said.
export function nameFromTranscript(transcript) {
  for (const { who, text } of turnsOf(transcript)) {
    if (who !== "ai") continue;
    const m = text.match(/\b(?:Hi|Hello|Hey)[, ]+([A-Z][a-zA-Z'’-]{1,40})(?:\s+([A-Z][a-zA-Z'’-]{1,40}))?/);
    if (!m) continue;
    if (/^(this|there|sam|san|everyone|all|valued)$/i.test(m[1])) continue;
    return `${m[1]} ${m[2] || ""}`.trim();
  }
  return "";
}

export function isGenericLogName(value) {
  const raw = String(value || "").trim();
  if (!raw || raw === "—" || raw === "-") return true;
  const stripped = raw.replace(/\(.*?\)/g, "").trim();
  if (!stripped) return true;
  if (GENERIC_LOG_NAMES.test(stripped)) return true;
  if (/^(caller|prospect)\b/i.test(stripped)) return true;
  return false;
}

export function logDisplayName(entry) {
  if (!entry) return "Unknown caller";
  const person = entry.personListedAs || entry.personCanonical || "";
  const stated = nameStatedByCaller(entry.transcript);
  const spoken = nameFromTranscript(entry.transcript);
  const listed = entry.listedAs || "";
  const company = entry.canonicalName || "";
  if (stated) return stated; // what the person said on the call comes first
  if (!isGenericLogName(person)) return person;
  if (entry.callerName) return entry.callerName; // the account's own contact that owns the number the call came from
  if (spoken) return spoken;
  if (!isGenericLogName(listed) && listed !== company) return listed;
  if (!isGenericLogName(company)) return company;
  return spoken || entry.phone || "Unknown caller";
}

let _notifSeq = 0;

export function notificationFingerprint(text) {
  return String(text || "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}

/** Infer where a notification should open (classic view ids). */
export function resolveNotificationTarget(n) {
  if (n && n.targetView) {
    return {
      targetView: n.targetView,
      targetExtra: n.targetExtra || {},
      targetAction: n.targetAction || null,
    };
  }
  const text = String((n && n.text) || "").toLowerCase();
  let targetView = "tasks";
  let targetExtra = {};
  if (text.includes("meeting") || text.includes("booked") || text.includes("cal.com")) {
    targetView = "meetings";
  } else if (
    text.includes("staff input") || text.includes("live") || text.includes("pricing")
    || text.includes("calling") || text.includes("intervention") || text.includes("human")
    || text.includes("inbound call") || text.includes("outbound to")
  ) {
    targetView = "live";
  } else if (text.includes("schedule") || text.includes("call back") || text.includes("callback") || text.includes("park")) {
    targetView = "schedule";
  } else if (
    text.includes("call log") || text.includes("do-not-call") || text.includes("dnc")
    || text.includes("verbatim") || text.includes("saved to log") || text.includes("saved to logs")
  ) {
    targetView = "calllog";
  } else if (text.includes("provider") || text.includes("api key") || text.includes("integration") || text.includes("ai config") || text.includes("elevenlabs")) {
    targetView = "provider";
  } else if (text.includes("profile") || text.includes("company") || text.includes("voice saved") || text.includes("setup saved")) {
    targetView = "company";
  } else if (text.includes("whatsapp")) {
    targetView = "schedule";
  } else if (text.includes("task") || text.includes("mission") || text.includes("batch") || text.includes("list")) {
    targetView = "tasks";
  }
  return { targetView, targetExtra, targetAction: (n && n.targetAction) || null };
}

// Where a notification that names its own place goes: a saved company in Leads. Anything else is guessed from its words (the Voice notices).
export function notificationLinkHash(n) {
  const l = n && n.link;
  if (l && l.app === "leads" && l.view === "territory") return "#/leadgen/territory";
  return l && l.app === "leads" && l.id ? `#/leadgen/lead/${encodeURIComponent(l.id)}` : "";
}

export function notificationActionLabel(n) {
  if (n && n.targetAction) return n.targetAction;
  if (n?.link?.app === "support") return "Open ticket →";
  if (n?.link?.view === "territory") return "Open My territory →";
  if (notificationLinkHash(n)) return "Open company →";
  const { targetView } = resolveNotificationTarget(n);
  if (targetView === "meetings") return "Open List view →";
  if (targetView === "live") return "Open Live →";
  if (targetView === "calllog") return "Open Call history →";
  if (targetView === "schedule") return "Open Schedule →";
  if (targetView === "provider") return "Open AI config →";
  if (targetView === "company") return "Open Company →";
  if (targetView === "tasks") return "Open List →";
  return "Go there →";
}

/** Map classic view ids → Calling workspace page ids. */
export function callingPageFromTarget(targetView) {
  const map = {
    live: "live",
    meetings: "schedule",
    booked: "schedule",
    schedule: "schedule",
    calllog: "logs",
    logs: "logs",
    provider: "ai",
    ai: "ai",
    company: "company",
    templates: "templates",
    conversation_templates: "templates",
    tasks: "list",
    list: "list",
    plugins: "plugins",
  };
  return map[targetView] || "list";
}

export function makeNotification(text, type = "info", extra = {}) {
  _notifSeq += 1;
  return {
    id: `n_${Date.now()}_${_notifSeq}_${Math.random().toString(36).slice(2, 7)}`,
    text: String(text || "").trim(),
    time: "just now",
    unread: true,
    type: type || "info",
    ...extra,
  };
}

/** Drop duplicate ids + same message text. Keeps newest first. */
export function dedupeNotifications(list) {
  const seenIds = new Set();
  const seenFp = new Set();
  const out = [];
  for (const n of list || []) {
    if (!n || !(n.text || "").trim()) continue;
    const id = n.id || makeNotification(n.text, n.type).id;
    if (seenIds.has(id)) continue;
    const fp = notificationFingerprint(n.text);
    if (fp && seenFp.has(fp)) continue;
    seenIds.add(id);
    if (fp) seenFp.add(fp);
    out.push({ ...n, id });
  }
  return out;
}

/** Prepend one note; skip if same text already near the top. */
export function prependNotification(ns, text, type = "info", extra = {}) {
  const list = Array.isArray(ns) ? ns : [];
  const fp = notificationFingerprint(text);
  if (!fp) return dedupeNotifications(list);
  const already = list.slice(0, 16).some((n) => notificationFingerprint(n.text) === fp);
  if (already) return dedupeNotifications(list);
  return dedupeNotifications([makeNotification(text, type, extra), ...list]).slice(0, 80);
}

export function meetingTimeLabel(m) {
  if (!m) return "";
  const hostTz = m.hostTimezone || m.host_timezone || "Europe/London";
  const pTz = m.prospectTimezone || m.prospect_timezone || hostTz;
  const hostTime = m.time || "";
  const date = m.date || "";
  const host = `${date} · ${hostTime} ${timezoneShort(hostTz)}`.trim();
  const pTime = m.prospectTime || m.prospect_time;
  if (!pTime || pTz === hostTz || pTime === hostTime) return host;
  return `${host} · attendee ${pTime} ${timezoneShort(pTz)}`;
}

/** True if value is a UI mask / ciphertext placeholder — never treat as a real key. */
export function isMaskedSecret(value) {
  const t = String(value || "").trim();
  if (!t) return false;
  return t.includes("•") || t.includes("…") || t.startsWith("enc:v1:");
}

/** Keep provider/model prefs in localStorage; drop raw API keys after they are saved server-side. */
export function scrubSecretsForStorage(obj) {
  if (!obj || typeof obj !== "object") return obj;
  const next = { ...obj };
  for (const k of ["apiKey", "api_key", "imageApiKey", "image_api_key", "authToken", "auth_token", "clientSecret", "signingSecret"]) {
    if (next[k] && !isMaskedSecret(next[k])) {
      next[`has_${k}`] = true;
      next[k] = "";
    }
  }
  if (Array.isArray(next.providers)) {
    next.providers = next.providers.map((p) => {
      if (!p || typeof p !== "object") return p;
      const row = { ...p };
      if (row.apiKey && !isMaskedSecret(row.apiKey)) {
        row.apiKeyMasked = row.apiKeyMasked || (row.apiKey.slice(0, 3) + "••••••••" + row.apiKey.slice(-4));
        row.apiKey = "";
        row.hasKey = true;
      }
      return row;
    });
  }
  return next;
}

export function getActiveAiCredentials(commonAi, pluginType = "leadgen", featureKey = "") {
  if (!commonAi) {
    return { apiKey: "", provider: "openai", model: "gpt-4o-mini", baseUrl: "" };
  }

  let modelName = "";
  if (pluginType === "leadgen") modelName = commonAi.leadgenLayers?.[featureKey || "researchLlm"] || "deepseek-chat";
  else if (pluginType === "email") modelName = commonAi.emailLayers?.[featureKey || "copywriterLlm"] || "Claude 3.5 Sonnet";
  else if (pluginType === "voice") modelName = commonAi.voiceLayers?.[featureKey || "llm"] || "xAI Grok-2";

  // Check custom connections
  const customConn = (commonAi.customConnections || []).find(
    (c) => c.modelId && c.modelId.toLowerCase() === String(modelName).toLowerCase()
  );
  if (customConn && customConn.apiKey) {
    return {
      apiKey: customConn.apiKey,
      provider: customConn.providerName || "custom",
      model: customConn.modelId,
      baseUrl: customConn.baseUrl || ""
    };
  }

  // Check provider in commonAi.providers
  const m = String(modelName || "").toLowerCase();
  let provId = "openai";
  if (m.includes("claude") || m.includes("anthropic") || m.includes("sonnet") || m.includes("haiku")) provId = "anthropic";
  else if (m.includes("gpt") || m.includes("openai") || m.includes("o3")) provId = "openai";
  else if (m.includes("deepseek")) provId = "deepseek";
  else if (m.includes("groq") || m.includes("llama")) provId = "groq";
  else if (m.includes("grok") || m.includes("xai")) provId = "xai";
  else if (m.includes("gemini")) provId = "gemini";
  else if (m.includes("ollama")) provId = "ollama";

  const provObj = (commonAi.providers || []).find((p) => p.id === provId);
  let resolvedKey = provObj?.apiKey || "";

  // Fallback: if resolvedKey is still empty, search ANY connected provider with an API key
  if (!resolvedKey && Array.isArray(commonAi.providers)) {
    const anyConnected = commonAi.providers.find((p) => p.apiKey && p.apiKey.trim().length > 0);
    if (anyConnected) {
      resolvedKey = anyConnected.apiKey;
      provId = anyConnected.id;
      modelName = modelName || anyConnected.models?.[0] || anyConnected.name;
    }
  }

  return {
    apiKey: isMaskedSecret(resolvedKey) ? "" : resolvedKey,
    provider: provId,
    model: modelName || "gpt-4o-mini",
    baseUrl: provObj?.baseUrl || ""
  };
}
