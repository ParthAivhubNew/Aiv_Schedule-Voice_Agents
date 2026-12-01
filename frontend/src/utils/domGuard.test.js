import { describe, expect, it, vi } from "vitest";
import { installDomGuard, isDomMoveError } from "./domGuard";

// A tiny stand-in for the DOM Node API: the browser throws when the child isn't really there.
function makeNodeClass() {
  class FakeNode {
    constructor() { this.childNodes = []; this.parentNode = null; }
    removeChild(child) {
      const i = this.childNodes.indexOf(child);
      if (i < 0) throw Object.assign(new Error("Failed to execute 'removeChild' on 'Node': The node to be removed is not a child of this node."), { name: "NotFoundError" });
      this.childNodes.splice(i, 1);
      child.parentNode = null;
      return child;
    }
    insertBefore(node, ref) {
      const i = ref ? this.childNodes.indexOf(ref) : this.childNodes.length;
      if (i < 0) throw Object.assign(new Error("Failed to execute 'insertBefore' on 'Node': The node before which the new node is to be inserted is not a child of this node."), { name: "NotFoundError" });
      this.childNodes.splice(i, 0, node);
      node.parentNode = this;
      return node;
    }
  }
  return FakeNode;
}

// What a translator does: wrap a text node in its own element, so its parent changes.
function translate(parent, text, Node) {
  const font = new Node();
  parent.childNodes[parent.childNodes.indexOf(text)] = font;
  font.parentNode = parent;
  font.childNodes.push(text);
  text.parentNode = font;
}

describe("installDomGuard", () => {
  it("without the guard a translated text node crashes removeChild (the bug)", () => {
    const Node = makeNodeClass();
    const parent = new Node();
    const text = new Node();
    parent.insertBefore(text, null);
    translate(parent, text, Node);
    expect(() => parent.removeChild(text)).toThrow(/not a child of this node/);
  });

  it("skips removing a node that moved, and logs it", () => {
    const Node = makeNodeClass();
    const log = vi.fn();
    expect(installDomGuard(Node, log)).toBe(true);
    const parent = new Node();
    const text = new Node();
    parent.insertBefore(text, null);
    translate(parent, text, Node);
    expect(parent.removeChild(text)).toBe(text);
    expect(log).toHaveBeenCalledTimes(1);
  });

  it("appends when the reference node moved, and logs it", () => {
    const Node = makeNodeClass();
    const log = vi.fn();
    installDomGuard(Node, log);
    const parent = new Node();
    const text = new Node();
    parent.insertBefore(text, null);
    translate(parent, text, Node);
    const added = new Node();
    expect(parent.insertBefore(added, text)).toBe(added);
    expect(parent.childNodes.at(-1)).toBe(added);
    expect(log).toHaveBeenCalledTimes(1);
  });

  it("leaves normal removes and inserts alone", () => {
    const Node = makeNodeClass();
    const log = vi.fn();
    installDomGuard(Node, log);
    const parent = new Node();
    const a = new Node();
    const b = new Node();
    parent.insertBefore(b, null);
    parent.insertBefore(a, b);
    expect(parent.childNodes).toEqual([a, b]);
    parent.removeChild(a);
    expect(parent.childNodes).toEqual([b]);
    expect(log).not.toHaveBeenCalled();
  });

  it("installs only once", () => {
    const Node = makeNodeClass();
    expect(installDomGuard(Node, vi.fn())).toBe(true);
    expect(installDomGuard(Node, vi.fn())).toBe(false);
  });

  it("does nothing where there is no DOM", () => {
    expect(installDomGuard(null)).toBe(false);
  });
});

describe("isDomMoveError", () => {
  it("knows the translator errors", () => {
    expect(isDomMoveError(new Error("Failed to execute 'removeChild' on 'Node': The node to be removed is not a child of this node."))).toBe(true);
    expect(isDomMoveError(Object.assign(new Error("x"), { name: "NotFoundError" }))).toBe(true);
  });

  it("leaves other errors to the card", () => {
    expect(isDomMoveError(new Error("Cannot read properties of undefined"))).toBe(false);
    expect(isDomMoveError(null)).toBe(false);
  });
});
