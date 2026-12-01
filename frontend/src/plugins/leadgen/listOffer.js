import { askConfirm } from "./Dialogs";
import { pendingList } from "./openList";
import { navigateHash } from "../../utils/route";
import { FAVOURITES } from "./find/findLogic";

// Lists nobody "made": the catch-all a save falls into, and Favourites.
const PLAIN = new Set(["unsorted", FAVOURITES.toLowerCase()]);

// A save answers with the list it went into. The person is asked after every save into a named list, new or not.
export function offersList(r) {
  const list = r?.list;
  if (!list?.id || PLAIN.has(String(list.name || "").trim().toLowerCase())) return false;
  return (r.added || 0) + (r.matched || 0) > 0 || list.created === true;
}

// The list was made by this save: the server says so; older answers without the flag fall back to the list holding only what was put in.
export function isNewList(r, extra = 0) {
  const list = r?.list;
  if (!list?.id || PLAIN.has(String(list.name || "").trim().toLowerCase())) return false;
  if (typeof list.created === "boolean") return list.created;
  const put = (r.added || 0) + (r.matched || 0) + extra;
  return typeof list.count === "number" && put > 0 && list.count <= put;
}

// Let the person choose: open the list in the Lists window, or carry on where they are.
export async function offerLists(list, count, { created = true } = {}) {
  const n = typeof count === "number" ? count : list?.count;
  const what = typeof n === "number" ? ` with ${n.toLocaleString()} ${n === 1 ? "company" : "companies"}` : "";
  const go = await askConfirm({
    title: created ? `Your list "${list?.name || "New list"}" is made` : `Saved to your list "${list?.name || "list"}"`,
    body: `${created ? "It is saved" : "The list now holds " + (typeof list?.count === "number" ? list.count.toLocaleString() + " " + (list.count === 1 ? "company" : "companies") : "them")}${created ? what : ""}. Do you want to go to the Lists window, or keep working where you are?`,
    confirm: "Go to Lists",
    cancel: "Keep working here",
  });
  if (!go) return false;
  if (list?.id) pendingList.id = list.id;
  navigateHash("#/leadgen/lists");
  return true;
}

// After any save or import: say what the exclusion list left out, then offer the list.
export async function offerIfNew(r, extra = 0) {
  if (r?.excluded_total) await askExcluded({ excluded: r.excluded || [], total: r.excluded_total });
  return offersList(r) ? offerLists(r.list, undefined, { created: isNewList(r, extra) }) : false;
}

// Shown in the middle of the screen after an import that brought in companies from places this person is not allowed to see.
export function askOutside({ outside = 0, rows = 0, areas = [] }) {
  const n = (x) => x.toLocaleString();
  const where = areas.length ? `Your account is limited to: ${areas.join(", ")}.` : "Your account is limited to certain areas.";
  return askConfirm({
    title: `${n(outside)} of ${n(rows)} ${rows === 1 ? "company is" : "companies are"} outside your areas`,
    body: `${where}\n\nThe file was saved, but you can't see or work with the companies outside those areas. This is a restriction on your account, not a fault with the file. Ask your administrator to give you access to more areas.`,
    confirm: "OK, I understand",
    notice: true,
  });
}

// Shown after a save or import when the organisation's exclusion list left some companies out.
export function askExcluded({ excluded = [], total = 0 }) {
  const n = total || excluded.length;
  const names = excluded.slice(0, 8).map((e) => e.name).filter(Boolean);
  return askConfirm({
    title: `${n.toLocaleString()} ${n === 1 ? "company was" : "companies were"} left out by your exclusion list`,
    body: `${names.length ? names.join("\n") + (n > names.length ? `\nand ${(n - names.length).toLocaleString()} more` : "") + "\n\n" : ""}Your organisation chooses which kinds of company are never saved or contacted. Ask your administrator if one of these should be allowed.`,
    confirm: "OK, I understand",
    notice: true,
  });
}
