import { useState } from "react";

const SEEN_KEY = "aivhub_social_comments_seen";
const READABLE = ["facebook", "instagram", "threads", "linkedin", "reddit"]; // the server's social_engagement.READABLE

export function readSeen() {
  try { return JSON.parse(localStorage.getItem(SEEN_KEY)) || {}; } catch (_) { return {}; }
}

export function saveSeen(seen) {
  try { localStorage.setItem(SEEN_KEY, JSON.stringify(seen)); } catch (_) { /* private window: the badge just stays */ }
}

export const newComments = (info, seen) => Math.max(0, ((info && info.comments) || 0) - (seen || 0));

export const peopleWord = (n) => (n === 1 ? "1 person commented" : `${n.toLocaleString("en-GB")} people commented`);

export const peopleIn = (rows) => new Set(rows.map((e) => `${e.network}|${String(e.handle || e.name || "").toLowerCase()}`)).size;

export const sharesComments = (channels) => !(channels || []).length || channels.some((c) => READABLE.includes(String(c).toLowerCase()));

export function filterPosts(posts, counts, which) {
  return which === "all" ? posts : posts.filter((p) => Boolean(counts[p.id]) === (which === "with"));
}

// The part of a list on the open page. A list that got shorter falls back to its last page.
export function usePaged(list, size) {
  const [page, setPage] = useState(1);
  const at = Math.min(page, Math.max(1, Math.ceil(list.length / size)));
  const rows = list.slice((at - 1) * size, at * size);
  return { rows, page: at, setPage, pager: list.length > size ? { page: at, size, total: list.length, pageable: Infinity, shown: rows.length, onPage: setPage } : null };
}
