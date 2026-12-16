import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { SupportPanel, checkFiles, statusInfo } from "./SupportPanel";
import { SUPPORT_OPEN_EVENT, openSupport } from "./openSupport";
import { notificationActionLabel } from "../tokens";

vi.mock("../api/apiClient", () => ({ api: { supportTickets: () => new Promise(() => {}), supportEmbed: () => new Promise(() => {}) } }));

describe("Support panel", () => {
  it("opens through an event that carries the ticket", () => {
    vi.stubGlobal("window", new EventTarget());
    const seen = [];
    window.addEventListener(SUPPORT_OPEN_EVENT, (e) => seen.push(e.detail));
    openSupport({ ticket: "AIV-46", plugin: "voice" });
    vi.unstubAllGlobals();
    expect(seen).toEqual([{ ticket: "AIV-46", plugin: "voice" }]);
  });

  it("shows nothing when closed and opens the support desk screen when open", () => {
    expect(renderToStaticMarkup(<SupportPanel open={false} onClose={() => {}} />)).toBe("");
    const html = renderToStaticMarkup(<SupportPanel open onClose={() => {}} />);
    expect(html).toContain("Opening support");
    expect(html).toContain('aria-label="Close support"');
  });

  it("is a floating popup, not a full-height sidebar", () => {
    const html = renderToStaticMarkup(<SupportPanel open onClose={() => {}} />);
    expect(html).toContain("bottom:24px");
    expect(html).not.toContain("inset:0;z-index:1200");
  });

  it("opens a ticket from a notice in our own panel", () => {
    const html = renderToStaticMarkup(<SupportPanel open ticket="OUT-46" onClose={() => {}} />);
    expect(html).toContain("All tickets");
    expect(html).not.toContain("Opening support");
  });

  it("names statuses in plain words", () => {
    expect(statusInfo("IN_PROGRESS")[1]).toBe("Being worked on");
    expect(statusInfo("RESOLVED")[1]).toBe("Resolved");
    expect(statusInfo("OPEN")[1]).toBe("Open");
  });

  it("checks file count and size before sending", () => {
    expect(checkFiles([{ name: "a.log", size: 10 }])).toBe("");
    expect(checkFiles([{ name: "big.zip", size: 11 * 1024 * 1024 }])).toContain("big.zip");
    expect(checkFiles(Array.from({ length: 6 }, (_, i) => ({ name: `${i}.log`, size: 1 })))).toContain("at most 5");
  });

  it("labels a support notice as opening the ticket", () => {
    expect(notificationActionLabel({ text: "Support replied on AIV-46", link: { app: "support", ticket: "AIV-46" } })).toBe("Open ticket →");
  });
});

describe("support launcher", () => {
  it("stays on screen wherever it is dragged", async () => {
    const { clampPos } = await import("./SupportWidgetBridge");
    expect(clampPos(-50, 9999, 1200, 800)).toEqual({ x: 8, y: 800 - 54 - 8 });
    expect(clampPos(300, 200, 1200, 800)).toEqual({ x: 300, y: 200 });
  });
});
