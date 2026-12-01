import { useEffect, useState } from "react";

// Telling an open tab that Outreach was updated. The page that starts the app names its main script by a hash of the build
// (/assets/main-<hash>.js), so a new release has a new name. A tab compares the name it started with against the live page's
// every few minutes and whenever the person comes back to it; when they differ, it offers a refresh. The app never reloads
// itself under someone's feet: a half-written email or a filter stays until they choose to refresh.

export const CHECK_EVERY_MS = 5 * 60 * 1000;
const MIN_GAP_MS = 60 * 1000; // coming back to the tab checks again, at most once a minute
const RELOAD_KEY = "outreach_stale_reload_at";

// The build's main script in a page's HTML, or "" (in development the app runs from /src and is never "updated").
export function entryOf(html) {
  const tags = String(html || "").match(/<script\b[^>]*\btype=["']module["'][^>]*>/gi) || [];
  for (const tag of tags) {
    const src = (tag.match(/\bsrc=["']([^"']+)["']/i) || [])[1] || "";
    if (src.startsWith("/assets/")) return src;
  }
  return "";
}

// A newer release is live: both names are known and they differ.
export const isNewer = (mine, live) => Boolean(mine && live && mine !== live);

// After a release, a tab still on the old one can ask for a piece of the old build that is gone (Vite says so with
// "vite:preloadError"). That page can't go on, so it reloads, but at most once a minute, so a real outage never loops.
export function shouldReload(lastAt, now = Date.now()) {
  const last = Number(lastAt) || 0;
  return now - last > MIN_GAP_MS;
}

function startedWith() {
  if (typeof document === "undefined") return "";
  return entryOf([...document.querySelectorAll('script[type="module"][src]')].map((s) => s.outerHTML).join(""));
}

async function liveEntry() {
  // A query that changes every time, so neither the browser nor the service worker answers from a copy.
  const res = await fetch(`/index.html?release-check=${Date.now()}`, { cache: "no-store", credentials: "same-origin" });
  return res.ok ? entryOf(await res.text()) : "";
}

// The live build's script name once it differs from this tab's, else "". Checks while the tab is visible.
export function useNewRelease(every = CHECK_EVERY_MS) {
  const [newer, setNewer] = useState("");
  useEffect(() => {
    const mine = startedWith();
    if (!mine) return undefined; // development, or a page with no built script
    let alive = true;
    let lastAt = 0;
    const check = async () => {
      if (document.visibilityState !== "visible" || Date.now() - lastAt < MIN_GAP_MS) return;
      lastAt = Date.now();
      try {
        const live = await liveEntry();
        if (alive && isNewer(mine, live)) setNewer(live);
      } catch (_) { /* offline or the server is restarting: try again later */ }
    };
    const onVisible = () => { if (document.visibilityState === "visible") check(); };
    const timer = setInterval(check, every);
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onVisible);
    return () => { alive = false; clearInterval(timer); document.removeEventListener("visibilitychange", onVisible); window.removeEventListener("focus", onVisible); };
  }, [every]);
  return newer;
}

// Reload once when a piece of an old build can't be loaded any more (see shouldReload).
export function reloadOnStaleBuild() {
  if (typeof window === "undefined") return;
  window.addEventListener("vite:preloadError", (event) => {
    let last = 0;
    try { last = sessionStorage.getItem(RELOAD_KEY); } catch (_) { /* storage blocked */ }
    if (!shouldReload(last)) return;
    try { sessionStorage.setItem(RELOAD_KEY, String(Date.now())); } catch (_) { /* storage blocked */ }
    event.preventDefault();
    window.location.reload();
  });
}
