import * as XLSX from "xlsx";

const pad = (n) => String(n).padStart(2, "0");

// Excel stores a date as a day count (46296.75); this gives back the date the person sees, year first so it reads the same everywhere and sorts.
function dateText(cell, date1904) {
  const shown = cell.w || XLSX.SSF.format(cell.z, cell.v, { date1904 });
  const bare = String(cell.z).replace(/"[^"]*"|\\.|\[[^\]]*\]/g, "");
  if (!/[yd]/i.test(bare)) return shown;
  const d = XLSX.SSF.parse_date_code(cell.v, { date1904 });
  if (!d) return shown;
  const time = d.H || d.M || d.S ? ` ${pad(d.H)}:${pad(d.M)}${d.S ? `:${pad(d.S)}` : ""}` : "";
  return `${d.y}-${pad(d.m)}-${pad(d.d)}${time}`;
}

const letterName = (i) => `Column ${XLSX.utils.encode_col(i)}`;

function sheetRecords(sheet, date1904) {
  if (!sheet || !sheet["!ref"]) return [];
  const range = XLSX.utils.decode_range(sheet["!ref"]);
  const cells = { ...sheet };
  const filled = new Set();
  for (let r = range.s.r; r <= range.e.r; r += 1) {
    for (let c = range.s.c; c <= range.e.c; c += 1) {
      const at = XLSX.utils.encode_cell({ r, c });
      const cell = cells[at];
      if (!cell) continue;
      if (cell.t === "n" && cell.z && XLSX.SSF.is_date(cell.z)) cells[at] = { t: "s", v: dateText(cell, date1904) };
      if (r > range.s.r && String(cells[at].v ?? "").trim()) filled.add(c);
    }
  }
  const unnamed = [];
  for (let c = range.s.c; c <= range.e.c; c += 1) {
    const at = XLSX.utils.encode_cell({ r: range.s.r, c });
    if (String(cells[at]?.v ?? "").trim()) continue;
    cells[at] = { t: "s", v: letterName(c) };
    if (!filled.has(c)) unnamed.push(letterName(c));
  }
  const rows = XLSX.utils.sheet_to_json(cells, { defval: "" });
  if (unnamed.length) rows.forEach((row) => unnamed.forEach((name) => { delete row[name]; }));
  return rows;
}

// Every sheet of an Excel or ODS file as rows keyed by column name. A column with data but no heading is named by its letter.
export function readWorkbook(data) {
  const wb = XLSX.read(data, { type: "array", cellNF: true });
  const date1904 = Boolean(wb.Workbook?.WBProps?.date1904);
  const sheetNames = wb.SheetNames || [];
  return { sheetNames, sheets: Object.fromEntries(sheetNames.map((n) => [n, sheetRecords(wb.Sheets[n], date1904)])) };
}

// The same naming for a CSV (Papa's transformHeader).
export const csvHeader = (h, i) => (String(h ?? "").trim() ? h : letterName(i));

export function dropEmptyUnnamed(rows) {
  const names = Object.keys(rows[0] || {}).filter((h) => /^Column [A-Z]+$/.test(h) && !rows.some((r) => String(r[h] ?? "").trim()));
  return names.length ? rows.map((r) => Object.fromEntries(Object.entries(r).filter(([k]) => !names.includes(k)))) : rows;
}

// Rows from JSON need not all have the same keys, and the column list is read from the first row, so every row gets every key.
export function evenKeys(rows) {
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))];
  return rows.map((r) => Object.fromEntries(keys.map((k) => [k, r[k] ?? ""])));
}
