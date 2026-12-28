export const SOURCES = [["sector", "Your industries"], ["best", "Your best posts"], ["calls", "Your calls"], ["town", "Your area"]];

// Ideas from the server and doubts heard on calls, as one list of cards.
export function ideaCards(ideas, objections) {
  const own = (ideas || []).map((i) => {
    const source = i.kind === "best_post" || i.kind === "engagement" ? "best" : i.kind === "town" ? "town" : "sector";
    return { key: `${i.kind}:${i.post_id || i.tag || i.title}`, source, tag: i.tag || (i.kind === "engagement" ? "People commented" : i.kind === "best_post" ? "Your best post" : "Your companies"),
      titles: i.titles && i.titles.length ? i.titles : [i.title], why: i.why, postId: i.post_id || "" };
  });
  const calls = (objections || []).map((o) => ({ key: `call:${o.key}`, source: "calls", tag: "Heard on your calls", titles: [o.title || o.label], objection: o.key,
    why: `“${o.label}” came up on ${o.calls} call${o.calls === 1 ? "" : "s"}. ${o.angle}` }));
  const lead = own.findIndex((c) => c.source !== "best");
  const at = lead < 0 ? own.length : lead;
  return [...own.slice(0, at), ...calls.slice(0, 2), ...own.slice(at), ...calls.slice(2)];
}
