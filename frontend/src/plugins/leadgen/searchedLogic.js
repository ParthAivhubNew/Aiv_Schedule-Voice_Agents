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
    if (r.searched && r.searched.at) cands.push({ at: r.searched.at, researched: Boolean(r.searched.researched), checked: Boolean(r.searched.checked) });
    if (r.researched_at) cands.push({ at: r.researched_at, researched: true, checked: false });
    if (r.verification && r.verification.checked_at) cands.push({ at: r.verification.checked_at, researched: false, checked: true });
    for (const c of cands) {
      if (!best) best = { ...c };
      else {
        best.researched = best.researched || c.researched;
        best.checked = best.checked || c.checked;
        if (String(c.at) > String(best.at)) best.at = c.at;
      }
    }
  }
  return best;
}

export function searchedLabel(info) {
  if (!info) return "";
  const when = dateWord(info.at);
  return `${info.researched ? "Researched" : "Checked"} ${when}`.trim();
}

export function searchedTip(info) {
  if (!info) return "";
  return `Already ${info.researched ? "researched" : "looked up"} on ${dateWord(info.at)}. What was found is shown here for free. Searching again uses credits only if it finds something new.`;
}
