export const money = (v) => `£${Math.round(Number(v) || 0).toLocaleString("en-GB")}`;

export const sourceWord = (s) => ({ meeting: "meetings", manual: "added by hand" })[s] || s;

export function pipelineColumns(deals, stages) {
  return (stages || []).map((s) => {
    const rows = (deals || []).filter((d) => d.stage === s.id);
    return { id: s.id, label: s.label, deals: rows, value: rows.reduce((n, d) => n + (Number(d.value) || 0), 0) };
  });
}

const CLOSED = ["won", "lost"];
const localDay = (now) => `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
export const dayWords = (iso) => new Date(`${String(iso).slice(0, 10)}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

// An open deal whose expected close date has passed.
export const isLate = (d, now = new Date()) => Boolean(d.close_date) && !CLOSED.includes(d.stage) && String(d.close_date).slice(0, 10) < localDay(now);

// The one next step for the page, or null when nothing needs doing: save a company, add the first deal, or settle a late one (the oldest first).
export function dealNext(deals, companies, now = new Date()) {
  const all = deals || [];
  if (!all.length) {
    return companies ? { go: "add", what: "Next: add your first deal.", why: "Pick a saved company you are talking to and say what it could be worth.", button: "Add deal" }
      : { go: "find", what: "Next: save a company.", why: "A deal belongs to a company you saved, so start in Find Leads.", button: "Find companies" };
  }
  const late = all.filter((d) => isLate(d, now)).sort((a, b) => String(a.close_date).localeCompare(String(b.close_date)));
  if (!late.length) return null;
  const more = late.length - 1;
  return { go: "open", leadId: late[0].lead_id, what: `Next: check ${late[0].company || late[0].name}.`, button: "Open company",
    why: `It was expected to close on ${dayWords(late[0].close_date)}${more ? `, and ${more} more ${more === 1 ? "deal is" : "deals are"} past the date too` : ""}. Move it to Won or Lost once you know.` };
}

export const reportStats = (r) => [
  { key: "open", label: "Open pipeline", value: money(r.open_value) },
  { key: "won", label: `Won, last ${r.days} days`, value: money(r.won_value), note: r.won ? `${r.won} ${r.won === 1 ? "deal" : "deals"}` : "" },
  { key: "rate", label: "Win rate", value: r.win_rate == null ? "None yet" : `${r.win_rate}%` },
  { key: "days", label: "Average days to win", value: r.avg_days_to_win == null ? "None yet" : r.avg_days_to_win },
];
export const wonFrom = (r) => (r.won_by_source?.length ? `Won from: ${r.won_by_source.map((s) => `${sourceWord(s.source)} ${money(s.value)}`).join(" · ")}` : "");

// What the Send to CRM menu holds for each CRM. `act` gets (what, provider).
export const crmItems = (providers, act, busy = false) => (providers || []).flatMap((p) => {
  if (!p.configured) return [{ label: `${p.name}: not available yet`, disabled: true, onClick: () => {} }];
  if (!p.connected) return [{ label: `Connect ${p.name}`, disabled: busy, onClick: () => act("connect", p.provider) }];
  return [{ label: `Send to ${p.name} now`, disabled: busy, onClick: () => act("send", p.provider) }, { label: `Disconnect ${p.name}`, disabled: busy, danger: true, onClick: () => act("disconnect", p.provider) }];
});
