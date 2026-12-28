// Clicking the Outreach button opens the side panel and, in the same click, reads a few facts about the page you are on
// (its address, title, site name, main heading and any text you selected). Chrome allows that for this click and this page only:
// the extension has no standing access to any site. Nothing is read until you click, and nothing leaves your browser from here.
importScripts("page_kind.js");
const OWN = Boolean(chrome.runtime.getManifest().content_scripts); // only our own build has page readers
if (OWN) importScripts("page_hosts.js", "panel_tabs.js");
const showPanel = (tab) => (OWN ? openPanel(tab) : chrome.sidePanel.open({ tabId: tab.id }).catch(() => {}));

function linkedInKey(url) {
  if (/^https:\/\/(?:[a-z]+\.)?linkedin\.com\/search\/results\/people\//i.test(String(url || ""))) return String(url).toLowerCase();
  const m = String(url || "").match(/^https:\/\/(?:[a-z]+\.)?linkedin\.com\/(in|company)\/([^/?#]+)/i);
  return m ? (m[1] + "/" + decodeURIComponent(m[2])).toLowerCase() : "";
}

chrome.action.onClicked.addListener((tab) => {
  showPanel(tab);
  readFor(tab);
});

async function readFor(tab) {
  if (OWN && !((await chrome.storage.local.get("consent1").catch(() => ({}))) || {}).consent1) return; // our own build reads nothing until the user agrees
  if (/^https:\/\/(?:[a-z]+\.)?linkedin\.com\/sales\/(lead|company)\//i.test(String(tab.url || ""))) { // only the reader can read these
    chrome.tabs.sendMessage(tab.id, { type: "linkedin-read-now" }).catch(() => {});
    return;
  }
  const onLinkedIn = linkedInKey(tab.url);
  if (onLinkedIn) {
    // Keep what the LinkedIn reader already handed over for this page, or ask it to read now (only our own build has a reader).
    const held = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
    if (held && held.linkedin && linkedInKey(held.linkedin.url) === onLinkedIn) return;
    chrome.tabs.sendMessage(tab.id, { type: "linkedin-read-now" }).catch(() => {});
    for (let i = 0; i < 8; i++) { // the reader waits for the page to draw: give it up to 4 seconds before reading only the title
      await new Promise((r) => setTimeout(r, 500));
      const got = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
      if (got && got.linkedin && linkedInKey(got.linkedin.url) === onLinkedIn) return;
    }
  }
  const heldMail = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
  if (heldMail && heldMail.mail && heldMail.mail.url === tab.url) return; // keep the sender the mail reader handed over
  const kind = OutreachPage.kind(tab.url || "");
  if (OWN && !onLinkedIn && ["mail", "calendar", "crm", "linkedin"].includes(kind)) return; // the panel asks that page's own reader
  let page = null;
  try {
    const [out] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["page_facts.js"] });
    page = out && out.result ? out.result : null;
  } catch (e) { /* a page the browser keeps private (settings, the web store): nothing to read */ }
  const now = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
  if (onLinkedIn && now && now.linkedin && linkedInKey(now.linkedin.url) === onLinkedIn) return; // the reader answered meanwhile
  await chrome.storage.session.set({ page: page ? { ...page, at: Date.now() } : null });
}

// A company's Home and About tabs each show part of its details: kept together while you move between them.
async function keepLinkedIn(p) {
  let page = p;
  if (p.kind === "company") {
    const held = (((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page || {}).linkedin;
    if (held && held.kind === "company" && held.url === p.url) {
      page = { ...held };
      for (const [k, v] of Object.entries(p)) if (v && !(Array.isArray(v) && !v.length)) page[k] = v;
    }
  }
  chrome.storage.session.set({ page: { url: page.url, title: page.name || "", site: "LinkedIn", heading: page.name || "", selection: "", linkedin: page, at: Date.now() } }).catch(() => {});
}

// Our own extension's LinkedIn reader (extension_linkedin/linkedin.js) hands over the profile or company page you opened. The partner
// build has no such reader, so nothing arrives there.
chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === "open-panel" && sender.id === chrome.runtime.id && sender.tab) { // the Outreach button on the page (our own build)
    showPanel(sender.tab);
    readFor(sender.tab);
    return;
  }
  if (!msg || sender.id !== chrome.runtime.id || !sender.tab || !msg.page || !msg.page.url) return;
  const p = msg.page;
  if (msg.type === "mail-page") {
    chrome.storage.session.set({ page: { url: p.url, title: p.subject || p.email, site: "Gmail", heading: p.name || "", selection: "", mail: p, at: Date.now() } }).catch(() => {});
    return;
  }
  if (msg.type === "calendar-page") {
    chrome.storage.session.set({ page: { url: p.url, title: p.title || "Meeting", site: "Calendar", heading: p.title || "", selection: "", calendar: p, at: Date.now() } }).catch(() => {});
    return;
  }
  if (msg.type === "crm-page") {
    chrome.storage.session.set({ page: { url: p.url, title: p.name || p.email || "Record", site: p.crm || "CRM", heading: p.name || "", selection: "", crm: p, at: Date.now() } }).catch(() => {});
    return;
  }
  if (msg.type !== "linkedin-page") return;
  keepLinkedIn(p);
});


// Desktop notices live in notices.js, which only our own build has (it alone asks for the notifications permission).
if (chrome.notifications) { try { importScripts("notices.js"); } catch (e) { /* not in this build */ } }
