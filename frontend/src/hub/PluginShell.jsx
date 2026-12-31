import React, { useEffect, useState, useSyncExternalStore } from "react";
import { ArrowLeft, ChevronDown, Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { C } from "../tokens";
import { MobileNavButton } from "../components/MobileNav";
import { useBodyClass } from "../components/usePhone";
import { PluginCredits } from "../team/PluginCredits";
import { BrandMark } from "./BrandMark";
import { useRailTip } from "./RailTip";
import { NavItem } from "./NavItem";
import { GlobalAssistant } from "./GlobalAssistant";
import { SidebarBrand, useEmbedded } from "../embed/EmbedContext";
import { WORKFLOWS_HEADER, useWorkflowsOpen } from "../workflows/openWorkflows";
import { useBrand } from "../brand/BrandContext";
import { SidebarAccountBadge } from "./SidebarAccountBadge";
import { SidebarStart } from "./SidebarStart";
import { settingsNavItem } from "./settingsNav";
import { setHeadSlot } from "./headSlot";

export { settingsNavItem };

// The side menu can shrink to a rail of icons so the page beside it gets the room; the choice is remembered in this browser.
// It only applies on wide screens (global.css); phones keep their slide-out menu.
// One shared value for every menu on screen, so the button, its label and the rail on the page can never disagree (each menu used to keep its
// own copy, and two copies drifted apart: the menu was a rail while the button still offered to collapse it).
let sidebarCollapsed = (() => { try { return localStorage.getItem("aivhub_sidebar") === "collapsed"; } catch { return false; } })();
const sidebarListeners = new Set();
// An app short of room folds the menu by itself; opening it again there lasts until the window is wide, and never touches the saved choice.
let autoFold = false;
let autoFoldRefused = false;
const isFolded = () => (autoFold ? !autoFoldRefused : sidebarCollapsed);
const paintSidebar = () => { if (typeof document !== "undefined") document.body.classList.toggle("sidebar-collapsed", isFolded() && sidebarListeners.size > 0); };
const subscribeSidebar = (fn) => {
  sidebarListeners.add(fn);
  paintSidebar();
  return () => { sidebarListeners.delete(fn); paintSidebar(); };
};
export function skipToContent(e) {
  const region = document.querySelector("[data-wf-anchor]")?.nextElementSibling;
  if (!region) return;
  e.preventDefault();
  region.setAttribute("tabindex", "-1");
  region.focus({ preventScroll: false });
}

const repaintSidebar = () => { paintSidebar(); sidebarListeners.forEach((fn) => fn()); };
const toggleSidebar = () => {
  if (autoFold) { autoFoldRefused = !autoFoldRefused; repaintSidebar(); return; }
  sidebarCollapsed = !sidebarCollapsed;
  try { localStorage.setItem("aivhub_sidebar", sidebarCollapsed ? "collapsed" : "open"); } catch { /* the choice just isn't remembered */ }
  repaintSidebar();
};

export function useAutoFoldSidebar(query) {
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return undefined;
    const mq = window.matchMedia(query);
    const set = (on) => { autoFold = on; autoFoldRefused = false; repaintSidebar(); };
    const sync = () => set(mq.matches);
    sync();
    mq.addEventListener?.("change", sync);
    return () => { mq.removeEventListener?.("change", sync); set(false); };
  }, [query]);
}

export function useSidebarCollapse() {
  const collapsed = useSyncExternalStore(subscribeSidebar, isFolded, () => false);
  return [collapsed, toggleSidebar];
}

export function SidebarToggle({ collapsed, onToggle }) {
  const Icon = collapsed ? PanelLeftOpen : PanelLeftClose;
  const [tip, tipNode] = useRailTip();
  return (
    <>
      <button type="button" className="sidebar-toggle" onClick={onToggle} aria-pressed={collapsed} {...tip(collapsed ? "Expand the menu" : "Collapse the menu", collapsed ? "Expand the menu" : "Collapse the menu to icons")}>
        <Icon size={16} strokeWidth={1.75} />
      </button>
      {tipNode}
    </>
  );
}

// The top of an app's sidebar: the Outreach logo, with the collapse button at the right end of that row. In the icon rail
// there is no room beside the icon, so the button sits under it (global.css). It is always Outreach's, for every brand: the
// company's own name and logo sit in the account badge at the bottom of the sidebar (SidebarAccountBadge).
export function SidebarHead({ icon, accent, name, collapsed, onToggle, onHome }) {
  const embedded = useEmbedded();
  const home = "Outreach by aivhub: back to Home";
  return (
    <div className="sb-head">
      {onHome && !embedded ? (
        <button type="button" className="sb-home" onClick={onHome} title={home}>
          <BrandMark size={30} />
          <span className="sb-home-text" style={{ display: "flex", flexDirection: "column", lineHeight: 1.1, minWidth: 0 }}>
            <span style={{ fontWeight: 650, fontSize: 20, letterSpacing: "-0.02em", color: `var(--ui-side-strong, ${C.onAccent})`, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>Outreach</span>
            <span style={{ fontSize: 9, fontWeight: 600, letterSpacing: "0.2em", color: "var(--ui-side-muted, #9BA3B4)", marginTop: 2 }}>BY AIVHUB</span>
          </span>
        </button>
      ) : (
        <SidebarBrand icon={icon} accent={accent} name={name} flush />
      )}
      <SidebarToggle collapsed={collapsed} onToggle={onToggle} />
    </div>
  );
}

// The menu's groups of pages. With only one group, its label adds nothing and is left out.
export function SidebarGroups({ groups, label }) {
  const shown = groups.map((g) => ({ ...g, items: g.items.filter(Boolean) })).filter((g) => g.items.length);
  return (
    <nav className="app-sidebar-nav" aria-label={label} style={{ display: "flex", flexDirection: "column" }}>
      {shown.map((group) => (
        <React.Fragment key={group.label}>
          {shown.length > 1 ? <div className="ui-nav-label">{group.label}</div> : null}
          {group.items.map((it) => <NavItem key={it.id} item={it} />)}
        </React.Fragment>
      ))}
    </nav>
  );
}

// The middle of every app's menu (plan 13): the everyday work under its headings, always there, then SETTINGS, a heading that folds
// its setup pages away. It is folded until you open it (remembered in this browser), so a new user sees the work first, and always open
// while a setup page is on screen.
let settingsOpenSaved = (() => { try { return localStorage.getItem("aivhub_settings_menu") === "open"; } catch { return false; } })();

export function SidebarMenu({ groups, settings, name }) {
  const setup = settingsNavItem(settings);
  const onSetupPage = Boolean(setup && setup.active);
  const [open, setOpen] = useState(() => settingsOpenSaved || onSetupPage);
  useEffect(() => { if (onSetupPage) setOpen(true); }, [onSetupPage]);
  const toggle = () => setOpen((was) => {
    settingsOpenSaved = !was;
    try { localStorage.setItem("aivhub_settings_menu", settingsOpenSaved ? "open" : "closed"); } catch { /* just not remembered */ }
    return !was;
  });
  return (
    <>
      <SidebarGroups groups={groups} label={name} />
      {setup ? (
        <div className="ui-nav-group" data-open={open ? "true" : undefined}>
          <button type="button" className="ui-nav-label ui-nav-group-head" aria-expanded={open} data-current={onSetupPage && !open ? "true" : undefined}
            title={open ? "Hide the setup pages" : setup.title} onClick={toggle}>
            <span>Settings</span>
            <ChevronDown size={13} strokeWidth={2} className="ui-nav-group-chev" aria-hidden="true" />
          </button>
          {open ? (
            <nav className="ui-nav-group-items" aria-label={`${name} settings`}>
              {setup.children.map((it) => <NavItem key={it.id} item={it} />)}
            </nav>
          ) : null}
        </div>
      ) : null}
      <div className="app-sidebar-spacer" style={{ flex: 1, minHeight: 16 }} />
    </>
  );
}

// The left side of every app, the same in Leads, Voice and Social (plan 13): Outreach, the app switcher, the app's everyday work,
// then Settings (its setup pages), the app's credits and the company badge. The AI Assistant, Support and Documentation each live
// once, in the header (the assistant button and the profile menu).
// groups: [{ label, items: [{ id, label, icon, active, locked, count, title, onClick }] }]; settings: the same item shape.
export function PluginSidebar({ appId, name, icon: Icon, accent, groups, settings, wallet, operator, onOpenPlan, onHome, refreshKey, nav, tabs }) {
  const [collapsed, toggleCollapsed] = useSidebarCollapse();
  const embedded = useEmbedded(); // inside a partner's page: no switching apps, no credits or log out (the partner owns those)
  const { hideCredits } = useBrand();
  const all = [...groups.flatMap((g) => g.items.filter(Boolean)), ...(settings || []).filter(Boolean)];
  const tabItems = tabs ? tabs.map((id) => all.find((it) => it.id === id)).filter(Boolean) : [];
  return (
    <>
    <div className="app-sidebar ui-scroll" style={{ width: 236, minWidth: 236, background: "var(--ui-side-bg)", height: "100vh", display: "flex", flexDirection: "column", padding: "16px 12px 12px", boxSizing: "border-box", overflowX: "hidden", overflowY: "auto" }}>
      <a className="skip-link" href="#main-content" onClick={skipToContent}>Skip to content</a>
      <SidebarHead icon={Icon} accent={accent} name={name} collapsed={collapsed} onToggle={toggleCollapsed} onHome={onHome} />
      <SidebarMenu groups={groups} settings={settings} name={name} />
      {!embedded ? <SidebarStart operator={operator} refreshKey={refreshKey} /> : null}
      {wallet && !embedded && !hideCredits ? <div className="sb-credits"><PluginCredits wallet={wallet} operator={operator} onOpen={onOpenPlan} refreshKey={refreshKey} /></div> : null}
      {!embedded ? <SidebarAccountBadge operator={operator} collapsed={collapsed} /> : null}
    </div>
    {tabItems.length && nav ? <PhoneTabBar items={tabItems} nav={nav} accent={accent} /> : null}
    </>
  );
}

// Phones: the app's main pages as a bar along the bottom, always in reach of a thumb, and "More"
// for the drawer with everything else. items: [{ id, label, icon, active, locked, count, onClick }]
export function PhoneTabBar({ items, nav, accent }) {
  useBodyClass("has-phone-tabs");
  // While the keyboard is up the bar steps aside, so a chat box or form keeps the room above the keys.
  useEffect(() => {
    const typing = (el) => el && (el.isContentEditable || (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) && !/^(checkbox|radio|button|submit|range|color|file)$/.test(el.type)));
    const sync = () => document.body.classList.toggle("phone-typing", Boolean(typing(document.activeElement)));
    const later = () => setTimeout(sync, 0);
    document.addEventListener("focusin", sync);
    document.addEventListener("focusout", later);
    return () => {
      document.removeEventListener("focusin", sync);
      document.removeEventListener("focusout", later);
      document.body.classList.remove("phone-typing");
    };
  }, []);
  return (
    <nav className="phone-tabs" aria-label="Main pages" style={{ "--tab-accent": "var(--ui-accent, #3457D5)" }}>
      {items.map((it) => {
        const TabIcon = it.icon;
        return (
          <button key={it.id} type="button" className="phone-tab" onClick={it.onClick} aria-current={it.active ? "page" : undefined} data-locked={it.locked ? "true" : undefined}>
            <span className="phone-tab-icon">
              <TabIcon size={22} strokeWidth={1.75} />
              {it.count ? <span className="phone-tab-count">{it.count}</span> : null}
            </span>
            <span className="phone-tab-label">{it.short || it.label}</span>
          </button>
        );
      })}
      <button type="button" className="phone-tab" onClick={nav.toggle} aria-expanded={nav.open} aria-label="More pages and settings">
        <span className="phone-tab-icon"><Menu size={22} strokeWidth={1.75} /></span>
        <span className="phone-tab-label">More</span>
      </button>
    </nav>
  );
}

// The top bar takes a light wash of its app's colour, so you can tell at a glance which app you are in.
export const headerTint = (accent) => (accent ? { background: `color-mix(in srgb, ${accent} 18%, #fff)`, borderBottom: `1px solid color-mix(in srgb, ${accent} 38%, #fff)`, "--bar-bell": `color-mix(in srgb, ${accent} 36%, #fff)`, "--bar-bell-line": `color-mix(in srgb, ${accent} 55%, #fff)` } : { background: C.surface });

// The bar across the top of every app, the same as Voice's: the page's name, a short line about it, then
// anything the page needs (children), your credits, notifications and profile (accountBar).
export function PluginHeader({ nav, title, sub, children, accountBar, assistant = true, assistantPlugin = "leads", accent, slot = false, onBack = null }) {
  const workflows = useWorkflowsOpen();
  useEffect(() => { if (workflows) nav?.close?.(); }, [workflows]); // eslint-disable-line react-hooks/exhaustive-deps -- the phone menu closes when Workflows opens over the page
  if (workflows) [title, sub] = WORKFLOWS_HEADER;
  return (
    <div data-wf-anchor="" style={{ minHeight: 56, padding: "8px 16px 8px 24px", boxSizing: "border-box", borderBottom: `1px solid ${C.border}`, ...headerTint(accent), display: "flex", alignItems: "center", gap: 12, position: "relative", zIndex: 60, overflow: "visible", flexShrink: 0 }}>
      <MobileNavButton nav={nav} />
      {onBack && !workflows ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" data-testid="page-back" title="Go back to the page you were on" onClick={onBack}><ArrowLeft size={14} /> Back</button> : null}
      <h1 style={{ margin: 0, fontWeight: 600, fontSize: 16, letterSpacing: "-0.01em", color: C.textInk, whiteSpace: "nowrap" }}>{title}</h1>
      {/* The slot stays in the page even when this view does not use it (hidden then), so a view that was drawing into it never loses its container. */}
      <div ref={setHeadSlot} className="app-head-slot" style={{ flex: 1, minWidth: 0, display: slot || workflows ? "flex" : "none", alignItems: "center" }} />
      {slot || workflows ? null : <div className="hide-mobile" style={{ flex: 1, minWidth: typeof sub === "string" ? 0 : "max-content", fontSize: 12.5, color: C.slate, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{sub}</div>}
      <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 10 }}>
        {workflows ? null : children}
        {/* The page's own assistant button is one of its children, which Workflows hides: the shared one stands in, so the button never disappears. */}
        {assistant || workflows ? <GlobalAssistant plugin={assistantPlugin} /> : null}
        {accountBar}
      </div>
    </div>
  );
}
