import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// The LinkedIn reader of our own extension (backend/app/partner_kit/extension_linkedin). Checked on hand-made pages: its selectors have
// not been tried on live LinkedIn, and that is not automated on purpose.
const source = readFileSync(new URL("../../backend/app/partner_kit/extension_linkedin/linkedin_reader.js", import.meta.url), "utf8");
const scope = {};
new Function("globalThis", "window", source)(scope, scope);
const R = scope.OutreachLinkedIn;

const node = (text, attrs = {}) => ({ innerText: text, textContent: text, getAttribute: (k) => attrs[k] ?? null });
const page = (title, map) => ({ title, querySelectorAll: (sel) => map[sel] || [] });

describe("the LinkedIn reader", () => {
  it("reads a profile's name, headline, place and current company", () => {
    const doc = page("(3) Ann Lee | LinkedIn", {
      "main h1": [node(" Ann  Lee ")],
      "main .text-body-medium.break-words": [node("Operations Director at Bright Cafe")],
      "main .text-body-small.inline.t-black--light.break-words": [node("Leeds, England, United Kingdom")],
      "main button[aria-label^='Current company']": [node("", { "aria-label": "Current company: Bright Cafe Ltd. Click to skip to experience card" })],
      "main section a[href*='/company/']": [node("", { href: "/company/bright-cafe/?trk=x" })],
    });
    expect(R.readLinkedIn(doc, "https://www.linkedin.com/in/ann-lee/details/", null)).toEqual({
      kind: "person", url: "https://www.linkedin.com/in/ann-lee", name: "Ann Lee", mismatch: false, headline: "Operations Director at Bright Cafe",
      location: "Leeds, England, United Kingdom", title: "", company_name: "Bright Cafe Ltd", company_linkedin: "https://www.linkedin.com/company/bright-cafe/", about: "", experience: [], education: [],
    });
  });

  it("falls back to the tab title when the page's heading is not drawn yet", () => {
    const got = R.readLinkedIn(page("(12) Bob Ray | LinkedIn", {}), "https://www.linkedin.com/in/bob-ray", null);
    expect(got.name).toBe("Bob Ray");
    expect(got.company_name).toBe("");
  });

  it("uses the rules Outreach sends, and its own when a rule is empty", () => {
    const doc = page("x", { ".new-name": [node("Cara Diaz")], "main .text-body-medium.break-words": [node("Founder")] });
    const got = R.readLinkedIn(doc, "https://www.linkedin.com/in/cara", { person: { name: [".new-name"], headline: [] } });
    expect(got.name).toBe("Cara Diaz");
    expect(got.headline).toBe("Founder");
  });

  it("reads a company page and ignores every other LinkedIn page", () => {
    const doc = page("Bright Cafe | LinkedIn", { "main h1": [node("Bright Cafe")], "a[data-test-id='about-us__website']": [node("", { href: "https://brightcafe.co.uk" })] });
    expect(R.readLinkedIn(doc, "https://www.linkedin.com/company/bright-cafe/about/", null)).toEqual({
      kind: "company", url: "https://www.linkedin.com/company/bright-cafe", name: "Bright Cafe", website: "https://brightcafe.co.uk",
    });
    expect(R.readLinkedIn(doc, "https://www.linkedin.com/feed/", null)).toBeNull();
    expect(R.readLinkedIn(doc, "https://example.com/in/ann", null)).toBeNull();
  });

  it("reads the people listed on a search page, leaving out hidden members and repeats", () => {
    const item = (href, name, headline, place) => ({
      querySelectorAll: (sel) => ({
        "a[href*='/in/']": href ? [node(name, { href })] : [],
        "a[href*='/in/'] span[aria-hidden='true']": [node(name)],
        ".entity-result__primary-subtitle": [node(headline)],
        ".entity-result__secondary-subtitle": [node(place)],
      })[sel] || [],
    });
    const doc = page("Search | LinkedIn", { "li.reusable-search__result-container": [
      item("https://www.linkedin.com/in/ann-lee?miniProfileUrn=x", "Ann Lee", "Director at Bright Cafe", "Leeds"),
      item("", "LinkedIn Member", "", ""),
      item("https://www.linkedin.com/search/results/people/headless?id=1", "LinkedIn Member", "", ""),
      item("/in/ann-lee/", "Ann Lee", "Director at Bright Cafe", "Leeds"),
      item("/in/bob-ray/", "Bob Ray", "Owner, Ray Builders", "York"),
    ] });
    const got = R.readLinkedIn(doc, "https://www.linkedin.com/search/results/people/?keywords=director&page=2", null);
    expect(got.kind).toBe("search");
    expect(got.people).toEqual([
      { url: "https://www.linkedin.com/in/ann-lee", name: "Ann Lee", headline: "Director at Bright Cafe", location: "Leeds" },
      { url: "https://www.linkedin.com/in/bob-ray", name: "Bob Ray", headline: "Owner, Ray Builders", location: "York" },
    ]);
    expect(R.readLinkedIn(page("x", {}), "https://www.linkedin.com/search/results/people/", null)).toBeNull();
    expect(R.readLinkedIn(doc, "https://www.linkedin.com/search/results/companies/", null)).toBeNull();
  });

  it("a bad selector in the rules does not stop the read", () => {
    const doc = { title: "Dee Fox | LinkedIn", querySelectorAll: (sel) => { if (sel === ":::") throw new Error("bad"); return []; } };
    expect(R.readLinkedIn(doc, "https://www.linkedin.com/in/dee", { person: { name: [":::"] } }).name).toBe("Dee Fox");
  });

  it("spots the last profile still on screen after the address changed", () => {
    const doc = page("Bob Ray | LinkedIn", { "main h1": [node("Ann Lee")], "main .text-body-medium.break-words": [node("Director at Bright Cafe")] });
    const got = R.readLinkedIn(doc, "https://www.linkedin.com/in/bob-ray", null);
    expect(got.mismatch).toBe(true);
    expect(R.titleOnly(doc, got)).toEqual({ kind: "person", url: "https://www.linkedin.com/in/bob-ray", name: "Bob Ray", headline: "", location: "", title: "", company_name: "", company_linkedin: "" });
    expect(R.readLinkedIn(page("LinkedIn", { "main h1": [node("Ann Lee")] }), "https://www.linkedin.com/in/ann", null).mismatch).toBe(false);
  });
});

describe("a company's LinkedIn People tab and events", () => {
  const card = (name, url, headline) => {
    const link = node(name, { href: url });
    return { querySelectorAll: (sel) => ({ "a[href*='/in/']": [link], ".artdeco-entity-lockup__title": [node(name)], ".artdeco-entity-lockup__subtitle": [node(headline)] }[sel] || []) };
  };

  it("reads everyone listed on the People tab, each with the company's name", () => {
    const doc = page("AIVHUB LTD: People | LinkedIn", {
      "main h1": [node("AIVHUB LTD")],
      "li.org-people-profile-card__profile-card-spacing": [
        card("Ritika Gupta", "/in/ritika-g/", "Software Associate"),
        card("Parth B", "https://www.linkedin.com/in/parth-b?mini=1", "Engineer"),
        card("LinkedIn Member", "/in/hidden/", ""),
      ],
    });
    const got = R.readLinkedIn(doc, "https://www.linkedin.com/company/aivhub/people/?viewAsMember=true", null);
    expect(got.kind).toBe("search");
    expect(got.company).toBe("AIVHUB LTD");
    expect(got.people.map((p) => [p.name, p.url, p.headline, p.company_name])).toEqual([
      ["Ritika Gupta", "https://www.linkedin.com/in/ritika-g", "Software Associate", "AIVHUB LTD"],
      ["Parth B", "https://www.linkedin.com/in/parth-b", "Engineer", "AIVHUB LTD"],
    ]);
  });

  it("lists the events shown on a company page, and adds nothing when there are none", () => {
    const ev = node("Live Dashboard Demos", { href: "/events/12345/?trk=x" });
    ev.closest = () => ({ innerText: "Fri, Oct 22, 3:30 AM - 6:30 AM\nLive Dashboard Demos\n3 interested" });
    const doc = page("AIVHUB LTD | LinkedIn", { "main h1": [node("AIVHUB LTD")], "main a[href*='/events/']": [ev] });
    const got = R.readLinkedIn(doc, "https://www.linkedin.com/company/aivhub/", null);
    expect(got.events).toEqual([{ title: "Live Dashboard Demos", when: "Fri, Oct 22, 3:30 AM - 6:30 AM", url: "https://www.linkedin.com/events/12345/" }]);
    expect(R.readLinkedIn(page("x", { "main h1": [node("Acme")] }), "https://www.linkedin.com/company/acme/", null).events).toBeUndefined();
  });
});
