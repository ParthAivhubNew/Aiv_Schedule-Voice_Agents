import React, { useState } from "react";
import { Pager } from "../components/Pager";
import { C, FONT_BODY, FONT_DISPLAY, FONT_MONO } from "../tokens";
import { day, fmt, money, WALLET_COLOUR } from "./CreditsTab";

const box = { border: `1px solid ${C.border}`, borderRadius: 16, padding: 20, background: "#fff" };
const sectionHead = { display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 12, flexWrap: "wrap", marginBottom: 14 };
const title = { margin: 0, fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 18, color: C.textInk, letterSpacing: "-.01em" };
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
            background: value === id ? "#fff" : "transparent", color: value === id ? C.textInk : C.slate, boxShadow: value === id ? "0 1px 2px rgba(0,0,0,.1)" : "none" }}>
          {text}
        </button>
      ))}
    </div>
  );
}

// The credits left, how long they last and what they buy.
export function BalanceCard({ w, wallet, children, buys, onTopUp }) {
  const size = w.batches.reduce((a, b) => a + b.amount, 0) || 1;
  const pct = Math.max(0, Math.min(100, Math.round((Math.max(w.balance, 0) / size) * 100)));
  const expiring = w.batches.filter((b) => b.expiresAt).reduce((a, b) => a + b.remaining, 0);
  const never = Math.max(0, w.balance - expiring);
  const base = w.empty ? C.red : WALLET_COLOUR[wallet] || C.cobalt;
  const chip = { background: "rgba(255,255,255,.18)", borderRadius: 99, padding: "4px 12px", fontSize: 13, fontWeight: 500 };
  return (
    <div style={{ borderRadius: 16, padding: 20, color: "#fff", display: "grid", gap: 14, alignContent: "start", background: `linear-gradient(135deg, ${base}, ${C.ink})` }}>
      <div>
        <div style={{ fontSize: 13, opacity: 0.85 }}>{w.label} credits</div>
        <div style={{ fontFamily: FONT_DISPLAY, fontSize: 56, fontWeight: 700, letterSpacing: "-.03em", lineHeight: 1 }}>{fmt(w.balance)}</div>
      </div>
      <div>
        <div role="img" aria-label={`${fmt(w.balance)} of ${fmt(size)} credits left`} style={{ height: 10, borderRadius: 99, background: "rgba(255,255,255,.25)", overflow: "hidden" }}>
          <div style={{ width: `${pct}%`, height: "100%", background: "#fff", borderRadius: 99 }} />
        </div>
        <div style={{ fontSize: 12.5, opacity: 0.85, marginTop: 6 }}>
          {w.empty ? "Paused: out of credits" : w.low ? `Running low: ${fmt(w.balance)} left of ${fmt(size)} added` : `${fmt(w.balance)} left of ${fmt(size)} added`}
        </div>
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        {buys && <span style={chip}>≈ {buys}</span>}
        {w.nextExpiry && <span style={chip}>{fmt(w.nextExpiry.amount)} expire {day(w.nextExpiry.at)}</span>}
        {never > 0 && <span style={chip}>{fmt(never)} never expire</span>}
      </div>
      {onTopUp && (
        <div>
          <button type="button" onClick={onTopUp} style={{ border: "none", background: "#fff", color: base, borderRadius: 10, padding: "8px 14px", fontFamily: FONT_BODY, fontWeight: 600, fontSize: 13, cursor: "pointer" }}>
            Top up credits
          </button>
        </div>
      )}
      {children}
    </div>
  );
}

// What one action costs, grouped, in credits or in money at any plan's rate.
export function CostGrid({ rates, wallet, plans = [], currentPlanId = "", cheapest, currency }) {
  const [mode, setMode] = useState("credits");
  const list = Object.entries(rates).filter(([, r]) => r.credits > 0);
  if (!list.length) return null;
  const known = GROUPS[wallet] || [];
  const placed = new Set(known.flatMap(([, keys]) => keys));
  const groups = known.map(([name, keys]) => [name, list.filter(([k]) => keys.includes(k))]).filter(([, l]) => l.length);
  const rest = list.filter(([k]) => !placed.has(k));
  if (rest.length) groups.push([known.length ? "Other" : "Prices", rest]);
  const top = Math.max(...list.map(([, r]) => r.credits));
  const rateList = planRates(plans);
  const fallbackRates = !rateList.length && cheapest ? [cheapest] : rateList;
  const activeRate = fallbackRates.find((r) => r.plan.id === mode) || null;
  const show = (c) => (activeRate ? money(c * activeRate.cents, activeRate.plan.currency || currency) : num(c));
  const segOptions = [
    ["credits", "Credits"],
    ...fallbackRates.map((r) => [r.plan.id, `Money · ${r.plan.name}${r.plan.id === currentPlanId ? " (yours)" : ""}`]),
  ];
  return (
    <section style={box}>
      <div style={sectionHead}>
        <div><h2 style={title}>What each thing costs</h2><p style={sub}>Price of one action.</p></div>
        {fallbackRates.length > 0 && <Seg label="Show prices in" value={activeRate ? activeRate.plan.id : "credits"} onChange={setMode} options={segOptions} />}
      </div>
      {groups.map(([name, items]) => (
        <div key={name} style={{ marginBottom: 18 }}>
          <h3 style={{ fontSize: 12, letterSpacing: ".08em", color: C.slate, margin: "0 0 8px", fontWeight: 600, textTransform: "uppercase" }}>{name}</h3>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(210px, 1fr))", gap: 10 }}>
            {items.map(([k, r]) => {
              const per = /^\d+\s/.test(r.unit || "") ? `per ${r.unit}` : `per ${r.unit || "use"}`;
              return (
                <div key={k} style={{ border: `1px solid ${C.border}`, borderRadius: 12, padding: "12px 14px", display: "grid", gap: 2 }}>
                  <span style={{ fontWeight: 600, fontSize: 13.5, color: C.textInk }}>{r.label}</span>
                  <span style={{ fontFamily: FONT_DISPLAY, fontSize: 22, fontWeight: 700, color: WALLET_COLOUR[wallet] || C.cobalt }}>
                    {show(r.credits)}{!activeRate && <small style={{ fontSize: 12, fontWeight: 500, color: C.slate }}> credit{r.credits === 1 ? "" : "s"}</small>}
                    <small style={{ fontSize: 12, fontWeight: 500, color: C.slate }}> {per}</small>
                  </span>
                  {r.charged === false && <span style={{ fontSize: 12, color: C.slate }}>Not charged yet</span>}
                  <i style={{ display: "block", height: 4, borderRadius: 9, background: WALLET_COLOUR[wallet] || C.cobalt, opacity: 0.7, marginTop: 6, width: `${Math.max(6, (r.credits / top) * 100)}%` }} />
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </section>
  );
}

// Type how many, see the credits a job needs before starting it.
export function Estimator({ rates, balance, wallet }) {
  const list = Object.entries(rates).filter(([, r]) => r.credits > 0 && r.charged !== false);
  const [qty, setQty] = useState({});
  if (!list.length) return null;
  const q = (k) => Math.max(0, Number(qty[k]) || 0);
  const total = list.reduce((a, [k, r]) => a + r.credits * q(k), 0);
  const short = total - balance;
  const colour = WALLET_COLOUR[wallet] || C.cobalt;
  const input = { border: `1px solid ${C.border}`, background: "#fff", borderRadius: 8, padding: "6px 8px", minHeight: 34, width: "100%", textAlign: "right", fontFamily: FONT_BODY, fontSize: 13, boxSizing: "border-box" };
  return (
    <section style={box}>
      <h2 style={title}>Estimate a job</h2>
      <p style={sub}>Type how many. See the credits it needs before you start.</p>
      <div style={{ marginTop: 10 }}>
        {list.map(([k, r], i) => (
          <div key={k} style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) 92px 64px", gap: 10, alignItems: "center", padding: "8px 0", borderTop: i ? `1px solid ${C.border}` : "none" }}>
            <label htmlFor={`est-${k}`} style={{ fontSize: 13.5, color: C.textInk }}>
              {r.label}<br /><small style={{ color: C.slate }}>{num(r.credits)} per {r.unit || "use"}</small>
            </label>
            <input id={`est-${k}`} type="number" min="0" value={qty[k] ?? ""} placeholder="0" onChange={(e) => setQty({ ...qty, [k]: e.target.value })} style={input} />
            <span style={{ textAlign: "right", fontWeight: 600, fontFamily: FONT_MONO, fontSize: 13 }}>{num(r.credits * q(k))}</span>
          </div>
        ))}
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", borderTop: `2px solid ${C.textInk}`, marginTop: 6, paddingTop: 12 }}>
        <span>Total</span>
        <b style={{ fontFamily: FONT_DISPLAY, fontSize: 30, color: colour }}>{num(total)} <small style={{ fontSize: 13, color: C.slate, fontWeight: 500 }}>credits</small></b>
      </div>
      {total > 0 && (
        <div role="status" style={{ padding: "10px 12px", borderRadius: 10, marginTop: 10, fontWeight: 500, fontSize: 13,
          background: short <= 0 ? C.tealSoft : C.redSoft, color: short <= 0 ? C.teal : C.red }}>
          {short <= 0 ? `Enough. You would have ${num(-short)} credits left.` : `Short by ${num(short)} credits. A plan or top-up covers it.`}
        </div>
      )}
    </section>
  );
}

const kindOf = (h) => (h.amount > 0 ? "a" : /expir/i.test(h.kind || "") ? "e" : "u");
const PAGE_SIZES = [10, 25, 50];
const FILTERS = [["all", "All"], ["u", "Used"], ["a", "Added"], ["e", "Expired"]];

// Every credit in and out, newest first, by day.
export function Ledger({ history }) {
  const [f, setF] = useState("all");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PAGE_SIZES[0]);
  const all = history.filter((h) => f === "all" || kindOf(h) === f);
  const at = Math.min(page, Math.max(1, Math.ceil(all.length / size)));
  const rows = all.slice((at - 1) * size, at * size);
  const days = [];
  rows.forEach((h) => {
    const d = h.at ? new Date(h.at + "Z").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) : "";
    const last = days[days.length - 1];
    if (last && last.d === d) last.items.push(h); else days.push({ d, items: [h] });
  });
  const icon = { u: "−", a: "+", e: "⏱" };
  return (
    <section style={box}>
      <div style={sectionHead}>
        <div><h2 style={title}>Latest activity</h2><p style={sub}>Every credit in and out, newest first.</p></div>
        <Seg label="Filter activity" value={f} onChange={(x) => { setF(x); setPage(1); }} options={FILTERS} />
      </div>
      {days.length === 0 && <div style={{ fontSize: 13, color: C.slate }}>Nothing yet.</div>}
      {days.map(({ d, items }) => {
        const sum = items.reduce((a, h) => a + h.amount, 0);
        return (
          <div key={d}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, fontWeight: 600, color: C.slate, padding: "14px 0 6px" }}>
              <span>{d}</span><span>{sum > 0 ? "+" : ""}{fmt(sum)}</span>
            </div>
            {items.map((h) => {
              const k = kindOf(h);
              return (
                <div key={h.id} style={{ display: "grid", gridTemplateColumns: "auto 1fr auto", gap: 12, alignItems: "center", padding: "10px 0", borderTop: `1px solid ${C.border}` }}>
                  <span aria-hidden="true" style={{ width: 30, height: 30, borderRadius: 9, display: "grid", placeItems: "center", fontSize: 13, background: C.paperSoft }}>{icon[k]}</span>
                  <span style={{ fontSize: 13, color: C.textInk }}>{h.note || h.kind}{h.by ? ` · ${h.by}` : ""}</span>
                  <span style={{ fontWeight: 700, fontFamily: FONT_MONO, fontSize: 13, color: k === "u" ? "#C2410C" : k === "a" ? C.teal : C.slate }}>{h.amount > 0 ? "+" : ""}{fmt(h.amount)}</span>
                </div>
              );
            })}
          </div>
        );
      })}
      {all.length > PAGE_SIZES[0] ? (
        <div style={{ margin: "12px -20px -20px" }}>
          <Pager page={at} size={size} total={all.length} shown={rows.length} onPage={setPage} sizes={PAGE_SIZES} onSize={(n) => { setSize(n); setPage(1); }} unit="Entries" />
        </div>
      ) : null}
    </section>
  );
}

export { box as sectionBox, title as sectionTitle, sub as sectionSub };
