const WRITING = ["queued", "writing", "imaging"];
export const NO_MADE = { key: "", ids: [], updated: [], seen: [] };

// The posts the chat has just made or changed. Ones from the batch before that are still being written stay in.
export function nextMade(prev, { created = [], updated = [] }, posts = [], now = Date.now()) {
  const still = (prev.ids || []).filter((id) => posts.some((p) => p.id === id && WRITING.includes(p.genState)));
  const changed = updated.map((p) => p.id);
  const ids = [...new Set([...created.map((p) => p.id), ...changed, ...still])];
  return { key: String(now), ids, updated: [...new Set([...changed, ...(prev.updated || []).filter((id) => still.includes(id))])], seen: [] };
}

// Nothing to show of the post yet: its whole card is the loading screen. A rewrite keeps showing the old text while it runs.
export function isLoading(p, made) {
  if (!WRITING.includes(p.genState)) return false;
  if (!String(p.caption || "").trim()) return true;
  return p.genState === "imaging" && made.ids.includes(p.id) && !made.updated.includes(p.id);
}

// "New" or "Updated" until the person opens it, approves it, or a newer batch arrives.
export function madeLabel(p, made) {
  if (!made.ids.includes(p.id) || made.seen.includes(p.id) || WRITING.includes(p.genState) || p.genState === "failed" || p.genState === "paused") return "";
  if (p.status && p.status !== "draft") return "";
  return made.updated.includes(p.id) ? "Updated" : "New";
}

export function madeReady(posts, made) {
  const c = posts.filter((p) => madeLabel(p, made)).length;
  return c ? `${c} ${c === 1 ? "post is" : "posts are"} ready. Check ${c === 1 ? "it" : "them"}, then approve.` : "";
}

export const madeFirst = (groups, made) => {
  const has = (g) => g.posts.some((p) => made.ids.includes(p.id));
  return [...groups.filter(has), ...groups.filter((g) => !has(g))];
};
