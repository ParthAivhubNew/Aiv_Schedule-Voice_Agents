export const SUPPORT_OPEN_EVENT = "aivhub:support-open";

export function openSupport(opts = {}) {
  try {
    window.dispatchEvent(new CustomEvent(SUPPORT_OPEN_EVENT, { detail: { ticket: opts.ticket || "", plugin: opts.plugin || "" } }));
  } catch (_) {
    // a browser without custom events cannot open the panel
  }
}
