const dateWord = (iso) => {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
};

// When this company was last researched or looked up, from whichever record holds it: the search row (`searched`), or a saved company
// (`researched_at`, the company check). One answer for every screen, so a row, the drawer and the full page never disagree.
export function searchedOf(...records) {
  let best = null;
  for (const r of records) {
    if (!r) continue;
    const cands = [];
    if (r.searched && r.searched.at) cands.push({ at: r.searched.at, researched: Boolean(r.searched.researched), checked: Boolean(r.searched.checked), by: r.searched.by || "" });
    if (r.researched_at) cands.push({ at: r.researched_at, researched: true, checked: false, by: r.researched_by || "" });
    if (r.verification && r.verification.checked_at) cands.push({ at: r.verification.checked_at, researched: false, checked: true, by: r.verification.checked_by || "" });
    for (const c of cands) {
      if (!best) best = { ...c };
      else {
        best.researched = best.researched || c.researched;
        best.checked = best.checked || c.checked;
        if (String(c.at) > String(best.at)) { best.at = c.at; best.by = c.by; }
      }
    }
  }
  return best;
}

// One word on every row, drawer and page: "Enriched 13 Dec 2026". Whether it was researched or checked is in the hover (searchedDetail):
// rows used to say "Researched" on some and "Checked" on others for the same thing (tester, 13 Dec).
export function searchedLabel(info) {
  if (!info) return "";
  return `Enriched ${dateWord(info.at)}`.trim();
}

// What the last check found for a company not saved yet, in one sentence (tester 1.4). "" when it was never checked, or was researched.
export function checkedFinding(co, info) {
  if (!co || !info || info.researched) return "";
  const when = dateWord(info.at);
  const have = [["website", co.website || co.web_website], ["phone", co.phone || co.web_phone], ["email", co.email || co.web_email]].filter(([, v]) => v).map(([k]) => k);
  return `Looked up${when ? ` on ${when}` : ""}: ${have.length ? `on file now: ${have.join(", ")}.` : "no website, phone or email was found that we could tie to this company."}`;
}

const timeWord = (iso) => {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "";
};

export function searchedTip(info) {
  if (!info) return "";
  const at = [dateWord(info.at), timeWord(info.at)].filter(Boolean).join(" at ");
  const who = info.by ? ` by ${info.by}` : "";
  return `Last ${info.researched ? "researched" : "looked up"}${who} on ${at}. What was found is shown here for free. Searching again uses credits only if it finds something new.`;
}

const AGO = [[60, "second"], [60, "minute"], [24, "hour"], [30, "day"], [12, "month"]];
export function agoWord(iso, now = Date.now()) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "";
  let n = Math.max(0, Math.round((now - d.getTime()) / 1000));
  if (n < 45) return "just now";
  for (const [size, unit] of AGO) {
    if (n < size * 1.5 || unit === "month") { const v = Math.max(1, Math.round(n)); return v + " " + unit + (v === 1 ? "" : "s") + " ago"; }
    n /= size;
  }
  return "";
}

export function searchedDetail(info, now = Date.now()) {
  if (!info) return null;
  const what = [info.researched ? "Researched" : "", info.checked ? "Checked" : ""].filter(Boolean);
  return {
    what: what.length ? what : ["Looked up"],
    by: info.by || "",
    when: [dateWord(info.at), timeWord(info.at)].filter(Boolean).join(" at "),
    ago: agoWord(info.at, now),
  };
}
