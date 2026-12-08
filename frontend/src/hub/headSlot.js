import { useSyncExternalStore } from "react";

// A place in an app's top bar that a page can fill with its own tools (Find Leads puts its search, Filters and Saved searches there,
// so the page starts right under the bar instead of under a second band). The bar renders the slot; the page portals into it.
// Only on screens wide enough for both: narrower ones keep the tools on the page.
let slot = null;
const subs = new Set();
const notify = () => subs.forEach((f) => f());
// How wide the slot really is: the window minus the side menu, the page's name, the bar's own buttons and an open assistant panel.
// Without ResizeObserver (tests, old browsers) it counts as roomy, as before.
const canMeasure = typeof window !== "undefined" && typeof window.ResizeObserver === "function";
let slotWidth = canMeasure ? 0 : Infinity;
let watcher = null;
export const setHeadSlot = (el) => {
  if (el === slot) return;
  slot = el;
  watcher?.disconnect();
  watcher = null;
  if (el && canMeasure) {
    watcher = new window.ResizeObserver((entries) => {
      const w = Math.round(entries[0]?.contentRect?.width || 0);
      if (w !== slotWidth) { slotWidth = w; notify(); }
    });
    watcher.observe(el);
  }
  notify();
};
const subscribe = (f) => { subs.add(f); return () => subs.delete(f); };
export const useHeadSlot = () => useSyncExternalStore(subscribe, () => slot, () => null);
// True when the slot has at least `min` pixels: a page's tools go in the bar only when they fit on one line there.
export const useHeadSlotFits = (min) => useSyncExternalStore(subscribe, () => slotWidth >= min, () => false);

const WIDE = "(min-width: 1100px)";
const wideNow = () => typeof window !== "undefined" && Boolean(window.matchMedia?.(WIDE).matches);
export const useWideHead = () => useSyncExternalStore((f) => {
  const m = typeof window !== "undefined" && window.matchMedia ? window.matchMedia(WIDE) : null;
  m?.addEventListener?.("change", f);
  return () => m?.removeEventListener?.("change", f);
}, wideNow, () => false);

// The Lists / Companies / People tabs are wider than Find Leads' tools, so they go in the bar only on a roomier screen.
const ROOMY = "(min-width: 1500px)";
const roomyNow = () => typeof window !== "undefined" && Boolean(window.matchMedia?.(ROOMY).matches);
export const useRoomyHead = () => useSyncExternalStore((f) => {
  const m = typeof window !== "undefined" && window.matchMedia ? window.matchMedia(ROOMY) : null;
  m?.addEventListener?.("change", f);
  return () => m?.removeEventListener?.("change", f);
}, roomyNow, () => false);
