import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../../api/apiClient";
import { addDays, keyOf, monthDays } from "./meetingsLogic";

const BACK = 7;
const AHEAD = 84;

// The items around today are read once; a month outside that is read when it is opened. Zooming never reads again.
export function useCalendar(today, months) {
  const [parts, setParts] = useState({});
  const [errors, setErrors] = useState({});
  const asked = useRef({});
  const near = useMemo(() => [addDays(today, -BACK), addDays(today, AHEAD)], [today]);

  const read = useCallback(async (key, start, end) => {
    const run = (asked.current[key] || 0) + 1;
    asked.current[key] = run;
    try {
      const data = await api.getCalendar(start, end);
      if (asked.current[key] === run) { setParts((p) => ({ ...p, [key]: data })); setErrors((x) => ({ ...x, [key]: "" })); }
    } catch (e) {
      if (asked.current[key] === run) setErrors((x) => ({ ...x, [key]: e.message || "Couldn't load your calendar." }));
    }
  }, []);
  const spanOf = useCallback((m) => { const d = monthDays(m); return [addDays(d[0], -7), addDays(d[d.length - 1], 7)]; }, []);
  const wanted = months.filter((m) => { const [a, b] = spanOf(m); return a < near[0] || b > near[1]; }).join(",");

  useEffect(() => { read("near", ...near); }, [read, near]);
  useEffect(() => { wanted.split(",").filter(Boolean).forEach((m) => { if (!asked.current[m]) read(m, ...spanOf(m)); }); }, [wanted, read, spanOf]);
  const reload = useCallback(() => {
    read("near", ...near);
    Object.keys(asked.current).forEach((k) => { if (k !== "near") read(k, ...spanOf(k)); });
  }, [read, near, spanOf]);

  const error = ["near", ...wanted.split(",")].map((k) => errors[k]).find(Boolean) || "";
  return useMemo(() => {
    const seen = new Map();
    const busy = new Map();
    Object.values(parts).forEach((p) => {
      p.items.forEach((i) => seen.set(keyOf(i), i));
      p.busy.forEach((b) => busy.set(`${b.date}${b.time}${b.minutes}`, b));
    });
    const loading = !parts.near || wanted.split(",").filter(Boolean).some((m) => !parts[m]);
    return { info: parts.near || null, items: [...seen.values()].sort((a, b) => (a.date + (a.time || "99")).localeCompare(b.date + (b.time || "99"))), nearItems: parts.near?.items || [], busy: [...busy.values()], loading: loading && !error, error, reload };
  }, [parts, wanted, error, reload]);
}
