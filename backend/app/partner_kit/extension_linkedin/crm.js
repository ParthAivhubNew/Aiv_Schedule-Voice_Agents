// In your CRM (HubSpot, Salesforce, Pipedrive): when a contact or company record is open, its email, name and website are handed to the
// Outreach side panel, so you see what Outreach holds on them. Nothing else is read, nothing is clicked or changed on the page.
(function (root) {
  "use strict";
  const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);
  const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
  const CRMS = [
    { crm: "HubSpot", host: /(^|\.)hubspot\.com$/i, person: /\/record\/0-1\/|\/contact\/\d+/i, company: /\/record\/0-2\/|\/company\/\d+/i },
    { crm: "Salesforce", host: /\.(lightning\.force|my\.salesforce)\.com$/i, person: /\/lightning\/r\/(Contact|Lead)\//i, company: /\/lightning\/r\/Account\//i },
    { crm: "Pipedrive", host: /\.pipedrive\.com$/i, person: /\/person\/\d+/i, company: /\/organization\/\d+/i },
  ];
  const NOT_A_WEBSITE = /(^|\.)(hubspot|hubspotusercontent|salesforce|force|pipedrive|linkedin|facebook|twitter|x|instagram|youtube|gravatar)\.(com|net)$/i;

  function readRecord(doc, loc) {
    const c = CRMS.find((x) => x.host.test(loc.hostname));
    if (!c) return null;
    const kind = c.person.test(loc.pathname) ? "person" : c.company.test(loc.pathname) ? "company" : "";
    if (!kind) return null;
    const main = doc.querySelector('main, [role="main"], .slds-template__container') || doc.body;
    const email = [...main.querySelectorAll('a[href^="mailto:"]')]
      .map((a) => decodeURIComponent(String(a.getAttribute("href")).slice(7).split("?")[0]).trim().toLowerCase()).find((e) => EMAIL.test(e))
      || (clip(main.innerText || main.textContent, 20000).match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/) || [""])[0].toLowerCase(); // shown as a field, not a link
    const head = main.querySelector('h1, [data-selenium-test="highlightTitle"], .slds-page-header__title, [data-test="header-title"]');
    const name = clip(head && head.textContent, 160);
    let website = "";
    for (const a of main.querySelectorAll('a[href^="http"]')) {
      try {
        const u = new URL(a.href);
        if (!c.host.test(u.hostname) && !NOT_A_WEBSITE.test(u.hostname.replace(/^www\./, ""))) { website = u.origin; break; }
      } catch (e) { /* not a web address */ }
    }
    if (!email && !name) return null;
    return { kind, crm: c.crm, email: kind === "person" ? email : "", name, website, company_email: kind === "company" ? email : "" };
  }

  root.OutreachCrm = { readRecord };
  if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.sendMessage || typeof document === "undefined") return;
  if (root.__outreachCrmOn) return;
  root.__outreachCrmOn = true;

  let lastKey = "";
  let off = true; // until the user has agreed in the panel, and while switched off in its settings
  const setOff = () => chrome.storage.local.get(["crmOff", "consent1"]).then((s) => { off = !!s.crmOff || !s.consent1; lastKey = ""; }).catch(() => {});
  setOff();
  chrome.storage.onChanged.addListener((ch, area) => { if (area === "local" && (ch.crmOff || ch.consent1)) setOff(); });
  chrome.runtime.onMessage.addListener((msg) => { if (msg && msg.type === "crm-read-now") lastKey = ""; });
  setInterval(() => {
    if (off || document.visibilityState !== "visible") return;
    const r = readRecord(document, location);
    if (!r) return;
    const key = location.pathname + "|" + r.email + "|" + r.name;
    if (key === lastKey) return;
    lastKey = key;
    chrome.runtime.sendMessage({ type: "crm-page", page: { ...r, url: location.href.split("#")[0] } }).catch(() => {});
  }, 1500);
})(typeof globalThis !== "undefined" ? globalThis : window);
