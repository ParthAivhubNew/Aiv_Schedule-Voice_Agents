// The one next step for each Settings page, worked out from what the page already loaded. Each returns { what, why, button, ... } or null.

// Data sources: a source that stopped working or is out of date.
export function sourcesNext(list) {
  const rank = ["error", "no_credit", "paused", "stale"];
  const c = (list || []).filter((x) => rank.includes(x.status)).sort((a, b) => rank.indexOf(a.status) - rank.indexOf(b.status))[0];
  return c ? { id: c.id, what: `Next: check ${c.name}.`, why: `${c.statusLabel}.`, button: "Details" } : null;
}

// Company profile: the first section not finished, unless it is the one already open.
const PROFILE_WORDS = {
  about: ["Next: say what your business does.", "AI cannot write your emails without it.", "Fill it in"],
  ideal: ["Next: choose your ideal customer.", "Companies then show how well each one fits.", "Choose"],
  footer: ["Next: add your company name and address.", "Every marketing email must show them.", "Add them"],
  lia: ["Next: check your reason for emailing.", "It is still a draft until you save it.", "Check it"],
};
export function profileNext(states, active) {
  const id = Object.keys(PROFILE_WORDS).find((k) => states?.[k] && !states[k].done);
  if (!id || id === active) return null;
  const [what, why, button] = PROFILE_WORDS[id];
  return { id, what, why, button };
}

// Plan and credits: a failed payment first, then running out of credits.
export function planNext({ status, canPay, wallet, canTopUp }) {
  if (status === "past_due") return canPay ? { go: "card", what: "Next: update your card.", why: "Your last payment failed.", button: "Card & invoices" } : null;
  if (!canTopUp || !wallet || !(wallet.empty || wallet.low)) return null;
  return { go: "topup", what: "Next: top up your credits.", why: wallet.empty ? "You have none left, so paid steps are paused." : "You are running low.", button: "See top-ups" };
}

// Users: somebody who can sign in but has no role, then nobody but you.
export function usersNext(users, me) {
  if (!users) return null;
  const bare = users.find((u) => u.is_active !== false && !u.is_admin && !(u.roles || []).length);
  if (bare) return { go: "edit", user: bare, what: `Next: give ${bare.name} a role.`, why: "Without one they cannot open anything.", button: "Choose a role" };
  if (me && users.length === 1) return { go: "add", what: "Next: add the people you work with.", why: "Each person signs in with their own account.", button: "Add user" };
  return null;
}
