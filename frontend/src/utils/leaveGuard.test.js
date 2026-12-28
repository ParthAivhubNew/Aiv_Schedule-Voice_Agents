import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { guardLeaving, leaveFirst, leaveNow, stay } from "./leaveGuard";

describe("leaving a screen with unsaved changes", () => {
  let on;
  beforeEach(() => {
    on = {};
    vi.stubGlobal("window", {
      location: { href: "/scheduler" },
      history: { pushState: vi.fn((_, __, url) => { window.location.href = url; }), back: vi.fn() },
      addEventListener: (type, fn) => { on[type] = fn; },
      removeEventListener: (type) => { delete on[type]; },
    });
  });
  afterEach(() => { leaveNow(); vi.unstubAllGlobals(); });

  it("goes straight away when nothing is unsaved", () => {
    const go = vi.fn();
    leaveFirst(go);
    expect(go).toHaveBeenCalledOnce();
  });

  it("asks once, then makes every waiting move in order", () => {
    const ask = vi.fn(), done = [];
    guardLeaving(ask);
    leaveFirst(() => done.push("address"));
    leaveFirst(() => done.push("app"));
    expect(ask).toHaveBeenCalledOnce();
    expect(done).toEqual([]);
    leaveNow();
    expect(done).toEqual(["address", "app"]);
  });

  it("forgets the move when the person stays, and asks again next time", () => {
    const ask = vi.fn(), first = vi.fn(), second = vi.fn();
    guardLeaving(ask);
    leaveFirst(first);
    stay();
    leaveFirst(second);
    leaveNow();
    expect(ask).toHaveBeenCalledTimes(2);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledOnce();
  });

  it("still makes the moves when the guard is released by a save", () => {
    const go = vi.fn();
    const release = guardLeaving(vi.fn());
    leaveFirst(go);
    const moves = stay();
    release();
    leaveNow(moves);
    expect(go).toHaveBeenCalledOnce();
  });

  it("stops guarding once released", () => {
    const go = vi.fn();
    guardLeaving(vi.fn())();
    leaveFirst(go);
    expect(go).toHaveBeenCalledOnce();
    expect(on).toEqual({});
  });

  it("holds the Back button until the person decides", () => {
    const ask = vi.fn(), e = { stopImmediatePropagation: vi.fn() };
    guardLeaving(ask);
    window.location.href = "/";
    on.popstate(e);
    expect(e.stopImmediatePropagation).toHaveBeenCalled();
    expect(window.location.href).toBe("/scheduler");
    expect(window.history.back).not.toHaveBeenCalled();
    leaveNow();
    expect(window.history.back).toHaveBeenCalledOnce();
  });

  it("lets Back close something that sat over the screen", () => {
    const ask = vi.fn(), e = { stopImmediatePropagation: vi.fn() };
    guardLeaving(ask);
    on.popstate(e);
    expect(ask).not.toHaveBeenCalled();
    expect(e.stopImmediatePropagation).not.toHaveBeenCalled();
  });
});
