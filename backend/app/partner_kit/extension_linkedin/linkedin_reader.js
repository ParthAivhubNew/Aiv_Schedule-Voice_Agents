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
    company: {
      name: ["main h1", "h1"], website: ["a[data-test-id='about-us__website']"],
      logo: ["main img.org-top-card-primary-content__logo", "main .org-top-card-primary-content__logo-container img", "main img[class*='org-top-card'][class*='logo']"],
    },
    search: {
      item: ["li.reusable-search__result-container", "[data-view-name='search-entity-result-universal-template']"],
      link: ["a[href*='/in/']"],
      name: ["a[href*='/in/'] span[aria-hidden='true']"],
      headline: [".entity-result__primary-subtitle"],
      location: [".entity-result__secondary-subtitle"],
    },
    company_people: {
      item: ["li.org-people-profile-card__profile-card-spacing", ".org-people-profile-card"],
      link: ["a[href*='/in/']"],
      name: [".artdeco-entity-lockup__title", ".org-people-profile-card__profile-title", "a[href*='/in/'] span[aria-hidden='true']", "a[href*='/in/']"],
      headline: [".artdeco-entity-lockup__subtitle", ".lt-line-clamp--multi-line"],
      location: [],
    },
  };
  const EVENTS_MAX = 3;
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
      const staff = u.pathname.match(/^\/company\/([^/?#]+)\/people\/?$/i);
      if (staff) return { kind: "company_people", url: "https://www.linkedin.com/company/" + staff[1] + "/people/" };
      const sales = u.pathname.match(/^\/sales\/(lead|company)\/([^/?#]+)/i);
      if (sales) return { kind: "sales_" + sales[1].toLowerCase(), url: "https://www.linkedin.com/sales/" + sales[1].toLowerCase() + "/" + sales[2] };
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

  // Read by the page's layout, not LinkedIn's class names (which change): the heading's card, the "Contact info" line, and the
  // Experience, Education and About sections by their headings. Used for whatever the rules above did not find.
  const lines = (n) => {
    const out = [];
    for (const l of String((n && (n.innerText || n.textContent)) || "").split("\n")) {
      const v = clip(l, 300);
      if (v && v !== out[out.length - 1]) out.push(v); // LinkedIn repeats each line for screen readers
    }
    return out;
  };
  const NOISE = /^(?:·\s*)?(?:1st|2nd|3rd\+?|he\/him|she\/her|they\/them|·|contact info|message|connect|follow|more|pending|open to|verified)$/i;
  function cleanCompany(v) {
    return clip(String(v || "").replace(/\s+(?:formerly|previously)(?:\s+known\s+as)?\b.*$/i, "").replace(/\s*\((?:formerly|previously)[^)]*\)/gi, "")
      .replace(/\s*\+\s*\d+\s+more$/i, "").replace(/\s+·.*$/, ""), 160);
  }
  function section(doc, title) {
    for (const s of doc.querySelectorAll("main section, section")) {
      const h = s.querySelector("h2");
      if (h && clip(h.innerText || h.textContent, 60).toLowerCase().startsWith(title.toLowerCase())) return s;
    }
    return null;
  }
  function entries(sec, max) {
    if (!sec) return [];
    const out = [];
    for (const li of sec.querySelectorAll("li")) {
      if (li.parentElement && li.parentElement.closest("li") && sec.contains(li.parentElement.closest("li"))) continue; // a role inside a company
      const ls = lines(li).filter((l) => !/^(show all|see more|…see more)/i.test(l));
      if (ls.length < 2) continue;
      out.push({ lines: ls.slice(0, 4), link: absolute(href(li.querySelector("a[href*='/company/'], a[href*='/school/']") || { getAttribute: () => "" })) });
      if (out.length >= max) break;
    }
    return out;
  }
  // The name on the page: the heading, or (in layouts with no h1) the first small element whose text is the name from the tab title.
  function nameNode(doc, name) {
    const h1 = doc.querySelector("main h1") || doc.querySelector("h1");
    if (h1 || !name) return h1;
    const root = doc.querySelector("main") || doc.body;
    for (const n of root.querySelectorAll("h1, h2, h3, p, span, a, div")) {
      const t = clip(n.textContent, 160);
      if (n.childElementCount <= 3 && t.length <= name.length + 3 && sameName(t, name)) return n;
    }
    return null;
  }

  function fromLayout(doc, name) {
    let box = nameNode(doc, name);
    for (let i = 0; box && i < 10 && box.parentElement; i++) {
      box = box.parentElement;
      if (box.tagName === "SECTION" || /contact info/i.test(box.innerText || box.textContent || "")) break; // the top card
    }
    const top = box ? lines(box) : [];
    const at = top.findIndex((l) => sameName(l, name));
    const after = top.slice(at + 1).filter((l) => !NOISE.test(l) && !sameName(l, name) && !/^\d+\+?\s+(connections|followers)/i.test(l) && !/mutual connection/i.test(l));
    const contact = top.findIndex((l) => /contact info/i.test(l));
    let location = contact > 0 ? clip(top[contact].replace(/·?\s*contact info/i, "").replace(/·\s*$/, ""), 120) : "";
    if (!location && contact > 0) location = clip(top[contact - 1], 120);
    if (!/\p{L}/u.test(location)) location = "";
    const companyNode = box && box.querySelector("[aria-label^='Current company'], a[href*='/company/']");
    let company = companyNode ? companyFromButton(companyNode.getAttribute("aria-label")) || clip(companyNode.innerText || companyNode.textContent, 160) : "";
    const usable = after.filter((l) => l !== location && !/contact info/i.test(l) && l !== company);
    const headline = usable.find((l) => /\s(at|@)\s|\||\s·\s/i.test(l) || l.length >= 25) || usable[0] || ""; // a headline, not a short company label
    const exp = entries(section(doc, "Experience"), 3).map((e) => ({ title: e.lines[0], company: cleanCompany(e.lines[1]), when: e.lines[2] || "", link: e.link }));
    const edu = entries(section(doc, "Education"), 2).map((e) => ({ school: e.lines[0], detail: e.lines[1] || "", link: e.link }));
    const aboutSec = section(doc, "About");
    const about = aboutSec ? clip(lines(aboutSec).filter((l) => !/^about/i.test(l)).join(" ").replace(/…?\s*see more$/i, ""), 2000) : "";
    if (!company && exp[0]) company = exp[0].company;
    if (!company) { const m = headline.match(/\bat\s+(.+)$/i); if (m) company = m[1]; }
    return { headline: clip(headline, 220), location, company: cleanCompany(company), experience: exp, education: edu, about,
      company_link: (exp[0] && exp[0].link) || absolute(companyNode && href(companyNode)) };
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
  function readSearch(doc, url, r, fallback) {
    const base = fallback || FALLBACK.search;
    const pick = (field) => (r[field] && r[field].length ? r[field] : base[field]) || [];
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

  // Sales Navigator: its pages carry no public profile address in the page address. When the page links one, the person is read as a
  // normal profile; otherwise only the name, title and company are handed over, and the panel shows the company.
  function readSales(doc, page) {
    const pickText = (sels) => clip(first(doc, sels, text), 160);
    if (page.kind === "sales_company") {
      const name = pickText(['[data-anonymize="company-name"]', "h1"]) || titleName(doc);
      if (!name) return null;
      let website = "";
      for (const a of doc.querySelectorAll('a[href^="http"]')) {
        try { const u = new URL(a.href); if (!/(^|\.)(linkedin|licdn)\.com$/i.test(u.hostname)) { website = u.origin; break; } } catch (e) { /* skip */ }
      }
      return { kind: "sales_company", url: page.url, name, website };
    }
    const name = pickText(['[data-anonymize="person-name"]', "h1"]) || titleName(doc);
    if (!name) return null;
    const title = pickText(['[data-anonymize="job-title"]']);
    const company = cleanCompany(pickText(['[data-anonymize="company-name"]']));
    const location = pickText(['[data-anonymize="location"]']);
    const publicUrl = profileUrl(first(doc, ['a[href*="linkedin.com/in/"]', 'a[href^="/in/"]'], href));
    const headline = [title, company].filter(Boolean).join(" at ");
    if (publicUrl) return { kind: "person", url: publicUrl, name, headline, location, title, company_name: company, company_linkedin: "", from_sales: true };
    return { kind: "sales_lead", url: page.url, name, headline, location, title, company_name: company };
  }

  function linkedInImage(src) {
    try {
      const u = new URL(String(src || ""));
      return u.protocol === "https:" && /(^|\.)licdn\.com$/i.test(u.hostname) ? u.href : "";
    } catch (e) { return ""; }
  }

  // A company's People tab: the people LinkedIn lists as working there, read like a search page, each with the company's name.
  function readCompanyPeople(doc, page, rules) {
    const company = clip(first(doc, ["main h1", "h1"], text) || titleName(doc).replace(/:\s*people$/i, ""), 160);
    const got = readSearch(doc, page.url, (rules && rules.company_people) || FALLBACK.company_people, FALLBACK.company_people)
      || anyPeople(doc, page.url);
    if (!got) return null;
    for (const p of got.people) p.company_name = company;
    return { ...got, company };
  }

  // Every profile linked on the page, read without relying on LinkedIn's class names: the name from the link (or its picture's alt
  // text), the headline from the first other line of its card. The site's own menus are left out.
  const NOT_HEADLINE = /^(·\s*)?(1st|2nd|3rd\+?|out of network)$|^(connect|message|follow|following|pending|view .*profile|.*degree connection.*)$/i;
  function anyPeople(doc, url) {
    let links = [];
    try { links = doc.querySelectorAll("a[href*='/in/']"); } catch (e) { return null; }
    const found = new Map();
    for (const a of links) {
      if (a.closest && a.closest("header, nav, #global-nav, .global-nav")) continue;
      const link = profileUrl(href(a));
      if (!link) continue;
      const key = link.toLowerCase();
      const hidden = a.querySelector ? a.querySelector("span[aria-hidden='true']") : null;
      const said = /view\s+(.+?)[’']s\s+profile/i.exec(String(a.innerText || a.textContent || "") + " " + String(a.getAttribute("aria-label") || ""));
      const pic = a.querySelector ? a.querySelector("img[alt]") : null;
      const name = clip((hidden && text(hidden)) || (said && said[1]) || String(a.innerText || "").split("\n").map((l) => l.trim()).find((l) => l && !NOT_HEADLINE.test(l))
        || (pic && pic.getAttribute("alt")) || "", 120);
      const had = found.get(key) || { url: link, name: "", headline: "", location: "" };
      if (name && !/^linkedin member$/i.test(name) && name.length > had.name.length && name.split(" ").length <= 8) had.name = name;
      if (!had.headline) {
        const card = (a.closest && a.closest("li, .artdeco-card, article")) || null;
        const lines = card ? String(card.innerText || "").split("\n").map((l) => l.trim()).filter(Boolean) : [];
        had.headline = clip(lines.find((l) => l !== had.name && l !== name && !NOT_HEADLINE.test(l) && l.length > 3 && !sameName(l, had.name || name)) || "", 220);
      }
      found.set(key, had);
    }
    const people = [...found.values()].filter((p) => p.name).slice(0, SEARCH_MAX);
    return people.length ? { kind: "search", url, people } : null;
  }

  // The line under a company's name ("Building Materials · Hull · 51K followers · 1K-5K employees") and its tagline, as shown.
  const COMPANY_TAB = /:\s*(home|about|people|posts|jobs|life|events|overview|insights|videos)\s*$/i;
  function pageLines(doc, limit, whole) {
    let h1 = null, main = null, body = null;
    try { h1 = doc.querySelectorAll("main h1")[0] || doc.querySelectorAll("h1")[0] || null; } catch (e) { /* none */ }
    const box = !whole && h1 && h1.closest ? h1.closest("section") : null;
    try { main = doc.querySelectorAll("main")[0] || null; body = doc.body || null; } catch (e) { /* none */ }
    const src = (box && box.innerText) || (main && main.innerText) || (body && body.innerText) || "";
    return String(src).slice(0, limit || 20000).split("\n").map((l) => l.trim()).filter(Boolean);
  }

  // The About tab's facts as LinkedIn lists them (Website, Phone, Industry, Company size, Headquarters, Founded, Specialties) and the
  // Overview text, read from the words on the page so a class-name change does not break it.
  const ABOUT_KEYS = { website: "website", phone: "phone", industry: "industry", "company size": "size", headquarters: "headquarters", founded: "founded", specialties: "specialties", type: "company_type" };
  function aboutFacts(doc) {
    const lines = pageLines(doc, 40000, true);
    const out = {};
    for (let i = 0; i < lines.length - 1; i++) {
      const key = ABOUT_KEYS[lines[i].toLowerCase()];
      if (key && !out[key]) out[key] = clip(lines[i + 1], key === "specialties" ? 400 : 160);
    }
    if (out.size) out.size = out.size.replace(/\s*employees?.*$/i, "");
    if (out.phone) out.phone = out.phone.replace(/\s*phone number is verified.*$/i, "");
    if (out.website && !/^https?:\/\//i.test(out.website)) out.website = /\./.test(out.website) ? "https://" + out.website.replace(/\s.*$/, "") : "";
    const ov = lines.findIndex((l) => /^overview$/i.test(l));
    if (ov >= 0 && lines[ov + 1] && lines[ov + 1].length > 40) out.overview = clip(lines[ov + 1], 1200);
    return out;
  }

  function topCard(doc, name) {
    const lines = pageLines(doc, 6000);
    const facts = lines.find((l) => /\bfollowers\b/i.test(l) && l.includes("·")) || "";
    const at = lines.indexOf(name);
    const next = at >= 0 ? lines[at + 1] || "" : "";
    const tagline = next && next !== facts && !/^(follow|following|message|visit website|learn more)$/i.test(next) && !/\bfollowers\b/i.test(next) ? next : "";
    let parts = facts.split("·").map((x) => x.trim()).filter(Boolean);
    if (!facts) { // the newer layout puts each fact on its own line, with the dots drawn between them
      const f = lines.findIndex((l, i) => i > at && i < at + 12 && /^[\d.,]+[KM]?\+?\s+followers$/i.test(l));
      if (f > at) parts = lines.slice(Math.max(at + 1, f - 8), f + 4).flatMap((l) => l === tagline ? [] : l.split("·")).map((l) => l.trim())
        .filter((l) => l && l !== tagline && l.length <= 60 && !/^(follow|following|message|visit website|learn more)\b/i.test(l) && !/mutual|connections? (work|follow)/i.test(l));
    }
    const size = parts.find((x) => /employees/i.test(x)) || "";
    const followers = parts.find((x) => /followers/i.test(x)) || "";
    const end = parts.indexOf(size) > -1 ? Math.max(parts.indexOf(size), parts.indexOf(followers)) : parts.indexOf(followers);
    const rest = parts.slice(0, end < 0 ? parts.length : end).filter((x) => x !== size && x !== followers);
    return { industry: clip(rest[0], 120), location: clip(rest[1], 120), followers: clip(followers, 40), size: clip(size.replace(/\s*employees?/i, ""), 40), tagline: clip(tagline, 200) };
  }

  // The company's own logo on its page: LinkedIn serves company logos from licdn.com with "company-logo" in the address. The first one
  // whose picture is labelled with the company's name, else the first in the page (the top card comes before the side lists).
  // The "Visit website" / "Learn more" button under the name: the company's own site (LinkedIn's redirect unwrapped).
  function siteButton(doc) {
    let links = [];
    try { links = doc.querySelectorAll("main a[href]"); } catch (e) { return ""; }
    for (const a of links) {
      if (!/^(visit website|learn more)\b/i.test(String(a.innerText || a.textContent || "").trim())) continue;
      let href = String(a.getAttribute("href") || "");
      try { const u = new URL(href, "https://www.linkedin.com"); href = /linkedin\.com$/i.test(u.hostname) ? u.searchParams.get("url") || "" : u.href; } catch (e) { href = ""; }
      if (/^https?:\/\//i.test(href) && !/linkedin\.com/i.test(href)) return href;
    }
    return "";
  }

  function companyLogo(doc, name, selectors) {
    const own = linkedInImage(first(doc, selectors, (n) => n.getAttribute("src")));
    if (own) return own;
    let imgs = [];
    try { imgs = doc.querySelectorAll("main img[src*='company-logo'], img[src*='company-logo']"); } catch (e) { return ""; }
    const want = String(name || "").toLowerCase().replace(/\b(ltd|limited|plc|llp)\b/g, "").trim();
    let firstOne = "";
    for (const img of imgs) {
      const src = linkedInImage(img.getAttribute("src"));
      if (!src) continue;
      firstOne = firstOne || src;
      const alt = String(img.getAttribute("alt") || "").toLowerCase();
      if (want && alt.includes(want)) return src;
    }
    return firstOne;
  }

  // The events a company page lists (title, when, link), as shown. Only what is on the open page; nothing is clicked.
  function readEvents(doc) {
    const out = [];
    const seen = new Set();
    let links = [];
    try { links = doc.querySelectorAll("main a[href*='/events/']"); } catch (e) { return out; }
    for (const a of links) {
      const url = absolute(href(a)).split("?")[0];
      const title = clip(text(a), 200);
      if (!url || !title || seen.has(url)) continue;
      seen.add(url);
      const card = (a.closest && a.closest("li, article, .artdeco-card")) || null;
      const when = card ? (String(card.innerText || "").split("\n").map((l) => l.trim()).find((l) => /\b(mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b.*\d/i.test(l) && l !== title) || "") : "";
      out.push({ title, when: clip(when, 80), url });
      if (out.length >= EVENTS_MAX) break;
    }
    return out;
  }

  function readLinkedIn(doc, url, rules) {
    const page = pageKind(url);
    if (!page) return null;
    if (page.kind === "search") return readSearch(doc, page.url, (rules && rules.search) || FALLBACK.search);
    if (page.kind === "company_people") return readCompanyPeople(doc, page, rules);
    if (page.kind === "sales_lead" || page.kind === "sales_company") return readSales(doc, page);
    const r = (rules && rules[page.kind]) || FALLBACK[page.kind];
    const pick = (field) => (r[field] && r[field].length ? r[field] : FALLBACK[page.kind][field]) || [];
    if (page.kind === "company") {
      const name = clip(first(doc, pick("name"), text) || titleName(doc).replace(COMPANY_TAB, ""), 160);
      if (!name) return null;
      const about = aboutFacts(doc);
      const out = { kind: "company", url: page.url, name, website: clip(first(doc, pick("website"), href), 300) || about.website || clip(siteButton(doc), 300) };
      delete about.website;
      for (const [k, v] of Object.entries(about)) if (v) out[k] = v;
      const events = readEvents(doc);
      if (events.length) out.events = events;
      const logo = companyLogo(doc, name, pick("logo"));
      for (const [k, v] of Object.entries(topCard(doc, name))) if (v && !out[k]) out[k] = v;
      if (logo) out.logo = logo; // shown in the panel only while this page is open; never sent to Outreach or kept
      return out;
    }
    const heading = first(doc, pick("name"), text);
    const fromTitle = titleName(doc);
    const name = heading || fromTitle;
    if (!name) return null;
    const company = first(doc, pick("company_button"), (n) => companyFromButton(n.getAttribute("aria-label")));
    let laid = { experience: [], education: [], about: "" };
    try { laid = fromLayout(doc, name); } catch (e) { /* the layout read is a fallback only */ }
    const exp0 = laid.experience[0] || {};
    return {
      kind: "person", url: page.url, name: clip(name, 120), mismatch: Boolean(heading && fromTitle && !sameName(heading, fromTitle)),
      headline: clip(first(doc, pick("headline"), text), 220) || laid.headline || "",
      location: clip(first(doc, pick("location"), text), 120) || laid.location || "",
      title: clip(first(doc, pick("title_from_experience"), text), 160) || clip(exp0.title, 160),
      company_name: cleanCompany(company) || laid.company || "",
      company_linkedin: absolute(first(doc, pick("company_link"), href)) || laid.company_link || "",
      experience: laid.experience, education: laid.education, about: laid.about,
    };
  }

  root.OutreachLinkedIn = { readLinkedIn, readSearch, readCompanyPeople, readEvents, readSales, profileUrl, pageKind, titleName, companyFromButton, sameName, titleOnly };
})(typeof globalThis !== "undefined" ? globalThis : window);
