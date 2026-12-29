import { api } from "../../api/apiClient";

// Two places keep answers a person has to choose from: Enrich leaves them on the saved company (free to answer), a single lookup leaves them on
// the company record (charged when one is chosen). An option with an account_id came from Enrich. Every screen saves through here.
export function saveContactPick(companyId, kind, option) {
  if (option.account_id) return api.answerCheckPick(option.account_id, { field: kind, value: option.value });
  return api.chooseContact(companyId, { kind, value: option.value, person: "" });
}

export const fromEnrich = (options) => Boolean((options || [])[0]?.account_id);

export function noneAreRight(kind, options) {
  return api.answerCheckPick(options[0].account_id, { field: kind, none: true });
}

// The options one detail still waits on. The server sends them with the profile; a saved company with no company record has only its own check.
export function waitingFor(kind, { profile, account } = {}) {
  const sent = profile?.pending?.[kind] || [];
  if (sent.length || profile) return sent;
  const pick = (account?.verification?.fixes || []).find((f) => f && f.kind === "pick" && !f.applied && f.field === kind);
  return (pick?.options || []).filter((o) => o?.value).map((o) => ({ ...o, account_id: account.id }));
}
