import { askConfirm } from "./Dialogs";
import { pendingList } from "./openList";
import { navigateHash } from "../../utils/route";
import { FAVOURITES } from "./find/findLogic";

// Lists nobody "made": the catch-all a save falls into, and Favourites.
const PLAIN = new Set(["unsorted", FAVOURITES.toLowerCase()]);

// A save answers with the list and how many companies it now holds. If it holds only what this save put in, the list was made just now.
export function isNewList(r, extra = 0) {
  const list = r?.list;
  if (!list?.id || PLAIN.has(String(list.name || "").trim().toLowerCase())) return false;
  const put = (r.added || 0) + (r.matched || 0) + extra;
  return typeof list.count === "number" && put > 0 && list.count <= put;
}

// After a list is made, let the person choose: open it in the Lists window, or carry on where they are.
export async function offerLists(list, count) {
  const n = typeof count === "number" ? count : list?.count;
  const what = typeof n === "number" ? ` with ${n.toLocaleString()} ${n === 1 ? "company" : "companies"}` : "";
  const go = await askConfirm({
    title: `Your list "${list?.name || "New list"}" is made`,
    body: `It is saved${what}. Do you want to go to the Lists window, or keep working where you are?`,
    confirm: "Go to Lists",
    cancel: "Keep working here",
  });
  if (!go) return false;
  if (list?.id) pendingList.id = list.id;
  navigateHash("#/leadgen/lists");
  return true;
}

export const offerIfNew = (r, extra = 0) => (isNewList(r, extra) ? offerLists(r.list) : Promise.resolve(false));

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
