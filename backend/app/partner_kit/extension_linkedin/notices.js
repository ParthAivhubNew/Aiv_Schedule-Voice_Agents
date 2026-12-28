// Our own build only (it alone asks for alarms and notifications): once a minute, a desktop notice when someone replies to your
// email or comes to your site from it. Uses the sign-in the panel already holds; nothing is checked while signed out.
const NOTICE_KEY = "t:api";
async function ownConfig() {
  try { return await (await fetch(chrome.runtime.getURL("config.json"))).json(); } catch (e) { return {}; }
}
async function noticeToken(cfg, host) {
  const have = ((await chrome.storage.session.get(NOTICE_KEY).catch(() => ({}))) || {})[NOTICE_KEY];
  if (!have || !have.token) return "";
  if (have.expires - Date.now() > 60000) return have.token;
  try {
    const res = await fetch(host + "/api/v1/run", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plugin: "auth", action: "refresh", data: { client_id: cfg.clientId, token: have.token } }) });
    if (!res.ok) return "";
    const d = await res.json();
    const fresh = { token: d.token, expires: (d.expires_at || 0) * 1000 };
    await chrome.storage.session.set({ [NOTICE_KEY]: fresh });
    return fresh.token;
  } catch (e) { return ""; }
}
const NOTICE_TEXT = {
  reply: (e) => [e.email + " replied", (e.subject ? "Re: " + e.subject + ". " : "") + (e.detail || "")],
  visit: (e) => [e.email + " is on your site", "From your email, looking at " + (e.subject || e.detail || "a page")],
  open: (e) => [e.email + " opened your email", e.subject || ""],
};
async function checkActivity() {
  const cfg = await ownConfig();
  if (!cfg.tool) return;
  const host = String(cfg.host || "").replace(/\/+$/, "");
  const set = (await chrome.storage.local.get(["notifyOff", "notifyOpens", "notifySince", "consent1"]).catch(() => ({}))) || {};
  if (set.notifyOff || !set.consent1) return;
  const token = await noticeToken(cfg, host);
  if (!token) return;
  let out;
  try {
    const res = await fetch(host + "/api/v1/run", { method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify({ plugin: "leads", action: "email.activity", data: { since: set.notifySince || undefined, opens: !!set.notifyOpens } }) });
    if (!res.ok) return;
    out = await res.json();
  } catch (e) { return; }
  await chrome.storage.local.set({ notifySince: out.now });
  if (!set.notifySince) return; // the first check only sets the starting point
  const events = (out.data || []).filter((e) => NOTICE_TEXT[e.kind]);
  for (const e of events.slice(0, 3)) {
    const [title, message] = NOTICE_TEXT[e.kind](e);
    chrome.notifications.create("o|" + e.email + "|" + e.id, { type: "basic", iconUrl: "icons/icon128.png", title, message: message.slice(0, 180) || " ", priority: e.kind === "reply" ? 2 : 0 });
  }
  if (events.length > 3) chrome.notifications.create("o||more", { type: "basic", iconUrl: "icons/icon128.png", title: (events.length - 3) + " more on your emails", message: "Open Outreach to see them." });
}
let lastWindow = null;
chrome.windows.onFocusChanged.addListener((id) => { if (id !== chrome.windows.WINDOW_ID_NONE) lastWindow = id; });
chrome.windows.getLastFocused().then((w) => { if (w && lastWindow === null) lastWindow = w.id; }).catch(() => {});
function openFromNotice(id) {
  if (!String(id).startsWith("o|")) return;
  // sidePanel.open must be called before anything is awaited, while Chrome still counts the click
  const tabId = activeIn.get(lastWindow);
  const opened = tabId ? openPanel({ id: tabId, url: "" }) : lastWindow !== null ? chrome.sidePanel.open({ windowId: lastWindow }) : Promise.reject(new Error("no window"));
  chrome.notifications.clear(id);
  const email = String(id).split("|")[1] || "";
  if (email) chrome.storage.session.set({ focus: { email, at: Date.now() } }).catch(() => {});
  opened.catch(async () => {
    const cfg = await ownConfig();
    chrome.tabs.create({ url: String(cfg.host || "").replace(/\/+$/, "") + "/" }).catch(() => {});
  });
}
if (chrome.alarms) {
  const every = () => chrome.alarms.create("activity", { periodInMinutes: 1 });
  chrome.runtime.onInstalled.addListener(every);
  chrome.runtime.onStartup.addListener(every);
  chrome.alarms.onAlarm.addListener((a) => { if (a.name === "activity") checkActivity(); });
  chrome.notifications.onClicked.addListener(openFromNotice);
}
