// On LinkedIn: when you open a profile or company page, its visible details are read once and handed to the Outreach side panel.
// Nothing is clicked, scrolled, typed or sent on LinkedIn, nothing is added to the page, and only pages you open yourself are read.
(function () {
  "use strict";
  if (globalThis.__outreachLinkedInOn) return; // the panel may add this reader to a tab that already has it
  globalThis.__outreachLinkedInOn = true;
  const SAME_PAGE_GAP = 5 * 60 * 1000;
  const sent = {};
  let lastUrl = "";
  let rules = null;

  chrome.storage.local.get("linkedinRules").then((v) => { rules = (v && v.linkedinRules) || null; }).catch(() => {});
  chrome.storage.onChanged.addListener((changes, area) => { if (area === "local" && changes.linkedinRules) rules = changes.linkedinRules.newValue || null; });

  function readWhenShown(url, tries, force) {
    if (location.href !== url || document.visibilityState !== "visible") return;
    let page = globalThis.OutreachLinkedIn.readLinkedIn(document, url, rules);
    if (!page || (page.mismatch && tries > 0) || (page.kind === "person" && !page.headline && tries > 0)) {
      if (tries > 0) setTimeout(() => readWhenShown(url, tries - 1, force), 1000); // the page is still drawing
      return;
    }
    if (page.mismatch) page = globalThis.OutreachLinkedIn.titleOnly(document, page); // still the last page's details: send only the name
    delete page.mismatch;
    const key = page.url.toLowerCase() + (page.kind === "search" ? ":" + page.people.length : "");
    if (!force && sent[key] && Date.now() - sent[key] < SAME_PAGE_GAP) return;
    sent[key] = Date.now();
    chrome.runtime.sendMessage({ type: "linkedin-page", page }).catch(() => {});
  }

  function check() {
    if (location.href === lastUrl) return;
    lastUrl = location.href;
    if (globalThis.OutreachLinkedIn.pageKind(lastUrl)) setTimeout(() => readWhenShown(lastUrl, 8), 1200);
  }

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.type === "linkedin-read-now" && globalThis.OutreachLinkedIn.pageKind(location.href)) readWhenShown(location.href, 4, true);
  });

  // LinkedIn changes pages without reloading, so the address is checked each second. A list of people (search, a company's People tab)
  // grows as you scroll, so it is read again every few seconds; it is only sent on when more people are shown.
  setInterval(check, 1000);
  setInterval(() => {
    const kind = (globalThis.OutreachLinkedIn.pageKind(location.href) || {}).kind;
    if (kind === "company_people" || kind === "search") readWhenShown(location.href, 0);
  }, 4000);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") { lastUrl = ""; check(); } });
  check();
})();
