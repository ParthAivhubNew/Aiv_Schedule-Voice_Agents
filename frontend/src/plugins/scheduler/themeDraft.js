const keyOf = (org) => "aivhub.social.themeDraft." + (org || "");
export const sameKit = (a, b) => JSON.stringify(a) === JSON.stringify(b);

export function keepDraft(org, kit, start) {
  try {
    if (!kit || sameKit(kit, start)) sessionStorage.removeItem(keyOf(org));
    else sessionStorage.setItem(keyOf(org), JSON.stringify({ kit, start }));
  } catch (_) { /* storage full or blocked: the page still warns before it closes */ }
}

// The unsaved changes put back on what the server has now, so a logo spot saved from a post meanwhile is not undone.
export function withDraft(org, current) {
  let d = null;
  try { d = JSON.parse(sessionStorage.getItem(keyOf(org)) || "null"); } catch (_) { /* unreadable: ignored */ }
  if (!d || !d.kit || !d.start) return current;
  const edits = Object.keys(d.kit).filter((k) => !sameKit(d.kit[k], d.start[k]));
  return edits.reduce((o, k) => ({ ...o, [k]: d.kit[k] }), current);
}
