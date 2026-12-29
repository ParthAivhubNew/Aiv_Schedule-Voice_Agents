import { useEffect } from "react";

// One tooltip for the whole app, in the same white card as the richer hover cards (app/ui.jsx Tooltip). Anything with a `title` shows it in a styled bubble on hover or keyboard
// focus (the browser's own one is slow and never shows on a touch screen), and a button with only an icon
// and an aria-label gets that label as its tooltip. Mounted once; no component has to opt in.
const SHOW_DELAY = 250;
const ICON_ONLY = "button[aria-label], [role='button'][aria-label], a[aria-label]";

const OWN_CARD = "[aria-describedby][aria-expanded], [role='tooltip']";

function adoptLabels(root) {
  root.querySelectorAll?.(ICON_ONLY).forEach((el) => {
    if (el.hasAttribute("title") || el.dataset.tip) return;
    const label = el.getAttribute("aria-label");
    const visible = (el.textContent || "").trim();
    if (label && !visible) el.dataset.tip = label; // icon-only: the label is all there is to read
  });
}

export function Tooltips() {
  useEffect(() => {
    const bubble = document.createElement("div");
    bubble.setAttribute("role", "tooltip");
    bubble.style.cssText = "position:fixed;z-index:2147483000;pointer-events:none;max-width:300px;padding:8px 12px;border-radius:10px;background:var(--ui-surface,#fff);color:var(--ui-ink,#1F2937);border:1px solid var(--ui-line,#E5E7EB);font:400 12.5px/1.45 system-ui,sans-serif;box-shadow:0 8px 24px rgba(15,23,42,.18);opacity:0;transition:opacity .12s;white-space:normal;overflow-wrap:anywhere";
    bubble.setAttribute("aria-hidden", "true");
    document.body.appendChild(bubble);
    let timer = 0;
    let current = null;

    const hide = () => { window.clearTimeout(timer); bubble.style.opacity = "0"; bubble.setAttribute("aria-hidden", "true"); current = null; };
    const place = (el) => {
      const r = el.getBoundingClientRect();
      const b = bubble.getBoundingClientRect();
      let left = r.left + r.width / 2 - b.width / 2;
      left = Math.max(8, Math.min(left, window.innerWidth - b.width - 8));
      let top = r.bottom + 8;
      if (top + b.height > window.innerHeight - 8) top = Math.max(8, r.top - b.height - 8);
      bubble.style.left = `${left}px`;
      bubble.style.top = `${top}px`;
    };
    const show = (el) => {
      const text = el.dataset.tip;
      if (!text || !document.contains(el)) return;
      bubble.textContent = text;
      bubble.removeAttribute("aria-hidden");
      place(el);
      bubble.style.opacity = "1";
      current = el;
    };
    const source = (target) => {
      const el = target instanceof Element ? target.closest("[title], [data-tip]") : null;
      if (!el) return null;
      const title = el.getAttribute("title");
      if (title === "") { delete el.dataset.tip; el.removeAttribute("title"); return null; }
      // Parents too: the browser falls back to the nearest titled parent and would show a second tooltip.
      for (let n = el; n; n = n.parentElement) {
        const t = n.getAttribute("title");
        if (t) { n.dataset.tip = t; n.removeAttribute("title"); }
      }
      return el.dataset.tip ? el : null;
    };
    const touchOnly = () => typeof window.matchMedia === "function" && window.matchMedia("(hover: none)").matches;
    const enter = (e) => {
      if (touchOnly()) return; // a tap would leave the bubble stuck over the page: with no pointer to hover there is nothing to point at
      // Inside a frame the page gets no mouseout, so a bubble shown for it would stay stuck.
      if (e.target instanceof Element && e.target.tagName === "IFRAME") { hide(); return; }
      // Over a badge that opens its own card (the source icons), only that card shows: this dark bubble would sit on top of it and hide it.
      if (e.target instanceof Element && e.target.closest(OWN_CARD)) { hide(); return; }
      const el = source(e.target);
      if (!el || el === current) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => show(el), SHOW_DELAY);
    };
    const leave = (e) => {
      if (current && e.target instanceof Element && current.contains(e.target) && !current.contains(e.relatedTarget)) hide();
      else if (!current) window.clearTimeout(timer);
    };

    adoptLabels(document);
    const mo = new MutationObserver((records) => {
      if (current && !document.contains(current)) hide(); // its element went away under the pointer, so no mouseout will come
      records.forEach((r) => {
        if (r.type === "attributes" && r.attributeName === "title" && r.target instanceof Element) {
          const val = r.target.getAttribute("title");
          if (val === "") { delete r.target.dataset.tip; if (current === r.target) hide(); }
          else if (val) { r.target.dataset.tip = val; }
          return;
        }
        r.addedNodes.forEach((n) => { if (n.nodeType === 1) { if (n.matches?.(ICON_ONLY)) adoptLabels({ querySelectorAll: () => [n] }); adoptLabels(n); } });
      });
    });
    mo.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["title"] });

    document.addEventListener("mouseover", enter);
    document.addEventListener("mouseout", leave);
    document.addEventListener("focusin", enter);
    document.addEventListener("focusout", hide);
    document.addEventListener("mousedown", hide);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
    window.addEventListener("scroll", hide, true);
    window.addEventListener("blur", hide);
    return () => {
      mo.disconnect();
      document.removeEventListener("mouseover", enter);
      document.removeEventListener("mouseout", leave);
      document.removeEventListener("focusin", enter);
      document.removeEventListener("focusout", hide);
      document.removeEventListener("mousedown", hide);
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("blur", hide);
      window.clearTimeout(timer);
      bubble.remove();
    };
  }, []);
  return null;
}
