import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

// The assistant's chat is kept for the whole tab. It must belong to one person: when someone else signs in, it starts empty.
vi.mock("./FindLeadsView", () => ({ asAccount: (x) => x }));

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
const memory = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };

async function signedInAs(id) {
  const { setSession } = await import("../../api/authStore");
  setSession({ access_token: `t${id}`, refresh_token: "r", operator: { id, username: `u${id}` } });
}

describe("the assistant's chat belongs to the person who had it", () => {
  it("keeps the chat through a renewed token, and empties it when someone else signs in", async () => {
    globalThis.window = new EventTarget();
    window.matchMedia = () => ({ matches: false });
    globalThis.sessionStorage = memory();
    globalThis.localStorage = memory();
    vi.resetModules();
    await signedInAs(1);
    const panel = await import("./AssistantPanel");
    panel.__chatStore("leads").s = { ...panel.__chatStore("leads").s, messages: [{ id: "u1", role: "user", text: "care homes in Leeds" }] };
    expect(panel.assistantHasChat("leads")).toBe(true);

    await signedInAs(1); // the same person, a new token
    expect(panel.assistantHasChat("leads")).toBe(true);

    await signedInAs(2); // someone else in this tab
    expect(panel.assistantHasChat("leads")).toBe(false);
    delete globalThis.window;
  });

  it("opens the list the assistant names, not just the Lists page", () => {
    const leads = read("./LeadGenerationPlugin.jsx");
    expect(leads.split("onOpenList={openList}").length - 1).toBe(2);
    expect(leads).toContain("<ListsView key={listsKey}");
    expect(read("../../hub/GlobalAssistant.jsx")).toContain("pendingList.id = id ? String(id)");
  });
});
