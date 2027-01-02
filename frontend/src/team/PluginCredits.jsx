import React, { useEffect, useState } from "react";
import { Coins } from "lucide-react";
import { api } from "../api/apiClient";

// In a plugin's sidebar (admins only): that plugin's credits at a glance; opens its
// Subscription page. `refreshKey` changes when the balance may have (e.g. the page shown).
// The full card shows the label, the balance and a Top up button. In the icon rail (global.css) only the coin shows,
// in the same state colour, so low or empty credits are still noticed.
const CREDITS_CHANGED = "leads-credits-changed"; // announced by plugins/leadgen/CreditsChip.jsx (announceCreditsChanged)

export function PluginCredits({ wallet, operator, onOpen, refreshKey }) {
  const [w, setW] = useState(null);
  const isAdmin = Boolean(operator?.is_admin);

  useEffect(() => {
    if (!isAdmin) return undefined;
    const load = () => api.getBillingOverview().then((ov) => setW(ov.wallets.find((x) => x.key === wallet) || null)).catch(() => {});
    load();
    // Something just spent credits (a search, a lookup, a Google list): the balance follows at once, not on the next page change.
    window.addEventListener(CREDITS_CHANGED, load);
    return () => window.removeEventListener(CREDITS_CHANGED, load);
  }, [isAdmin, wallet, refreshKey]);

  if (!w) return null;
  const state = w.empty ? "empty" : w.low ? "low" : undefined;
  const balance = Number(w.balance || 0);
  const label = w.empty ? "Out of credits" : w.low ? "Credits running low" : "Credits";
  return (
    <button type="button" onClick={onOpen} className="ui-credits" data-state={state} title={`${label}: open your plan to ${w.low && !w.empty ? "upgrade" : "top up"}`}>
      <span className="ui-credits-full" title={label}>
        <span className="ui-credits-num">{balance.toLocaleString()}</span>
        <span className="ui-credits-label">{w.empty ? "credits left" : w.low ? "credits, running low" : "credits"}</span>
      </span>
      <span className="ui-credits-action ui-credits-full">{w.low && !w.empty ? "Upgrade plan" : "Top up"}</span>
      <span className="ui-credits-mini"><Coins size={18} strokeWidth={1.75} aria-hidden="true" /><span className="sr-only">{balance.toLocaleString()} credits</span></span>
    </button>
  );
}
