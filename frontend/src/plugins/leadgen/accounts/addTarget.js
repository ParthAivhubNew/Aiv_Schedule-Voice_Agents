// Where a company typed in by hand is saved. It always goes into a list the person can see, and the form says which.

// The list open on the Lists page when the form opens, else none (the company then goes to Unsorted). "all" is every company, not a list.
export function addTarget(lists, openId, view) {
  if (view !== "lists" || !openId || openId === "all") return null;
  const hit = (lists || []).find((l) => l.id === openId && !l.virtual);
  return hit ? { id: hit.id, name: hit.name } : null;
}

export const chosenList = (lists, id) => (lists || []).find((l) => l.id === id && !l.virtual) || null;

// The names in the form's list box. Two lists with one name (two people made "Internal") are told apart by who made them.
export function listChoices(lists) {
  const real = (lists || []).filter((l) => !l.virtual);
  const seen = {};
  real.forEach((l) => { const k = String(l.name || "").toLowerCase(); seen[k] = (seen[k] || 0) + 1; });
  return real.map((l) => ({ id: l.id, label: seen[String(l.name || "").toLowerCase()] > 1 && l.owner ? `${l.name} (${l.owner})` : l.name }));
}
