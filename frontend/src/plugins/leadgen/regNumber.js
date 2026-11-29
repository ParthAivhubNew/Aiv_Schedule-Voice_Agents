// How a record's number reads on screen. Companies House numbers are "No. 01234567"; a register that lists businesses under its own number says
// which register it is, so an ICO sole trader never looks like a company ("ICO reg. ZB663855").
const PREFIXES = [
  ["ICO-", "ICO reg."],
  ["NHS-", "NHS code"],
  ["CC-", "Charity no."],
];

export function regNumberLabel(number) {
  const n = String(number || "").trim();
  if (!n) return "";
  for (const [prefix, words] of PREFIXES) {
    if (n.toUpperCase().startsWith(prefix)) return `${words} ${n.slice(prefix.length)}`;
  }
  return `No. ${n}`;
}
