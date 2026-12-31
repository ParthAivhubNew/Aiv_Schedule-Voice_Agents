import { readFileSync } from "node:fs";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { SidebarAccountBadge } from "./SidebarAccountBadge";
import { accountLinkOf, resolveBrand } from "../brand/brandLogic";

// The menu is drawn on the server here: leave out the header's assistant, whose map needs a browser window.
vi.mock("./GlobalAssistant", () => ({ GlobalAssistant: () => null }));

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("Support and Documentation in the sidebars", () => {
  const shell = read("./PluginShell.jsx");
  const voice = read("../plugins/voice/calling/CallingWorkspace.jsx");
  const leads = read("../plugins/leadgen/LeadGenerationPlugin.jsx");
  const social = read("../plugins/scheduler/SocialWorkspace.jsx");

  // Plan 13: every app's menu has the same shape. The everyday work, then one Settings entry with the setup pages, then credits and
  // the company badge. The AI Assistant is the header's button; Support and Documentation are in the profile menu, following the app.
  it("has no Support, Documentation or AI Assistant item in any app's menu", () => {
    for (const src of [shell, voice, leads, social]) {
      expect(src).not.toContain('id: "support"');
      expect(src).not.toContain('id: "documentation"');
    }
    expect(social).not.toContain('{ id: "assistant", label: "AI Assistant"');
    expect(voice).toContain('{ label: "Outreach", ids: ["list", "logs", "schedule", "analytics"] }');
    // Leads lists the assistant as a page only inside a partner's embed, which has no header of ours.
    expect(leads).toContain('...(embedViews ? [{ id: "assistant", label: "AI Assistant"');
  });

  it("puts one Settings group between the work and the credits, which folds open in place and never hides the work", () => {
    const menu = shell.slice(shell.indexOf("export function SidebarMenu"), shell.indexOf("export function PluginSidebar"));
    expect(menu).not.toContain("Back to");
    expect(menu).toContain('className="ui-nav-group-items"');
    expect(shell.indexOf("<SidebarMenu")).toBeLessThan(shell.indexOf('className="sb-credits"'));
    expect(voice).toContain('<SidebarMenu groups={[{ label: "Voice"');
    expect(voice.indexOf("<SidebarMenu")).toBeLessThan(voice.indexOf('className="sb-credits"'));
    expect(leads).toContain("settings={embedViews ? null : setupGroup.items}");
    expect(social).toContain("settings={settingsItems}");
  });

  it("opens each app's own guide and tells Support which app you are in, from the profile menu", async () => {
    const { helpForHere } = await import("./PluginHub");
    expect(helpForHere("#/leadgen/find_leads")).toEqual({ plugin: "leadgen", docs: "/help/leads" });
    expect(helpForHere("#/voice/list")).toEqual({ plugin: "voice", docs: "/help/voice" });
    expect(helpForHere("#/scheduler/plan")).toEqual({ plugin: "scheduler", docs: "/help/social" });
    expect(helpForHere("")).toEqual({ plugin: "home", docs: "/help" });
  });

  const Icon = () => null;
  const work = [{ label: "Outreach", items: [{ id: "find_leads", label: "Find Leads", icon: Icon, onClick: () => {} }, { id: "lists", label: "Lists", icon: Icon, onClick: () => {} }] }];
  const setupPages = (activeId) => [{ id: "connectors", label: "Data sources", icon: Icon, active: activeId === "connectors", onClick: () => {} },
    { id: "administration", label: "Administration", icon: Icon, active: activeId === "administration", onClick: () => {} }];
  const menuHtml = async (activeId) => {
    const { SidebarMenu } = await import("./PluginShell");
    return renderToStaticMarkup(React.createElement(SidebarMenu, { groups: work, settings: setupPages(activeId), name: "Leads" }));
  };

  it("shows the work pages, with Settings folded until you open it", async () => {
    const html = await menuHtml(null);
    expect(html).toContain("Find Leads");
    expect(html).toContain("Lists");
    expect(html).toContain("Settings");
    expect(html).toContain('aria-expanded="false"'); // folded, so a new user sees the work first
    expect(html).not.toContain("Administration");
    expect(html).not.toContain("Back to");
  });

  it("files the Leads pages under Leads, Engage, Win deals and Automate, with no app switcher in any app's menu", () => {
    expect(leads).toContain('group: "Leads"');
    expect(leads).toContain('{ id: "outreach", label: "Email campaigns", icon: Megaphone, group: "Engage" }');
    expect(leads).toContain("groups={embedViews ? [leadsGroup, engageGroup, winGroup, automateGroup, setupGroup] : [leadsGroup, engageGroup, winGroup, automateGroup]}");
    expect(shell).not.toContain("<AppSwitcher");
    expect(voice).not.toContain("<AppSwitcher");
  });

  it("keeps the work pages and opens the Settings group on a setup page, with no Back button", async () => {
    const html = await menuHtml("administration");
    expect(html).toContain("Find Leads");
    expect(html).toContain("Lists");
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain("Data sources");
    expect(html).toMatch(/aria-current="page"[^>]*>(?:(?!<\/button>).)*Administration/);
    expect(html).not.toContain("Back to");
  });

  it("draws the company's account without a box around it", () => {
    const badge = read("./SidebarAccountBadge.jsx");
    expect(badge).not.toContain("border: \"1px solid");
  });

  it("keeps the Settings entry's pages reachable when a plan is locked (Plan & credits always opens)", () => {
    expect(leads).toContain('locked: isLocked && item.id !== "subscription"');
    expect(voice).toContain('locked: pluginLocked && id !== "subscription"');
  });

  it("places FSB account badge directly below credits in PluginShell and CallingWorkspace", () => {
    expect(shell).toContain("<SidebarAccountBadge");
    expect(voice).toContain("<SidebarAccountBadge");
    const shellCredits = shell.indexOf('className="sb-credits"');
    const shellBadge = shell.indexOf("<SidebarAccountBadge");
    expect(shellBadge).toBeGreaterThan(shellCredits);

    const voiceCredits = voice.indexOf('className="sb-credits"');
    const voiceBadge = voice.indexOf("<SidebarAccountBadge");
    expect(voiceBadge).toBeGreaterThan(voiceCredits);
  });

  // The badge is a brand setting (theme.accountLink), never a list of usernames (plan 12, F3).
  const FSB = { active: true, name: "Federation of Small Businesses", shortName: "FSB", logoUrl: "", accent: "",
    accountLink: { url: "https://account.fsb.org.uk/", label: "Federation of Small Businesses" } };

  it("SidebarAccountBadge shows the crown only for an admin", () => {
    const admin = renderToStaticMarkup(React.createElement(SidebarAccountBadge, { operator: { username: "anyone", is_admin: true }, brand: FSB }));
    const user = renderToStaticMarkup(React.createElement(SidebarAccountBadge, { operator: { username: "anyone", is_admin: false }, brand: FSB }));
    expect(admin).toContain("Administrator");
    expect(user).not.toContain("Administrator");
  });

  it("SidebarAccountBadge draws the brand's mark and name only when its brand has an account link", () => {
    const html = renderToStaticMarkup(React.createElement(SidebarAccountBadge, { operator: { username: "x" }, brand: FSB }));
    expect(html).toContain("Federation of Small Businesses");
    expect(html).toContain("FSB account");
    expect(html).toContain("fsb");
    expect(html).toContain("<svg");
    expect(html).toContain('href="https://account.fsb.org.uk/"');
    expect(html).toContain('target="_blank"');
    expect(html).toContain('rel="noopener noreferrer"');

    const collapsedHtml = renderToStaticMarkup(React.createElement(SidebarAccountBadge, { operator: {}, brand: FSB, collapsed: true }));
    expect(collapsedHtml).toContain('title="Federation of Small Businesses (opens in new tab)"');
    expect(collapsedHtml).toContain('href="https://account.fsb.org.uk/"');
    expect(collapsedHtml).not.toContain("FSB account");

    // a username that used to be special shows nothing without the brand setting
    expect(renderToStaticMarkup(React.createElement(SidebarAccountBadge, { operator: { username: "fsbadmin" } }))).toBe("");
    expect(renderToStaticMarkup(React.createElement(SidebarAccountBadge, { operator: {}, brand: { ...FSB, accountLink: null } }))).toBe("");
  });

  it("reads the account link from the brand's theme, https only", () => {
    expect(accountLinkOf({ accountLink: { url: "https://account.fsb.org.uk/", label: "FSB" } })).toEqual({ url: "https://account.fsb.org.uk/", label: "FSB" });
    expect(accountLinkOf({ accountLink: { url: "javascript:alert(1)" } })).toBe(null);
    expect(accountLinkOf({ accountLink: { url: "http://plain.example" } })).toBe(null);
    expect(accountLinkOf({})).toBe(null);
    expect(resolveBrand({ me: { name: "FSB", displayName: "Federation of Small Businesses", theme: { accountLink: { url: "https://account.fsb.org.uk/" } } } }).accountLink)
      .toEqual({ url: "https://account.fsb.org.uk/", label: "" });
    expect(resolveBrand({ host: { name: "FSB", theme: { accountLink: { url: "https://account.fsb.org.uk/" } } } }).accountLink).toBe(null); // signed-in accounts only
  });
});
