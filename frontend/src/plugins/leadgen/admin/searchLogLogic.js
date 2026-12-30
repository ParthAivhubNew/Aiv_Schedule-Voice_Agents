const NAMES = { sector: "Sector", keyword: "Words", sic_codes: "SIC", towns: "Town", areas: "Area", postcode_prefixes: "Postcode", local_authorities: "Local authority", status: "Status", area_kind: "Area", imd_deciles: "Deprivation decile" };

export function resultWords(detail) {
  const d = detail || {};
  if (d.refused) return "Not run (explained to the person)";
  return typeof d.total === "number" ? `${d.total.toLocaleString()} found` : "";
}

export function filterWords(detail) {
  const f = (detail || {}).filters || {};
  return Object.keys(NAMES).filter((k) => (Array.isArray(f[k]) ? f[k].length : f[k])).map((k) => `${NAMES[k]}: ${[].concat(f[k]).join(", ")}`).join(" · ");
}
