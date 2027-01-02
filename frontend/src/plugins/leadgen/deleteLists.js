import { listsWord, splitLocked } from "./listsBulkLogic";

const CHUNK = 500; // small enough that one call never runs into the web server's time limit
const companies = (n) => `${n.toLocaleString()} ${n === 1 ? "company" : "companies"}`;

// "Unsorted" holds the companies that are in no list, so deleting it deletes the companies. Any other list only lets go of them.
export function deleteQuestion(rows, held = 0) {
  const real = rows.filter((r) => !r.virtual);
  const view = rows.find((r) => r.virtual);
  const kept = held ? ` ${listsWord(held)} with a company being checked will be kept.` : "";
  const names = `${real.map((r) => r.name).slice(0, 6).join(", ")}${real.length > 6 ? ` and ${real.length - 6} more` : ""}`;
  const stays = "The companies stay in your account; any that are in no other list show under Unsorted.";
  if (!view) {
    return { title: real.length === 1 ? `Delete the list ${real[0].name}?` : `Delete ${listsWord(real.length)}?`, body: `${real.length === 1 ? "" : `${names}. `}${stays}${kept}`, confirm: `Delete ${listsWord(real.length)}`, danger: true };
  }
  const n = view.ids.length;
  const gone = `${n === 1 ? "This company is" : "These companies are"} in no list, so deleting this deletes ${n === 1 ? "it" : "them"} from your account and from any email campaign. This can't be undone.`;
  return {
    title: real.length ? `Delete ${listsWord(real.length)} and the ${companies(n)} in no list?` : `Delete the ${companies(n)} in no list?`,
    body: `${gone}${real.length ? ` Also deleted: ${names}. For ${real.length === 1 ? "that list" : "those lists"}, the companies stay in your account.` : ""}${kept}`,
    confirm: `Delete ${companies(n)}`, danger: true,
  };
}

// Deletes the lists and says what happened. Of Unsorted, only companies the person was shown and that are still in no list are deleted.
export async function deleteLists(rows, api) {
  const real = rows.filter((r) => !r.virtual);
  const view = rows.find((r) => r.virtual);
  const said = [];
  if (view) {
    let deleted = 0;
    let checking = 0;
    try {
      const now = new Set(((await api.listLeadLists()).lists || []).find((l) => l.virtual)?.ids || []);
      const ids = view.ids.filter((i) => now.has(i));
      for (let n = 0; n < ids.length; n += CHUNK) {
        const out = await api.deleteLeadAccounts(ids.slice(n, n + CHUNK));
        deleted += out.deleted;
        checking += out.locked?.length || 0;
      }
      said.push(`Deleted ${companies(deleted)}.${checking ? ` ${companies(checking)} being checked right now ${checking === 1 ? "was" : "were"} kept.` : ""}`);
    } catch (e) {
      said.push(`${deleted ? `Deleted ${companies(deleted)}, then stopped. ` : ""}${e.message || "The companies could not be deleted."}`);
    }
  }
  let gone = 0;
  let why = "";
  for (const r of real) {
    try { await api.deleteLeadList(r.id); gone += 1; } catch (e) { why = e.message || ""; }
  }
  if (gone) said.push(`Deleted ${listsWord(gone)}.`);
  if (gone < real.length) said.push(real.length === 1 && why ? why : `${listsWord(real.length - gone)} could not be deleted.`);
  return said.join(" ");
}

export const askAndDelete = async (rows, { api, ask, locked }) => {
  const { free, held } = splitLocked(rows, locked);
  if (!free.length || !(await ask(deleteQuestion(free, held.length)))) return null;
  return deleteLists(free, api);
};
