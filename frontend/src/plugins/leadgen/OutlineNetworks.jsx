import React from "react";
import { C, FONT_BODY } from "../../tokens";

// On the assistant's outline card when the person named no network: a tick box for each connected network, so they choose where the
// post goes (one, several or all) instead of the AI choosing one for them. Each network ticked gets its own post.

const NAMES = { linkedin: "LinkedIn", x: "X", facebook: "Facebook", instagram: "Instagram", threads: "Threads", reddit: "Reddit", telegram: "Telegram" };
export const networkName = (c) => NAMES[c] || (c ? c[0].toUpperCase() + c.slice(1) : "");

// The networks ticked right now: the person's own choice once they touched a box, else what the plan starts with.
export const pickedNetworks = (plan, chosen) => chosen || plan?.networkChoice?.picked || [];

// The plan with each new post repeated on every ticked network. Changes to existing posts, and plans with no choice to make, are untouched.
export function withNetworks(plan, chosen) {
  const choice = plan?.networkChoice;
  const nets = pickedNetworks(plan, chosen).filter((c) => (choice?.options || []).includes(c));
  if (!choice || !nets.length) return plan;
  const seen = new Set();
  const fresh = (plan.posts || []).filter((p) => !p.existing).filter((p) => {
    const key = [p.date, p.time, p.headline].join("|");
    return seen.has(key) ? false : seen.add(key);
  });
  const posts = [...(plan.posts || []).filter((p) => p.existing), ...fresh.flatMap((p) => nets.map((c) => ({ ...p, channel: c })))];
  return { ...plan, posts, channels: nets };
}

// How many new posts pressing the button would write.
export const newPostCount = (plan, chosen) => (withNetworks(plan, chosen)?.posts || []).filter((p) => !p.existing).length;

export function OutlineNetworks({ plan, chosen, onChange, disabled }) {
  const options = plan?.networkChoice?.options || [];
  if (options.length < 2) return null;
  const on = pickedNetworks(plan, chosen);
  const all = options.every((c) => on.includes(c));
  const toggle = (c) => onChange(on.includes(c) ? on.filter((x) => x !== c) : options.filter((x) => x === c || on.includes(x)));
  const box = { display: "inline-flex", alignItems: "center", gap: 5, fontFamily: FONT_BODY, fontSize: 12.5, color: C.textInk, cursor: disabled ? "default" : "pointer" };
  const n = newPostCount(plan, chosen);
  return (
    <fieldset disabled={disabled} style={{ border: 0, padding: 0, margin: "0 0 8px", minWidth: 0 }}>
      <legend style={{ padding: 0, fontFamily: FONT_BODY, fontSize: 12.5, fontWeight: 600, color: C.textInk, marginBottom: 4 }}>Which networks?</legend>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "6px 14px" }}>
        <label style={{ ...box, fontWeight: 600 }}><input type="checkbox" checked={all} onChange={() => onChange(all ? [] : options)} /> All</label>
        {options.map((c) => <label key={c} style={box}><input type="checkbox" checked={on.includes(c)} onChange={() => toggle(c)} /> {networkName(c)}</label>)}
      </div>
      <div role="status" style={{ fontFamily: FONT_BODY, fontSize: 12, color: on.length ? C.slate : C.red, marginTop: 4 }}>
        {on.length ? `Writes ${n} post${n === 1 ? "" : "s"}: one for each network ticked.` : "Tick at least one network."}
      </div>
    </fieldset>
  );
}
