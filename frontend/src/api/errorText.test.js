import { afterEach, describe, expect, it, vi } from "vitest";
import { isNetworkError, networkErrorText, statusErrorText } from "./errorText";
import { api, apiRequest } from "./apiClient";

afterEach(() => vi.unstubAllGlobals());

describe("isNetworkError", () => {
  it("spots browser network failures", () => {
    expect(isNetworkError(new TypeError("Failed to fetch"))).toBe(true);
    expect(isNetworkError(new TypeError("NetworkError when attempting to fetch resource."))).toBe(true);
    expect(isNetworkError(new TypeError("Load failed"))).toBe(true);
  });
  it("leaves other errors alone", () => {
    expect(isNetworkError(new Error("Failed to fetch"))).toBe(false);
    expect(isNetworkError(new TypeError("x is not a function"))).toBe(false);
    expect(isNetworkError(null)).toBe(false);
  });
});

describe("messages", () => {
  it("tells signing-in users to hard refresh or switch network", () => {
    const t = networkErrorText({ isAuth: true });
    expect(t).toContain("Ctrl+Shift+R");
    expect(t).toMatch(/firewall|extension/);
  });
  it("says when offline", () => {
    expect(networkErrorText({ offline: true, isAuth: true })).toMatch(/offline/);
  });
  it("warns a write may not have saved", () => {
    expect(networkErrorText({ isGet: false })).toMatch(/may not have been saved/);
  });
  it("words common statuses", () => {
    expect(statusErrorText(429)).toMatch(/Too many attempts/);
    expect(statusErrorText(500)).toMatch(/our side/);
    expect(statusErrorText(405)).toMatch(/out of date/);
    expect(statusErrorText(418)).toBe("Request failed with status 418");
  });
});

describe("apiRequest", () => {
  it("never shows 'Failed to fetch' on sign-in", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = await api.login("a@b.com", "pw").catch((e) => e);
    expect(err.message).not.toMatch(/failed to fetch/i);
    expect(err.message).toMatch(/sign you in/);
    expect(err.code).toBe("network");
  });
  it("uses a friendly line when the server sends no detail, and marks it generic", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 500 })));
    const err = await apiRequest("/things", { method: "POST", body: {} }).catch((e) => e);
    expect(err.message).toMatch(/our side/);
    expect(err.generic).toBe(true);
  });
  it("keeps the server's own message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Wrong password." }), { status: 401 })));
    const err = await api.login("a@b.com", "pw").catch((e) => e);
    expect(err.message).toBe("Wrong password.");
    expect(err.generic).toBe(false);
  });
});
