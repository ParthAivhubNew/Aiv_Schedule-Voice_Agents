// What a ticked set of lists adds up to, and which of them an action may touch. Rows are the table's rows: { id, name, ids, members, withEmail }.

// Companies in the ticked lists, each counted once however many lists hold it.
export function bulkSummary(rows) {
  const ids = new Set();
  const withEmail = new Set();
  rows.forEach((r) => {
    (r.ids || []).forEach((i) => ids.add(i));
    (r.withEmail || []).forEach((a) => withEmail.add(a.id));
  });
  return { lists: rows.length, companies: ids.size, withEmail: withEmail.size, ids: [...ids] };
}

// A list with a company that is being checked right now can't be deleted.
export function splitLocked(rows, locked) {
  const free = [];
  const held = [];
  rows.forEach((r) => ((r.ids || []).some((i) => locked.has(i)) ? held : free).push(r));
  return { free, held };
}

// "Leeds dentists + Brighton cafes + 2 more", at most `max` characters, for a list made from several.
export function mergedName(names, max = 80) {
  const clean = names.map((n) => String(n || "").trim()).filter(Boolean);
  if (!clean.length) return "Merged list";
  let out = "";
  for (let i = 0; i < clean.length; i += 1) {
    const next = out ? `${out} + ${clean[i]}` : clean[i];
    const rest = clean.length - i - 1;
    if (next.length > max - (rest ? 12 : 0)) {
      const left = clean.length - i;
      return out ? `${out} + ${left} more`.slice(0, max) : clean[i].slice(0, max);
    }
    out = next;
  }
  return out;
}

// "3 lists", "1 list".
export const listsWord = (n) => `${n.toLocaleString()} ${n === 1 ? "list" : "lists"}`;
