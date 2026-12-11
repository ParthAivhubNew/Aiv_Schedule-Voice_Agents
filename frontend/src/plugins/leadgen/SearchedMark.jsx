import React from "react";
import { CheckCircle2, Clock } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { Tooltip } from "../../app/ui";
import { searchedDetail, searchedLabel, searchedOf } from "./searchedLogic";

const initials = (name) => String(name || "").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");

// "Researched 9 Dec 2026": the same small mark on a search row, a saved row, the side drawer and the full page. Hover or focus it for the details:
// what was done, who did it and when (the latest one, whoever did it).
export function SearchedMark({ company, account = null, style = {} }) {
  const info = searchedOf(company, account);
  if (!info) return null;
  const d = searchedDetail(info);
  return (
    <Tooltip width={300} label={`Last enriched: ${d.what.join(" and ")}${d.by ? ` by ${d.by}` : ""}, ${d.when}`}
      triggerStyle={{ color: C.green, fontSize: 11, lineHeight: 1.2, whiteSpace: "nowrap", minHeight: 0, minWidth: 0, ...style }}
      trigger={<span data-searched="1" style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><CheckCircle2 size={11} aria-hidden="true" /> {searchedLabel(info)}</span>}>
      <span style={{ display: "block", fontFamily: FONT_BODY }}>
        <span style={{ display: "block", fontSize: 10.5, fontWeight: 700, letterSpacing: 0.6, textTransform: "uppercase", color: C.slate, marginBottom: 8 }}>Last enriched</span>
        <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span aria-hidden="true" style={{ flex: "0 0 auto", width: 32, height: 32, borderRadius: "50%", background: d.by ? C.cobaltSoft : C.neutralBg, color: d.by ? C.cobalt : C.slate, display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 12, fontWeight: 700 }}>
            {d.by ? initials(d.by) : "?"}
          </span>
          <span style={{ display: "block", minWidth: 0 }}>
            <span style={{ display: "block", fontSize: 13.5, fontWeight: 600, color: C.textInk }}>{d.by || "Name not recorded"}</span>
            <span style={{ display: "block", fontSize: 12, color: C.slate }}>{d.what.join(" and ")}</span>
          </span>
        </span>
        <span style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 8, fontSize: 12.5, color: C.textInk }}>
          <Clock size={13} aria-hidden="true" color={C.slate} /> {d.when}{d.ago ? <span style={{ color: C.slate }}> · {d.ago}</span> : null}
        </span>
        <span style={{ display: "block", marginTop: 8, paddingTop: 8, borderTop: `1px solid ${C.border}`, fontSize: 11.5, lineHeight: 1.45, color: C.slate }}>
          What was found is shown here for free. Searching again uses credits only if it finds something new.
        </span>
      </span>
    </Tooltip>
  );
}
