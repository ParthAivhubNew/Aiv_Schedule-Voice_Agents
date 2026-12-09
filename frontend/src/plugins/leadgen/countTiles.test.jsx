import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CountTiles, countText } from "./FindLeadsParts";

const html = (props) => renderToStaticMarkup(<CountTiles saved={0} filter="" onPick={() => {}} busy={false} {...props} />);

describe("the All / New to you count", () => {
  it("says Counting while the real total is on its way, never 10,000+", () => {
    const out = html({ total: 10000, capped: true, counting: true });
    expect(out).toContain("Counting…");
    expect(out).not.toContain("10,000+");
  });
  it("says Over 10,000 when the real total could not be worked out", () => {
    const out = html({ total: 10000, capped: true, counting: false });
    expect(out).toContain("Over 10,000");
    expect(out).not.toContain("10,000+");
  });
  it("shows the exact number once it is known", () => {
    expect(html({ total: 184089, capped: false, counting: false })).toContain("184,089");
  });
});

describe("a count that is still growing", () => {
  it("shows the number reached so far, not just 'counting'", () => {
    expect(countText(48213, true, true)).toBe("48,213 so far…");
    expect(countText(10000, true, true)).toBe("counting…");
    expect(countText(48213, false, false)).toBe("48,213");
  });
});
