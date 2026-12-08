import { blockAt, childId } from "./workflowModel";

// Where the cards of a workflow sit on the free canvas, and the lines between them.
// A card has a place of its own once someone drags it (`pos` on the step, `trigger_pos` on the workflow); until then it takes the tidy place below.
// The lines always follow what runs after what, so a card can sit anywhere and the flow stays connected.

export const NODE = { w: 300, h: 76, vgap: 70, lane: 56, pad: 40, join: 34 };

const widthOf = (blocks) => Math.max(NODE.w, ...(blocks || []).map((b) => (b.type === "if" ? widthOf(b.then) + widthOf(b.else) + NODE.lane : NODE.w)));

// The tidy layout: a column, with the two paths of an if side by side. Returns top-left places by id ("trigger" is the start card),
// the middle of each empty path, and the size it needs.
export function autoLayout(blocks) {
  const pos = new Map();
  const lanes = new Map();
  const place = (list, container, cx, y) => {
    if (!list.length) { lanes.set(container, cx); return y + 8; }
    let at = y;
    list.forEach((b, i) => {
      const id = childId(container, i);
      pos.set(id, { x: cx - NODE.w / 2, y: at });
      at += NODE.h;
      if (b.type === "if") {
        const tw = widthOf(b.then);
        const ew = widthOf(b.else);
        const total = tw + ew + NODE.lane;
        const top = at + NODE.vgap;
        const a = place(b.then || [], `${id}/then`, cx - total / 2 + tw / 2, top);
        const c = place(b.else || [], `${id}/else`, cx + total / 2 - ew / 2, top);
        at = Math.max(a, c) + NODE.vgap;
      } else at += NODE.vgap;
    });
    return at;
  };
  pos.set("trigger", { x: -NODE.w / 2, y: 0 });
  const end = place(blocks || [], "", 0, NODE.h + NODE.vgap);
  let minX = Infinity;
  let maxX = -Infinity;
  pos.forEach((p) => { minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x + NODE.w); });
  const out = new Map();
  pos.forEach((p, id) => out.set(id, { x: p.x - minX, y: p.y + NODE.pad / 2 }));
  const lane = new Map();
  lanes.forEach((cx, k) => lane.set(k, cx - minX));
  return { pos: out, lanes: lane, width: maxX - minX, height: end + NODE.pad / 2 };
}

// The place a card is drawn at: the one it was dragged to, else its tidy place (moved right by `shift`).
export function placeOf(w, id, auto, shift = 0) {
  const own = id === "trigger" ? w.trigger_pos : blockAt(w.do, id)?.pos;
  if (own && Number.isFinite(own.x) && Number.isFinite(own.y)) return { x: own.x, y: own.y };
  const a = auto.pos.get(id);
  return a ? { x: a.x + shift, y: a.y } : { x: 0, y: 0 };
}

// Lines and "+" points for the workflow with every card at `at(id)`.
// edge: {from, to, label?}; slot: {container, index, x, y} (where a step added there would go).
export function buildGraph(w, at, auto, shift = 0) {
  const edges = [];
  const slots = [];
  const bottom = (id) => { const p = at(id); return { x: p.x + NODE.w / 2, y: p.y + NODE.h }; };
  const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

  // Walks one list. `from` holds the points the lines arrive from (two after an if: the end of each path). Returns the points the next step hangs from.
  const build = (list, container, from) => {
    let anchors = from;
    list.forEach((b, i) => {
      const id = childId(container, i);
      const p = at(id);
      const top = { x: p.x + NODE.w / 2, y: p.y };
      if (anchors.length === 1) {
        edges.push({ from: anchors[0], to: top, label: anchors[0].label, tag: anchors[0].tag });
        slots.push({ container, index: i, ...mid(anchors[0], top) });
      } else if (anchors.length > 1) {
        const j = { x: top.x, y: top.y - NODE.join };
        anchors.forEach((a) => edges.push({ from: a, to: j, label: a.label }));
        edges.push({ from: j, to: top });
        slots.push({ container, index: i, ...mid(j, top) });
      }
      if (b.type === "stop") { anchors = []; return; }
      if (b.type !== "if") { anchors = [bottom(id)]; return; }
      const b0 = bottom(id);
      const own = auto.pos.get(id);
      const ends = [];
      [["then", "Yes"], ["else", "Otherwise"]].forEach(([k, label]) => {
        const sub = `${id}/${k}`;
        const items = b[k] || [];
        if (!items.length) {
          const dx = (auto.lanes.get(sub) ?? 0) + shift - ((own ? own.x : 0) + shift + NODE.w / 2);
          const s = { x: b0.x + dx, y: b0.y + NODE.vgap - 8 };
          edges.push({ from: b0, to: s, label, tag: sub });
          slots.push({ container: sub, index: 0, x: s.x, y: s.y });
          ends.push(s);
        } else ends.push(...build(items, sub, [{ ...b0, label, tag: sub }]));
      });
      anchors = ends;
    });
    if (anchors.length === 1) {
      const e = { x: anchors[0].x, y: anchors[0].y + NODE.join };
      edges.push({ from: anchors[0], to: e, label: anchors[0].label, tag: anchors[0].tag });
      slots.push({ container, index: list.length, ...e });
      return [e];
    }
    if (anchors.length > 1) {
      const j = { x: anchors.reduce((s, a) => s + a.x, 0) / anchors.length, y: Math.max(...anchors.map((a) => a.y)) + NODE.join };
      anchors.forEach((a) => edges.push({ from: a, to: j, label: a.label }));
      slots.push({ container, index: list.length, ...j });
      return [j];
    }
    return [];
  };

  build(w.do || [], "", [bottom("trigger")]);
  let width = 0;
  let height = 0;
  const ids = ["trigger"];
  const all = (list, container) => list.forEach((b, i) => { const id = childId(container, i); ids.push(id); if (b.type === "if") { all(b.then || [], `${id}/then`); all(b.else || [], `${id}/else`); } });
  all(w.do || [], "");
  ids.forEach((id) => { const p = at(id); width = Math.max(width, p.x + NODE.w); height = Math.max(height, p.y + NODE.h); });
  slots.forEach((s) => { width = Math.max(width, s.x + 30); height = Math.max(height, s.y + 30); });
  return { edges, slots, width: width + NODE.pad, height: height + NODE.pad * 2 };
}

// The same flow with every dragged-to place forgotten, so the tidy layout shows again.
export function tidy(w) {
  const strip = (list) => (list || []).map((b) => {
    const { pos, ...rest } = b;
    return b.type === "if" ? { ...rest, then: strip(b.then), else: strip(b.else) } : rest;
  });
  const { trigger_pos, ...rest } = w;
  return { ...rest, do: strip(w.do) };
}

export const hasOwnPlaces = (w) => !!w.trigger_pos || JSON.stringify(w.do || []).includes('"pos"');
