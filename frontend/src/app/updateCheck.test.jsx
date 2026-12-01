import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { entryOf, isNewer, shouldReload } from "./updateCheck";
import { UpdateNoticeView } from "./UpdateNotice";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
const BUILT = `<!doctype html><html><head>
  <script type="module" crossorigin src="/assets/main-B5n340SM.js"></script>
  <link rel="modulepreload" crossorigin href="/assets/Tooltips-CGgSqRZs.js">
</head><body><div id="root"></div></body></html>`;

describe("telling an open tab that Outreach was updated", () => {
  it("reads the build's main script from the page", () => {
    expect(entryOf(BUILT)).toBe("/assets/main-B5n340SM.js");
    expect(entryOf('<script src="/assets/x.js" type="module"></script>')).toBe("/assets/x.js"); // any attribute order
    expect(entryOf('<script type="module" src="/src/main.jsx"></script>')).toBe(""); // development is never "updated"
    expect(entryOf("")).toBe("");
    expect(entryOf(null)).toBe("");
  });

  it("offers a refresh only when both builds are known and differ", () => {
    expect(isNewer("/assets/main-a.js", "/assets/main-b.js")).toBe(true);
    expect(isNewer("/assets/main-a.js", "/assets/main-a.js")).toBe(false);
    expect(isNewer("/assets/main-a.js", "")).toBe(false); // the check failed: say nothing
    expect(isNewer("", "/assets/main-b.js")).toBe(false);
  });

  it("reloads for a missing piece of an old build at most once a minute", () => {
    const now = 1_000_000;
    expect(shouldReload(null, now)).toBe(true);
    expect(shouldReload(String(now - 61_000), now)).toBe(true);
    expect(shouldReload(String(now - 5_000), now)).toBe(false);
  });

  it("says what happened and offers Refresh and Not now", () => {
    const html = renderToStaticMarkup(<UpdateNoticeView onRefresh={() => {}} onClose={() => {}} />);
    expect(html).toContain("Outreach has been updated. Refresh to get the latest version.");
    expect(html).toContain("Refresh</button>");
    expect(html).toContain('aria-label="Not now"');
    expect(html).toContain('role="status"');
  });

  it("is mounted for the whole app, with the stale-build reload in production only", () => {
    const main = read("../main.jsx");
    expect(main).toContain("<UpdateNotice />");
    expect(main).toContain("if (import.meta.env.PROD) reloadOnStaleBuild();");
  });
});
