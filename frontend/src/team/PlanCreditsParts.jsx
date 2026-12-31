import React, { useState } from "react";
import { Plus, X } from "lucide-react";
import { Pager } from "../components/Pager";
import { C, FONT_BODY, FONT_DISPLAY } from "../tokens";
import { day, fmt, money } from "./CreditsTab";

const box = { border: `1px solid ${C.border}`, borderRadius: 12, padding: 18, background: C.surface, minWidth: 0 };
const sectionHead = { display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 12, flexWrap: "wrap", marginBottom: 14 };
const title = { margin: 0, fontFamily: FONT_DISPLAY, fontWeight: 600, fontSize: 15, color: C.textInk };
const sub = { margin: "2px 0 0", fontSize: 13, color: C.slate };

const GROUPS = {
  leadgen: [
    ["Find", ["lead_lookup", "google_deep_search", "google_view", "check_registry", "lead_social"]],
    ["Contact details", ["lead_email", "check_email", "lead_phone_check", "lead_tps_check"]],
    ["Send", ["email_send", "lead_email_write"]],
  ],
};

const num = (x) => String(+Number(x || 0).toFixed(2));

// Per-credit price in cents for every monthly plan on sale, sorted from lowest price to highest.
export function planRates(plans) {
  return (plans || [])
    .filter((p) => p.credits > 0 && p.priceUsdCents > 0)
    .map((p) => ({ cents: p.priceUsdCents / p.credits, plan: p }))
    .sort((a, b) => a.plan.priceUsdCents - b.plan.priceUsdCents);
}

// Cheapest price of one credit across the plans on sale, in cents: lets the cost screens show pounds as well as credits.
export function cheapestCredit(plans) {
  const per = (plans || []).filter((p) => p.credits > 0).map((p) => ({ cents: p.priceUsdCents / p.credits, plan: p }));
  return per.sort((a, b) => a.cents - b.cents)[0] || null;
}

function Seg({ value, options, onChange, label }) {
  return (
    <div role="group" aria-label={label} style={{ display: "flex", background: C.paperSoft, borderRadius: 10, padding: 3, flexWrap: "wrap" }}>
      {options.map(([id, text]) => (
        <button key={id} type="button" aria-pressed={value === id} onClick={() => onChange(id)}
          style={{ border: "none", padding: "5px 12px", borderRadius: 8, fontFamily: FONT_BODY, fontSize: 13, fontWeight: value === id ? 600 : 500, cursor: "pointer",
            background: value === id ? C.surface : "transparent", color: value === id ? C.textInk : C.slate, boxShadow: value === id ? "0 1px 2px rgba(0,0,0,.1)" : "none" }}>
          {text}
        </button>
      ))}
    </div>
  );
}

// The credits left, how long they last and what they buy.
export function BalanceCard({ w, buys, onTopUp }) {
  const size = w.batches.reduce((a, b) => a + b.amount, 0) || 1;
  const pct = Math.max(0, Math.min(100, Math.round((Math.max(w.balance, 0) / size) * 100)));
  const expiring = w.batches.filter((b) => b.expiresAt).reduce((a, b) => a + b.remaining, 0);
  const never = Math.max(0, w.balance - expiring);
  const tone = w.empty ? C.red : w.low ? C.amber : C.cobalt;
  const facts = [`Of ${fmt(size)} added.`, buys && w.balance > 0 ? `Enough for about ${buys}.` : "", w.nextExpiry ? `${fmt(w.nextExpiry.amount)} expire on ${day(w.nextExpiry.at)}.` : "", never > 0 ? `${fmt(never)} never expire.` : ""];
  return (
    <section style={{ ...box, display: "grid", gap: 12, alignContent: "start" }} aria-label={`${w.label} credits`}>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <h2 style={{ margin: "0 auto 0 0", fontFamily: FONT_DISPLAY, fontSize: 24, fontWeight: 600, color: w.empty ? C.red : C.textInk }}>{fmt(w.balance)} credits left</h2>
        {onTopUp ? <button type="button" className="ui-btn ui-btn--secondary" onClick={onTopUp}>Top up</button> : null}
      </div>
      <div role="img" aria-label={`${fmt(w.balance)} of ${fmt(size)} credits left`} style={{ height: 8, borderRadius: 99, background: C.paperSoft, overflow: "hidden" }}>
        <div style={{ width: `${pct}%`, height: "100%", background: tone, borderRadius: 99 }} />
      </div>
      <p style={{ ...sub, margin: 0, lineHeight: 1.5 }}>
        {w.empty ? <strong style={{ color: C.red, fontWeight: 600 }}>Paused: out of credits. </strong> : w.low ? <strong style={{ color: C.amber, fontWeight: 600 }}>Running low. </strong> : null}
        {facts.filter(Boolean).join(" ")}
      </p>
    </section>
  );
}

const perUnit = (r) => (/^\d+\s/.test(r.unit || "") ? `per ${r.unit}` : `per ${r.unit || "use"}`);
const costLine = { display: "flex", justifyContent: "space-between", gap: 12, padding: "7px 0", borderBottom: `1px solid ${C.borderLight}`, fontSize: 13.5, color: C.textInk };
const groupTitle = { fontFamily: FONT_BODY, fontSize: 13, color: C.slate, margin: "0 0 4px", fontWeight: 600 };

// What one action costs, grouped, in credits or in money at the rate of the plan you pick. The estimate sits beside the prices (children).
export function CostGrid({ rates, wallet, plans = [], children }) {
  const [mode, setMode] = useState("credits");
  const list = Object.entries(rates).filter(([, r]) => r.credits > 0);
  if (!list.length) return null;
  const known = GROUPS[wallet] || [];
  const placed = new Set(known.flatMap(([, keys]) => keys));
  const groups = known.map(([name, keys]) => [name, list.filter(([k]) => keys.includes(k))]).filter(([, l]) => l.length);
  const rest = list.filter(([k]) => !placed.has(k));
  if (rest.length) groups.push([known.length ? "Other" : "Prices", rest]);
  const priced = planRates(plans);
  const rate = priced.find((x) => x.plan.id === mode);
  const show = (c) => (rate ? money(c * rate.cents, rate.plan.currency) : num(c));
  return (
    <section style={box}>
      <div style={sectionHead}>
        <h2 style={title}>What each thing costs{rate ? "" : ", in credits"}</h2>
        {priced.length ? <Seg label="Show prices in" value={rate ? mode : "credits"} onChange={setMode} options={[["credits", "Credits"], ...priced.map((x) => [x.plan.id, `Money on ${x.plan.name}`])]} /> : null}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(250px, 100%), 1fr))", gap: "20px 32px", alignItems: "start" }}>
        {groups.map(([name, items]) => (
          <section key={name} aria-label={name}>
            <h3 style={groupTitle}>{name}</h3>
            {items.map(([k, r]) => (
              <div key={k} style={costLine}>
                <span>{r.label}{r.charged === false ? <span style={{ color: C.slate }}> (not charged yet)</span> : null}</span>
                <span style={{ color: C.slate, textAlign: "right" }}><b style={{ fontWeight: 600, color: C.textInk }}>{show(r.credits)}</b> {perUnit(r)}</span>
              </div>
            ))}
          </section>
        ))}
        {children}
      </div>
    </section>
  );
}

// The credits a job needs: pick a thing and how many; add more things to price them together.
export const jobCredits = (lines, rates) => lines.reduce((sum, l) => sum + (rates[l.key]?.credits || 0) * Math.max(0, Number(l.n) || 0), 0);
export function Estimator({ rates, balance }) {
  const list = Object.entries(rates).filter(([, r]) => r.credits > 0 && r.charged !== false);
  const [lines, setLines] = useState([{ key: "", n: "" }]);
  if (!list.length) return null;
  const rows = lines.map((l) => ({ ...l, key: l.key || list[0][0] }));
  const change = (i, patch) => setLines(rows.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  const total = jobCredits(rows, rates);
  const short = total - balance;
  const spare = list.find(([k]) => !rows.some((l) => l.key === k));
  return (
    <section aria-label="Estimate a job">
      <h3 style={groupTitle}>Estimate a job</h3>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8, marginTop: 8 }}>
        {rows.map((l, i) => (
          <div key={i} style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <select className="ui-input" aria-label="What" value={l.key} onChange={(e) => change(i, { key: e.target.value })} style={{ flex: 1, minWidth: 0 }}>
              {list.map(([k, r]) => <option key={k} value={k}>{r.label}, {perUnit(r)}</option>)}
            </select>
            <input className="ui-input" type="number" min="0" aria-label="How many" placeholder="How many" value={l.n} onChange={(e) => change(i, { n: e.target.value })} style={{ width: 96, flex: "none" }} />
            {rows.length > 1 ? <button type="button" className="ui-icon-btn" aria-label={`Remove ${rates[l.key]?.label || "this line"}`} onClick={() => setLines(rows.filter((_, j) => j !== i))}><X size={14} /></button> : null}
          </div>
        ))}
        {spare ? <div><button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setLines([...rows, { key: spare[0], n: "" }])}><Plus size={13} aria-hidden="true" /> Add another</button></div> : null}
        <div role="status" style={{ fontSize: 13.5, color: C.slate }}>
          <b style={{ fontWeight: 600, fontSize: 15, color: C.textInk }}>{num(total)} credits.</b>{" "}
          {total > 0 ? <span style={{ color: short <= 0 ? C.green : C.red }}>{short <= 0 ? `Enough. You would have ${num(-short)} left.` : `Short by ${num(short)}. A plan or top-up covers it.`}</span> : "Type how many to see what it needs."}
        </div>
      </div>
    </section>
  );
}

const kindOf = (h) => (h.amount > 0 ? "a" : /expir/i.test(h.kind || "") ? "e" : "u");
const PAGE_SIZES = [10, 25, 50];
const FILTERS = [["all", "All"], ["u", "Used"], ["a", "Added"], ["e", "Expired"]];

// Every credit in and out, newest first.
export function Ledger({ history }) {
  const [f, setF] = useState("all");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PAGE_SIZES[0]);
  const all = history.filter((h) => f === "all" || kindOf(h) === f);
  const at = Math.min(page, Math.max(1, Math.ceil(all.length / size)));
  const rows = all.slice((at - 1) * size, at * size);
  return (
    <section style={box}>
      <div style={sectionHead}>
        <h2 style={title}>Latest activity</h2>
        <Seg label="Filter activity" value={f} onChange={(x) => { setF(x); setPage(1); }} options={FILTERS} />
      </div>
      {rows.length === 0 ? <div style={{ fontSize: 13, color: C.slate }}>Nothing yet.</div> : (
        <div style={{ overflowX: "auto", margin: "0 -18px" }}>
          <table className="ui-table" style={{ width: "100%" }}>
            <thead><tr><th scope="col">What</th><th scope="col">When</th><th scope="col" style={{ textAlign: "right" }}>Credits</th></tr></thead>
            <tbody>
              {rows.map((h) => (
                <tr key={h.id}>
                  <td style={{ whiteSpace: "normal" }}>{h.note || (kindOf(h) === "e" ? "Credits expired" : h.kind)}{h.by ? <span style={{ color: C.slate }}> · {h.by}</span> : null}</td>
                  <td style={{ color: C.slate }}>{h.at ? new Date(h.at + "Z").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) : ""}</td>
                  <td style={{ textAlign: "right", fontWeight: 600, color: kindOf(h) === "a" ? C.green : kindOf(h) === "e" ? C.slate : C.textInk }}>{h.amount > 0 ? "+" : ""}{fmt(h.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {all.length > PAGE_SIZES[0] ? (
        <div style={{ margin: "0 -18px -18px" }}>
          <Pager page={at} size={size} total={all.length} shown={rows.length} onPage={setPage} sizes={PAGE_SIZES} onSize={(n) => { setSize(n); setPage(1); }} unit="Entries" />
        </div>
      ) : null}
    </section>
  );
}

export { box as sectionBox, title as sectionTitle, sub as sectionSub };
