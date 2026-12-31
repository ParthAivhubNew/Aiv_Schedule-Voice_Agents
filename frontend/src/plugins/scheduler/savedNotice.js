// What a hand edit to a post just changed, said in words, instead of a bare "Saved.". A network change also says where the post will go,
// using the same pick as the server's publisher (social_publisher.account_for_post): the account picked on the post, else the default, never another one.
export const TITLES = { linkedin: "LinkedIn", x: "X", facebook: "Facebook", instagram: "Instagram", threads: "Threads", reddit: "Reddit", telegram: "Telegram" };
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const usable = (a) => ["connected", "ok"].includes(a.status) || !!a.hasToken;

export function accountChoice(accounts, channel, post) {
  const plat = String(channel || "").toLowerCase();
  const title = TITLES[plat] || channel;
  const rows = (accounts || []).filter((a) => String(a.platform || "").toLowerCase() === plat);
  const pick = (((post || {}).channelOptions || {})._accounts || {})[plat];
  if (pick && pick.id) {
    const acc = rows.find((a) => a.id === pick.id) || rows.find((a) => pick.remote && a.accountId === pick.remote);
    if (acc && usable(acc)) return { rows, account: acc, problem: "" };
    return { rows, account: null, problem: `${pick.name || "The picked account"} is no longer connected, so this post won't go out.` };
  }
  if (!rows.some(usable)) return { rows: [], account: null, problem: "" };
  const defaults = rows.filter((a) => a.isDefault);
  const acc = defaults.length === 1 ? defaults[0] : rows.length === 1 ? rows[0] : null;
  if (!acc) return { rows, account: null, problem: `Several ${title} accounts are connected. Pick one, or this post won't go out.` };
  if (!usable(acc)) return { rows, account: null, problem: `${accountName(acc)} needs reconnecting, so this post won't go out.` };
  return { rows, account: acc, problem: "" };
}

export const sentAs = (post, plat) => (post.publishResults || []).find((r) => r && r.ok && String(r.platform || "").toLowerCase() === plat);

export const accountFor = (accounts, channel, post) => accountChoice(accounts, channel, post).account;

export function whenText(date, time) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(date || ""));
  if (!m) return "";
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}, ${time || "09:00"}`;
}

const kindOf = (acc) => {
  if (String(acc.platform || "").toLowerCase() !== "linkedin") return "";
  return (acc.extra || {}).authorType === "organization" || (acc.extra || {}).orgId ? " (company page)" : " (personal profile)";
};

export const accountName = (acc) => (acc.handle || acc.label || TITLES[String(acc.platform || "").toLowerCase()] || "Account") + kindOf(acc);

const where = (acc, plat) => (acc.label || acc.handle || TITLES[plat] || plat) + kindOf(acc);

export function savedNotice(changes, { accounts = [], post = {}, testMode = false } = {}) {
  const c = changes || {};
  const when = whenText(c.date || post.date, c.time || post.time);
  const approved = ["approved", "scheduled"].includes(post.status);
  const test = testMode ? " Test mode is on, so nothing is sent to any network." : "";
  if ("channel" in c) {
    const plat = String(c.channel || "").toLowerCase();
    const title = TITLES[plat] || c.channel;
    const { account: acc, problem } = accountChoice(accounts, plat, post);
    if (problem) return `Moved to ${title}. ${problem}`;
    if (!acc) return `Moved to ${title}, but no ${title} account is connected, so it stays a draft. Connect one under Accounts to publish it.`;
    return `Moved to ${title}. It will post to ${where(acc, plat)}${when ? ` on ${when}` : " at the scheduled time"}${approved ? "" : ", once approved"}.${test}`;
  }
  if ("date" in c || "time" in c) return `Rescheduled to ${when || "the new time"}${approved ? "" : ", once approved"}.${test}`;
  if ("trackLinks" in c) return c.trackLinks ? "Links in this post will be tracked." : "Links in this post won't be tracked.";
  if ("headline" in c || "caption" in c) return "Text saved.";
  if ("imageUrl" in c || "media" in c || "imagePrompt" in c) return "Picture saved.";
  if ("altText" in c) return "Picture description saved.";
  if ("firstComment" in c) return "First comment saved.";
  if ("channelOptions" in c && (c.channelOptions || {})._accounts) {
    const acc = accountFor(accounts, post.channel, post);
    if (acc) return `This post will go out as ${accountName(acc)}${approved ? "" : ", once approved"}.${test}`;
  }
  if ("channelOptions" in c) return `${TITLES[String(post.channel || "").toLowerCase()] || "Network"} settings saved.`;
  return "Saved.";
}
