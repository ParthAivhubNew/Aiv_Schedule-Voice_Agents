// What a hand edit to a post just changed, said in words, instead of a bare "Saved.". A network change also says where the post will go,
// using the same pick as the server's publisher (social_publisher.pick_account_for_channel): a connected account, the default one first.
const TITLES = { linkedin: "LinkedIn", x: "X", facebook: "Facebook", instagram: "Instagram", threads: "Threads", reddit: "Reddit", telegram: "Telegram" };
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function accountFor(accounts, channel) {
  const plat = String(channel || "").toLowerCase();
  const ok = (accounts || []).filter((a) => String(a.platform || "").toLowerCase() === plat && (["connected", "ok"].includes(a.status) || a.hasToken));
  return ok.find((a) => a.isDefault) || ok[0] || null;
}

export function whenText(date, time) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(date || ""));
  if (!m) return "";
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}, ${time || "09:00"}`;
}

const where = (acc, plat) => {
  const name = acc.label || acc.handle || TITLES[plat] || plat;
  if (plat !== "linkedin") return name;
  const page = (acc.extra || {}).authorType === "organization" || (acc.extra || {}).orgId;
  return `${name} (${page ? "company page" : "personal profile"})`;
};

export function savedNotice(changes, { accounts = [], post = {}, testMode = false } = {}) {
  const c = changes || {};
  const when = whenText(c.date || post.date, c.time || post.time);
  const approved = ["approved", "scheduled"].includes(post.status);
  const test = testMode ? " Test mode is on, so nothing is sent to any network." : "";
  if ("channel" in c) {
    const plat = String(c.channel || "").toLowerCase();
    const title = TITLES[plat] || c.channel;
    const acc = accountFor(accounts, plat);
    if (!acc) return `Moved to ${title}, but no ${title} account is connected, so it won't post. Connect one under Accounts.`;
    return `Moved to ${title}. It will post to ${where(acc, plat)}${when ? ` on ${when}` : " at the scheduled time"}${approved ? "" : ", once approved"}.${test}`;
  }
  if ("date" in c || "time" in c) return `Rescheduled to ${when || "the new time"}${approved ? "" : ", once approved"}.${test}`;
  if ("trackLinks" in c) return c.trackLinks ? "Links in this post will be tracked." : "Links in this post won't be tracked.";
  if ("headline" in c || "caption" in c) return "Text saved.";
  if ("imageUrl" in c || "media" in c || "imagePrompt" in c) return "Picture saved.";
  if ("altText" in c) return "Picture description saved.";
  if ("firstComment" in c) return "First comment saved.";
  if ("channelOptions" in c) return `${TITLES[String(post.channel || "").toLowerCase()] || "Network"} settings saved.`;
  return "Saved.";
}
