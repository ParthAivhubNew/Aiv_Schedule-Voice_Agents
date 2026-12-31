import { api } from "./apiClient";

// The AI models this person can use (the built-in one, the company's, and their own), read once and shared by every picker on the page.
let listed = null; // { built_in, default, can_edit, providers, models }
let loading = null;
const watchers = new Set();

export const currentAiModels = () => listed;

export function watchAiModels(fn) {
  watchers.add(fn);
  return () => watchers.delete(fn);
}

export function loadAiModels(force = false) {
  if (loading && !force) return loading;
  loading = api.getAiModels()
    .then((r) => {
      listed = r && Array.isArray(r.models) ? r : null;
      watchers.forEach((fn) => fn(listed));
      return listed;
    })
    .catch(() => {
      loading = null; // tried again the next time a picker opens
      return listed;
    });
  return loading;
}

// What the picker shows as chosen: the person's pick while it still exists, else the company's default.
export function shownModel(list, pick) {
  if (!list) return "";
  const usable = (list.models || []).filter((m) => m.usable);
  return pick === list.built_in || usable.some((m) => m.id === pick) ? pick : list.default;
}

// The one list a person picks from, in groups: what the company provides (the built-in model and the administrator's), then their own.
export function modelGroups(list) {
  if (!list) return [];
  const mark = (id, label) => ({ id, label: id === list.default ? `${label} (default)` : label });
  const usable = (list.models || []).filter((m) => m.usable);
  const company = [mark(list.built_in, "Built-in model"), ...usable.filter((m) => !m.personal).map((m) => mark(m.id, m.label))];
  const mine = usable.filter((m) => m.personal).map((m) => mark(m.id, m.label));
  return [{ title: "Provided by your company", choices: company }, ...(mine.length ? [{ title: "My own models", choices: mine }] : [])];
}
