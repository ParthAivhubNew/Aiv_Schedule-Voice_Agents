export const KINDS = { buy: "Wants to buy", you: "About you", rival: "About a competitor" };
const READY_KEY = "aivhub_mentions_ready";

export const wordList = (text) => String(text || "").split(",").map((w) => w.trim()).filter(Boolean);

// Instagram only searches single hashtags, so it is asked only when there is a one-word entry.
export const sourcesFor = (words) => ["reddit", "threads", "x", ...(words.some((w) => !/\s/.test(w)) ? ["instagram"] : [])];

// The text cut into [part, matched] pairs, so the words that were found can be marked.
export function splitMatches(text, words) {
  const want = (words || []).filter(Boolean).sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!text || !want.length) return [[text || "", false]];
  return String(text).split(new RegExp(`(${want.join("|")})`, "gi")).map((part, i) => [part, i % 2 === 1]).filter(([part]) => part);
}

export function countByKind(byTopic, topics) {
  const kind = Object.fromEntries((topics || []).map((t) => [t.id, t.kind]));
  const out = { all: 0, buy: 0, you: 0, rival: 0 };
  Object.entries(byTopic || {}).forEach(([id, n]) => { out.all += n; if (out[kind[id]] != null) out[kind[id]] += n; });
  return out;
}

export function lastChecked(topics, states) {
  const times = (topics || []).flatMap((t) => Object.entries(t.checked || {}).filter(([s]) => states[s] === "on").map(([, iso]) => Date.parse(iso + "Z"))).filter(Boolean);
  return times.length ? Math.max(...times) : 0;
}

// Problems worth showing: only from networks that are on, each said once.
export const problems = (topics, states) => [...new Set((topics || []).flatMap((t) => Object.entries(t.errors || {}).filter(([s]) => states[s] === "on").map(([, e]) => e)))];

export function rememberReady(ready) {
  try { localStorage.setItem(READY_KEY, ready ? "1" : ""); } catch (_) { /* the menu still works */ }
}

export function mentionsReady() {
  try { return localStorage.getItem(READY_KEY) === "1"; } catch (_) { return false; }
}
