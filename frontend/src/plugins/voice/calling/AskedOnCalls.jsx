import React, { useEffect, useState } from "react";
import { api } from "../../../api/apiClient";
import { Pager } from "../../../components/Pager";
import { C, FONT_BODY } from "../../../tokens";

const SIZE = 5;

export function AskedOnCalls() {
  const [asked, setAsked] = useState(null);
  const [page, setPage] = useState(1);
  useEffect(() => { api.callQuestions(90).then(setAsked).catch(() => setAsked({ questions: [] })); }, []);
  const all = asked?.questions || [];
  const shown = all.slice((page - 1) * SIZE, page * SIZE);
  return (
    <section className="ui-card" style={{ fontFamily: FONT_BODY, overflow: "hidden" }}>
      <div style={{ padding: "14px 16px 6px" }}>
        <h3 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: C.ink }}>What people ask on your calls</h3>
        <p style={{ margin: "2px 0 0", fontSize: 12.5, color: C.slate }}>{asked ? all.length ? `From ${asked.calls} calls in the last ${asked.days} days, in their own words.` : "No questions from calls yet." : "Loading"}</p>
      </div>
      {shown.map((q) => (
        <div key={q.question} style={{ display: "flex", gap: 12, padding: "9px 16px", fontSize: 13.5, color: C.ink }}>
          <span style={{ flex: 1, minWidth: 0 }}>{q.question}</span>
          <span style={{ color: C.slate, fontSize: 12.5, whiteSpace: "nowrap" }}>{q.topic} · {q.calls} call{q.calls === 1 ? "" : "s"}</span>
        </div>
      ))}
      {all.length > SIZE ? <Pager page={page} size={SIZE} total={all.length} shown={shown.length} onPage={setPage} /> : null}
    </section>
  );
}
