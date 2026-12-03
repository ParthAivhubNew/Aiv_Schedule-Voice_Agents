import { useSyncExternalStore } from "react";

// A place in an app's top bar that a page can fill with its own tools (Find Leads puts its search, Filters and Saved searches there,
// so the page starts right under the bar instead of under a second band). The bar renders the slot; the page portals into it.
// Only on screens wide enough for both: narrower ones keep the tools on the page.
let slot = null;
const subs = new Set();
export const setHeadSlot = (el) => {
  if (el === slot) return;
  slot = el;
  subs.forEach((f) => f());
};
export const useHeadSlot = () => useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => slot, () => null);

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
