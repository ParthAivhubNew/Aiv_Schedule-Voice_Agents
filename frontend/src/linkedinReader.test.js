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

describe("a company page's logo", () => {
  it("keeps LinkedIn's own logo address, and nothing from anywhere else", () => {
    const logo = (src) => page("Acme | LinkedIn", { "main h1": [node("Acme")], "main img.org-top-card-primary-content__logo": [node("", { src })] });
    expect(R.readLinkedIn(logo("https://media.licdn.com/dms/image/abc/company-logo_200_200/0"), "https://www.linkedin.com/company/acme/", null).logo)
      .toBe("https://media.licdn.com/dms/image/abc/company-logo_200_200/0");
    expect(R.readLinkedIn(logo("https://evil.example/x.png"), "https://www.linkedin.com/company/acme/", null).logo).toBeUndefined();
    expect(R.readLinkedIn(logo("data:image/gif;base64,R0lGOD"), "https://www.linkedin.com/company/acme/", null).logo).toBeUndefined();
  });
});

describe("reading without LinkedIn's class names", () => {
  const link = (href, opts = {}) => ({
    innerText: opts.text || "", textContent: opts.text || "",
    getAttribute: (k) => ({ href, "aria-label": opts.label || null }[k] ?? null),
    querySelector: (sel) => (sel === "span[aria-hidden='true']" && opts.hidden ? node(opts.hidden) : sel === "img[alt]" && opts.alt ? node("", { alt: opts.alt }) : null),
    closest: (sel) => (sel.startsWith("header") ? (opts.inNav ? {} : null) : opts.card ? { innerText: opts.card } : null),
  });

  it("finds everyone linked on a company's People tab, with a headline from their card", () => {
    const doc = page("AIVHUB LTD: People | LinkedIn", {
      "main h1": [node("AIVHUB LTD")],
      "a[href*='/in/']": [
        link("/in/me-myself/", { text: "Me", inNav: true }),
        link("/in/ritika-g/", { alt: "Ritika Gupta", card: "Ritika Gupta\n· 1st\nSoftware Associate at AIVHUB LTD\nMessage" }),
        link("/in/ritika-g/", { hidden: "Ritika Gupta" }),
        link("https://www.linkedin.com/in/harsh-s?x=1", { text: "View Harshvardhan Singh’s profile", card: "Harshvardhan Singh\nAspiring Software Engineer\nConnect" }),
      ],
    });
    const got = R.readLinkedIn(doc, "https://www.linkedin.com/company/aivhub/people/", null);
    expect(got.people.map((p) => [p.name, p.url, p.headline, p.company_name])).toEqual([
      ["Ritika Gupta", "https://www.linkedin.com/in/ritika-g", "Software Associate at AIVHUB LTD", "AIVHUB LTD"],
      ["Harshvardhan Singh", "https://www.linkedin.com/in/harsh-s", "Aspiring Software Engineer", "AIVHUB LTD"],
    ]);
  });

  it("finds the company's logo by LinkedIn's logo address, preferring the one named after the company", () => {
    const img = (src, alt) => node("", { src, alt });
    const doc = page("AIVHUB LTD | LinkedIn", {
      "main h1": [node("AIVHUB LTD")],
      "main img[src*='company-logo'], img[src*='company-logo']": [
        img("https://media.licdn.com/dms/image/other/company-logo_100_100/0", "Rishabh Software"),
        img("https://media.licdn.com/dms/image/aiv/company-logo_200_200/0", "AIVHUB LTD logo"),
      ],
    });
    expect(R.readLinkedIn(doc, "https://www.linkedin.com/company/aivhub/", null).logo).toBe("https://media.licdn.com/dms/image/aiv/company-logo_200_200/0");
  });
});

describe("a company page's top card", () => {
  it("reads the industry, place, followers, size and tagline shown under the name", () => {
    const h1 = node("MKM Building Supplies");
    h1.closest = () => ({ innerText: "MKM Building Supplies\nThe UK's leading independent builders merchant.\nBuilding Materials · Hull · 51K followers · 1K-5K employees\nFollow\nMessage" });
    const got = R.readLinkedIn(page("MKM | LinkedIn", { "main h1": [h1] }), "https://www.linkedin.com/company/mkm-building-supplies/", null);
    expect(got).toMatchObject({ name: "MKM Building Supplies", industry: "Building Materials", location: "Hull", followers: "51K followers", size: "1K-5K",
      tagline: "The UK's leading independent builders merchant." });
  });

  it("reads the facts when the newer layout puts each on its own line, and the website from the Learn more button", () => {
    const h1 = node("FSB UK");
    h1.closest = () => ({ innerText: "FSB UK\nThe Federation of Small Businesses (FSB) campaigns for the UK's small businesses and self-employed. Non-party political.\nNon-profit Organizations\n·\nLondon\n·\n5.3K followers\n·\n51-200 employees\nFollow\nMessage\nLearn more" });
    const learn = node("Learn more", { href: "https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fwww.fsb.org.uk%2F&urlhash=x" });
    const got = R.readLinkedIn(page("FSB UK | LinkedIn", { "main h1": [h1], "main a[href]": [node("Home", { href: "/company/fsb-uk/" }), learn] }), "https://www.linkedin.com/company/fsb-uk/", null);
    expect(got).toMatchObject({ name: "FSB UK", industry: "Non-profit Organizations", location: "London", followers: "5.3K followers", size: "51-200", website: "https://www.fsb.org.uk/" });
  });

  it("reads the About tab's website, phone, founded, headquarters and overview from the page's words, and drops the tab from the name", () => {
    const main = { innerText: "Overview\nMKM is the UK's largest independent builders merchant with over 100 branches.\nWebsite\nmkmbs.co.uk\nPhone\n01482 000000 Phone number is verified\nIndustry\nBuilding Materials\nCompany size\n1,001-5,000 employees\nHeadquarters\nHull, East Yorkshire\nFounded\n1995\nSpecialties\nTimber, Plumbing" };
    const got = R.readLinkedIn(page("MKM Building Supplies: About | LinkedIn", { main: [main] }), "https://www.linkedin.com/company/mkm-building-supplies/about/", null);
    expect(got).toMatchObject({ name: "MKM Building Supplies", website: "https://mkmbs.co.uk", phone: "01482 000000", industry: "Building Materials", size: "1,001-5,000",
      headquarters: "Hull, East Yorkshire", founded: "1995", specialties: "Timber, Plumbing", overview: "MKM is the UK's largest independent builders merchant with over 100 branches." });
  });
});
