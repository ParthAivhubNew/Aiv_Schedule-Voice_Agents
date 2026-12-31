import React, { useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { useHeadSlot } from "../../../hub/headSlot";
import { Ban, Building2, ScrollText, Shield, ShieldCheck, Users } from "lucide-react";
import { C } from "../../../tokens";
import { DataAccess } from "../DataAccess";
import { isAdminOperator } from "../importMatchLogic";
import { UserManagement } from "./UserManagement";
import { RoleManagement } from "./RoleManagement";
import { ExclusionRules } from "./ExclusionRules";
import { SearchLog } from "./SearchLog";
import { ADMIN_CSS, muted, text } from "./adminUi";

export const ADMIN_TABS = [
  { id: "users", label: "User management", icon: Users },
  { id: "roles", label: "Role management", icon: ShieldCheck },
  { id: "access", label: "Data access", icon: Shield },
  { id: "exclusions", label: "Exclusions", icon: Ban },
  { id: "searches", label: "Search log", icon: ScrollText },
];
// A phone has no room for the name in the top bar: there it goes back above the tabs, in full.
const BAR_ROOM = "(min-width: 760px)";
const roomForBar = () => typeof window !== "undefined" && Boolean(window.matchMedia?.(BAR_ROOM).matches);
const useRoomForBar = () => useSyncExternalStore((f) => {
  const m = typeof window !== "undefined" && window.matchMedia ? window.matchMedia(BAR_ROOM) : null;
  m?.addEventListener?.("change", f);
  return () => m?.removeEventListener?.("change", f);
}, roomForBar, () => false);

// In the top bar the name shrinks with the room: on small screens only the name shows, on one line, cut with an ellipsis if it is still too long.
const ORG_CSS = `
.adm-org-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media (max-width:1100px) and (min-width:760px){.adm-org-lead{display:none}.adm-org{padding:6px 10px!important;max-width:100%}.adm-org-name{font-size:13.5px!important}}
`;
export const NOT_ADMIN_LINE = "Administration is for admins only. Ask an administrator for access.";

export function AdministrationBody({ operator, tab, onTab, children }) {
  const slot = useHeadSlot();
  const room = useRoomForBar();
  const headSlot = room ? slot : null;
  if (!isAdminOperator(operator)) {
    return <div role="alert" style={{ ...text, ...muted, padding: "24px 0", color: C.textInk }}>{NOT_ADMIN_LINE}</div>;
  }
  // The organisation line always sits in the top bar beside the page name (a short form on small screens); with no bar to put it in, it stays above the tabs.
  const banner = operator.org_name ? (
    <div className="adm-org" role="status" aria-label={`You are in ${operator.org_name}`} style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 14px", borderRadius: 12, background: "var(--ui-accent-soft)", color: "var(--ui-accent-ink)", marginLeft: headSlot ? 14 : 0, minWidth: 0, overflow: "hidden" }}>
      <Building2 size={18} aria-hidden="true" />
      <span style={{ display: "grid", lineHeight: 1.2, minWidth: 0 }}>
        <span className="adm-org-lead" style={{ ...text, fontSize: 10.5, fontWeight: 600, letterSpacing: "0.05em", textTransform: "uppercase", opacity: 0.8 }}>You are managing</span>
        <span className="adm-org-name" style={{ ...text, fontSize: 15, fontWeight: 700 }}>{operator.org_name}</span>
      </span>
    </div>
  ) : null;
  return (
    <div style={{ display: "grid", gap: 16, width: "100%", minWidth: 0 }}>
      <style>{ADMIN_CSS}{ORG_CSS}</style>
      {operator.org_name ? (headSlot ? createPortal(banner, headSlot) : banner) : null}
      <div className="adm-tabs" role="tablist" aria-label="Administration">
        {ADMIN_TABS.map((t) => (
          <button key={t.id} type="button" role="tab" id={`adm-tab-${t.id}`} aria-selected={tab === t.id} aria-controls="adm-panel" className="adm-tab" onClick={() => onTab(t.id)}>
            <t.icon size={14} aria-hidden="true" /> {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="adm-panel" aria-labelledby={`adm-tab-${tab}`}>{children}</div>
    </div>
  );
}

export function AdministrationView({ operator, initialTab = "users" }) {
  const [tab, setTab] = useState(initialTab);
  return (
    <AdministrationBody operator={operator} tab={tab} onTab={setTab}>
      {tab === "users" ? <UserManagement operator={operator} onOpenDataAccess={() => setTab("access")} /> : null}
      {tab === "roles" ? <RoleManagement /> : null}
      {tab === "access" ? <DataAccess /> : null}
      {tab === "exclusions" ? <ExclusionRules /> : null}
      {tab === "searches" ? <SearchLog /> : null}
    </AdministrationBody>
  );
}
