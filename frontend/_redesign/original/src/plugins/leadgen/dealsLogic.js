export const money = (v) => `£${Math.round(Number(v) || 0).toLocaleString("en-GB")}`;

export const sourceWord = (s) => ({ meeting: "meetings", manual: "added by hand" })[s] || s;

export function pipelineColumns(deals, stages) {
  return (stages || []).map((s) => {
    const rows = (deals || []).filter((d) => d.stage === s.id);
    return { id: s.id, label: s.label, deals: rows, value: rows.reduce((n, d) => n + (Number(d.value) || 0), 0) };
  });
}
