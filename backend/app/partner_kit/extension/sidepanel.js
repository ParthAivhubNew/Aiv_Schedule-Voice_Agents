// The Outreach side panel: the same screens a partner embeds, in the browser. Signing in uses Chrome's own sign-in window, so a
// password is only ever typed into Outreach. Switching screens signs in again without asking when Outreach remembers you.
(async function () {
  "use strict";
  const LABELS = { leadgen: "Leads", leads: "Leads", campaigns: "Campaigns", mail: "Mail", voice: "Voice", social: "Social" };
  const cfg = await (await fetch(chrome.runtime.getURL("config.json"))).json();
  const host = String(cfg.host || "").replace(/\/+$/, "");
  if (cfg.tool) { document.body.classList.add("tool"); chrome.storage.local.set({ outreachHost: host }).catch(() => {}); } // the page button stays off our own app
  const frame = document.getElementById("frame");
  const connectBox = document.getElementById("connect");
  const connectText = document.getElementById("connect-text");
  const loading = document.getElementById("loading");
  const connectError = document.getElementById("connect-error");
  let current = "";
  const tokens = {}; // screen -> { token, expires }

  async function api(action, data) {
    const res = await fetch(host + "/api/v1/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plugin: "auth", action, data: { client_id: cfg.clientId, ...data } }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((body.error && body.error.message) || body.message || "Outreach answered " + res.status + ".");
    return body;
  }

  function keep(screen, d) {
    tokens[screen] = { token: d.token, expires: (d.expires_at || 0) * 1000 };
    chrome.storage.session.set({ ["t:" + screen]: tokens[screen] }).catch(() => {});
  }

  async function signIn(screen, interactive) {
    const start = await api("connect", { component: screen, return_url: chrome.identity.getRedirectURL("cb") });
    const done = await chrome.identity.launchWebAuthFlow({ url: host + "/embed/connect?state=" + encodeURIComponent(start.state), interactive });
    const hash = new URLSearchParams(new URL(done).hash.replace(/^#/, ""));
    const code = hash.get("outreach_code") || hash.get("code");
    if (!code) throw new Error("Sign-in did not finish.");
    keep(screen, await api("exchange", { code }));
  }

  async function tokenFor(screen) {
    const have = tokens[screen];
    if (!have) return "";
    if (have.expires - Date.now() > 60000) return have.token;
    try { keep(screen, await api("refresh", { token: have.token })); return tokens[screen].token; } catch (e) { delete tokens[screen]; return ""; }
  }

  function showConnect(message) {
    frame.hidden = true;
    loading.hidden = true;
    connectBox.hidden = false;
    connectText.textContent = "Sign in once to use " + (LABELS[current] || "Outreach") + " from this browser.";
    connectError.textContent = message || "";
  }

  function open(screen) {
    connectBox.hidden = true;
    frame.hidden = false;
    loading.hidden = false;
    frame.src = host + "/embed/" + screen + "?client_id=" + encodeURIComponent(cfg.clientId) + "&ext=1";
  }

  async function choose(screen) {
    current = screen;
    const btns = [...document.querySelectorAll("#tabs button")];
    btns.forEach((b, i) => {
      b.setAttribute("aria-selected", String(b.dataset.screen === screen));
      if (b.dataset.screen === screen) document.getElementById("ind").style.transform = "translateX(" + i * 100 + "%)";
    });
    frame.removeAttribute("src");
    loading.hidden = true;
    if (!(await tokenFor(screen))) {
      try { await signIn(screen, false); } catch (e) { return showConnect(""); } // not remembered yet: ask for a click
    }
    open(screen);
  }

  frame.addEventListener("load", () => { if (frame.getAttribute("src")) loading.hidden = true; });

  window.addEventListener("message", async (ev) => {
    if (ev.source !== frame.contentWindow || ev.origin !== host) return;
    const d = ev.data;
    if (!d || d.source !== "outreach-embed") return;
    const send = (msg) => frame.contentWindow.postMessage({ source: "outreach-loader", ...msg }, host);
    if (d.type === "ready") send({ type: "init", token: await tokenFor(current), appearance: cfg.look && Object.keys(cfg.look).length ? { variables: cfg.look } : undefined });
    else if (d.type === "ready-ui" && pendingFind) { send({ type: "find", company: pendingFind }); pendingFind = ""; }
    else if (d.type === "token-needed") send({ type: "token", token: await tokenFor(current) });
    else if (d.type === "session-ended") { delete tokens[current]; showConnect("Your session ended."); }
    else if (d.type === "error") showConnect(d.message || "Something went wrong.");
  });

  document.getElementById("connect-button").addEventListener("click", async () => {
    connectError.textContent = "";
    try { await signIn(current, true); open(current); } catch (e) { connectError.textContent = e.message || "Could not sign in."; }
  });


  // The company behind this page, from what Outreach already holds (free, nothing searched on the web). It reads and saves through
  // the same /v1/run the partner pages use, with the Leads sign-in; the page's text is only ever shown with textContent.
  // One "api" pass covers every action the card uses: looking the company up, saving it, journeys and calls.
  const cardScreen = (cfg.screens || []).length ? "api" : "";
  const card = document.getElementById("company");
  let cardSeq = 0;
  let cardPage = null;

  async function run(action, data, id, plugin) {
    const token = await tokenFor(cardScreen);
    if (!token) throw Object.assign(new Error("Sign in to see this company."), { signin: true });
    const res = await fetch(host + "/api/v1/run", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify({ plugin: plugin || "leads", action, id, data }),
    });
    const body = await res.json().catch(() => ({}));
    if (res.status === 401) { delete tokens[cardScreen]; throw Object.assign(new Error("Sign in to see this company."), { signin: true }); }
    if (!res.ok) throw new Error((body.error && body.error.message) || body.message || "Outreach answered " + res.status + ".");
    return body;
  }

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  const ICONS = {
    email: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A15 15 0 0 1 3 6a2 2 0 0 1 2-2"/>',
    web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    lead: '<circle cx="10" cy="8" r="4"/><path d="M3 20a7 7 0 0 1 14 0M19 8v6M16 11h6"/>',
    journey: '<circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M8 18h6a4 4 0 0 0 0-8h-4a4 4 0 0 1 0-8h6"/>',
    open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5H5V6h5"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 17l.8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8z"/>',
    check: '<path d="M4 12l5 5L20 6"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    flag: '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
  };
  function icon(name, size) {
    const s = size || 18;
    const t = document.createElement("template");
    t.innerHTML = '<svg width="' + s + '" height="' + s + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICONS[name] + "</svg>";
    return t.content.firstChild;
  }
  function button(cls, text, iconName) {
    const b = el("button", cls);
    b.type = "button";
    if (iconName) b.append(icon(iconName, 16));
    if (text) b.append(el("span", "", text));
    return b;
  }
  function label(b, text) { b.lastChild.textContent = text; }
  function square(label, iconName) {
    const b = button("co-quiet sq", "", iconName);
    b.setAttribute("aria-label", label);
    b.title = label;
    return b;
  }
  const toastBox = document.getElementById("toast");
  function toast(text) {
    toastBox.textContent = text;
    toastBox.classList.add("on");
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => toastBox.classList.remove("on"), 1400);
  }
  function copyButton(label, value) {
    const b = el("button", "cp");
    b.type = "button";
    b.setAttribute("aria-label", "Copy " + label.toLowerCase());
    b.title = "Copy";
    b.append(icon("copy", 15));
    b.addEventListener("click", () => navigator.clipboard.writeText(typeof value === "function" ? value() : value).then(() => toast(label + " copied")).catch(() => {}));
    return b;
  }
  function initials(name) {
    const words = String(name || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter((w) => w && !/^(ltd|limited|plc|llp|the|and|of)$/i.test(w));
    return (words.length > 1 ? words[0][0] + words[1][0] : (words[0] || "?").slice(0, 2)).toUpperCase();
  }
  const heroMatch = document.getElementById("page-match");
  function hero(name, line, pill, tone) {
    document.getElementById("page-avatar").textContent = initials(name);
    document.getElementById("page-domain").textContent = name || "";
    document.getElementById("page-line").textContent = line || "";
    heroMatch.hidden = !pill;
    heroMatch.className = "match" + (tone ? " " + tone : "");
    heroMatch.querySelector("span").textContent = pill || "";
  }
  function dock(primary, ...rest) {
    const box = el("div", "dock co-actions");
    box.append(...[primary, ...rest].filter(Boolean));
    return box;
  }
  const pageForm = document.getElementById("page-form");
  function fill(...kids) { closeSheet(); card.replaceChildren(...kids); card.hidden = false; }
  function note(text, ...extra) { const box = el("div", "card co-note"); box.append(el("p", "", text), ...extra); fill(box); }

  const sheet = document.getElementById("sheet");
  const sheetDraft = document.getElementById("sheet-draft");
  let sheetRetry = null;
  let typing = 0;
  function closeSheet() { sheet.hidden = true; clearInterval(typing); sheetRetry = null; }
  function sheetBusy() {
    clearInterval(typing);
    sheetDraft.replaceChildren(el("span", "co-meta", "Writing "), el("span", "caret"));
  }
  function sheetText(text, animate) {
    clearInterval(typing);
    if (!animate || matchMedia("(prefers-reduced-motion: reduce)").matches) { sheetDraft.textContent = text; return; }
    let i = 0;
    typing = setInterval(() => {
      i += 2;
      sheetDraft.replaceChildren(text.slice(0, i), el("span", "caret"));
      if (i >= text.length) { clearInterval(typing); sheetDraft.textContent = text; }
    }, 14);
  }
  function openSheet(retry) { sheetRetry = retry; sheet.hidden = false; }
  document.getElementById("sheet-close").addEventListener("click", closeSheet);
  document.getElementById("sheet-again").addEventListener("click", () => { if (sheetRetry) sheetRetry(); });
  document.getElementById("sheet-copy").addEventListener("click", () => navigator.clipboard.writeText(sheetDraft.textContent).then(() => toast("Message copied")).catch(() => {}));

  async function lookupCompany(p, name) {
    if (!cardScreen) return;
    cardPage = p;
    const mine = ++cardSeq;
    pageForm.hidden = false;
    fill(el("div", "card co-note co-wait", "Looking this company up"));
    const domain = (() => { try { return new URL(p.url).hostname; } catch (e) { return ""; } })();
    try {
      if (!(await tokenFor(cardScreen))) { try { await signIn(cardScreen, false); } catch (e) { /* asked for below */ } }
      const out = await run("company.lookup", { domain, name: name || "" });
      if (mine !== cardSeq) return;
      showMatches(out.matches || [], out.matched_by, 0);
    } catch (e) {
      if (mine !== cardSeq) return;
      if (e.signin) {
        const b = el("button", "co-primary", "Sign in");
        b.type = "button";
        b.addEventListener("click", async () => { try { await signIn(cardScreen, true); lookupCompany(p, name); } catch (err) { note(err.message || "Could not sign in."); } });
        note("Sign in to see who is behind this page.", b);
      } else {
        const b = el("button", "co-quiet", "Try again");
        b.type = "button";
        b.addEventListener("click", () => lookupCompany(p, name));
        note(e.message || "Could not look this company up.", b);
      }
    }
  }

  // Our own extension on LinkedIn: the person or company page you opened, from the shared LinkedIn store and what Outreach holds.
  let rulesAsked = false;
  async function keepRules() {
    if (rulesAsked) return;
    rulesAsked = true;
    try { const r = await run("linkedin.rules", {}); if (r && r.person) await chrome.storage.local.set({ linkedinRules: r }); } catch (e) { rulesAsked = false; }
  }

  async function signedInOr(retry) {
    if (await tokenFor(cardScreen)) return true;
    try { await signIn(cardScreen, false); return true; } catch (e) { /* asked for below */ }
    const b = el("button", "co-primary", "Sign in");
    b.type = "button";
    b.addEventListener("click", async () => { try { await signIn(cardScreen, true); retry(); } catch (err) { note(err.message || "Could not sign in."); } });
    note("Sign in to see who this is.", b);
    return false;
  }

  async function lookupLinkedInCompany(p, li) {
    if (!cardScreen) return;
    cardPage = p;
    const mine = ++cardSeq;
    pageForm.hidden = true;
    fill(el("div", "card co-note co-wait", "Looking this company up"));
    try {
      if (!(await signedInOr(() => lookupLinkedInCompany(p, li)))) return;
      keepRules();
      const out = await run("linkedin.company", { url: li.url, name: li.name || "", website: li.website || "" });
      if (mine !== cardSeq) return;
      if ((out.matches || []).length) return showMatches(out.matches, out.matched_by === "linkedin" ? "domain" : out.matched_by, 0);
      lookupCompany(p, li.name || "");
    } catch (e) {
      if (mine === cardSeq) note(e.message || "Could not look this company up.");
    }
  }

  async function lookupPerson(li) {
    if (!cardScreen) return;
    const mine = ++cardSeq;
    pageForm.hidden = true;
    fill(el("div", "card co-note co-wait", "Looking " + (li.name || "this person") + " up"));
    try {
      if (!(await signedInOr(() => lookupPerson(li)))) return;
      keepRules();
      const out = await run("linkedin.person", li);
      if (mine === cardSeq) showPerson(out.person, li);
    } catch (e) {
      if (mine !== cardSeq) return;
      const b = el("button", "co-quiet", "Try again");
      b.type = "button";
      b.addEventListener("click", () => lookupPerson(li));
      note(e.message || "Could not look this person up.", b);
    }
  }

  async function lookupSender(m) {
    if (!cardScreen) return;
    const mine = ++cardSeq;
    pageForm.hidden = true;
    fill(el("div", "card co-note co-wait", "Looking " + (m.name || m.email) + " up"));
    try {
      if (!(await signedInOr(() => lookupSender(m)))) return;
      const out = await run("email.sender", { email: m.email, name: m.name });
      if (mine === cardSeq) showSender(out, m);
    } catch (e) {
      if (mine !== cardSeq) return;
      const b = el("button", "co-quiet", "Try again");
      b.type = "button";
      b.addEventListener("click", () => lookupSender(m));
      note(e.message || "Could not look the sender up.", b);
    }
  }

  function showSender(out, m) {
    const co = out.company;
    hero(m.name || out.email, co ? co.name : out.email, out.opted_out ? "Opted out" : (co ? "Matched by email address" : ""), out.opted_out ? "bad" : "");
    const kids = [];
    if (out.opted_out) kids.push(el("p", "co-err", "Opted out: don't add them to campaigns."));
    const facts = el("dl", "card facts co-facts");
    facts.append(fact("Email", out.email, "mailto:" + out.email));
    if (co) {
      const site = co.website || co.domain || "";
      for (const f of [fact("Company phone", co.phone, co.phone ? "tel:" + co.phone.replace(/\s+/g, "") : ""),
                       fact("Website", site, /^https?:\/\//i.test(site) ? site : (site ? "https://" + site : ""))]) if (f) facts.append(f);
    }
    if (out.saved) facts.append(fact("In your leads", out.saved.name + (out.saved.stage ? " · " + out.saved.stage : ""), "", true));
    for (const j of out.journeys || []) facts.append(fact("Journey", j.name + " · " + j.status, "", true));
    kids.push(facts);
    const slot = el("div", "co-slot");
    let journey = null;
    if (!out.opted_out) {
      journey = button("co-primary", "Add to journey", "journey");
      journey.setAttribute("aria-expanded", "false");
      journey.addEventListener("click", () => {
        const open = journey.getAttribute("aria-expanded") === "true";
        journey.setAttribute("aria-expanded", open ? "false" : "true");
        slot.replaceChildren(...(open ? [] : [journeyPanel({ name: (co && co.name) || (out.saved && out.saved.name) || "", email: out.email, saved: out.saved })]));
      });
    }
    let open = null;
    if (co) {
      open = journey ? square("Open in Leads", "open") : button("co-primary", "Open in Leads", "open");
      open.addEventListener("click", () => openFind(co.name));
    }
    const foot = el("p", "co-foot", co ? "Company matched from their email address." : "Their company isn't known from this address.");
    kids.push(foot, slot);
    if (journey || open) kids.push(dock(journey, open));
    fill(...kids);
  }

  async function lookupSearch(li) {
    if (!cardScreen) return;
    const mine = ++cardSeq;
    pageForm.hidden = true;
    fill(el("div", "card co-note co-wait", "Looking up " + li.people.length + " people"));
    try {
      if (!(await signedInOr(() => lookupSearch(li)))) return;
      keepRules();
      const out = await run("linkedin.search", { url: li.url, people: li.people });
      if (mine === cardSeq) showSearch(out.people || []);
    } catch (e) {
      if (mine !== cardSeq) return;
      const b = el("button", "co-quiet", "Try again");
      b.type = "button";
      b.addEventListener("click", () => lookupSearch(li));
      note(e.message || "Could not look these people up.", b);
    }
  }

  function showSearch(people) {
    const ready = people.filter((pp) => !pp.saved && pp.company_name).length;
    hero(people.length + (people.length === 1 ? " person" : " people") + " on this page", "LinkedIn search", ready + " ready to save", ready ? "" : "warn");
    document.getElementById("page-avatar").textContent = String(people.length);
    const rows = el("div", "card co-search");
    const boxes = [];
    for (const pp of people) {
      const row = el("label", "co-search-row");
      const box = el("input");
      box.type = "checkbox";
      box.value = pp.id;
      box.checked = !pp.saved && !!pp.company_name;
      box.disabled = pp.saved || !pp.company_name;
      boxes.push(box);
      const who = el("span");
      who.append(el("strong", "", pp.name));
      who.append(el("small", "co-meta", [pp.title || pp.headline, pp.company_name].filter(Boolean).join(" · ") || "Company not known yet"));
      if (pp.saved) who.append(el("small", "co-meta", "In your leads"));
      row.append(box, who);
      rows.append(row);
    }
    const listName = el("input", "co-input");
    listName.placeholder = "List name (optional)";
    listName.maxLength = 120;
    const save = button("co-primary", "Save selected as leads", "lead");
    const msg = el("p", "co-msg");
    msg.setAttribute("role", "status");
    save.addEventListener("click", async () => {
      const ids = boxes.filter((b) => b.checked && !b.disabled).map((b) => b.value);
      if (!ids.length) { msg.textContent = "Tick at least one person."; return; }
      save.disabled = true;
      try {
        const r = await run("linkedin.people_save", { ids, list_name: listName.value.trim() });
        msg.textContent = r.added + " saved" + (r.matched ? ", " + r.matched + " already in your leads" : "") + (r.no_company ? ", " + r.no_company + " with no known company" : "") + ".";
        toast(r.added + " saved as leads");
        for (const b of boxes) if (b.checked) { b.checked = false; b.disabled = true; }
      } catch (e) { msg.textContent = e.message || "Could not save."; }
      save.disabled = false;
    });
    const foot = el("p", "co-foot", "Only what this page shows is read. People with no known company can't be saved yet: open their profile to match them.");
    fill(rows, listName, msg, foot, dock(save));
  }

  // Everything useful the reader picked up from the profile you have open, as shown there (text only).
  function pageDetails(li) {
    if (!li) return null;
    const box = el("section", "card co-panel co-seen");
    box.append(el("h3", "", "From their profile"));
    const row = (label, value) => { if (!value) return; const d = el("div", "seen-row"); d.append(el("small", "", label), el("p", "", value)); box.append(d); };
    row("Headline", li.headline);
    row("Location", li.location);
    const exp = (li.experience || []).filter((e) => e && e.title);
    if (exp.length) {
      const d = el("div", "seen-row");
      d.append(el("small", "", "Experience"));
      const ul = el("ul");
      for (const e of exp) { const item = el("li"); item.append(el("strong", "", e.title), el("span", "", [e.company, e.when].filter(Boolean).join(" · "))); ul.append(item); }
      d.append(ul);
      box.append(d);
    }
    const edu = (li.education || []).filter((e) => e && e.school);
    if (edu.length) row("Education", edu.map((e) => [e.school, e.detail].filter(Boolean).join(", ")).join("; "));
    row("About", li.about);
    return box.childElementCount > 1 ? box : null;
  }

  function showPerson(pp, li) {
    const co = pp.company || null;
    const role = [pp.title, co ? co.name : pp.company_name].filter(Boolean).join(" · ") || li.headline || "";
    const place = String(pp.location || "").split(",").slice(0, 1).join("").trim();
    hero(pp.name || li.name || "", role, co ? "Matched" + (place ? " · " + place : "") : "From this page", co ? "" : "warn");
    const taskBox = el("div", "co-tasks");
    const kids = [taskBox];
    if (cfg.tool && co) kids.unshift(switcher("person", null, () => showMatches([co], "domain", 0, () => showPerson(pp, li))));
    loadTasks(taskBox, li);
    const facts = el("dl", "card facts co-facts");
    const emailRow = el("div", "fact");
    const emailCell = el("dd");
    const emailWrap = el("div", "fv");
    emailWrap.append(el("dt", "", "Email"), emailCell);
    emailRow.append(icon("email"), emailWrap);
    const drawEmail = () => {
      emailCell.replaceChildren();
      emailRow.querySelector(".cp")?.remove();
      if (pp.email) {
        const a = el("a", "", pp.email);
        a.href = "mailto:" + pp.email;
        emailCell.append(a);
        emailRow.append(copyButton("Email", pp.email));
        if (cfg.tool && co && co.saved && co.saved.id) emailRow.append(flagButton("email", pp.email, co.saved.id));
      } else if (pp.email_missed) {
        emailCell.append("No email found");
      } else if (pp.can_find_email) {
        const find = el("button", "co-quiet", "Find email");
        find.type = "button";
        find.title = "Looks for their work email. Credits are used only if one is found.";
        find.addEventListener("click", async () => {
          find.disabled = true; find.textContent = "Looking";
          try {
            const r = await run("linkedin.person_email", {}, pp.id);
            if (r.found) pp.email = r.email; else pp.email_missed = true;
            drawEmail();
            if (!r.found && r.detail) emailCell.append(el("small", "co-msg", " " + r.detail));
          } catch (e) { find.disabled = false; find.textContent = "Find email"; emailCell.append(el("p", "co-err", e.message || "Could not look.")); }
        });
        emailCell.append(find);
      } else {
        emailCell.append("Company not known yet");
      }
    };
    drawEmail();
    facts.append(emailRow);
    if (co) {
      const site = co.website || co.domain || "";
      for (const f of [
        fact("Company phone", co.phone, co.phone ? "tel:" + co.phone.replace(/\s+/g, "") : ""),
        fact("Website", site, /^https?:\/\//i.test(site) ? site : (site ? "https://" + site : "")),
      ]) if (f) facts.append(f);
    }
    kids.push(facts);
    const seen = pageDetails(li);
    if (seen) kids.push(seen);
    if (cfg.tool && co) kids.push(recordBox(co));
    const saved = co && co.saved;
    const save = button("co-primary", saved ? "In your leads" : "Save as lead", "lead");
    save.disabled = !!saved || !(co || pp.company_name);
    const foot = el("p", "co-foot", co ? "Company matched from their profile." : "Their company isn't in Outreach yet.");
    save.addEventListener("click", async () => {
      save.disabled = true; label(save, "Saving");
      try {
        const out = await run("linkedin.person_save", {}, pp.id);
        label(save, "In your leads");
        toast("Saved as lead");
        if (co) co.saved = out.saved;
        if (out.saved && out.saved.id) { slot.after(listPicker(out.saved.id)); afterSave(out.saved.id); }
      } catch (e) { save.disabled = false; label(save, "Save as lead"); foot.after(el("p", "co-err", e.message || "Could not save.")); }
    });
    const slot = el("div", "co-slot");
    const asCompany = () => ({ name: co ? co.name : pp.company_name, email: pp.email || "", phone: co ? co.phone : "", saved: co && co.saved });
    const squares = [];
    const toggle = (btn, build) => btn.addEventListener("click", () => {
      if (btn.getAttribute("aria-expanded") === "true") { btn.setAttribute("aria-expanded", "false"); slot.replaceChildren(); return; }
      for (const b of squares) if (b.hasAttribute("aria-expanded")) b.setAttribute("aria-expanded", "false");
      btn.setAttribute("aria-expanded", "true");
      slot.replaceChildren(build(asCompany()));
    });
    const journey = square("Add to journey", "journey");
    journey.setAttribute("aria-expanded", "false");
    toggle(journey, journeyPanel);
    squares.push(journey);
    if (co && co.phone) {
      const call = square("Call company", "phone");
      call.setAttribute("aria-expanded", "false");
      toggle(call, callPanel);
      squares.push(call);
    }
    if (co) {
      const open = square("Open in Leads", "open");
      open.addEventListener("click", () => openFind(co.name));
      squares.push(open);
    }
    kids.push(foot, slot);
    if (saved && saved.id) kids.push(listPicker(saved.id));
    kids.push(dock(save, ...squares));
    fill(...kids);
  }

  async function loadTasks(box, li) {
    let tasks = [];
    try { tasks = (await run("linkedin.tasks", { url: li.url })).tasks || []; } catch (e) { return; }
    box.replaceChildren();
    for (const t of tasks) box.append(taskCard(t, li, box));
  }

  function taskCard(t, li, box) {
    const card = el("article", "card task");
    const h = el("h3");
    const titles = el("span", "", "Due: " + t.title);
    if (t.journey) titles.append(el("small", "", t.journey));
    h.append(icon("clock"), titles);
    card.append(h);
    let draft = (t.notes || "").split("\n\n")[0];
    const writes = t.linkedin_action && t.linkedin_action !== "view";
    if (!writes && draft) card.append(el("p", "co-task-text", draft));
    const row = el("div", "row");
    if (writes) {
      const write = button("co-quiet", draft ? "See draft" : "Write it for me", "spark");
      write.title = "Writes the text from your business profile and this page. You send it yourself.";
      const again = async () => {
        openSheet(again);
        sheetBusy();
        try {
          const r = await run("linkedin.task_draft", { page: li }, t.id);
          if (r.text) { draft = r.text; sheetText(r.text, true); label(write, "See draft"); }
          else sheetDraft.replaceChildren(el("p", "co-err", r.reason || "No text could be written."));
        } catch (e) { sheetDraft.replaceChildren(el("p", "co-err", e.message || "Could not write it.")); }
      };
      write.addEventListener("click", () => {
        if (!draft) return again();
        openSheet(again);
        sheetText(draft, false);
      });
      row.append(write);
    }
    for (const [status, word] of [["done", "Mark done"], ["skipped", "Skip"]]) {
      const b = button(status === "done" ? "co-primary" : "co-quiet", word);
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          await run("linkedin.task_done", { status }, t.id);
          closeSheet();
          const done = el("div", "done");
          done.append(icon(status === "done" ? "check" : "info"), status === "done" ? "Done. The journey carries on." : "Skipped.");
          card.replaceWith(done);
        } catch (e) { b.disabled = false; card.append(el("p", "co-err", e.message || "Could not save that.")); }
      });
      row.append(b);
    }
    card.append(row);
    return card;
  }

  function fact(label, value, href, plain, flagFor) {
    if (!value) return null;
    const row = el("div", "fact");
    const kind = /email/i.test(label) ? "email" : /phone/i.test(label) ? "phone" : /website/i.test(label) ? "web" : /journey/i.test(label) ? "journey" : "lead";
    const wrap = el("div", "fv");
    const dd = el("dd");
    const shown = kind === "web" ? String(value).replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "") : value;
    if (href) { const a = el("a", "", shown); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; dd.append(a); } else dd.append(value);
    wrap.append(el("dt", "", label), dd);
    row.append(icon(kind), wrap);
    if (!plain) row.append(copyButton(label, value));
    if (flagFor) row.append(flagButton(kind === "phone" ? "phone" : "email", value, flagFor));
    return row;
  }

  // "This is wrong": marks a saved lead's email or phone as not working, for the whole team.
  function flagButton(field, value, accountId) {
    const b = el("button", "cp flag");
    b.type = "button";
    b.title = "Flag as wrong";
    b.setAttribute("aria-label", "Flag the " + field + " as wrong");
    b.append(icon("flag", 15));
    b.addEventListener("click", async () => {
      if (b.classList.contains("sure")) {
        b.disabled = true;
        try { await run("lead.flag", { account_id: accountId, field, value }); b.classList.add("done"); b.title = "Flagged as wrong"; toast("Flagged as wrong"); }
        catch (e) { b.disabled = false; toast(e.message || "Could not flag it"); }
        return;
      }
      b.classList.add("sure");
      b.title = "Click again to flag it as wrong";
      toast("Click the flag again to report it as wrong");
      setTimeout(() => b.classList.remove("sure"), 4000);
    });
    return b;
  }

  async function afterSave(leadId) {
    const s = await chrome.storage.local.get("defaultList").catch(() => ({}));
    if (!leadId || !s.defaultList || !s.defaultList.id) return;
    try { await run("list.edit", { add: [leadId] }, s.defaultList.id); toast("Saved to " + s.defaultList.name); } catch (e) { /* the list may be gone: the lead stays saved */ }
  }

  function switcher(active, toPerson, toCompany) {
    const box = el("div", "seg");
    box.setAttribute("role", "tablist");
    for (const [key, word, go] of [["person", "Person", toPerson], ["company", "Company", toCompany]]) {
      const b = el("button", "", word);
      b.type = "button";
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", String(key === active));
      if (key !== active && go) b.addEventListener("click", go);
      box.append(b);
    }
    return box;
  }

  function aboutCompany(m) {
    const box = el("section", "card co-panel co-seen");
    box.append(el("h3", "", "About the company"));
    const row = (k, v) => { if (!v) return; const d = el("div", "seen-row"); d.append(el("small", "", k), el("p", "", v)); box.append(d); };
    row("About", m.about);
    row("Industry", m.industry);
    row("Size", m.size);
    row("Founded", m.founded);
    row("Company number", m.registration_number);
    row("Address", m.address);
    return box.childElementCount > 1 ? box : null;
  }

  const WHEN = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  function ago(iso) {
    const s = (Date.parse(iso) - Date.now()) / 1000;
    if (!isFinite(s)) return "";
    for (const [unit, n] of [["year", 31536000], ["month", 2592000], ["day", 86400], ["hour", 3600], ["minute", 60]]) if (Math.abs(s) >= n) return WHEN.format(Math.round(s / n), unit);
    return "just now";
  }

  function fold(title, count, open) {
    const d = el("details", "card fold");
    d.open = !!open;
    const sum = el("summary");
    sum.append(el("span", "", title));
    if (count !== undefined) sum.append(el("small", "", String(count)));
    d.append(sum);
    return d;
  }

  // What your team holds on this company (our own build): fit, record, notes, activity, the people there and your CRM.
  function recordBox(m) {
    const box = el("div", "co-record");
    if (!m || !(m.id || (m.saved && m.saved.id))) return box;
    box.append(el("div", "card co-note co-wait", "Loading your record"));
    run("lead.record", { company_id: m.id || "", account_id: (m.saved && m.saved.id) || "" }).then((r) => {
      const kids = [];
      if (r.fit || r.record) {
        const fit = el("div", "card fitline");
        if (r.fit) {
          const tone = r.fit.score >= 70 ? "" : r.fit.score >= 40 ? " warn" : " bad";
          fit.append(el("span", "score" + tone, String(r.fit.score)), el("span", "", "Fit with your ideal customer"));
          if (r.fit.reasons.length) fit.title = r.fit.reasons.join("\n");
        }
        if (r.record) fit.append(el("small", "", (r.record === "full" ? "Full" : r.record === "partial" ? "Partial" : "Basic") + " record"));
        kids.push(fit);
      }
      if (r.saved) {
        const rec = el("dl", "card facts co-facts");
        const stage = r.saved.stage.replace(/_/g, " ");
        rec.append(fact("Stage", stage.charAt(0).toUpperCase() + stage.slice(1), "", true));
        rec.append(fact("Lists", r.lists.length ? r.lists.map((l) => l.name).join(", ") : "Not in a list", "", true));
        if (r.journeys.length) rec.append(fact("Journey", r.journeys.map((j) => j.name + " · " + j.status).join(", "), "", true));
        const all = button("co-quiet see-all", "See all in Outreach", "open");
        all.addEventListener("click", openApp);
        kids.push(rec, all);
      }
      const notes = fold("Notes", r.notes.length, r.notes.length > 0);
      const list = el("ul", "plain");
      const noteItem = (n) => { const li = el("li"); li.append(el("p", "", n.text), el("small", "", [n.author_name, ago(n.created_at)].filter(Boolean).join(" · "))); return li; };
      for (const n of r.notes) list.append(noteItem(n));
      const text = el("textarea", "co-input");
      text.placeholder = "Add a note for your team";
      text.maxLength = 2000;
      text.rows = 2;
      const add = el("button", "co-quiet", "Add note");
      add.type = "button";
      add.addEventListener("click", async () => {
        if (!text.value.trim()) return text.focus();
        add.disabled = true;
        try {
          const out = await run("lead.note_add", { company_id: m.id || "", account_id: (m.saved && m.saved.id) || "", text: text.value });
          list.prepend(noteItem(out.note));
          text.value = "";
          notes.querySelector("summary small").textContent = String(list.childElementCount);
          toast("Note added");
        } catch (e) { toast(e.message || "Could not add the note"); }
        add.disabled = false;
      });
      notes.append(list, text, add);
      kids.push(notes);
      if (r.activity.length) {
        const act = fold("Latest activity", r.activity.length, false);
        const ul = el("ul", "plain");
        for (const a of r.activity) { const li = el("li"); li.append(el("p", "", a.summary || a.kind), el("small", "", [a.kind, ago(a.at)].filter(Boolean).join(" · "))); ul.append(li); }
        act.append(ul);
        kids.push(act);
      }
      if (r.colleagues.length) {
        const ppl = fold("People at this company", r.colleagues.length, false);
        const ul = el("ul", "plain people");
        for (const c of r.colleagues) {
          const li = el("li");
          const who = el("div");
          who.append(el("strong", "", c.name), el("small", "", [c.title, c.on_record ? "on the official register" : "seen on LinkedIn"].filter(Boolean).join(" · ")));
          const go = el("button", "co-quiet", c.linkedin_url ? "Open profile" : "Find on LinkedIn");
          go.type = "button";
          go.addEventListener("click", () => chrome.tabs.create({ url: c.linkedin_url || "https://www.linkedin.com/search/results/people/?keywords=" + encodeURIComponent(c.name + " " + (m.name || "")) }).catch(() => {}));
          li.append(who, go);
          ul.append(li);
        }
        ppl.append(ul, el("p", "co-foot", "Open a profile to save that person, add them to a list or a journey."));
        kids.push(ppl);
      }
      if (r.saved && r.crm.length) {
        const row = el("div", "row crm");
        for (const c of r.crm) {
          const b = button("co-quiet", "Send to " + c.name, "open");
          b.addEventListener("click", async () => {
            b.disabled = true; label(b, "Sending");
            try { await run("crm.push", { account_id: r.saved.id, provider: c.provider }); label(b, "Sent to " + c.name); toast("Sent to " + c.name); }
            catch (e) { b.disabled = false; label(b, "Send to " + c.name); toast(e.message || "Could not send it"); }
          });
          row.append(b);
        }
        kids.push(row);
      }
      box.replaceChildren(...kids);
    }).catch((e) => box.replaceChildren(el("p", "co-foot", e.message || "Your record could not be loaded.")));
    return box;
  }

  function showMatches(matches, by, i, back) {
    if (!matches.length) {
      const b = el("button", "co-quiet", "Search in Leads");
      b.type = "button";
      b.addEventListener("click", () => openFind(pageName.value.trim() || (cardPage && companyOf(cardPage)) || ""));
      return note("Outreach has no record of this company yet. Check the name above, or search for it in Leads.", b);
    }
    const m = matches[i];
    pageForm.hidden = true;
    const meta = [m.industry, m.address].filter(Boolean).join(" · ");
    const inactive = m.status && !/^active$/i.test(m.status);
    hero(m.name, meta, m.status || (by === "name" ? "Matched by name" : "Matched by web address"), inactive ? "warn" : (by === "name" && !m.status ? "warn" : ""));
    const facts = el("dl", "card facts co-facts");
    const site = m.website || m.domain || "";
    const flagFor = cfg.tool && m.saved && m.saved.id;
    for (const f of [
      fact("Phone", m.phone, m.phone ? "tel:" + m.phone.replace(/\s+/g, "") : "", false, flagFor),
      fact("Email", m.email, m.email ? "mailto:" + m.email : "", false, flagFor),
      fact("Website", site, /^https?:\/\//i.test(site) ? site : (site ? "https://" + site : "")),
    ]) if (f) facts.append(f);
    const kids = [];
    if (back) kids.push(switcher("company", back, null));
    if (facts.childElementCount) kids.push(facts);
    if (cfg.tool) { const about = aboutCompany(m); if (about) kids.push(about); kids.push(recordBox(m)); }
    else if (m.people && m.people.length) {
      const ul = el("ul", "card co-people");
      for (const x of m.people) { const li = el("li"); li.append(el("span", "", x.name)); if (x.role) li.append(el("small", "", x.role)); ul.append(li); }
      kids.push(el("h2", "co-h", "People on record"), ul);
    }
    const save = button("co-primary", m.saved ? "In your leads" : "Save as lead", "lead");
    save.disabled = !!m.saved;
    save.addEventListener("click", async () => {
      save.disabled = true; label(save, "Saving");
      try {
        const out = await run("lead.add", { leads: [{ name: m.name, website: site, phone: m.phone || "", email: m.email || "", industry: m.industry || "" }] });
        const rows = out.data || [];
        const row = rows.find((x) => String(x.name || "").toLowerCase() === m.name.toLowerCase()) || rows[0];
        m.saved = { id: row ? row.id : "", stage: "" };
        toast("Saved as lead");
        afterSave(m.saved.id);
        showMatches(matches, by, i, back);
      } catch (e) { save.disabled = false; label(save, "Save as lead"); card.append(el("p", "co-err", e.message || "Could not save.")); }
    });
    const open = square("Open in Leads", "open");
    open.addEventListener("click", () => openFind(m.name));
    const slot = el("div", "co-slot");
    const squares = [];
    const toggle = (btn, build) => btn.addEventListener("click", () => {
      if (btn.getAttribute("aria-expanded") === "true") { btn.setAttribute("aria-expanded", "false"); slot.replaceChildren(); return; }
      for (const b of squares) if (b.hasAttribute("aria-expanded")) b.setAttribute("aria-expanded", "false");
      btn.setAttribute("aria-expanded", "true");
      slot.replaceChildren(build(m));
    });
    const journey = square("Add to journey", "journey");
    journey.setAttribute("aria-expanded", "false");
    toggle(journey, journeyPanel);
    squares.push(journey);
    if (m.phone) {
      const call = square("Call", "phone");
      call.setAttribute("aria-expanded", "false");
      toggle(call, callPanel);
      squares.push(call);
    }
    squares.push(open);
    const foot = el("div", "co-foot");
    foot.append(el("span", "", by === "name" ? "Matched by name. Check it is the right company." : "Matched by this page's web address."));
    if (matches.length > 1) {
      const next = el("button", "co-quiet", "Not this one? " + (matches.length - 1) + " more");
      next.type = "button";
      next.addEventListener("click", () => showMatches(matches, by, (i + 1) % matches.length, back));
      foot.append(next);
    }
    const other = el("button", "co-quiet", "Search another name");
    other.type = "button";
    other.addEventListener("click", () => { pageForm.hidden = false; pageName.focus(); });
    foot.append(other);
    kids.push(foot, slot);
    if (m.saved && m.saved.id) kids.push(listPicker(m.saved.id));
    kids.push(dock(save, ...squares));
    fill(...kids);
  }


  const WHY = { invalid: "That email address does not look right.", duplicate: "Already in this journey.", do_not_email: "This address is on your do-not-email list.",
    in_another_journey: "Already in another running journey.", no_contact: "There is no email address to use.", problem: "This company cannot be added right now.", email_bad: "That address cannot receive email." };

  function field(placeholder, value, type) {
    const i = el("input");
    i.type = type || "text";
    i.placeholder = placeholder;
    i.setAttribute("aria-label", placeholder);
    i.value = value || "";
    return i;
  }

  function journeyPanel(m) {
    const box = el("div", "card co-panel");
    const sel = el("select");
    sel.setAttribute("aria-label", "Journey");
    const email = field("Email to use", m.email, "email");
    const go = el("button", "co-primary", "Add");
    go.type = "button";
    go.disabled = true;
    const msg = el("p", "co-msg", "Loading your journeys");
    msg.setAttribute("role", "status");
    box.append(sel, email, go, msg);
    const status = {};
    run("journey.list", {}).then((out) => {
      const list = out.journeys || [];
      if (!list.length) { msg.textContent = "You have no journeys yet. Make one in Leads, then add people here."; sel.hidden = true; email.hidden = true; go.hidden = true; return; }
      for (const j of list) { const o = el("option", "", j.name + (j.status === "running" ? "" : " (" + j.status + ")")); o.value = j.id; sel.append(o); status[j.id] = j.status; }
      go.disabled = false;
      msg.textContent = "";
    }).catch((e) => { msg.textContent = e.message || "Could not load your journeys."; sel.hidden = true; email.hidden = true; go.hidden = true; });
    go.addEventListener("click", async () => {
      go.disabled = true;
      msg.textContent = "Adding";
      try {
        const out = await run("journey.add", { people: [{ email: email.value.trim(), company: m.name, lead_id: (m.saved && m.saved.id) || "" }] }, sel.value);
        if (out.added) msg.textContent = status[sel.value] === "running" ? "Added. It starts with the journey's next step." : "Added. It starts when you start the journey.";
        else { const why = Object.keys(out.skipped || {}).find((k) => out.skipped[k]); msg.textContent = WHY[why] || "Nobody was added."; go.disabled = false; }
      } catch (e) { msg.textContent = e.message || "Could not add."; go.disabled = false; }
    });
    return box;
  }

  function callPanel(m) {
    const box = el("div", "card co-panel");
    box.append(el("p", "co-msg", "The AI assistant will call " + m.phone + " now. This is a real call and uses voice minutes."));
    const goal = field("What should the call achieve? (optional)", "");
    goal.maxLength = 300;
    const go = el("button", "co-primary", "Start call");
    go.type = "button";
    const msg = el("p", "co-msg");
    msg.setAttribute("role", "status");
    box.append(goal, go, msg);
    go.addEventListener("click", async () => {
      go.disabled = true;
      msg.textContent = "Starting the call";
      try {
        await run("call.start", { to: m.phone, lead_name: m.name, goal: goal.value.trim() || undefined, lead_id: (m.saved && m.saved.id) || undefined }, undefined, "voice");
        msg.textContent = "The call has started. Follow it in Voice.";
      } catch (e) { msg.textContent = e.message || "Could not start the call."; go.disabled = false; }
    });
    return box;
  }

  function listPicker(leadId) {
    const box = el("div", "card co-panel co-list");
    const sel = el("select");
    sel.setAttribute("aria-label", "List to add to");
    const add = el("button", "co-quiet", "Add to list");
    add.type = "button";
    add.disabled = true;
    box.append(sel, add);
    run("list.list", {}).then((out) => {
      const lists = out.lists || [];
      if (!lists.length) { box.hidden = true; return; }
      for (const l of lists) { const o = el("option", "", l.name || "Untitled list"); o.value = l.id; sel.append(o); }
      add.disabled = false;
    }).catch(() => { box.hidden = true; });
    add.addEventListener("click", async () => {
      add.disabled = true;
      try { await run("list.edit", { add: [leadId] }, sel.value); add.textContent = "Added"; toast("Added to list"); } catch (e) { add.disabled = false; add.textContent = "Could not add. Try again"; }
    });
    return box;
  }

  function openApp() { chrome.tabs.create({ url: host + "/" }).catch(() => {}); }

  function openFind(company) {
    if (!company) return;
    if (cfg.tool) return openApp(); // our own build: the full app opens in its own tab, never inside the panel
    if ((current === "leadgen" || current === "leads") && !frame.hidden && frame.contentWindow) frame.contentWindow.postMessage({ source: "outreach-loader", type: "find", company }, host);
    else { pendingFind = company; choose((cfg.screens || []).includes("leads") && !(cfg.screens || []).includes("leadgen") ? "leads" : "leadgen"); }
  }

  // The page you were on when you clicked the toolbar button (read by background.js, only then), as a company to look up.
  let pendingFind = "";
  const pageBox = document.getElementById("page");
  const pageName = document.getElementById("page-name");
  const pageClear = document.getElementById("page-clear");
  function onLinkedIn(p) {
    try { const u = new URL(p.url); return /(^|\.)linkedin\.com$/i.test(u.hostname) ? (u.pathname.match(/^\/(in|company)\//i) || [])[1] || "other" : ""; } catch (e) { return ""; }
  }
  function companyOf(p) {
    if (p.selection && p.selection.length <= 80) return p.selection.slice(0, 120);
    const where = onLinkedIn(p);
    if (where) {
      // LinkedIn's tab title is "Name | LinkedIn": the company page's first part is the company; a person's profile names no company.
      const head = String(p.title || "").replace(/^\(\d+\+?\)\s*/, "").split(/\s+\|\s+/)[0].trim();
      return where.toLowerCase() === "company" ? head.slice(0, 120) : "";
    }
    const parts = String(p.site || p.title || "").split(/\s+[|\u2013\u2014-]\s+/).map((x) => x.trim()).filter(Boolean);
    const host = (() => { try { return new URL(p.url).hostname.replace(/^www\./, ""); } catch (e) { return ""; } })();
    return (p.site || parts[parts.length > 1 ? parts.length - 1 : 0] || host).slice(0, 120);
  }
  function showPage(p) {
    if (cfg.tool) {
      const focused = Boolean(p && p.url && (p.linkedin || p.mail)); // a person or email open: only its card, nothing below
      document.body.classList.toggle("card-only", focused);
      if (focused) homeBox.hidden = true; else showHome();
    }
    if (!p || !p.url) { pageBox.hidden = true; pageClear.hidden = true; card.hidden = true; closeSheet(); return; }
    pageBox.hidden = false;
    pageClear.hidden = false;
    const domain = (() => { try { return new URL(p.url).hostname.replace(/^www\./, ""); } catch (e) { return p.url; } })();
    hero(domain, p.title || p.url, "", "");
    document.getElementById("page-avatar").textContent = (domain[0] || "?");
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "person") { pageName.value = ""; return lookupPerson(p.linkedin); }
    if (cfg.linkedin && p.mail) { pageName.value = ""; return lookupSender(p.mail); }
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "search") { pageName.value = ""; return lookupSearch(p.linkedin); }
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "company") { pageName.value = p.linkedin.name || ""; return lookupLinkedInCompany(p, p.linkedin); }
    pageName.value = companyOf(p);
    if (!pageName.value) {
      pageForm.hidden = false;
      return note(onLinkedIn(p) ? "This is a person's profile. Type their company above to look it up." : "Type a company name above to look it up.");
    }
    lookupCompany(p, pageName.value);
  }
  document.getElementById("page-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const company = pageName.value.trim();
    if (!company) return;
    if (cardPage) lookupCompany(cardPage, company);
    if ((current === "leadgen" || current === "leads") && !frame.hidden && frame.contentWindow) frame.contentWindow.postMessage({ source: "outreach-loader", type: "find", company }, host);
    else { pendingFind = company; choose((cfg.screens || []).includes("leads") && !(cfg.screens || []).includes("leadgen") ? "leads" : "leadgen"); }
  });
  pageClear.addEventListener("click", () => { pageBox.hidden = true; pageClear.hidden = true; card.hidden = true; closeSheet(); cardSeq += 1; chrome.storage.session.set({ page: null }).catch(() => {}); });

  // Our own build's home, when no person or email is open: find a saved lead, today's LinkedIn tasks and your newest leads.
  const homeBox = document.getElementById("home");
  let homeSeq = 0;
  function rows(items, draw) {
    const ul = el("ul", "card rows");
    for (const it of items) { const li = el("li"); li.append(draw(it)); ul.append(li); }
    return ul;
  }
  function leadRow(l) {
    const b = el("button");
    b.type = "button";
    const t = el("span");
    t.append(el("strong", "", l.name || "Lead"), el("small", "", [l.industry, l.postcode].filter(Boolean).join(" · ")));
    b.append(t);
    b.addEventListener("click", openApp);
    return b;
  }
  function taskRow(t) {
    const b = el("button");
    b.type = "button";
    const s = el("span");
    s.append(el("strong", "", t.title || "LinkedIn task"), el("small", "", [t.contact, t.journey].filter(Boolean).join(" · ")));
    b.append(s, el("span", "due", t.overdue ? "Overdue" : "Today"));
    b.addEventListener("click", () => { if (t.linkedin_url) chrome.tabs.create({ url: t.linkedin_url }).catch(() => {}); else openApp(); });
    return b;
  }
  // The Outreach button on web pages: on or off everywhere, and the sites where it was hidden with ×.
  async function launcherSettings() {
    const box = el("div", "card co-panel launcher-set");
    const draw = async () => {
      const s = await chrome.storage.local.get(["launcherOff", "launcherHidden", "gmailOff", "defaultList"]).catch(() => ({}));
      const hidden = s.launcherHidden || [];
      const toggle = (on, text, key) => {
        const row = el("label", "set-row");
        const tick = el("input");
        tick.type = "checkbox";
        tick.checked = on;
        tick.addEventListener("change", async () => { await chrome.storage.local.set({ [key]: !tick.checked }); draw(); });
        row.append(tick, el("span", "", text));
        return row;
      };
      const pick = el("label", "set-pick");
      const sel = el("select");
      sel.append(Object.assign(el("option", "", "Don't add to a list"), { value: "" }));
      pick.append(el("span", "", "Put new saves in"), sel);
      run("list.list", {}).then((out) => {
        for (const l of out.lists || []) { const o = el("option", "", l.name || "Untitled list"); o.value = l.id; sel.append(o); }
        sel.value = (s.defaultList && s.defaultList.id) || "";
      }).catch(() => { pick.hidden = true; });
      sel.addEventListener("change", () => {
        const o = sel.selectedOptions[0];
        chrome.storage.local.set({ defaultList: sel.value ? { id: sel.value, name: o.textContent } : null });
        toast(sel.value ? "New saves go to " + o.textContent : "New saves stay out of lists");
      });
      const kids = [el("h3", "", "Settings"), pick, toggle(!s.launcherOff, "Show the Outreach button on web pages", "launcherOff"),
        toggle(!s.gmailOff, "Show who sent the email open in Gmail", "gmailOff")];
      if (hidden.length) {
        const again = el("button", "co-quiet", "Show it again");
        again.type = "button";
        again.addEventListener("click", async () => { await chrome.storage.local.set({ launcherHidden: [] }); draw(); });
        const line = el("p", "set-note", "Hidden on " + hidden.length + (hidden.length === 1 ? " site: " : " sites: ") + hidden.slice(-3).join(", ") + (hidden.length > 3 ? "…" : ""));
        kids.push(line, again);
      }
      kids.push(el("p", "set-note", "Drag the button to move it along either edge. Press × on it to hide it on that site."));
      box.replaceChildren(...kids);
    };
    await draw();
    return box;
  }

  async function showHome() {
    const mine = ++homeSeq;
    homeBox.hidden = false;
    if (!(await tokenFor(cardScreen))) { try { await signIn(cardScreen, false); } catch (e) { /* asked for below */ } }
    if (mine !== homeSeq) return;
    if (!(await tokenFor(cardScreen))) {
      const b = el("button", "co-primary", "Sign in");
      b.type = "button";
      b.addEventListener("click", async () => { try { await signIn(cardScreen, true); showHome(); } catch (err) { msg.textContent = err.message || "Could not sign in."; } });
      const box = el("div", "card co-note");
      const msg = el("p", "", "Sign in with your Outreach account to use it on the pages you open.");
      box.append(msg, b);
      return homeBox.replaceChildren(box);
    }
    const form = el("form");
    const input = el("input");
    input.type = "search";
    input.placeholder = "Search your saved leads";
    input.setAttribute("aria-label", "Search your saved leads");
    const find = el("button", "co-primary", "Find");
    find.type = "submit";
    form.append(input, find);
    const results = el("div");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = input.value.trim();
      if (!q) return results.replaceChildren();
      results.replaceChildren(el("p", "empty", "Searching…"));
      try {
        const out = await run("lead.list", { q, limit: 8 });
        const items = out.data || out.items || [];
        results.replaceChildren(items.length ? rows(items, leadRow) : el("p", "empty", "No saved lead matches “" + q + "”."));
      } catch (err) { results.replaceChildren(el("p", "empty", err.message || "Could not search.")); }
    });
    const tasksBox = el("div", "", "");
    const recentBox = el("div", "", "");
    const open = button("co-quiet open-app", "Open Outreach", "open");
    open.addEventListener("click", openApp);
    homeBox.replaceChildren(form, results, el("h2", "", "Due today"), tasksBox, el("h2", "", "Recent leads"), recentBox, open, await launcherSettings());
    tasksBox.append(el("p", "empty", "Loading…"));
    recentBox.append(el("p", "empty", "Loading…"));
    run("linkedin.tasks_due", {}).then((out) => {
      if (mine !== homeSeq) return;
      const items = out.tasks || [];
      tasksBox.replaceChildren(items.length ? rows(items, taskRow) : el("p", "empty", "Nothing due today."));
    }).catch(() => tasksBox.replaceChildren(el("p", "empty", "Tasks could not be loaded.")));
    run("lead.list", { limit: 5 }).then((out) => {
      if (mine !== homeSeq) return;
      const items = out.data || out.items || [];
      recentBox.replaceChildren(items.length ? rows(items, leadRow) : el("p", "empty", "No saved leads yet. Open a LinkedIn profile or a company's website to save one."));
    }).catch((err) => recentBox.replaceChildren(el("p", "empty", err.message || "Leads could not be loaded.")));
  }
  chrome.storage.onChanged.addListener((changes, area) => { if (area === "session" && changes.page) showPage(changes.page.newValue); });
  const stored = await chrome.storage.session.get(null).catch(() => ({}));
  for (const k of Object.keys(stored)) if (k.startsWith("t:")) tokens[k.slice(2)] = stored[k];
  showPage(stored.page); // after the remembered sign-ins are loaded, so the card doesn't ask to sign in again

  // Our own build: ask the tab you are looking at for its LinkedIn or Gmail page whenever the panel opens or you switch tabs. A tab
  // opened before the extension was installed has no reader yet, so it is added then (only on LinkedIn and Gmail).
  // Any other website (our own build may read all sites): the same few facts the toolbar click reads, so the panel follows your tab.
  function readPageFacts() {
    const meta = (n) => (document.querySelector(`meta[property="${n}"],meta[name="${n}"]`) || {}).content || "";
    const clip = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);
    return { url: location.href.split("#")[0], title: clip(document.title, 200), site: clip(meta("og:site_name"), 120),
      heading: clip((document.querySelector("h1") || {}).innerText, 200), selection: clip(String(getSelection() || ""), 300) };
  }
  async function readOtherPage(tab) {
    if (!cfg.tool || !/^https?:\/\//i.test(tab.url)) return;
    try { if (new URL(tab.url).origin === new URL(host).origin) return; } catch (e) { return; }
    const held = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
    if (held && held.url === tab.url.split("#")[0]) return;
    try {
      const [out] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readPageFacts });
      if (out && out.result) await chrome.storage.session.set({ page: { ...out.result, at: Date.now() } });
    } catch (e) { /* a page Chrome keeps private: nothing to read */ }
  }

  async function readActiveTab() {
    if (!cfg.linkedin) return;
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true }).catch(() => []);
    if (!tab || !tab.url) return;
    const fits = (m) => new RegExp("^" + m.replace(/[.?+^$()|[\]\\]/g, "\\$&").replace(/\*/g, ".*") + "$").test(tab.url);
    const reader = (chrome.runtime.getManifest().content_scripts || []).find((cs) => !cs.js.includes("launcher.js") && (cs.matches || []).some(fits));
    if (!reader) return readOtherPage(tab);
    const li = reader.js.includes("linkedin.js");
    if (li && !/linkedin\.com\/(?:in|company|search\/results\/people)\//i.test(tab.url)) return;
    try {
      await chrome.tabs.sendMessage(tab.id, { type: li ? "linkedin-read-now" : "mail-read-now" });
    } catch (e) {
      if (!/receiving end does not exist/i.test(String(e && e.message))) return;
      await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: reader.js }).catch(() => {});
    }
  }
  if (cfg.linkedin) {
    readActiveTab();
    chrome.tabs.onActivated.addListener(() => { readActiveTab(); });
    chrome.tabs.onUpdated.addListener((id, info, tab) => { if (tab.active && (info.url || info.status === "complete")) readActiveTab(); });
  }

  if (cfg.tool) { // our own build: a tool beside the pages you work on; the full app only ever opens in its own tab
    const openBtn = document.getElementById("open-app");
    openBtn.hidden = false;
    openBtn.addEventListener("click", openApp);
    return;
  }
  const tabs = document.getElementById("tabs");
  for (const screen of (cfg.screens || Object.keys(LABELS)).filter((s) => LABELS[s])) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = LABELS[screen];
    b.dataset.screen = screen;
    b.setAttribute("role", "tab");
    b.addEventListener("click", () => choose(screen));
    tabs.appendChild(b);
  }
  document.getElementById("ind").style.width = "calc((100% - 32px) / " + Math.max(1, tabs.querySelectorAll("button").length) + ")";
  choose((cfg.screens || ["leads"])[0]);
})();
