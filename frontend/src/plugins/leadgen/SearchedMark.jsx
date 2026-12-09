import React from "react";
import { CheckCircle2 } from "lucide-react";
import { C } from "../../tokens";
import { searchedLabel, searchedOf, searchedTip } from "./searchedLogic";

// "Researched 9 Dec 2026": the same small mark on a search row, a saved row, the side drawer and the full page.
export function SearchedMark({ company, account = null, style = {} }) {
  const info = searchedOf(company, account);
  if (!info) return null;
  return (
    <span title={searchedTip(info)} data-searched="1" style={{ display: "inline-flex", alignItems: "center", gap: 3, fontSize: 11, lineHeight: 1.2, color: C.green, whiteSpace: "nowrap", ...style }}>
      <CheckCircle2 size={11} aria-hidden="true" /> {searchedLabel(info)}
    </span>
  );
}
