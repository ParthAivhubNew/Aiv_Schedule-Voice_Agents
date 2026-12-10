import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";

const shell = readFileSync(new URL("./PluginShell.jsx", import.meta.url), "utf8");

describe("keyboard and screen-reader basics (N-9)", () => {
  it("the first thing in the sidebar is a skip link that moves focus to the content", () => {
    const link = shell.indexOf('className="skip-link"');
    expect(link).toBeGreaterThan(-1);
    expect(link).toBeLessThan(shell.indexOf("<SidebarHead icon={Icon}"));
    expect(shell).toContain('region.setAttribute("tabindex", "-1")');
  });
});
