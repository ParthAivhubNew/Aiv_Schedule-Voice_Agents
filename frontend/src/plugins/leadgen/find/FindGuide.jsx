import React, { useState } from "react";
import { navigateHash } from "../../../utils/route";

const KEY = "aivhub_find_guide";
const wasHidden = () => { try { return localStorage.getItem(KEY) === "hidden"; } catch (_) { return false; } };

// What to do next on Find Leads, in one line: tick, save, then check them in the list. It follows what the person has done.
export function guideLine({ picked = 0, saved = false, people = false }) {
  const noun = people ? "people" : "companies";
  if (picked) return { lead: "Next: save them to a list.", more: "Use Save or Add to list." };
  if (saved) return { lead: "Saved. Next: check their details.", more: "Then you can email them.", open: true };
  return { lead: `Start here: tick the ${noun} you like.`, more: "Click a name to see everything we know." };
}

export function FindGuide(props) {
  const [hidden, setHidden] = useState(wasHidden);
  if (hidden) return null;
  const line = guideLine(props);
  const hide = () => { try { localStorage.setItem(KEY, "hidden"); } catch (_) { /* just not remembered */ } setHidden(true); };
  return (
    <div className="fl-next" role="status">
      <span><strong>{line.lead}</strong> {line.more}</span>
      {line.open ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={() => navigateHash("#/leadgen/lists")}>Open Lists</button> : null}
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Hide these tips" onClick={hide}>Hide</button>
    </div>
  );
}
