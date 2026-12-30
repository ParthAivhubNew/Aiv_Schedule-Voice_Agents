import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const source = readFileSync(new URL("./AssistantPanel.jsx", import.meta.url), "utf8");

describe("a question handed to a closed assistant", () => {
  it("waits until the panel is drawn, because send does not exist on the render that returns early", () => {
    const early = source.indexOf("if (!render && !page) return null;");
    expect(early).toBeGreaterThan(-1);
    expect(source.indexOf("const send = async")).toBeGreaterThan(early);
    const before = source.slice(0, early).split("\n").filter((line) => /(?<![\w.])send\(/.test(line));
    expect(before).toHaveLength(1);
    expect(before[0]).toContain("(render || page)");
  });
});
