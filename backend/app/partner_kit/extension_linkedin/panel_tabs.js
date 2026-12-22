// Our own build: the panel belongs to the tab it was opened on, and closes there on sites with nothing to look up (YouTube, news, shopping).
const PANEL = "sidepanel.html";
const keptOpen = new Map(); // tab id -> site where the user opened the panel by hand
const activeIn = new Map(); // window id -> its active tab, for opening from a desktop notice

function openPanel(tab) {
  // Nothing may be awaited before open(), or Chrome no longer counts the click.
  chrome.sidePanel.setOptions({ tabId: tab.id, path: PANEL, enabled: true }).catch(() => {});
  const opened = chrome.sidePanel.open({ tabId: tab.id });
  opened.catch(() => {});
  const site = OutreachPage.hostOf(tab.url);
  keptOpen.set(tab.id, site);
  chrome.storage.session.set({ ["kept:" + tab.id]: site }).catch(() => {});
  return opened;
}

async function fitPanel(tabId, url) {
  const site = OutreachPage.hostOf(url);
  if (!site) return;
  const skipped = ((await chrome.storage.local.get("launcherHidden").catch(() => ({}))) || {}).launcherHidden || [];
  const key = "kept:" + tabId;
  const kept = keptOpen.get(tabId) || ((await chrome.storage.session.get(key).catch(() => ({}))) || {})[key];
  if (kept === site) return;
  if (kept) { keptOpen.delete(tabId); chrome.storage.session.remove(key).catch(() => {}); }
  const hide = OutreachPage.kind(url) === "hide" || OutreachPage.listed(site, skipped);
  const now = await chrome.sidePanel.getOptions({ tabId }).catch(() => ({}));
  if ((now.enabled === false) !== hide) await chrome.sidePanel.setOptions(hide ? { tabId, enabled: false } : { tabId, path: PANEL, enabled: true }).catch(() => {});
}

chrome.tabs.onUpdated.addListener((id, info, tab) => { if (info.url || info.status === "loading") fitPanel(id, tab.url || ""); });
chrome.tabs.onActivated.addListener(({ tabId, windowId }) => { activeIn.set(windowId, tabId); });
chrome.tabs.query({ active: true }).then((all) => { for (const t of all) if (!activeIn.has(t.windowId)) activeIn.set(t.windowId, t.id); }).catch(() => {});
chrome.tabs.onRemoved.addListener((id) => { keptOpen.delete(id); chrome.storage.session.remove("kept:" + id).catch(() => {}); });
