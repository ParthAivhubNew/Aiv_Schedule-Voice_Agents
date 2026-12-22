(() => {
  const meta = (n) => (document.querySelector(`meta[property="${n}"],meta[name="${n}"]`) || {}).content || "";
  const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);
  const orgs = [];
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const top = JSON.parse(s.textContent);
      for (const x of [].concat(top, (top && top["@graph"]) || [])) {
        if (x && typeof x.name === "string" && /Organization|Business|Corporation|Store|Dentist|Attorney|Restaurant/.test(String(x["@type"]))) orgs.push(x.name);
      }
    } catch (e) { /* not valid JSON */ }
  }
  // UK companies must show their registered number on their site; several different ones means a list, not one company.
  const text = clip(document.body && document.body.innerText, 400000).slice(-20000);
  const numbers = new Set();
  for (const m of text.matchAll(/\b(?:company|registered|registration)\b([^0-9]{0,80}?)\b((?:SC|NI|OC|SO|NC)\d{6}|\d{7,8})\b/gi)) {
    if (/\b(no|number|reg|england|wales|scotland|ireland)\b/i.test(m[1]) && !/charity|vat|phone|tel\b/i.test(m[1])) numbers.add(m[2].toUpperCase().padStart(8, "0"));
  }
  return { url: location.href.split("#")[0], title: clip(document.title, 200), site: clip(meta("og:site_name"), 120), org: clip(orgs[0], 120),
    number: numbers.size === 1 ? [...numbers][0] : "", heading: clip((document.querySelector("h1") || {}).innerText, 200), selection: clip(String(getSelection() || ""), 300) };
})();
