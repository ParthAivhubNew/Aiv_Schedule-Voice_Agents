// In Gmail: when you open an email, the sender's name and address are handed to the Outreach side panel. Nothing else is read,
// nothing is clicked or sent, and nothing is added to the page.
(function (root) {
  "use strict";
  const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);

  function readSender(doc) {
    const senders = doc.querySelectorAll("h3.iw span[email], span.gD[email]");
    const last = senders.length ? senders[senders.length - 1] : null; // the newest message open in the thread
    if (!last) return null;
    const email = clip(last.getAttribute("email"), 200).toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return null;
    const subject = doc.querySelector("h2.hP");
    return { kind: "mail", email, name: clip(last.getAttribute("name") || last.textContent, 120), subject: clip(subject && subject.textContent, 200) };
  }

  root.OutreachGmail = { readSender };
  if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.sendMessage || typeof document === "undefined") return;

  let lastKey = "";
  setInterval(() => {
    if (document.visibilityState !== "visible" || !/#.+\/[A-Za-z0-9]{12,}/.test(location.hash)) return; // an open email, not a list
    const p = readSender(document);
    if (!p) return;
    const key = location.hash + "|" + p.email;
    if (key === lastKey) return;
    lastKey = key;
    chrome.runtime.sendMessage({ type: "mail-page", page: { ...p, url: location.href } }).catch(() => {});
  }, 1500);
})(typeof globalThis !== "undefined" ? globalThis : window);
