import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";
import { askText, askYes, questionParts, setAskHost } from "./ask";

const files = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(`${dir}/${e.name}`) : [`${dir}/${e.name}`]));

describe("questions in the app's own window", () => {
  it("splits a question into title, body and button", () => {
    expect(questionParts("Delete this post? It will leave the schedule.")).toEqual({ title: "Delete this post?", body: "It will leave the schedule.", confirm: "Delete", danger: true });
    expect(questionParts("Import and approve 3 posts? They go out.")).toMatchObject({ confirm: "Import and approve", danger: false });
    expect(questionParts("Start a blank list? Rows are cleared.")).toMatchObject({ confirm: "Yes, go ahead", danger: false });
    expect(questionParts("Your minutes are low.")).toMatchObject({ title: "Are you sure?", body: "Your minutes are low." });
  });

  it("answers with what the person chose", async () => {
    const off = setAskHost((d) => d.resolve(d.kind === "text" ? "My list" : true));
    expect(await askYes("Delete this post?")).toBe(true);
    expect(await askText({ title: "Name" })).toBe("My list");
    off();
  });

  it("does nothing when no window can show the question", async () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(await askYes("Delete this post?")).toBe(false);
    expect(await askText({ title: "Name" })).toBe(null);
    quiet.mockRestore();
  });

  it("is used everywhere instead of the browser's boxes", () => {
    const own = /window\.(confirm|prompt|alert)\(|(^|[^.\w])(alert|confirm)\((?!p\))/;
    const bad = files("src").filter((f) => /\.jsx?$/.test(f) && !/\.test\./.test(f))
      .flatMap((f) => readFileSync(f, "utf8").split("\n").flatMap((l, i) => (own.test(l) ? [`${f}:${i + 1}`] : [])));
    expect(bad).toEqual([]);
  });
});
