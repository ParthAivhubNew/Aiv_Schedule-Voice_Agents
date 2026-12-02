import { useRef, useState } from "react";
import { api } from "../../../api/apiClient";
import { EMPTY_FORM, formToFilters } from "./findLogic";

const AREA_FIRST = 50; // a drawn area first shows this many straight away; the user can ask for more

// Find Leads' drawn map area. The first companies are read and placed straight away while the area is counted beside them (it used to be
// counted first, and the screen waited); then the user can ask for more, and they are placed in steps.
// Moved out of FindLeadsSearch unchanged; what it needs from the search comes in by name. Clearing the area and going back to the
// normal list stays in the screen (resetArea, then its own search), because the search is declared after this hook.
export function useMapArea({
  applied, companies, countHold, dropTerms, excludedRef, form, pausedRef, runId, setApplied, setBroadenedNote, setBusy, setCapped, setChips,
  setCompanies, setError, setExcluded, setPaused, setPoints, setSearched, setSelKey, setTotal, setUnderstood,
}) {
  const [area, setArea] = useState(null); // a polygon drawn on the map: [[lat, lng], ...]
  const [areaNote, setAreaNote] = useState(""); // said above the map when the area shows every company because none fit the filters
  const [areaStep, setAreaStep] = useState(null); // null | {phase: counting|choose|running|done, ...}
  const stopArea = useRef(false);
  const areaRun = useRef(0); // each area scan gets a number; a scan that is no longer the latest never writes to the screen
  const widenRef = useRef(false); // the drawn area's count found nothing for the typed words, so nearby words are used
  const countRef = useRef({ candidates: null, capped: false }); // the area's count once it has arrived, for the lines beside the companies
  const supersedeArea = () => { stopArea.current = true; areaRun.current += 1; };

  // Step 1: read the first companies straight away, and count how many the area holds beside them. Both are free.
  const countArea = async (shape, f = form, drop = dropTerms) => {
    supersedeArea();
    setError("");
    setSelKey(JSON.stringify(["area", shape, formToFilters(f), drop]));
    const myRun = ++runId.current;
    countHold.clear();
    widenRef.current = false;
    countRef.current = { candidates: null, capped: false };
    showFromArea(shape, AREA_FIRST, null, f, drop); // the first companies appear while the count runs
    try {
      const r = await api.areaCount({ filters: formToFilters(f), area: shape, drop_terms: drop });
      if (myRun !== runId.current) return;
      // If the count was paused, its answer waits here until Resume.
      countHold.settle(() => {
        if (myRun !== runId.current) return;
        setUnderstood(r.understood || []);
        if (r.candidates && !r.widened) {
          // The companies being read are the right ones: the count only fills in "of up to N" beside them.
          countRef.current = { candidates: r.candidates, capped: Boolean(r.capped) };
          setAreaStep((st) => (st && st.phase !== "choose" ? { ...st, candidates: r.candidates, capped: Boolean(r.capped) } : st));
          return;
        }
        // The typed words find nothing here: the reading started with them is replaced, as before.
        widenRef.current = Boolean(r.widened);
        if (r.candidates) {
          setAreaNote("");
          countRef.current = { candidates: r.candidates, capped: Boolean(r.capped) };
          showFromArea(shape, Math.min(AREA_FIRST, r.candidates), r.candidates, f, drop); // show a few at once, then offer more
        } else if (Object.keys(formToFilters(f)).length) {
          // Nothing here fits the filters: show every company in the area rather than an empty map.
          api.areaCount({ filters: {}, area: shape, drop_terms: [] }).then((all) => {
            if (myRun !== runId.current) return;
            if (all.candidates) {
              setAreaNote("No company in this area matches your filters, so this shows every company in it.");
              setUnderstood([]);
              widenRef.current = false;
              showFromArea(shape, Math.min(AREA_FIRST, all.candidates), all.candidates, EMPTY_FORM, []);
            } else setAreaStep({ phase: "choose", candidates: 0, capped: r.capped, inArea: 0 });
          }).catch(() => { if (myRun === runId.current) setAreaStep({ phase: "choose", candidates: 0, capped: r.capped, inArea: r.in_area || 0 }); });
        } else {
          setAreaStep({ phase: "choose", candidates: 0, capped: r.capped, inArea: r.in_area || 0 });
        }
      });
    } catch (err) {
      if (myRun !== runId.current) return;
      countHold.settle(() => {
        if (myRun !== runId.current) return;
        if (err.status === 422) { // the shape itself can't be searched (too big to map, not valid): nothing can be read either
          supersedeArea();
          setAreaStep(null);
          setError(err.message || "The area couldn't be searched. Draw it again.");
          return;
        }
        // The count ran out of time or failed: the companies keep coming in, and the screen says why there's no total.
        setAreaNote(err.message || "The companies in this area couldn't be counted, so they show as they are read.");
      });
    }
  };

  // Step 2: read the area in steps until there are as many as the user asked for (or none are left).
  const showFromArea = async (shape, target, candidates, f = form, drop = dropTerms) => {
    const mine = ++areaRun.current;
    stopArea.current = false;
    pausedRef.current = false;
    setPaused(false);
    const stale = () => mine !== areaRun.current;
    const got = [];
    let scan = 0;
    let more = true;
    let lastChips = [];
    let lastFilters = applied;
    setCompanies([]);
    setTotal(0);
    setSearched(true);
    try {
      while (more && !stopArea.current && got.length < target) {
        while (pausedRef.current && !stopArea.current) await new Promise((r) => setTimeout(r, 300)); // paused: nothing new is read
        if (stale()) return;
        if (stopArea.current) break;
        setAreaStep({ phase: "running", found: got.length, scanned: scan, candidates: countRef.current.candidates ?? candidates, capped: countRef.current.capped, target });
        const r = await api.searchCompanies({ filters: formToFilters(f), area: shape, scan, exclude_ids: excludedRef.current, drop_terms: drop, widen: widenRef.current });
        if (stale()) return;
        if (stopArea.current) break;
        if (r.points) setPoints((p) => ({ ...p, ...r.points }));
        got.push(...r.companies);
        setCompanies(got.slice(0, target));
        setTotal(Math.min(got.length, target));
        lastChips = r.chips || lastChips;
        setBroadenedNote(r.broadened ? r.broadened_note || "" : "");
        if (r.understood) setUnderstood(r.understood);
        lastFilters = r.filters || lastFilters;
        more = r.next_scan != null;
        scan = r.next_scan ?? scan;
      }
      if (stale()) return;
      const shown = got.slice(0, target);
      setCompanies(shown);
      setTotal(shown.length);
      setCapped(false);
      setApplied(lastFilters);
      setChips(lastChips);
      setAreaStep({ phase: "done", shown: shown.length, more: more || got.length > target, candidates: countRef.current.candidates ?? candidates, capped: countRef.current.capped });
    } catch (err) {
      if (stale()) return;
      setError(err.message || "The search didn't finish. Try again.");
      setAreaStep({ phase: "done", shown: got.length, more: true, candidates: countRef.current.candidates ?? candidates, capped: countRef.current.capped, stopped: true });
    }
  };

  const drawArea = (shape) => {
    setArea(shape);
    setAreaNote("");
    setExcluded([]);
    setCompanies([]);
    setTotal(0);
    countArea(shape, form);
  };

  // Everything clearArea did before its search: stop any count or scan, and forget the area.
  const resetArea = () => {
    supersedeArea();
    runId.current += 1; // a count still on its way is ignored
    countHold.clear();
    setAreaStep(null);
    setArea(null);
    setAreaNote("");
    setExcluded([]);
    setError("");
    setBusy(false);
  };

  // A drawn area is being counted or waiting for the user to pick an amount: nothing has been searched yet,
  // so the screen must not claim "0 companies" or "no companies match".
  const inArea = Boolean(area && areaStep);
  const areaPending = inArea && (areaStep.phase === "counting" || areaStep.phase === "choose") && !companies.length;
  const pickAmount = (n) => showFromArea(area, n, areaStep.candidates);

  return { area, setArea, areaNote, setAreaNote, areaStep, setAreaStep, stopArea, supersedeArea, countArea, drawArea, resetArea, inArea, areaPending, pickAmount };
}
