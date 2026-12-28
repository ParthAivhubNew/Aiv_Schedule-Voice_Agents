// In Calendar: when you open a meeting, its title, time and guest addresses are handed to the Outreach side panel, so you can see who
// each outside guest is and add a note, a reminder or a deal. Nothing else is read, nothing is clicked or changed on the page.
(function (root) {
  "use strict";
  const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);
  const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

  function me(doc) {
    const acct = doc.querySelector('a[aria-label*="@"][href*="accounts"]');
    const m = acct && String(acct.getAttribute("aria-label")).match(/[^\s()]+@[^\s()]+/);
    return m ? m[0].toLowerCase() : "";
  }

  function readMeeting(doc) {
    const box = doc.querySelector('[role="dialog"]') || doc.querySelector('[data-eventid][role="main"], [jsname][data-eventid]') || doc.body;
    const seen = new Map();
    for (const n of box.querySelectorAll("[data-email], [data-hovercard-id]")) {
      const email = clip(n.getAttribute("data-email") || n.getAttribute("data-hovercard-id"), 200).toLowerCase();
      if (!EMAIL.test(email) || seen.has(email)) continue;
      const name = clip(n.getAttribute("data-name") || n.getAttribute("aria-label") || n.textContent, 120).replace(email, "").replace(/[(),]/g, " ").trim();
      seen.set(email, { email, name: name && !EMAIL.test(name) ? clip(name, 120) : "" });
    }
    const self = me(doc);
    if (self) seen.delete(self);
    const guests = [...seen.values()].slice(0, 25);
    if (!guests.length) return null;
    const heading = box.querySelector('[role="heading"], #rAECCd, input[aria-label="Title"]');
    const title = clip(heading && (heading.value || heading.textContent), 200);
    const when = clip((box.querySelector('[data-key="time"], .AzuXid, .DN1TJ') || {}).textContent, 160);
    return { kind: "calendar", title, when, guests, me: self };
  }

  root.OutreachCalendar = { readMeeting };
  if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.sendMessage || typeof document === "undefined") return;
  if (root.__outreachCalendarOn) return;
  root.__outreachCalendarOn = true;

  let lastKey = "";
  let off = true; // until the user has agreed in the panel, and while switched off in its settings
  const setOff = () => chrome.storage.local.get(["calendarOff", "consent1"]).then((s) => { off = !!s.calendarOff || !s.consent1; lastKey = ""; }).catch(() => {});
  setOff();
  chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && (c.calendarOff || c.consent1)) setOff(); });
  chrome.runtime.onMessage.addListener((msg) => { if (msg && msg.type === "calendar-read-now") lastKey = ""; });
  setInterval(() => {
    if (off || document.visibilityState !== "visible") return;
    const m = readMeeting(document);
    if (!m) return;
    const key = m.title + "|" + m.guests.map((g) => g.email).join(",");
    if (key === lastKey) return;
    lastKey = key;
    chrome.runtime.sendMessage({ type: "calendar-page", page: { ...m, url: location.href } }).catch(() => {});
  }, 1500);
})(typeof globalThis !== "undefined" ? globalThis : window);
