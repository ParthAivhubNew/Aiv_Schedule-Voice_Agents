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
  let agreed = false; // nothing is read until the user has agreed in the panel

  chrome.storage.local.get(["linkedinRules", "consent1"]).then((v) => { rules = (v && v.linkedinRules) || null; agreed = Boolean(v && v.consent1); lastUrl = ""; }).catch(() => {});
  chrome.storage.onChanged.addListener((changes, area) => { if (area === "local" && changes.linkedinRules) rules = changes.linkedinRules.newValue || null; });
  chrome.storage.onChanged.addListener((changes, area) => { if (area === "local" && changes.consent1) { agreed = Boolean(changes.consent1.newValue); lastUrl = ""; } });

  function readWhenShown(url, tries, force) {
    if (!agreed || location.href !== url || document.visibilityState !== "visible") return;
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

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (msg && msg.type === "linkedin-read-now" && globalThis.OutreachLinkedIn.pageKind(location.href)) readWhenShown(location.href, 4, true);
    if (msg && msg.type === "linkedin-compose") { compose(msg.kind, String(msg.text || ""), String(msg.name || "")).then(reply, () => reply("none")); return true; }
  });

  // Opens LinkedIn's own message (or connection note) box for the profile on screen and types the draft in. It never presses Send.
  const pause = (ms) => new Promise((r) => setTimeout(r, ms));
  async function waitFor(find, ms) {
    for (let t = 0; t < (ms || 4000); t += 200) { const n = find(); if (n) return n; await pause(200); }
    return null;
  }
  const words = (n) => (n.getAttribute("aria-label") || n.textContent || "").replace(/\s+/g, " ").trim();
  function typeInto(box, text) {
    box.focus();
    if (document.execCommand("insertText", false, text) && (box.value || box.textContent || "").includes(text.slice(0, 20))) return;
    if ("value" in box) {
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value").set.call(box, text);
      box.dispatchEvent(new Event("input", { bubbles: true }));
    } else box.textContent = text;
  }
  async function compose(kind, text, name) {
    const main = document.querySelector("main") || document.body;
    const first = (re) => {
      const all = [...main.querySelectorAll("button, a[role='button'], a[href*='/messaging/compose']")].filter((b) => re.test(words(b)));
      return all.find((b) => name && words(b).toLowerCase().includes(name.toLowerCase().split(" ")[0])) || all[0] || null;
    };
    if (kind === "connect") {
      let go = first(/^(invite .+ to connect|connect)$/i);
      if (!go) {
        const more = first(/^more( actions)?$/i);
        if (more) {
          more.click();
          go = await waitFor(() => [...document.querySelectorAll("[role='menu'] [role='button'], .artdeco-dropdown__content [role='button'], [aria-label^='Invite']")]
            .find((x) => /connect/i.test(words(x))), 2000);
        }
      }
      if (!go) return "none";
      go.click();
      const note = await waitFor(() => [...document.querySelectorAll("[role='dialog'] button")].find((b) => /add a note/i.test(words(b))), 3000);
      if (note) note.click();
      const box = await waitFor(() => document.querySelector("[role='dialog'] textarea"), 3000);
      if (!box) return "opened";
      typeInto(box, text);
      return "placed";
    }
    const go = first(/^message\b/i);
    if (!go) return "none";
    go.click();
    const box = await waitFor(() => [...document.querySelectorAll(".msg-form__contenteditable, .msg-form [contenteditable='true'], [role='textbox'][contenteditable='true']")].pop(), 5000);
    if (!box) return "opened";
    typeInto(box, text);
    return "placed";
  }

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
