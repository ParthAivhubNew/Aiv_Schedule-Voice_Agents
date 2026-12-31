import React, { useCallback, useEffect, useState } from "react";
import { usageCount } from "./usageUnits";
import { Loader } from "../app/Loader";
import { AlertTriangle, CalendarDays, Coins, CreditCard, Download, ExternalLink, Mail, PhoneCall, Search } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY, FONT_MONO } from "../tokens";
import { api } from "../api/apiClient";
import { goExternal, inFrame } from "../utils/goExternal";
import { APPS } from "../hub/apps";
import { PeopleUsage } from "./PeopleUsage";
import { planName } from "../hub/planName";

const input = { padding: "8px 12px", borderRadius: 8, border: `1px solid ${C.border}`, fontSize: 13, fontFamily: FONT_BODY, background: "#fff", boxSizing: "border-box" };
export const btn = (primary, disabled) => ({
  display: "inline-flex", alignItems: "center", gap: 6, padding: "8px 13px", borderRadius: 9, cursor: disabled ? "not-allowed" : "pointer",
  border: primary ? "none" : `1px solid ${C.border}`, background: primary ? C.ink : "#fff", color: primary ? "#fff" : C.textInk,
  fontFamily: FONT_BODY, fontSize: 12.5, fontWeight: 600, opacity: disabled ? 0.55 : 1,
});
export const heading = { fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 14.5, color: C.textInk, margin: "20px 0 10px" };
export const fmt = (n) => Number(n || 0).toLocaleString();
export const money = (cents, currency) => new Intl.NumberFormat(undefined, { style: "currency", currency: (currency || "usd").toUpperCase() }).format(Number(cents || 0) / 100);
export const day = (iso) => (iso ? new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleDateString([], { day: "numeric", month: "short" }) : "");

export const loadPeople = (days, userId) => api.getCreditPeople(days, userId);
export const loadHistory = (userId, page, size) => api.getCreditHistory(userId, page, size);
export const saveCap = (userId, cap, kind) => api.setCreditCap(userId, cap, kind);

const WALLET_ICON = { voice: PhoneCall, leadgen: Search, email: Mail, scheduler: CalendarDays };
export const WALLET_COLOUR = { voice: C.cobalt, leadgen: "#8B5CF6", email: "#F59E0B", scheduler: C.teal };

export function WalletCard({ w }) {
  const Icon = WALLET_ICON[w.key] || Coins;
  const size = w.batches.reduce((a, b) => a + b.amount, 0) || 1;
  const pct = Math.max(0, Math.min(100, Math.round((Math.max(w.balance, 0) / size) * 100)));
  const colour = w.empty ? C.red : w.low ? "#D97706" : WALLET_COLOUR[w.key];
  // When credits end, in plain words, the same on every app: what expires and when, and what never does.
  const expiring = w.batches.filter((b) => b.expiresAt).reduce((a, b) => a + b.remaining, 0);
  const never = Math.max(0, w.balance - expiring);
  const soon = w.nextExpiry && (new Date(w.nextExpiry.at + (w.nextExpiry.at.endsWith("Z") ? "" : "Z")) - Date.now()) / 86400000 <= 7;
  const expiryText = w.nextExpiry
    ? `${fmt(w.nextExpiry.amount)} expire ${day(w.nextExpiry.at)}${never > 0 ? ` · ${fmt(never)} never expire` : ""}`
    : "No expiry date is set on these credits";
  return (
    <div style={{ border: `1px solid ${w.empty ? "#F0C4B8" : C.border}`, borderRadius: 14, padding: "14px 16px", background: "#fff" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, color: C.slate, fontWeight: 600 }}>
        <Icon size={15} color={WALLET_COLOUR[w.key]} /> {w.label}
      </div>
      <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 26, color: colour, margin: "4px 0 6px" }}>{fmt(w.balance)}</div>
      <div style={{ height: 5, borderRadius: 3, background: C.paperSoft, overflow: "hidden" }}>
        <div style={{ width: `${pct}%`, height: "100%", background: colour, transition: "width .4s" }} />
      </div>
      <div style={{ fontSize: 11.5, color: w.empty ? C.red : C.slate, marginTop: 6, minHeight: 16 }}>
        {w.empty ? "Paused: out of credits" : w.low ? "Running low (20% or less)" : null}
      </div>
      <div title="Plan credits expire when the plan renews. Top-up credits never expire."
        style={{ fontSize: 11.5, marginTop: 2, color: soon ? "#B45309" : C.slate, fontWeight: soon ? 700 : 400 }}>
        {expiryText}
      </div>
      {w.ledger ? (
        <div title="Everything on this wallet since it began. Added, minus used, minus expired, plus adjustments, is what is left."
          style={{ fontSize: 11.5, marginTop: 6, color: w.ledger.ok ? C.slate : C.red }}>
          All time: {fmt(w.ledger.added)} added · {fmt(w.ledger.used)} used{w.ledger.expired ? ` · ${fmt(w.ledger.expired)} expired` : ""}{w.ledger.adjusted ? ` · ${fmt(w.ledger.adjusted)} adjusted` : ""} · {fmt(w.ledger.ledger_net)} left
          {w.ledger.ok ? "" : ` · ${fmt(w.ledger.difference)} unexplained`}
        </div>
      ) : null}
    </div>
  );
}

// The organisation's wallets per app, each app's plan (bought on that app's Subscription page), and history.
// Outreach staff manage plans, credits and the rate card in the admin portal (/admin).
export function CreditsTab() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      setData(await api.getBillingOverview());
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (error && !data) return <div style={{ color: C.red, fontSize: 12.5 }}>{error}</div>;
  if (!data) return <Loader compact label="Loading" />;

  // Plugins already on a plan change it on their Subscription page; the others can still be bought.
  const subscribed = ["active", "past_due", "trialing"].includes(data.subscription.status) ? data.subscription.plans : {};

  const portal = async () => {
    setBusy("portal");
    try {
      const { url } = await api.openBillingPortal();
      goExternal(url);
    } catch (err) {
      setError(err.message);
      setBusy("");
    }
  };

  return (
    <div style={{ fontFamily: FONT_BODY }}>
      {data.testMode && <div style={{ fontSize: 12, fontWeight: 700, color: "#7A5200", background: "#FFF3D6", padding: "6px 10px", borderRadius: 8, marginBottom: 10 }}>Payments are in test mode: no real money moves.</div>}
      {data.subscription.status === "past_due" && (
        <div style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, color: C.red, background: C.redSoft, padding: "8px 12px", borderRadius: 10, marginBottom: 10 }}>
          <AlertTriangle size={15} /> Your last payment failed. Update your card in Manage billing.
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 10 }}>
        {data.wallets.map((w) => <WalletCard key={w.key} w={w} />)}
      </div>
      <div style={{ fontSize: 12, color: C.slate, marginTop: 8 }}>
        {data.enforce ? "Each app pauses when its own credits reach zero; the others keep working." : "Tracking only: nothing is paused when credits run out."}
        {data.subscription.renewsAt && ` Plan renews ${day(data.subscription.renewsAt)}.`}
      </div>

      <div style={{ ...heading, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <span>Plans</span>
        {data.subscription.hasCustomer && (
          <button type="button" style={btn(false, busy === "portal")} onClick={portal} disabled={busy === "portal"}>
            <CreditCard size={13} /> Manage billing <ExternalLink size={11} />
          </button>
        )}
      </div>
      {!data.stripeReady ? (
        <div style={{ fontSize: 13, color: C.slate, background: C.paperSoft, padding: "10px 12px", borderRadius: 10 }}>Online payments are coming soon. Until then the Outreach team adds credits for you.</div>
      ) : (
        <>
          <div style={{ fontSize: 12.5, color: C.slate, marginBottom: 8 }}>Each app has its own plan and is paid for on its own, from that app's Subscription page.</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 10 }}>
            {APPS.filter((app) => app.plans).map((app) => {
              const plan = data.plans.find((p) => p.id === subscribed[app.wallet]);
              return (
                <div key={app.id} style={{ border: `1px solid ${C.border}`, borderRadius: 14, padding: 14, display: "flex", flexDirection: "column", gap: 8 }}>
                  <div style={{ fontWeight: 700, fontSize: 13.5, display: "flex", alignItems: "center", gap: 6 }}>
                    {React.createElement(WALLET_ICON[app.wallet] || Coins, { size: 15, color: WALLET_COLOUR[app.wallet] })} {app.name}
                  </div>
                  <div style={{ fontSize: 12.5, color: plan ? C.teal : C.slate }}>
                    {plan ? `${planName(plan.name)} · ${money(plan.priceUsdCents, plan.currency)} a month${data.taxAdded ? " + VAT" : ""}` : "No plan yet"}
                  </div>
                  <button type="button" style={{ ...btn(!plan), alignSelf: "flex-start" }} onClick={() => (inFrame() ? window.dispatchEvent(new CustomEvent("outreach-account-plans", { detail: app.wallet })) : window.location.assign(app.plans.replace(/^#/, "")))}>
                    <CreditCard size={13} /> {plan ? "Manage plan" : "See plans"}
                  </button>
                </div>
              );
            })}
          </div>
        </>
      )}
      {error && <div role="alert" style={{ color: C.red, fontSize: 12.5, marginTop: 8 }}>{error}</div>}

      <MonthlyUsage wallets={data.wallets} />

      <PeopleUsage load={loadPeople} saveCap={saveCap} loadHistory={loadHistory} />

      {data.nightly && Object.keys(data.nightly.latest || {}).length ? (
        <div style={{ fontSize: 12.5, color: data.nightly.days_failed ? C.red : C.slate, margin: "6px 0 2px" }}>
          {data.nightly.days_failed
            ? `Nightly check: ${data.nightly.days_failed} of the last ${data.nightly.days_checked} days did not add up. Support has been told.`
            : `Nightly check: every one of the last ${data.nightly.days_checked} days adds up (opening + added − used = closing).`}
        </div>
      ) : null}

      <div style={heading}>Latest changes</div>
      {data.history.length === 0 ? (
        <div style={{ fontSize: 13, color: C.slate }}>Nothing yet.</div>
      ) : (
        <div style={{ border: `1px solid ${C.border}`, borderRadius: 10, overflow: "hidden", maxHeight: 260, overflowY: "auto" }}>
          {data.history.map((h) => (
            <div key={h.id} style={{ display: "grid", gridTemplateColumns: "120px 90px 1fr 80px", gap: 10, padding: "7px 12px", borderTop: `1px solid ${C.border}`, fontSize: 12.5 }}>
              <span style={{ color: C.slate }}>{h.at ? new Date(h.at + "Z").toLocaleDateString() : ""}</span>
              <span style={{ color: WALLET_COLOUR[h.wallet] || C.slate, fontWeight: 600 }}>{h.wallet}</span>
              <span style={{ color: C.textInk }}>{h.note || h.kind}{h.by ? ` · ${h.by}` : ""}{h.kind === "usage" && h.unit_price != null ? ` · ${fmt(h.quantity)} × ${fmt(h.unit_price)}` : ""}</span>
              <span style={{ fontFamily: FONT_MONO, textAlign: "right", color: h.amount < 0 ? C.red : C.teal }}>{h.amount > 0 ? "+" : ""}{fmt(h.amount)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const csvCell = (v) => {
  const t = String(v ?? "");
  const safe = /^[=+\-@]/.test(t) ? `'${t}` : t; // never a spreadsheet formula
  return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
};

// `only`: one app's credits (its Subscription page), without the app picker.
export function MonthlyUsage({ wallets, only = "" }) {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [picked, setWallet] = useState("");
  const wallet = only || picked;
  const [usage, setUsage] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setError("");
    api.getCreditUsage(month, wallet).then((u) => live && setUsage(u), (err) => live && setError(err.message));
    return () => { live = false; };
  }, [month, wallet]);

  const names = Object.fromEntries(wallets.map((w) => [w.key, w.label]));
  const download = () => {
    const rows = [["When (UTC)", "App", "Kind", "Item", "Quantity", "Unit price", "Price version", "Credits", "Reference", "Note", "By"],
      ...usage.entries.map((e) => [e.at, names[e.wallet] || e.wallet, e.kind, e.item, e.quantity, e.unit_price ?? "", e.price_version ?? "", e.amount, e.ref, e.note, e.by])];
    const blob = new Blob([rows.map((r) => r.map(csvCell).join(",")).join("\n")], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `outreach-credits-${month}${wallet ? `-${wallet}` : ""}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const peak = Math.max(1, ...(usage?.days || []).map((d) => d.credits));
  const cell = { padding: "7px 12px", borderTop: `1px solid ${C.border}`, fontSize: 12.5 };
  return (
    <>
      <div style={{ ...heading, ...(only ? { margin: "12px 0" } : {}), display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <span>{only ? "" : "Usage by month"}</span>
        <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input type="month" aria-label="Month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} style={input} />
          {!only && (
            <select aria-label="App" value={wallet} onChange={(e) => setWallet(e.target.value)} style={input}>
              <option value="">All apps</option>
              {wallets.map((w) => <option key={w.key} value={w.key}>{w.label}</option>)}
            </select>
          )}
          <button type="button" style={btn(false, !usage?.entries.length)} disabled={!usage?.entries.length} onClick={download}><Download size={13} /> Spreadsheet</button>
        </span>
      </div>
      {error && <div role="alert" style={{ color: C.red, fontSize: 12.5 }}>{error}</div>}
      {usage && (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: 10, marginBottom: 10 }}>
            {[["Used", usage.totals.used], ["Added", usage.totals.added], ["Expired", usage.totals.expired]].map(([k, v]) => (
              <div key={k} style={{ border: `1px solid ${C.border}`, borderRadius: 12, padding: "10px 12px" }}>
                <div style={{ fontSize: 12, color: C.slate, fontWeight: 600 }}>{k}</div>
                <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 18 }}>{fmt(v)}</div>
              </div>
            ))}
          </div>
          {usage.days.length > 0 && (
            <div aria-label="Credits used per day" style={{ display: "flex", alignItems: "flex-end", gap: 2, height: 70, padding: "0 2px", marginBottom: 10, borderBottom: `1px solid ${C.border}` }}>
              {usage.days.map((d) => (
                <div key={d.day} title={`${d.day}: ${fmt(d.credits)} credits`} style={{ flex: 1, minWidth: 3, maxWidth: 18, height: `${Math.max(4, (d.credits / peak) * 100)}%`, background: only ? C.cobalt : WALLET_COLOUR[wallet] || C.cobalt, borderRadius: "3px 3px 0 0" }} />
              ))}
            </div>
          )}
          {usage.items.length === 0 ? (
            <div style={{ fontSize: 13, color: C.slate }}>Nothing used this month.</div>
          ) : (
            <div style={{ border: `1px solid ${C.border}`, borderRadius: 10, overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 360 }}>
                <thead><tr>{["What", "App", "How many", "Credits"].map((h) => <th key={h} style={{ ...cell, borderTop: "none", textAlign: "left", fontSize: 11, color: C.slate, textTransform: "uppercase" }}>{h}</th>)}</tr></thead>
                <tbody>
                  {usage.items.map((it) => (
                    <tr key={it.item}>
                      <td style={cell}>{it.label}</td>
                      <td style={{ ...cell, color: WALLET_COLOUR[it.wallet] || C.slate, fontWeight: 600 }}>{names[it.wallet] || it.wallet}</td>
                      <td style={{ ...cell, fontFamily: FONT_MONO }}>{usageCount(it.units, it.unit).text}</td>
                      <td style={{ ...cell, fontFamily: FONT_MONO }}>{fmt(it.credits)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
