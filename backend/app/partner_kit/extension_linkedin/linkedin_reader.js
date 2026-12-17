// Reads the LinkedIn profile or company page that is open: text only, from the page as it is shown. The selectors come from Outreach
// as data (rules), with these built-in ones as the fallback, so a LinkedIn page change is fixed without a new extension.
(function (root) {
  "use strict";
  const FALLBACK = {
    person: {
      name: ["main h1", "h1"],
      headline: ["main .text-body-medium.break-words"],
      location: ["main .text-body-small.inline.t-black--light.break-words"],
      company_button: ["main button[aria-label^='Current company']", "main [aria-label^='Current company']"],
      company_link: ["main section a[href*='/company/']"],
      title_from_experience: [],
    },
    company: { name: ["main h1", "h1"], website: ["a[data-test-id='about-us__website']"] },
    search: {
      item: ["li.reusable-search__result-container", "[data-view-name='search-entity-result-universal-template']"],
      link: ["a[href*='/in/']"],
      name: ["a[href*='/in/'] span[aria-hidden='true']"],
      headline: [".entity-result__primary-subtitle"],
      location: [".entity-result__secondary-subtitle"],
    },
  };
  const SEARCH_MAX = 25;
  const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);

  function first(doc, selectors, read) {
    for (const sel of selectors || []) {
      let nodes;
      try { nodes = doc.querySelectorAll(sel); } catch (e) { continue; }
      for (const n of nodes) {
        const v = read(n);
        if (v) return v;
      }
    }
    return "";
  }
  const text = (n) => clip(n.innerText || n.textContent, 300);
  const href = (n) => String(n.getAttribute("href") || "");

  function pageKind(url) {
    try {
      const u = new URL(url);
      if (!/(^|\.)linkedin\.com$/i.test(u.hostname)) return null;
      if (/^\/search\/results\/people\/?$/i.test(u.pathname)) return { kind: "search", url: u.href };
      const m = u.pathname.match(/^\/(in|company)\/([^/?#]+)/i);
      if (!m) return null;
      return { kind: m[1].toLowerCase() === "in" ? "person" : "company", url: "https://www.linkedin.com/" + m[1].toLowerCase() + "/" + m[2] };
    } catch (e) { return null; }
  }

  function titleName(doc) {
    const name = clip(String(doc.title || "").replace(/^\(\d+\+?\)\s*/, "").split(/\s+\|\s+/)[0], 120);
    return /^(linkedin|feed|loading)$/i.test(name) ? "" : name; // a page still loading is titled just "LinkedIn"
  }

  function companyFromButton(label) {
    const m = String(label || "").match(/Current company:\s*(.+?)(?:\.\s*Click|$)/i);
    return m ? clip(m[1], 160) : "";
  }

  function absolute(link) {
    if (!link) return "";
    try { return new URL(link, "https://www.linkedin.com").href.split("?")[0]; } catch (e) { return ""; }
  }

  // LinkedIn changes the address before it redraws the page: a heading that shares no word with the tab title is the last profile's.
  function sameName(a, b) {
    const words = (v) => new Set(String(v || "").toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((w) => w.length > 1));
    const x = words(a);
    for (const w of words(b)) if (x.has(w)) return true;
    return false;
  }

  function titleOnly(doc, page) {
    return { kind: page.kind, url: page.url, name: titleName(doc) || page.name, headline: "", location: "", title: "", company_name: "", company_linkedin: "" };
  }

  function profileUrl(link) {
    const m = absolute(link).match(/^https:\/\/[^/]*linkedin\.com\/in\/([^/?#]+)/i);
    return m ? "https://www.linkedin.com/in/" + m[1] : "";
  }

  // The people listed on a search results page, as shown: name, profile address, headline and place. Results with no profile address
  // (LinkedIn hides some as "LinkedIn Member") are left out.
  function readSearch(doc, url, r) {
    const pick = (field) => (r[field] && r[field].length ? r[field] : FALLBACK.search[field]) || [];
    const people = [];
    const seen = new Set();
    for (const sel of pick("item")) {
      let items;
      try { items = doc.querySelectorAll(sel); } catch (e) { continue; }
      for (const item of items) {
        const link = profileUrl(first(item, pick("link"), href));
        if (!link || seen.has(link.toLowerCase())) continue;
        const name = clip(first(item, pick("name"), text), 120);
        if (!name || /^linkedin member$/i.test(name)) continue;
        seen.add(link.toLowerCase());
        people.push({ url: link, name, headline: clip(first(item, pick("headline"), text), 220), location: clip(first(item, pick("location"), text), 120) });
        if (people.length >= SEARCH_MAX) break;
      }
      if (people.length) break;
    }
    return people.length ? { kind: "search", url, people } : null;
  }

  function readLinkedIn(doc, url, rules) {
    const page = pageKind(url);
    if (!page) return null;
    if (page.kind === "search") return readSearch(doc, page.url, (rules && rules.search) || FALLBACK.search);
    const r = (rules && rules[page.kind]) || FALLBACK[page.kind];
    const pick = (field) => (r[field] && r[field].length ? r[field] : FALLBACK[page.kind][field]) || [];
    if (page.kind === "company") {
      const name = first(doc, pick("name"), text) || titleName(doc);
      if (!name) return null;
      return { kind: "company", url: page.url, name: clip(name, 160), website: clip(first(doc, pick("website"), href), 300) };
    }
    const heading = first(doc, pick("name"), text);
    const fromTitle = titleName(doc);
    const name = heading || fromTitle;
    if (!name) return null;
    const company = first(doc, pick("company_button"), (n) => companyFromButton(n.getAttribute("aria-label")));
    return {
      kind: "person", url: page.url, name: clip(name, 120), mismatch: Boolean(heading && fromTitle && !sameName(heading, fromTitle)),
      headline: clip(first(doc, pick("headline"), text), 220),
      location: clip(first(doc, pick("location"), text), 120),
      title: clip(first(doc, pick("title_from_experience"), text), 160),
      company_name: company,
      company_linkedin: absolute(first(doc, pick("company_link"), href)),
    };
  }

  root.OutreachLinkedIn = { readLinkedIn, readSearch, profileUrl, pageKind, titleName, companyFromButton, sameName, titleOnly };
})(typeof globalThis !== "undefined" ? globalThis : window);
