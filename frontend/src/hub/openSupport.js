import { useEffect, useState } from "react";

export const SUPPORT_OPEN_EVENT = "aivhub:support-open";

export function openSupport(opts = {}) {
  try {
    window.dispatchEvent(new CustomEvent(SUPPORT_OPEN_EVENT, { detail: { ticket: opts.ticket || "", plugin: opts.plugin || "" } }));
  } catch (_) {
    // a browser without custom events cannot open the panel
  }
}

const HIDDEN_KEY = "aivhub_support_button_hidden";
export const SUPPORT_LAUNCHER_EVENT = "aivhub:support-launcher";

export function isLauncherHidden() {
  try { return localStorage.getItem(HIDDEN_KEY) === "1"; } catch (_) { return false; }
}

export function setLauncherHidden(hidden) {
  try {
    if (hidden) localStorage.setItem(HIDDEN_KEY, "1");
    else localStorage.removeItem(HIDDEN_KEY);
  } catch (_) { /* storage blocked: this visit only */ }
  try { window.dispatchEvent(new CustomEvent(SUPPORT_LAUNCHER_EVENT, { detail: { hidden: !!hidden } })); } catch (_) { /* old browser */ }
}

export function useLauncherHidden() {
  const [hidden, setHidden] = useState(isLauncherHidden);
  useEffect(() => {
    const on = (e) => setHidden(e && e.detail ? !!e.detail.hidden : isLauncherHidden());
    window.addEventListener(SUPPORT_LAUNCHER_EVENT, on);
    return () => window.removeEventListener(SUPPORT_LAUNCHER_EVENT, on);
  }, []);
  return hidden;
}
