import { describe, expect, it } from "vitest";
import * as XLSX from "xlsx";
import { csvHeader, dropEmptyUnnamed, evenKeys, readWorkbook } from "./sheetRows";

const book = (cells, ref, wb = {}) => XLSX.write({ SheetNames: ["S"], Sheets: { S: { ...cells, "!ref": ref } }, ...wb }, { type: "array", bookType: "xlsx" });
const n = (v, z) => ({ t: "n", v, ...(z ? { z } : {}) });
const s = (v) => ({ t: "s", v });

describe("reading a workbook", () => {
  const { sheets } = readWorkbook(book({
    B1: s("Email"), C1: s("Sent"), D1: s("Day"), E1: s("Time"), F1: s("Amount"),
    A2: n(879220000000, "0.00E+00"), B2: s("a@one.co.uk"), C2: n(46296.755266203705, "yyyy-mm-dd hh:mm:ss"), D2: n(46296, "dd/mm/yyyy"), E2: n(0.5, "hh:mm"), F2: n(1250.5, "#,##0.00"),
    B3: s("b@two.co.uk"), G3: s("x"),
  }, "A1:I3"));

  it("gives dates as the person sees them, and leaves other numbers alone", () => {
    expect(sheets.S[0]).toMatchObject({ Sent: "2026-10-01 18:07:35", Day: "2026-10-01", Time: "12:00", Amount: 1250.5, "Column A": 879220000000 });
  });

  it("names a filled column with no heading by its letter and drops the empty ones", () => {
    expect(Object.keys(sheets.S[0])).toEqual(["Column A", "Email", "Sent", "Day", "Time", "Amount", "Column G"]);
    expect(sheets.S[1]["Column G"]).toBe("x");
    expect(sheets.S[1].Sent).toBe("");
  });

  it("reads the 1904 date system of older Mac files", () => {
    const got = readWorkbook(book({ A1: s("Day"), A2: n(0 + 44834, "yyyy-mm-dd") }, "A1:A2", { Workbook: { WBProps: { date1904: true } } }));
    expect(got.sheets.S[0].Day).toBe("2026-10-01");
  });
});

describe("CSV and JSON rows", () => {
  it("keep a column with no heading only when it holds something", () => {
    expect([csvHeader("", 0), csvHeader("Email", 1)]).toEqual(["Column A", "Email"]);
    expect(dropEmptyUnnamed([{ "Column A": "", Email: "a", "Column C": "" }, { "Column A": "7", Email: "b", "Column C": " " }])).toEqual([{ "Column A": "", Email: "a" }, { "Column A": "7", Email: "b" }]);
  });
  it("give every JSON row every key", () => {
    expect(evenKeys([{ a: 1 }, { b: 2 }])).toEqual([{ a: 1, b: "" }, { a: "", b: 2 }]);
  });
});
