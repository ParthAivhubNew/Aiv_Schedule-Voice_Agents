import { SIGNAL_OPTIONS, coversText, signalName } from "./savedSearchLogic";
import { SOURCE_LABELS } from "./SourceMark";
import { IMD_BANDS, SOURCE_OPTIONS } from "./find/findLogic";
import { COUNTY_AREAS } from "./countyAreas";

// What a closed filter group shows under its name: one small chip per value that is on, each able to remove just that value.
// A chip is { id, text, patch }: patch(form) returns the part of the form to change to remove it.

const SIZE_NAMES = { micro: "Micro", small: "Small", medium_large: "Medium / large", dormant: "Dormant" };
const TYPE_NAMES = { ltd: "Ltd", plc: "PLC", llp: "LLP", cic: "CIC", guarantee: "By guarantee", partnership: "Partnership" };
const SOURCE_NAMES = Object.fromEntries(SOURCE_OPTIONS);
const IMD_BAND_NAMES = Object.fromEntries(IMD_BANDS.map(([id, name]) => [id, name]));
const LEGAL_NAMES = { company: "Registered company", sole: "Sole trader / no company number" };
// The sources the server can tell apart (business_records.DATA_FROM), in the plain names clients see.
export const DATA_FROM_OPTIONS = [["register", SOURCE_LABELS.register], ["web", SOURCE_LABELS.web], ["data", "Business data (licensed or scraped)"],
  ["google", SOURCE_LABELS.google_places], ["enrichment", SOURCE_LABELS.apollo]];
const DATA_FROM_NAMES = Object.fromEntries(DATA_FROM_OPTIONS);
// "" = any result; the server treats a result choice as "checked" too.
export const TPS_OPTIONS = [["", "Any result"], ["listed", "On TPS"], ["clear", "Not on TPS"]];
const TPS_NAMES = { listed: "On TPS", clear: "Not on TPS" };
const LISTS_NAMES = { exclude: "Not in my lists", only: "In my lists" };
export const ENRICHED_NAMES = { only: "Enriched", not: "Not enriched yet" };

const split = (v) => String(v || "").split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
const without = (list, i) => list.filter((_, j) => j !== i);

const fromList = (form, key, prefix = "") => split(form[key]).map((t, i, all) => ({ id: `${key}:${i}`, text: prefix + t, patch: () => ({ [key]: without(all, i).join(", ") }) }));
const fromArray = (form, key, names, prefix = "") => (form[key] || []).map((v) => ({ id: `${key}:${v}`, text: prefix + (names?.[v] || v), patch: (f) => ({ [key]: (f[key] || []).filter((x) => x !== v) }) }));
// Filters the panel has no control for (form.keep) still get a chip, so a filter brought back from a chat or a saved search is never
// hidden: tester, 13 Dec, saw 0 results under an "email or phone" filter that showed nowhere on the page.
const dropKept = (f, key) => { const keep = { ...(f.keep || {}) }; delete keep[key]; return { keep }; };
export const SITE_NAMES = { bcorp: "Website says it is a B Corp", mtd: "Website mentions Making Tax Digital", hiring: "Website says it is hiring",
  software: "Website names its accounting software" };
const siteChips = (form) => (form.keep?.site || []).map((v) => ({ id: `site:${v}`, text: SITE_NAMES[v] || `Website: ${v}`, patch: (f) => {
  const left = (f.keep?.site || []).filter((x) => x !== v);
  return left.length ? { keep: { ...f.keep, site: left } } : dropKept(f, "site");
} }));
const flag = (key, text) => (form) => (form[key] ? [{ id: key, text, patch: () => ({ [key]: false }) }] : []);
const one = (form, key, text) => (String(form[key] || "").trim() ? [{ id: key, text, patch: () => ({ [key]: "" }) }] : []);

// Postcode areas that are exactly one county's show as one chip, "Oxfordshire (by postcode area)"; any other postcodes are listed as typed.
export function countyOf(postcode) {
  const have = [...new Set(split(postcode).map((p) => p.toUpperCase()))].sort().join(",");
  const hits = have ? Object.entries(COUNTY_AREAS).filter(([, areas]) => [...areas].sort().join(",") === have) : [];
  return hits.length === 1 ? `${hits[0][0].split(" ").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ")} (by postcode area)` : "";
}
const titled = (name) => name.split(" ").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
export const COUNTY_NAMES = Object.keys(COUNTY_AREAS).map(titled);
// The county whose name is this text ("oxfordshire", "East Sussex"), or "".
export const countyNamed = (text) => { const t = String(text || "").trim().toLowerCase(); return COUNTY_AREAS[t] ? t : ""; };
// The postcode text that stands for a county: its areas, as typed in the Postcode box.
export const countyPostcode = (name) => (COUNTY_AREAS[countyNamed(name)] || []).join(", ");
// The county the Postcode box currently stands for, in plain words, or "".
export const currentCounty = (postcode) => countyOf(postcode).replace(" (by postcode area)", "");
const postcodeChips = (form) => {
  const county = countyOf(form.postcode);
  return county ? [{ id: "county", text: county, patch: () => ({ postcode: "" }) }] : fromList(form, "postcode");
};

export function summaryChips(group, form, sicLabels = {}) {
  switch (group) {
    case "industry":
      return [
        ...fromList(form, "sector"),
        ...split(form.sic).map((c, i, all) => ({ id: `sic:${c}`, text: sicLabels[c] || c, patch: () => ({ sic: without(all, i).join(", ") }) })),
        ...fromArray(form, "industryTypes"),
        // A kind of the trade no register records ("Indian vegetarian"): it does not narrow the list, it is what Google is asked for.
        ...(form.keep?.speciality ? [{ id: "speciality", text: `Asked for: ${form.keep.speciality}`, patch: (f) => dropKept(f, "speciality") }] : []),
        ...fromList(form, "notSector", "Not "),
        ...flag("includeSecondary", "Side activities")(form),
        ...flag("includeNonBusiness", "Schools & community")(form),
      ];
    case "location":
      return [
        ...fromList(form, "town"),
        ...(form.keep?.areas || []).map((v) => ({ id: `area:${v}`, text: v, patch: (f) => {
          const left = (f.keep?.areas || []).filter((x) => x !== v);
          return left.length ? { keep: { ...f.keep, areas: left } } : dropKept(f, "areas");
        } })),
        ...postcodeChips(form),
        ...fromList(form, "notTown", "Not "),
        ...(form.keep?.local_authorities || []).map((v) => ({ id: `council:${v}`, text: `Council: ${v}`, patch: (f) => {
          const left = (f.keep?.local_authorities || []).filter((x) => x !== v);
          return left.length ? { keep: { ...f.keep, local_authorities: left } } : dropKept(f, "local_authorities");
        } })),
        ...(form.areaKind ? [{ id: "areaKind", text: form.areaKind === "rural" ? "Rural areas" : "Urban areas", patch: () => ({ areaKind: "" }) }] : []),
        ...fromArray(form, "imdBands", IMD_BAND_NAMES, "Deprivation: "),
        ...(form.near?.districts?.length ? [{ id: "near", text: `${form.near.miles || ""} mi of ${form.near.postcode || "postcode"} · ${coversText(form.near).replace("Covers ", "")}`, patch: () => ({ near: null, nearPostcode: "", nearError: "" }) }] : []),
      ];
    case "signals":
      return fromArray(form, "signals", Object.fromEntries(SIGNAL_OPTIONS.map(([k]) => [k, signalName(form, k)])));
    case "size":
      return [...fromArray(form, "sizes", SIZE_NAMES), ...employeeChip(form)];
    case "company":
      return [
        ...fromList(form, "category"),
        ...fromArray(form, "types", TYPE_NAMES),
        ...(form.legalForm ? [{ id: "legalForm", text: LEGAL_NAMES[form.legalForm] || form.legalForm, patch: () => ({ legalForm: "" }) }] : []),
        ...flag("noCharities", "No charities")(form),
        ...fromList(form, "notCategory", "Not "),
        ...fromList(form, "excludeItems", "Not "),
        ...flag("includeHolding", "Including head offices, holding & dormant")(form),
        ...flag("includeContacted", "Including companies already contacted")(form),
        ...siteChips(form),
      ];
    case "sources":
      return [
        ...fromArray(form, "recordSources", SOURCE_NAMES),
        ...flag("googleData", "Includes Google data")(form),
        ...fromArray(form, "dataFrom", DATA_FROM_NAMES),
      ];
    case "status":
      return [...one(form, "minAge", `Trading ≥ ${form.minAge} yrs`), ...one(form, "maxAge", `Trading ≤ ${form.maxAge} yrs`), ...flag("includeClosed", "Incl. closed")(form)];
    case "contact":
      return [...flag("hasWebsite", "Has website")(form),
        ...(form.keep?.has_email_or_phone ? [{ id: "hasEmailOrPhone", text: "Has phone or email", patch: (f) => dropKept(f, "has_email_or_phone") }] : []),
        ...(form.hasPhone && form.hasEmail ? [{ id: "hasPhone", text: "Has phone AND email", patch: () => ({ hasPhone: false, hasEmail: false }) }] : [...flag("hasPhone", "Has phone")(form), ...flag("hasEmail", "Has email")(form)]),
        ...(form.tpsChecked || form.tpsStatus ? [{ id: "tpsChecked", text: TPS_NAMES[form.tpsStatus] || "TPS checked", patch: () => ({ tpsChecked: false, tpsStatus: "" }) }] : [])];
    case "lists":
      return [...(form.saved ? [{ id: "saved", text: LISTS_NAMES[form.saved] || form.saved, patch: () => ({ saved: "" }) }] : []),
        ...(form.enriched ? [{ id: "enriched", text: ENRICHED_NAMES[form.enriched] || form.enriched, patch: () => ({ enriched: "" }) }] : []), ...(form.notes ? [{ id: "notes", text: "Has notes", patch: () => ({ notes: "" }) }] : [])];
    case "person":
      return fromList(form, "title");
    default:
      return [];
  }
}

function employeeChip(form) {
  const lo = String(form.minEmployees || "").trim();
  const hi = String(form.maxEmployees || "").trim();
  if (!lo && !hi) return [];
  const n = (v) => (Number.isFinite(Number(v)) ? Number(v).toLocaleString("en-GB") : v);
  const span = lo && hi ? (lo === hi ? `exactly ${n(lo)}` : `${n(lo)} to ${n(hi)}`) : lo ? `${n(lo)} or more` : `${n(hi)} or fewer`;
  return [{ id: "minEmployees", text: `Employees: ${span} (filed accounts)`, patch: () => ({ minEmployees: "", maxEmployees: "", includeNoEmployees: false }) }];
}
