// In Gmail: when you open an email, the sender's name and address are handed to the Outreach side panel. Nothing else is read,
// nothing is clicked or sent, and nothing is added to the page.
(function (root) {
  "use strict";
  const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);

  function readSender(doc) {
    const senders = doc.querySelectorAll("h3.iw span[email], span.gD[email]");
    const mine = clip((String(doc.title || "").match(/[^\s@]+@[^\s@]+\.[^\s@]+(?= - )/g) || []).pop(), 200).toLowerCase(); // "Subject - me@x.com - Gmail"
    const last = [...senders].reverse().find((s) => clip(s.getAttribute("email"), 200).toLowerCase() !== mine); // the newest message you didn't send
    if (!last) return null;
    const email = clip(last.getAttribute("email"), 200).toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return null;
    const subject = doc.querySelector("h2.hP");
    return { kind: "mail", email, name: clip(last.getAttribute("name") || last.textContent, 120), subject: clip(subject && subject.textContent, 200) };
  }

  root.OutreachGmail = { readSender };
  if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.sendMessage || typeof document === "undefined") return;
  if (root.__outreachGmailOn) return; // the panel may add this reader to a tab that already has it
  root.__outreachGmailOn = true;

  let lastKey = "";
  let off = true; // until the user has agreed in the panel, and while switched off in its settings
  const setOff = () => chrome.storage.local.get(["gmailOff", "consent1"]).then((s) => { off = !!s.gmailOff || !s.consent1; lastKey = ""; }).catch(() => {});
  setOff();
  chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && (c.gmailOff || c.consent1)) setOff(); });
  chrome.runtime.onMessage.addListener((msg) => { if (msg && msg.type === "mail-read-now") lastKey = ""; });
  setInterval(() => {
    if (off || document.visibilityState !== "visible") return;
    if (!/#.+\/[A-Za-z0-9]{12,}/.test(location.hash)) { lastKey = ""; return; } // a list, not an open email
    const p = readSender(document);
    if (!p) return;
    const key = location.hash + "|" + p.email;
    if (key === lastKey) return;
    lastKey = key;
    chrome.runtime.sendMessage({ type: "mail-page", page: { ...p, url: location.href } }).catch(() => {});
  }, 1500);
})(typeof globalThis !== "undefined" ? globalThis : window);
