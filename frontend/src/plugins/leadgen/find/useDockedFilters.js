import { useCallback, useRef, useState } from "react";

// The filters sit beside the results from this width of Find Leads itself (not the window: an open AI Assistant panel takes room too).
export const DOCK_FROM = 1000;
const KEY = "aivhub_find_filters";
export const readDocked = () => { try { return localStorage.getItem(KEY) !== "closed"; } catch (_) { return true; } };
export const saveDocked = (open) => { try { localStorage.setItem(KEY, open ? "open" : "closed"); } catch (_) { /* just not remembered */ } };

// [ref, wide]: whether the element is at least `min` pixels wide, kept up to date. A callback ref, as Find Leads draws nothing while
// another page is open and gets a new element when it comes back. Without ResizeObserver (tests, old browsers) it is never wide.
export function useWiderThan(min) {
  const [wide, setWide] = useState(false);
  const watcher = useRef(null);
  const ref = useCallback((el) => {
    watcher.current?.disconnect();
    watcher.current = null;
    if (!el || typeof window.ResizeObserver !== "function") return;
    setWide(el.getBoundingClientRect().width >= min);
    watcher.current = new window.ResizeObserver((entries) => {
      const w = entries[0]?.contentRect?.width || 0;
      if (w) setWide(w >= min);
    });
    watcher.current.observe(el);
  }, [min]);
  return [ref, wide];
}
