import { SIGNAL_WINDOWS } from "../savedSearchLogic";


// The most rows one "Select all" ticks across pages; the server holds the same cap (lead_accounts.SELECT_ALL_CAP).
export const SELECT_ALL_LIMIT = 2000;

export const FAVOURITES = "Favourites";

export const SIZE_OPTIONS = [["micro", "Micro"], ["small", "Small"], ["medium_large", "Medium / large"], ["dormant", "Dormant"]];
export const EMPTY_FORM = { name: "", sector: "", sic: "", industryTypes: [], town: "", postcode: "", sizes: [], minEmployees: "", maxEmployees: "", includeNoEmployees: false, includeHolding: false, includeContacted: false, contactedDays: "", minAge: "", maxAge: "", includeClosed: false, includeNonBusiness: false, includeSecondary: false, hasWebsite: false, hasPhone: false, hasEmail: false, tpsChecked: false, tpsStatus: "", googleData: false, dataFrom: [], category: "", types: [], noCharities: false, excludeItems: "", legalForm: "", recordSources: [], notSector: "", notTown: "", notCategory: "", saved: "", enriched: "", notes: "", title: "", nearPostcode: "", nearMiles: "10", near: null, nearError: "", signals: [], newCompanyDays: "365", newDirectorDays: "90", areaKind: "", imdBands: [], keep: {} };
export const FIRST_KEY = "aivhub_find_first";
export const GROUP_KEYS = { name: ["name"], industry: ["sector", "sic", "industryTypes", "notSector", "includeSecondary", "includeNonBusiness"], location: ["town", "postcode", "notTown", "nearPostcode", "near", "nearError", "areaKind", "imdBands"], signals: ["signals", "newCompanyDays", "newDirectorDays"], size: ["sizes", "minEmployees", "maxEmployees", "includeNoEmployees"], company: ["category", "types", "noCharities", "excludeItems", "legalForm", "notCategory", "includeHolding", "includeContacted", "contactedDays"], sources: ["recordSources", "googleData", "dataFrom"], status: ["minAge", "maxAge", "includeClosed"], contact: ["hasWebsite", "hasPhone", "hasEmail", "tpsChecked", "tpsStatus"], lists: ["saved", "enriched"], person: ["title"] };
export const isOn = (form, k) => (k === "nearPostcode" || k === "nearError" || k === "newCompanyDays" || k === "newDirectorDays" ? false : k === "tpsStatus" ? false : k === "near" ? Boolean(form.near?.districts?.length) : Array.isArray(form[k]) ? form[k].length > 0 : typeof form[k] === "boolean" ? form[k] : String(form[k] || "").trim() !== "");
export const FORM_OPTIONS = [["", "Any"], ["company", "Registered company"], ["sole", "Sole trader / no company number"]];
export const SOURCE_OPTIONS = [["ch", "Companies House"], ["charity", "Charity Commission"], ["oscr", "Scottish Charity Regulator"], ["food", "Food hygiene register"], ["care", "Care register (CQC)"], ["ico", "Data protection register (ICO)"], ["nhs", "NHS practices"], ["gpg", "Gender pay gap"], ["bcorp", "Certified B Corp (B Lab list)"], ["other", "Imported or web-found"]];
export const AREA_KIND_OPTIONS = [["", "Any"], ["urban", "Urban"], ["rural", "Rural"]];
// Fifths of the deprivation index, each two of its deciles. Ranked within the postcode's own country (England, Wales, Scotland or Northern Ireland).
export const IMD_BANDS = [["1-2", "Most deprived 20%", [1, 2]], ["3-4", "20–40%", [3, 4]], ["5-6", "40–60%", [5, 6]], ["7-8", "60–80%", [7, 8]], ["9-10", "Least deprived 20%", [9, 10]]];
export const imdBandsToDeciles = (bands) => IMD_BANDS.filter(([id]) => (bands || []).includes(id)).flatMap(([, , d]) => d);
export const decilesToImdBands = (deciles) => IMD_BANDS.filter(([, , d]) => d.some((x) => (deciles || []).map(Number).includes(x))).map(([id]) => id);
export const TYPE_OPTIONS = [["ltd", "Ltd"], ["plc", "PLC"], ["llp", "LLP"], ["cic", "CIC"], ["guarantee", "By guarantee"], ["partnership", "Partnership"]];

export const splitList = (v) => String(v || "").split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
const num = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? undefined : Number(v));

// The filter panel and the chat are the same search: the panel's fields become this filter object,
// and a chat reply's filters are written back into the panel -- so neither can drift from the other.
// Filters the panel has no control for (a site filter, a status such as Dissolved) are carried in form.keep,
// so applying the panel again, or filling it from a sentence, does not silently drop them.
// Every filter the panel has a field for. Any other filter a search arrives with (from the assistant, a saved search or a chat brought back)
// has no field of its own, so it is carried through exactly as it came: the list runs the very search it was handed, nothing dropped on the
// way (a council area, `local_authorities`, used to be). filterSummary gives each one a chip, so none is hidden.
const FORM_KEYS = new Set(["name_contains", "keyword", "sector", "sic_codes", "industry_types", "company_types", "exclude_charities", "exclude_items",
  "legal_form", "record_sources", "towns", "postcode_prefixes", "size_bands", "employees_min", "employees_max", "include_no_employees", "include_holding",
  "include_contacted", "contacted_days", "min_age_years", "max_age_years", "status", "company_category", "include_non_business",
  "include_secondary_activity", "has_website", "has_phone", "has_email", "tps_checked", "tps_status", "has_google_data", "data_from", "not_keyword",
  "not_towns", "not_company_category", "saved", "enriched", "notes", "near", "signals", "new_company_days", "new_director_days", "area_kind", "imd_deciles"]);
const isSet = (v) => v != null && v !== "" && v !== false && !(Array.isArray(v) && !v.length) && !(typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length);
const keptFrom = (fl) => {
  const keep = Object.fromEntries(Object.entries(fl || {}).filter(([k, v]) => !FORM_KEYS.has(k) && isSet(v)));
  const status = String(fl.status || "");
  if (status && !["active", "any"].includes(status.toLowerCase())) keep.status = status;
  return keep;
};

export function formToFilters(f) {
  const out = { ...(f.keep || {}) };
  // One box for industry words and company names: each word is matched against both.
  if (String(f.name || "").trim()) out.name_contains = f.name.trim();
  // The words a search arrived with as a sector (matched on the whole word) go back as a sector, the rest as keywords: one box, the same search.
  const asSector = new Set((f.sectorWords || []).map((w) => String(w).trim().toLowerCase()));
  const words = splitList(f.sector);
  if (words.some((w) => !asSector.has(w.toLowerCase()))) out.keyword = words.filter((w) => !asSector.has(w.toLowerCase()));
  if (words.some((w) => asSector.has(w.toLowerCase()))) out.sector = words.filter((w) => asSector.has(w.toLowerCase()));
  if (splitList(f.sic).length) out.sic_codes = splitList(f.sic);
  if ((f.industryTypes || []).length) out.industry_types = f.industryTypes;
  if (splitList(f.town).length) out.towns = splitList(f.town);
  if (splitList(f.postcode).length) out.postcode_prefixes = splitList(f.postcode);
  if (f.sizes.length) out.size_bands = f.sizes;
  if (f.includeHolding) out.include_holding = true;
  if (f.includeContacted) out.include_contacted = true;
  if (Number(f.contactedDays) >= 1) out.contacted_days = Math.floor(Number(f.contactedDays));
  if (num(f.minEmployees) !== undefined) out.employees_min = Math.round(num(f.minEmployees));
  if (num(f.maxEmployees) !== undefined) out.employees_max = Math.round(num(f.maxEmployees));
  if (f.includeNoEmployees && (out.employees_min !== undefined || out.employees_max !== undefined)) out.include_no_employees = true;
  if (num(f.minAge) !== undefined) out.min_age_years = num(f.minAge);
  if (num(f.maxAge) !== undefined) out.max_age_years = num(f.maxAge);
  if (f.includeClosed) out.status = "any";
  if (f.category.trim()) out.company_category = f.category.trim();
  if ((f.types || []).length) out.company_types = f.types;
  if (f.noCharities) out.exclude_charities = true;
  if (splitList(f.excludeItems).length) out.exclude_items = splitList(f.excludeItems);
  if (f.legalForm) out.legal_form = f.legalForm;
  if ((f.recordSources || []).length) out.record_sources = f.recordSources;
  if (f.hasWebsite) out.has_website = true;
  if (f.includeNonBusiness) out.include_non_business = true;
  if (f.includeSecondary) out.include_secondary_activity = true;
  if (f.hasPhone) out.has_phone = true;
  if (f.hasEmail) out.has_email = true;
  // A TPS result choice already means "checked", so the server gets one key, not two.
  if (f.tpsStatus) out.tps_status = f.tpsStatus;
  else if (f.tpsChecked) out.tps_checked = true;
  if (f.googleData) out.has_google_data = true;
  if ((f.dataFrom || []).length) out.data_from = f.dataFrom;
  if (splitList(f.notSector).length) out.not_keyword = splitList(f.notSector);
  if (splitList(f.notTown).length) out.not_towns = splitList(f.notTown);
  if (splitList(f.notCategory).length) out.not_company_category = splitList(f.notCategory);
  if (f.saved === "only" || f.saved === "exclude") out.saved = f.saved;
  if (f.enriched === "only" || f.enriched === "not") out.enriched = f.enriched;
  if (f.notes === "only") out.notes = "only";
  if (f.near?.districts?.length) out.near = f.near;
  if ((f.signals || []).length) out.signals = f.signals;
  if (f.areaKind === "urban" || f.areaKind === "rural") out.area_kind = f.areaKind;
  const deciles = imdBandsToDeciles(f.imdBands);
  if (deciles.length && deciles.length < 10) out.imd_deciles = deciles;
  // A chosen window goes with its own signal; the default is left out (plan 16, step 1.2).
  Object.entries(SIGNAL_WINDOWS).forEach(([signal, w]) => {
    if ((f.signals || []).includes(signal) && f[w.key] && f[w.key] !== w.choices[0][0]) out[w.filter] = Number(f[w.key]);
  });
  return out;
}

// What the user asked for, in a few words ("accounting, bookkeeping · Leeds"), for the status card.
// Which search the figures beside the list (real total, Full/Partial/Basic, saved) belong to: the filters it ran, the companies hidden
// from it, and how many companies are saved (a save changes "Saved"). Another page of the same search has the same key.
export const summaryKey = (filters, excludeIds = [], savedCount = 0) => JSON.stringify([filters || {}, [...(excludeIds || [])].sort(), Number(savedCount) || 0]);

export function appliedWords(f) {
  return [f.sector, f.town, f.postcode ? `postcode ${f.postcode}` : ""].map((s) => String(s || "").trim()).filter(Boolean).join(" · ");
}

const SIZE_BANDS = ["micro", "small", "medium_large", "dormant"];

// "More like this": a search built from one company's main activity, size band and area, for the person to adjust.
export function moreLikeThis(c) {
  const out = {};
  const code = String(c?.sic_text || c?.industry || "").match(/\b\d{4,5}\b/);
  if (code) out.sic_codes = [code[0]];
  if (SIZE_BANDS.includes(c?.size_band)) out.size_bands = [c.size_band];
  const town = String(c?.region || "").trim();
  const district = String(c?.postcode || "").trim().toUpperCase().split(/\s+/)[0];
  if (town) out.towns = [town.toLowerCase()];
  else if (district) out.postcode_prefixes = [district];
  return out;
}

export function filtersToForm(fl) {
  return {
    name: fl.name_contains || "", sector: [...(fl.keyword || []), ...(fl.sector || [])].join(", "), sectorWords: fl.sector || [], sic: (fl.sic_codes || []).join(", "), industryTypes: fl.industry_types || [],
    types: fl.company_types || [], noCharities: !!fl.exclude_charities, excludeItems: (fl.exclude_items || []).join(", "), legalForm: fl.legal_form || "", recordSources: fl.record_sources || [], town: (fl.towns || []).map((t) => t.replace(/\b\w/g, (m) => m.toUpperCase())).join(", "),
    postcode: (fl.postcode_prefixes || []).join(", "), sizes: fl.size_bands || [],
    minEmployees: fl.employees_min != null ? String(fl.employees_min) : "", maxEmployees: fl.employees_max != null ? String(fl.employees_max) : "", includeNoEmployees: Boolean(fl.include_no_employees), includeHolding: Boolean(fl.include_holding), includeContacted: Boolean(fl.include_contacted), contactedDays: fl.contacted_days != null ? String(fl.contacted_days) : "",
    minAge: fl.min_age_years != null ? String(fl.min_age_years) : "", maxAge: fl.max_age_years != null ? String(fl.max_age_years) : "",
    includeClosed: String(fl.status || "").toLowerCase() === "any", category: fl.company_category || "",
    includeNonBusiness: !!fl.include_non_business, includeSecondary: !!fl.include_secondary_activity, hasWebsite: !!fl.has_website, hasPhone: !!fl.has_phone, hasEmail: !!fl.has_email,
    tpsChecked: !!(fl.tps_checked || fl.tps_status), tpsStatus: fl.tps_status || "", googleData: !!fl.has_google_data, dataFrom: fl.data_from || [],
    notSector: (fl.not_keyword || []).join(", "), notTown: (fl.not_towns || []).join(", "), notCategory: (fl.not_company_category || []).join(", "),
    saved: fl.saved || "", enriched: fl.enriched || "", notes: fl.notes === "only" ? "only" : "", title: "",
    near: fl.near || null, nearPostcode: fl.near?.postcode || "", nearMiles: fl.near ? String(fl.near.miles) : "10", nearError: "", signals: fl.signals || [],
    newCompanyDays: fl.new_company_days ? String(fl.new_company_days) : "365", newDirectorDays: fl.new_director_days ? String(fl.new_director_days) : "90",
    areaKind: ["urban", "rural"].includes(fl.area_kind) ? fl.area_kind : "", imdBands: decilesToImdBands(fl.imd_deciles),
    keep: keptFrom(fl),
  };
}

export function asAccount(c) {
  const notes = [c.registration_number && `Reg no. ${c.registration_number}`, c.status, c.sic_text, c.postcode].filter(Boolean).join(" · ");
  return { name: c.name, website: c.website || "", phone: c.phone || "", email: c.email || "", industry: c.industry || "", region: c.region || "", notes, source: "scout", business_record_id: c.id,
    registration_number: c.registration_number || "", postcode: c.postcode || "", address: c.address || "" };
}

// A person from the People tab, saved as a contact: the company's details with the person's name and job title on the same row, so the
// contact always carries the company behind it. Two people at one company are two contacts on that company.
export const personName = (p) => (p.first_name || p.last_name ? `${p.first_name || ""} ${p.last_name || ""}`.trim() : String(p.name || "").trim());
export const sameName = (a, b) => String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
export const personKey = (p) => `${p.company.id}:${personName(p).toLowerCase()}`;
export function asPersonAccount(p, email = "") {
  const co = asAccount(p.company);
  const role = p.role || "Officer";
  return { ...co, ...(email ? { email } : {}), contact_name: personName(p), contact_title: role, notes: [`${role} at ${p.company.name}`, p.appointed_on ? `on the register since ${p.appointed_on}` : "", co.notes].filter(Boolean).join(" · ") };
}

// The second line under an officer: how long in the role, nationality, trade, where they live, birth year. Only what the register publishes.
export function personLine(o) {
  const years = o.years_in_role == null ? "" : o.years_in_role === 0 ? "joined this year" : `${o.years_in_role} ${o.years_in_role === 1 ? "year" : "years"} in the role`;
  return [years, o.nationality, o.occupation, o.country_of_residence ? `lives in ${o.country_of_residence}` : "", o.born_year ? `born ${o.born_year}` : ""].filter(Boolean).join(" · ");
}

// The strip over a search handed to Find Leads: from the assistant, or from "Get started" (the company's ideal customers or a sample).
export function draftTitle(draft) {
  if (draft?.own) return "Your ideal customers, from About your business. Change any filter to look further.";
  if (draft?.sample) return "A sample search, to show how it works. Change any filter, or clear them to start your own.";
  return "Draft from the AI assistant";
}

// Where a company's phone, email or website came from, in words: "Web search", "Your file", "Official register (CQC)". "" when unknown.
const SOURCE_WORDS_FOR_CONTACT = {
  website: "Company website", register: "Official register", user: "Added by you", import: "Your file", web: "Web search",
  check: "Number check", google_places: "Google", apollo: "Apollo", licensed: "Licensed business data", scrape: "Directory data",
  research: "Web research", record: "Company record",
};
export function contactSourceLabel(src) {
  const [key, detail] = String(src || "").split(":");
  const word = SOURCE_WORDS_FOR_CONTACT[key] || "";
  return word && detail && key === "register" ? `${word} (${detail.toUpperCase()})` : word;
}
