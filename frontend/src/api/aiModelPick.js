// Which AI model this person picked on an AI screen. Kept in this browser and sent with every request as X-AI-Model; the server uses it only
// if it names the built-in model or one of the organisation's own, and falls back to the organisation's default otherwise.
const KEY = "ai_model_pick";
const listeners = new Set();

export function getAiModelPick() {
  try {
    const id = localStorage.getItem(KEY) || "";
    return /^[\w-]{1,64}$/.test(id) ? id : "";
  } catch (_) {
    return "";
  }
}

export function setAiModelPick(id) {
  try {
    if (id) localStorage.setItem(KEY, id);
    else localStorage.removeItem(KEY);
  } catch (_) {
    // private browsing: the pick lasts until the page is closed
  }
  listeners.forEach((fn) => fn(id || ""));
}

export function onAiModelPick(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function aiModelHeader() {
  const id = getAiModelPick();
  return id ? { "X-AI-Model": id } : {};
}
