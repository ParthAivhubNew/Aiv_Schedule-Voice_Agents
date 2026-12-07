import { describe, expect, it } from "vitest";
import { NODE, autoLayout, buildGraph, hasOwnPlaces, placeOf, tidy } from "./workflowLayout";

const a = (n) => ({ type: "action", action: "add_note", value: n });
const iff = (then, other = []) => ({ type: "if", cond: { field: "stage", op: "is", value: "new" }, then, else: other });
const flow = (steps) => ({ do: steps });

describe("autoLayout", () => {
  it("stacks steps in a column under the trigger, and puts the two paths of an if side by side", () => {
    const l = autoLayout([a("x"), iff([a("y")], [a("z")]), a("end")]);
    const t = l.pos.get("trigger");
    expect(l.pos.get("0").x).toBe(t.x);
    expect(l.pos.get("0").y).toBeGreaterThan(t.y);
    expect(l.pos.get("1/then/0").x).toBeLessThan(l.pos.get("1/else/0").x);
    expect(l.pos.get("1/then/0").y).toBe(l.pos.get("1/else/0").y);
    expect(l.pos.get("2").y).toBeGreaterThan(l.pos.get("1/then/0").y);
    expect(l.pos.get("2").x).toBe(t.x);
  });
});

describe("buildGraph", () => {
  const graph = (w) => { const auto = autoLayout(w.do); return buildGraph(w, (id) => placeOf(w, id, auto), auto); };

  it("has a + before the first step, between steps and at the end", () => {
    const g = graph(flow([a("x"), a("y")]));
    expect(g.slots.map((s) => `${s.container}#${s.index}`)).toEqual(["#0", "#1", "#2"]);
  });

  it("joins both paths of an if before the next step, and gives an empty path its own +", () => {
    const g = graph(flow([iff([a("y")]), a("end")]));
    expect(g.slots.map((s) => `${s.container}#${s.index}`)).toEqual(["#0", "0/then#0", "0/then#1", "0/else#0", "#1", "#2"]);
  });

  it("keeps the lines attached to a card that was dragged somewhere else", () => {
    const w = flow([{ ...a("x"), pos: { x: 900, y: 700 } }, a("y")]);
    const auto = autoLayout(w.do);
    const g = buildGraph(w, (id) => placeOf(w, id, auto), auto);
    const into = g.edges.find((e) => e.to.x === 900 + NODE.w / 2 && e.to.y === 700);
    expect(into).toBeTruthy();
    expect(g.edges.some((e) => e.from.x === 900 + NODE.w / 2 && e.from.y === 700 + NODE.h)).toBe(true);
  });

  it("draws nothing after a stop", () => {
    const g = graph(flow([{ type: "stop" }]));
    expect(g.slots.map((s) => `${s.container}#${s.index}`)).toEqual(["#0"]);
  });
});

describe("tidy", () => {
  it("forgets every dragged-to place, in paths too", () => {
    const w = { trigger_pos: { x: 1, y: 2 }, do: [{ ...a("x"), pos: { x: 5, y: 5 } }, { ...iff([{ ...a("y"), pos: { x: 9, y: 9 } }]), pos: { x: 3, y: 3 } }] };
    expect(hasOwnPlaces(w)).toBe(true);
    const t = tidy(w);
    expect(hasOwnPlaces(t)).toBe(false);
    expect(t.do[1].then[0].value).toBe("y");
  });
});
