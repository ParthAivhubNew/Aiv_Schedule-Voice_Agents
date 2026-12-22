import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path) => readFileSync(new URL("../../backend/app/partner_kit/" + path, import.meta.url), "utf8");
const scope = {};
new Function("globalThis", read("extension/page_kind.js"))(scope);
const P = scope.OutreachPage;
new Function("OutreachPage", read("extension_linkedin/page_hosts.js"))(P);

describe("what kind of page is open", () => {
  it.each([
    ["https://www.youtube.com/watch?v=1", "hide"], ["https://m.youtube.com/", "hide"], ["https://www.amazon.co.uk/dp/1", "hide"], ["https://x.com/a", "hide"],
    ["https://www.google.co.uk/search?q=dentist", "home"], ["https://docs.google.com/document/d/1", "home"], ["https://claude.ai/new", "home"],
    ["http://localhost:5173/", "home"], ["http://192.168.1.1/", "home"], ["chrome://extensions", "home"], ["", "home"],
    ["https://mail.google.com/mail/u/0/#inbox", "mail"], ["https://calendar.google.com/calendar/u/0/r", "calendar"],
    ["https://www.linkedin.com/feed/", "linkedin"], ["https://acme.lightning.force.com/lightning/r/Contact/1/view", "crm"],
    ["https://www.brightcafe.co.uk/about", "site"], ["https://insightaccountax.com", "site"], ["https://www.hubspot.com/", "site"],
  ])("%s is %s", (url, kind) => expect(P.kind(url)).toBe(kind));

  it("takes a website's name only when its address agrees", () => {
    const name = (url, title, site = "", org = "") => P.companyName({ url, title, site, org });
    expect(name("https://www.brightcafe.co.uk/", "Home | Bright Cafe")).toBe("Bright Cafe");
    expect(name("https://www.smithandjones.co.uk/", "Welcome", "Smith & Jones Ltd")).toBe("Smith & Jones Ltd");
    expect(name("https://www.randomblog.net/post", "Ten tips | Marketing")).toBe("");
    expect(name("https://www.youtube.com/watch?v=1", "A video - YouTube", "YouTube")).toBe("");
  });
});
