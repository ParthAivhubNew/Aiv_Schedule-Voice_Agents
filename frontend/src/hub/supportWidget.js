// The AIV Support widget (a separate script that adds the support drawer). Our own Support card stays as the fallback:
// openSupport() uses the widget only once it has loaded and been told who is signed in.
const SCRIPT_URL = (import.meta.env && import.meta.env.VITE_SUPPORT_WIDGET_URL) || "https://support.aivhub.com/aiv-support-widget.js";

let loading = null; // one load per page
let readyFor = ""; // the email the widget was last started for

const widget = () => (typeof window !== "undefined" ? window.AivSupport : undefined);

// True once the script is there and has been started for a signed-in person.
export const supportWidgetReady = () => Boolean(readyFor && widget() && typeof widget().open === "function");

// Adds the script once. Resolves true when window.AivSupport exists afterwards, false when it could not be loaded
// (a missing file served as the app's own page counts as not loaded).
export function loadSupportWidget(doc = typeof document !== "undefined" ? document : null) {
  if (widget()) return Promise.resolve(true);
  if (!doc) return Promise.resolve(false);
  if (loading) return loading;
  loading = new Promise((resolve) => {
    const tag = doc.createElement("script");
    tag.src = SCRIPT_URL;
    tag.async = true;
    tag.onload = () => resolve(Boolean(widget()));
    tag.onerror = () => resolve(false);
    doc.head.appendChild(tag);
  }).then((ok) => { if (!ok) loading = null; return ok; });
  return loading;
}

// The widget's frame comes from another site and has no title; screen readers need one.
function titleSupportFrame() {
  if (typeof document === "undefined") return;
  const set = () => { const f = document.getElementById("aiv-support-iframe"); if (f && !f.title) f.title = "Support chat"; return Boolean(f); };
  if (set() || typeof MutationObserver === "undefined") return;
  const watch = new MutationObserver(() => { if (set()) watch.disconnect(); });
  watch.observe(document.body, { childList: true, subtree: true });
  setTimeout(() => watch.disconnect(), 15000);
}

const POS_KEY = "aivhub_support_pos";
const SIZE = 54;

const clampPos = (x, y) => ({
  x: Math.min(Math.max(8, x), Math.max(8, window.innerWidth - SIZE - 8)),
  y: Math.min(Math.max(8, y), Math.max(8, window.innerHeight - SIZE - 8)),
});

function placeLauncher(btn, x, y) {
  const p = clampPos(x, y);
  Object.assign(btn.style, { left: `${p.x}px`, top: `${p.y}px`, right: "auto", bottom: "auto" });
  return p;
}

// The launcher is drawn by the widget, so the drag is added from outside: press and move to drag, a plain click still opens support.
function attachDrag(btn) {
  if (btn.dataset.movable) return;
  btn.dataset.movable = "1";
  btn.style.touchAction = "none";
  try {
    const saved = JSON.parse(localStorage.getItem(POS_KEY) || "null");
    if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) placeLauncher(btn, saved.x, saved.y);
  } catch (_) { /* no saved spot */ }
  let start = null;
  let moved = false;
  btn.addEventListener("pointerdown", (e) => {
    const r = btn.getBoundingClientRect();
    start = { px: e.clientX, py: e.clientY, x: r.left, y: r.top };
    moved = false;
    btn.setPointerCapture?.(e.pointerId);
  });
  btn.addEventListener("pointermove", (e) => {
    if (!start) return;
    const dx = e.clientX - start.px;
    const dy = e.clientY - start.py;
    if (!moved && Math.hypot(dx, dy) < 5) return;
    moved = true;
    placeLauncher(btn, start.x + dx, start.y + dy);
  });
  const end = () => {
    if (start && moved) {
      const r = btn.getBoundingClientRect();
      try { localStorage.setItem(POS_KEY, JSON.stringify({ x: r.left, y: r.top })); } catch (_) { /* not saved */ }
    }
    start = null;
  };
  btn.addEventListener("pointerup", end);
  btn.addEventListener("pointercancel", end);
  btn.addEventListener("click", (e) => { if (moved) { e.stopImmediatePropagation(); e.preventDefault(); moved = false; } }, true);
  window.addEventListener("resize", () => {
    if (!btn.style.left) return;
    const r = btn.getBoundingClientRect();
    placeLauncher(btn, r.left, r.top);
  });
}

function makeLauncherMovable() {
  if (typeof document === "undefined") return;
  const find = () => { const b = document.getElementById("aiv-support-launcher-btn"); if (b) attachDrag(b); return Boolean(b); };
  if (find() || typeof MutationObserver === "undefined") return;
  const watch = new MutationObserver(() => { if (find()) watch.disconnect(); });
  watch.observe(document.body, { childList: true, subtree: true });
  setTimeout(() => watch.disconnect(), 15000);
}

// Tells the widget who is signed in. Only the three fields the widget takes; nothing is read from the address bar.
export function initSupportWidget({ email, name, company }) {
  const w = widget();
  if (!w || typeof w.init !== "function" || !email) return false;
  if (readyFor === email) return true;
  try {
    w.init({ email, name: name || "", company: company || "" });
    readyFor = email;
    titleSupportFrame();
    makeLauncherMovable();
    return true;
  } catch (_) {
    return false;
  }
}

// Opens the drawer. False when the widget is not ready, so the caller can use the Support card instead.
export function openSupportWidget() {
  if (!supportWidgetReady()) return false;
  try { widget().open(); return true; } catch (_) { return false; }
}

// On sign-out: close the drawer and drop the identity so the next person does not inherit the conversation.
export function resetSupportWidget() {
  const w = widget();
  readyFor = "";
  if (!w) return;
  try { if (typeof w.close === "function") w.close(); } catch (_) { /* nothing to close */ }
  for (const fn of ["logout", "reset", "destroy"]) {
    try { if (typeof w[fn] === "function") { w[fn](); break; } } catch (_) { /* try the next one */ }
  }
}
