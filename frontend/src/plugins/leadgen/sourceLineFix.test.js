import { describe, expect, it } from "vitest";
import { withSourceLine } from "./journeyLogic";

describe("Fix for a step 1 that does not say where people were found", () => {
  it("puts the tag after the greeting", () => {
    expect(withSourceLine("Hi {{first_name}},\n\nI help firms.")).toBe("Hi {{first_name}},\n\n{{source_line}} I help firms.");
  });
  it("puts it on top when there is no greeting paragraph, and leaves a step that has it alone", () => {
    expect(withSourceLine("Short note")).toBe("{{source_line}}\n\nShort note");
    expect(withSourceLine("Hi,\n\n{{ source_line }} Hello")).toBe("Hi,\n\n{{ source_line }} Hello");
  });
});
