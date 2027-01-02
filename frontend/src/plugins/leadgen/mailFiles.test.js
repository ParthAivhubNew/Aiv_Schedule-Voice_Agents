import { describe, expect, it } from "vitest";
import { fitFiles } from "./mailFiles";

const f = (name, mb = 1) => ({ name, size: mb * 1024 * 1024 });

describe("files added to an email", () => {
  it("takes what fits beside the files already there, and names what does not", () => {
    expect(fitFiles([f("a", 15)], [f("b", 6), f("c", 5)])).toEqual({ take: [f("c", 5)], problem: "Attachments can be up to 20 MB together. Not added: b." });
    const nine = Array.from({ length: 9 }, (_, i) => f(`n${i}`));
    expect(fitFiles(nine, [f("x"), f("y")])).toEqual({ take: [f("x")], problem: "An email can have up to 10 attachments. Not added: y." });
    expect(fitFiles([], [f("x")]).problem).toBe("");
  });
});
