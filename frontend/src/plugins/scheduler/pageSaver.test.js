import { describe, expect, it } from "vitest";
import { sayChange, sayValue } from "./PageSaver";

describe("the words in the list of changes", () => {
  it("are plain", () => {
    expect([true, false, "", null, ["a"], ["a", "b"], 18].map(sayValue)).toEqual(["on", "off", "empty", "empty", "1 item", "2 items", "18"]);
    expect(sayValue("x".repeat(60))).toBe("x".repeat(39) + "…");
  });

  it("never reads the same on both sides", () => {
    const long = "Friendly bookkeeping and tax help for small local businesses";
    expect(sayChange(long + " in Leeds.", long + " in York.")).toEqual({ from: "…sinesses in Leeds.", to: "…sinesses in York." });
    expect(sayChange(long, long + ".").to).toBe("…l businesses.");
    expect(sayChange("Hi", "Hi ")).toEqual({ from: "Hi", to: "spaces changed" });
    expect(sayChange(false, true)).toEqual({ from: "off", to: "on" });
  });
});
