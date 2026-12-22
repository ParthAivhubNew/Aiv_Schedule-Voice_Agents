import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// The Gmail reader of our own extension (backend/app/partner_kit/extension_linkedin/gmail.js), checked on hand-made pages.
const source = readFileSync(new URL("../../backend/app/partner_kit/extension_linkedin/gmail.js", import.meta.url), "utf8");
const scope = {};
new Function("globalThis", "window", "chrome", "document", source)(scope, scope, undefined, undefined);
const G = scope.OutreachGmail;

const sender = (addr, name) => ({ textContent: name, getAttribute: (k) => ({ email: addr, name })[k] ?? null });
const page = (senders, subject) => ({ querySelectorAll: () => senders, querySelector: () => (subject ? { textContent: subject } : null) });

describe("the Gmail reader", () => {
  it("reads the newest open message's sender and the subject", () => {
    const got = G.readSender(page([sender("Old@Example.com", "Old Person"), sender(" Ann@BrightCafe.co.uk ", "Ann Lee")], " Quick  question "));
    expect(got).toEqual({ kind: "mail", email: "ann@brightcafe.co.uk", name: "Ann Lee", subject: "Quick question" });
  });

  it("reads nothing when no email is open or the address is not one", () => {
    expect(G.readSender(page([], ""))).toBeNull();
    expect(G.readSender(page([sender("not an address", "X")], ""))).toBeNull();
  });

  it("skips your own replies, so a thread shows the other person", () => {
    const thread = page([sender("ann@brightcafe.co.uk", "Ann Lee"), sender("me@acme.co.uk", "Me")], "Hello");
    thread.title = "Hello - me@acme.co.uk - Acme Mail";
    expect(G.readSender(thread).email).toBe("ann@brightcafe.co.uk");
    const sent = page([sender("me@acme.co.uk", "Me")], "Hello");
    sent.title = thread.title;
    expect(G.readSender(sent)).toBeNull();
  });
});
