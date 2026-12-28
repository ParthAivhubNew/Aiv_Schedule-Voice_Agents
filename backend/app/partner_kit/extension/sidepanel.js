// The Outreach side panel: the same screens a partner embeds, in the browser. Signing in uses Chrome's own sign-in window, so a
// password is only ever typed into Outreach. Switching screens signs in again without asking when Outreach remembers you.
(async function () {
  "use strict";
  const LABELS = { leadgen: "Leads", leads: "Leads", campaigns: "Campaigns", mail: "Mail", voice: "Voice", social: "Social" };
  const cfg = await (await fetch(chrome.runtime.getURL("config.json"))).json();
  const host = String(cfg.host || "").replace(/\/+$/, "");
  if (cfg.linkedin) await import(chrome.runtime.getURL("page_hosts.js"));
  if (cfg.tool) { document.body.classList.add("tool"); chrome.storage.local.set({ outreachHost: host }).catch(() => {}); } // the page button stays off our own app
  if (cfg.tool) { // nothing is read or sent before the user agrees
    await import(chrome.runtime.getURL("consent.js"));
    await OutreachConsent.ask(host);
    OutreachConsent.reloadWhenWithdrawn();
  }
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
    // Chrome otherwise gives up on a silent sign-in as soon as the page loads, before the page can use the remembered sign-in
    const done = await chrome.identity.launchWebAuthFlow({ url: host + "/embed/connect?state=" + encodeURIComponent(start.state), interactive,
      abortOnLoadForNonInteractive: false, timeoutMsForNonInteractive: 10000 });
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

  async function run(action, data, id, plugin, again) {
    let token = await tokenFor(cardScreen);
    if (!token) { try { await signIn(cardScreen, false); token = await tokenFor(cardScreen); } catch (e) { /* asked for below */ } }
    if (!token) throw Object.assign(new Error("Sign in to see this company."), { signin: true });
    const res = await fetch(host + "/api/v1/run", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify({ plugin: plugin || "leads", action, id, data }),
    });
    const body = await res.json().catch(() => ({}));
    if (res.status === 401) {
      delete tokens[cardScreen];
      if (!again) return run(action, data, id, plugin, true);
      throw Object.assign(new Error("Sign in to see this company."), { signin: true });
    }
    if (!res.ok) throw new Error((body.error && body.error.message) || body.message || "Outreach answered " + res.status + ".");
    return body;
  }

  const RING = '<svg class="ld-ring" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle class="ld-ring-track" cx="12" cy="12" r="9" stroke-width="3"/><circle class="ld-ring-arc" cx="12" cy="12" r="9" stroke-width="3" stroke-linecap="round"/></svg>';
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    if (cls && /(^|\s)co-wait(\s|$)/.test(cls)) { // the app's loading look: a turning ring and growing dots
      const orb = document.createElement("span");
      orb.className = "ld-orb";
      orb.innerHTML = RING;
      const label = document.createElement("span");
      label.className = "ld-label";
      label.textContent = String(text || "Loading").replace(/[\s.…]+$/, "");
      n.replaceChildren(orb, label);
      n.setAttribute("role", "status");
    }
    return n;
  }
  function signInCard(text, done) {
    const box = el("div", "co-signin");
    const mark = el("span", "si-mark");
    const img = el("img");
    img.src = "icons/icon128.png";
    img.alt = "";
    mark.append(img);
    const b = el("button", "co-primary", "Sign in");
    b.type = "button";
    const err = el("p", "co-err");
    err.setAttribute("role", "alert");
    b.addEventListener("click", async () => {
      b.disabled = true;
      err.textContent = "";
      try { await signIn(cardScreen, true); done(); } catch (e) { b.disabled = false; err.textContent = e.message || "Could not sign in."; }
    });
    box.append(mark, el("h2", "", "Sign in to Outreach"), el("p", "", text), b, err, el("small", "", "You sign in on Outreach's own page. Your password never passes through this panel."));
    return box;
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
    pin: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    team: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.2a6.5 6.5 0 0 1 3.5 5.8"/>',
    building: '<rect x="4" y="3" width="11" height="18" rx="1.5"/><path d="M15 9h4a1 1 0 0 1 1 1v11M8 7h3M8 11h3M8 15h3M3 21h18"/>',
    signal: '<path d="M5 20v-4M10 20v-8M15 20V8M20 20V4"/>',
    list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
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
  // Our own logo (from the company's website, through Outreach) first. On the company's LinkedIn page, LinkedIn's own logo when we have
  // none: shown from the open page only, never sent or kept, and never for a company that asked us to remove its logo.
  async function showLogo(companyId) {
    const mine = logoSeq;
    if (!companyId) return;
    const li = linkedInCompanyPage();
    const draw = (src, ok) => {
      if (mine !== logoSeq || !ok.test(src || "")) return;
      const img = el("img");
      img.src = src;
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      const av = document.getElementById("page-avatar");
      const letters = av.textContent;
      img.addEventListener("error", () => { if (mine === logoSeq) { av.classList.remove("logo"); av.textContent = letters; } });
      av.replaceChildren(img);
      av.classList.add("logo");
    };
    let out = null;
    try { out = await run("company.logo", { website: (li && li.website) || "" }, companyId); } catch (e) { /* not reachable: the page's logo below */ }
    if (out && out.blocked) return;
    if (out && out.image) return draw(out.image, /^data:image\//);
    if (li && li.logo) draw(li.logo, /^https:\/\/([a-z0-9-]+\.)*licdn\.com\//i);
  }
  let logoSeq = 0;
  function hero(name, line, pill, tone) {
    const av = document.getElementById("page-avatar");
    logoSeq += 1;
    av.classList.remove("logo");
    av.textContent = initials(name);
    ring(0, 0);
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
  const sheetPlace = document.getElementById("sheet-place");
  const sheetCopy = document.getElementById("sheet-copy");
  let sheetPlacing = null;
  function openSheet(retry, place) {
    sheetRetry = retry;
    sheetPlacing = place || null;
    sheetPlace.hidden = !place;
    document.getElementById("sheet-title").textContent = "Your draft";
    sheetCopy.className = place ? "btn" : "btn p";
    document.getElementById("sheet-note").textContent = place ? "Outreach types it into LinkedIn's box. You read it and press Send yourself." : "Paste it into LinkedIn yourself. Outreach never sends for you.";
    sheet.hidden = false;
  }
  sheetPlace.addEventListener("click", async () => {
    const text = sheetDraft.textContent.trim();
    if (!text || !sheetPlacing) return;
    navigator.clipboard.writeText(text).catch(() => {});
    sheetPlace.disabled = true;
    const how = await sheetPlacing(text).catch(() => "none");
    sheetPlace.disabled = false;
    if (how === "placed") { toast("It's in LinkedIn's box. Read it, then press Send"); closeSheet(); }
    else if (how === "opened") toast("LinkedIn's box is open. The text is copied: paste it in");
    else toast("Couldn't find LinkedIn's button here. The text is copied: paste it in");
  });
  // Asks the LinkedIn tab to open its own box for this profile and type the text in.
  const placeOnLinkedIn = (kind, name) => async (text) => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !/^https:\/\/([a-z]+\.)?linkedin\.com\//i.test(tab.url || "")) return "none";
    return chrome.tabs.sendMessage(tab.id, { type: "linkedin-compose", kind, text, name });
  };
  function linkedInWriter(li) {
    const box = el("div", "row li-write");
    for (const [kind, word] of [["message", "Write a LinkedIn message"], ["connect", "Connection note"]]) {
      const b = button("co-quiet", word, kind === "message" ? "spark" : "lead");
      b.title = kind === "message" ? "Writes a short message from your business profile and this page. You send it yourself." : "Writes a note of up to 300 characters to go with a connection request.";
      const again = async () => {
        openSheet(again, placeOnLinkedIn(kind, li.name || ""));
        document.getElementById("sheet-title").textContent = kind === "message" ? "LinkedIn message" : "Connection note";
        sheetBusy();
        try {
          const r = await run("linkedin.draft", { kind, page: { url: li.url, name: li.name || "", headline: li.headline || "", title: li.title || "",
            company_name: li.company_name || "", company_linkedin: li.company_linkedin || "", location: li.location || "" } });
          if (r.text) sheetText(r.text, true);
          else sheetDraft.replaceChildren(el("p", "co-err", r.reason || "No text could be written."));
        } catch (e) { sheetDraft.replaceChildren(el("p", "co-err", e.message || "Could not write it.")); }
      };
      b.addEventListener("click", again);
      box.append(b);
    }
    return box;
  }
  document.getElementById("sheet-close").addEventListener("click", closeSheet);
  document.getElementById("sheet-again").addEventListener("click", () => { if (sheetRetry) sheetRetry(); });
  document.getElementById("sheet-copy").addEventListener("click", () => navigator.clipboard.writeText(sheetDraft.textContent).then(() => toast("Message copied")).catch(() => {}));

  async function lookupCompany(p, name, typed) {
    if (!cardScreen) return;
    cardPage = p;
    const mine = ++cardSeq;
    pageForm.hidden = false;
    fill(el("div", "card co-note co-wait", "Looking this company up"));
    const domain = typed || OutreachPage.kind(p.url) !== "site" ? "" : OutreachPage.hostOf(p.url);
    try {
      if (!(await tokenFor(cardScreen))) { try { await signIn(cardScreen, false); } catch (e) { /* asked for below */ } }
      const out = await run("company.lookup", { domain, name: name || "", number: (!typed && p.number) || "", loose: typed ? 1 : 0 });
      if (mine !== cardSeq) return;
      showMatches(out.matches || [], out.matched_by, 0);
    } catch (e) {
      if (mine !== cardSeq) return;
      if (e.signin) {
        const b = el("button", "co-primary", "Sign in");
        b.type = "button";
        b.addEventListener("click", async () => { try { await signIn(cardScreen, true); lookupCompany(p, name, typed); } catch (err) { note(err.message || "Could not sign in."); } });
        note("Sign in to see who is behind this page.", b);
      } else {
        const b = el("button", "co-quiet", "Try again");
        b.type = "button";
        b.addEventListener("click", () => lookupCompany(p, name, typed));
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
    fill(signInCard("Sign in to see who this is, what your team knows about them, and what to do next.", retry));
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
      const byName = li.name ? await run("company.lookup", { domain: li.website || "", name: li.name }).catch(() => ({})) : {};
      if (mine !== cardSeq) return;
      if ((byName.matches || []).length) return showMatches(byName.matches, byName.matched_by, 0);
      showLinkedInOnly(li);
    } catch (e) {
      if (mine === cardSeq) note(e.message || "Could not look this company up.");
    }
  }

  // Unknown company: its LinkedIn Home and About facts, laid out like a known company.
  const savedFromLinkedIn = {};
  function showLinkedInOnly(li) {
    const savedId = savedFromLinkedIn[li.url] || "";
    const place = li.headquarters || li.location || "";
    hero(li.name || "This company", [li.industry, place].filter(Boolean).join(" · "), savedId ? "In your leads" : "From its LinkedIn page", savedId ? "" : "warn");
    if (li.logo) {
      const img = el("img");
      img.src = li.logo;
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      const av = document.getElementById("page-avatar");
      const letters = av.textContent;
      img.addEventListener("error", () => { av.classList.remove("logo"); av.textContent = letters; });
      av.replaceChildren(img);
      av.classList.add("logo");
    }
    const site = li.website || "";
    const known = [site, li.phone, li.industry, li.size, li.overview || li.tagline, place, li.founded, li.specialties];
    ring(known.filter(Boolean).length, known.length);
    const m = { id: "", name: li.name, website: site, domain: "", phone: li.phone || "", email: "", industry: li.industry || "",
      saved: savedId ? { id: savedId, stage: "" } : null };
    const kids = [];

    const acts = el("div", "card li-acts");
    const save = button("co-primary", savedId ? "In your leads" : "Save as lead", savedId ? "check" : "lead");
    save.disabled = !!savedId;
    const toList = button("co-quiet", "Add to list", "list");
    toList.setAttribute("aria-expanded", "false");
    const listSlot = el("div", "li-list");
    const saveIt = async () => {
      const out = await run("lead.add", { leads: [{ name: li.name, website: site, phone: li.phone || "", industry: li.industry || "", region: place,
        notes: ["From LinkedIn: " + li.url, li.overview || li.tagline || ""].filter(Boolean).join("\n") }] });
      const rows = out.data || [];
      const row = rows.find((x) => String(x.name || "").toLowerCase() === String(li.name || "").toLowerCase()) || rows[0];
      savedFromLinkedIn[li.url] = (row && row.id) || "saved";
      if (row && row.id) afterSave(row.id);
      return savedFromLinkedIn[li.url];
    };
    save.addEventListener("click", async () => {
      save.disabled = true;
      label(save, "Saving");
      try { await saveIt(); toast("Saved as lead"); showLinkedInOnly(li); }
      catch (e) { save.disabled = false; label(save, "Save as lead"); toast(e.message || "Could not save"); }
    });
    toList.addEventListener("click", async () => {
      if (toList.getAttribute("aria-expanded") === "true") { toList.setAttribute("aria-expanded", "false"); listSlot.replaceChildren(); return; }
      let id = savedFromLinkedIn[li.url] || "";
      if (!id) {
        toList.disabled = true;
        label(toList, "Saving");
        try { id = await saveIt(); toast("Saved as lead"); } catch (e) { toList.disabled = false; label(toList, "Add to list"); return toast(e.message || "Could not save"); }
        save.disabled = true;
        label(save, "In your leads");
        toList.disabled = false;
        label(toList, "Add to list");
      }
      if (id === "saved") return toast("Saved. Open it in Leads to add it to a list");
      toList.setAttribute("aria-expanded", "true");
      listSlot.replaceChildren(listPicker(id));
    });
    acts.append(save, toList);
    acts.append(el("small", "li-src", savedId ? "Saved from its LinkedIn page" : "New to Outreach · read from its LinkedIn page"));
    kids.push(acts, listSlot);

    const sum = el("section", "card li-sum");
    const blurb = li.overview || li.tagline || "";
    if (blurb) {
      const p = el("p", "li-about clamp", blurb);
      sum.append(el("h3", "", "About"), p);
      if (blurb.length > 160) {
        const more = el("button", "li-more", "Show more");
        more.type = "button";
        more.addEventListener("click", () => { const open = p.classList.toggle("clamp"); more.textContent = open ? "Show more" : "Show less"; });
        sum.append(more);
      }
    }
    const tags = String(li.specialties || "").split(/\s*,\s*|\s+and\s+/).map((x) => x.trim()).filter(Boolean);
    if (!tags.length && li.industry) tags.push(li.industry);
    if (tags.length) {
      const chips = el("div", "chips li-tags");
      const shown = 5;
      tags.forEach((t, n) => { const c = el("span", "chip", t); if (n >= shown) c.hidden = true; chips.append(c); });
      if (tags.length > shown) {
        const all = el("button", "chip li-all", "+" + (tags.length - shown) + " more");
        all.type = "button";
        all.addEventListener("click", () => { for (const c of chips.querySelectorAll("[hidden]")) c.hidden = false; all.remove(); });
        chips.append(all);
      }
      sum.append(chips);
    }
    const rows = el("ul", "li-rows");
    const line = (iconName, text, href, extra) => {
      if (!text) return;
      const r = el("li");
      r.append(icon(iconName, 16));
      if (href) { const a = el("a", "", text); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; r.append(a); }
      else r.append(el("span", "", text));
      if (extra) r.append(extra);
      rows.append(r);
    };
    const copy = (value) => {
      const b = el("button", "cp", "");
      b.type = "button";
      b.title = "Copy";
      b.setAttribute("aria-label", "Copy " + value);
      b.append(icon("copy", 15));
      b.addEventListener("click", () => navigator.clipboard.writeText(value).then(() => toast("Copied")).catch(() => {}));
      return b;
    };
    const staffBtn = el("button", "li-view", "View");
    staffBtn.type = "button";
    staffBtn.title = "Opens their People tab on LinkedIn; everyone listed there shows here, ready to save.";
    staffBtn.addEventListener("click", () => chrome.tabs.create({ url: li.url.replace(/\/+$/, "") + "/people/" }).catch(() => {}));
    line("building", li.industry);
    line("pin", place);
    line("team", li.size ? li.size + " employees" : "", "", staffBtn);
    line("signal", li.followers);
    line("web", site.replace(/^https?:\/\//i, "").replace(/\/$/, ""), /^https?:\/\//i.test(site) ? site : (site ? "https://" + site : ""));
    line("phone", li.phone, li.phone ? "tel:" + li.phone.replace(/\s+/g, "") : "", li.phone ? copy(li.phone) : null);
    line("clock", li.founded ? "Founded " + li.founded : "");
    line("info", li.company_type);
    if (rows.childElementCount) sum.append(rows);
    if (!site || !li.phone) {
      const more = el("button", "li-more", "Get " + [!site ? "website" : "", !li.phone ? "phone" : ""].filter(Boolean).join(" and ") + " from their About tab");
      more.type = "button";
      more.title = "Opens the company's About tab on LinkedIn; its details then show here.";
      more.addEventListener("click", () => openHere(li.url.replace(/\/+$/, "") + "/about/"));
      sum.append(more);
    }
    if (sum.childElementCount) kids.push(sum);

    kids.push(peopleFold(m, []));
    const where = { industry: li.industry || "", place };
    if (where.industry) kids.push(similarCompanies(where), similarPeople(m, "", where));
    const news = fold("News", undefined, false);
    const posts = el("a", "co-link", "See their posts on LinkedIn");
    posts.href = li.url.replace(/\/+$/, "") + "/posts/";
    posts.target = "_blank";
    posts.rel = "noopener noreferrer";
    const evs = li.events || [];
    news.append(posts);
    if (evs.length) {
      const ul = el("ul", "plain people");
      for (const e of evs.slice(0, 5)) {
        const r = el("li");
        const who = el("div");
        const a = el("a", "", e.title || "Event");
        if (e.url) { a.href = e.url; a.target = "_blank"; a.rel = "noopener noreferrer"; }
        who.append(a, el("small", "", e.when || ""));
        r.append(who);
        ul.append(r);
      }
      news.append(ul);
    }
    kids.push(news);

    const squares = [];
    const slot = el("div", "co-slot");
    if (savedId) {
      const toggle = (btn, build) => btn.addEventListener("click", () => {
        if (btn.getAttribute("aria-expanded") === "true") { btn.setAttribute("aria-expanded", "false"); slot.replaceChildren(); return; }
        for (const x of squares) x.setAttribute("aria-expanded", "false");
        btn.setAttribute("aria-expanded", "true");
        slot.replaceChildren(build(m));
      });
      const journey = square("Add to journey", "journey");
      journey.setAttribute("aria-expanded", "false");
      toggle(journey, journeyPanel);
      squares.push(journey);
      const write = square("Write an email", "email");
      write.setAttribute("aria-expanded", "false");
      toggle(write, writePanel);
      squares.push(write);
    }
    const find = el("button", "co-quiet", "Search in Leads");
    find.type = "button";
    find.addEventListener("click", () => openFind(li.name || ""));
    kids.push(slot, dock(find, ...squares));
    fill(...kids);
  }

  async function lookupPerson(li) {
    if (!cardScreen) return;
    const mine = ++cardSeq;
    pageForm.hidden = true;
    fill(el("div", "card co-note co-wait", "Looking " + (li.name || "this person") + " up"));
    try {
      if (!(await signedInOr(() => lookupPerson(li)))) return;
      keepRules();
      const { about, experience, education, ...sent } = li; // shown in the panel only
      const out = await run("linkedin.person", sent);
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
    const who = { id: co ? co.id : "", name: (co && co.name) || (out.saved && out.saved.name) || "", email: out.email, contact: m.name || "", saved: out.saved || null, phone: co ? co.phone : "" };
    const toggles = [];
    const toggle = (b, build) => {
      b.setAttribute("aria-expanded", "false");
      b.addEventListener("click", () => {
        const open = b.getAttribute("aria-expanded") === "true";
        for (const x of toggles) x.setAttribute("aria-expanded", "false");
        b.setAttribute("aria-expanded", String(!open));
        slot.replaceChildren(...(open ? [] : [build(who)]));
      });
      toggles.push(b);
      return b;
    };
    let journey = null;
    const squares = [];
    if (!out.opted_out) {
      journey = toggle(button("co-primary", "Add to journey", "journey"), journeyPanel);
      if (cfg.tool) squares.push(toggle(square("Write an email", "email"), writePanel));
    }
    if (cfg.tool && who.saved && who.saved.id) squares.push(toggle(square("Remind me", "clock"), reminderPanel));
    if (co) {
      const open = journey ? square("Open in Leads", "open") : button("co-primary", "Open in Leads", "open");
      open.addEventListener("click", () => openFind(co.name));
      squares.push(open);
    }
    const foot = el("p", "co-foot", co ? "Company matched from their email address." : "Their company isn't known from this address.");
    kids.push(foot, slot);
    if (journey || squares.length) kids.push(dock(journey, ...squares));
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
      if (mine === cardSeq) showSearch(out.people || [], li.company || "");
    } catch (e) {
      if (mine !== cardSeq) return;
      const b = el("button", "co-quiet", "Try again");
      b.type = "button";
      b.addEventListener("click", () => lookupSearch(li));
      note(e.message || "Could not look these people up.", b);
    }
  }

  // "Find" on someone with no LinkedIn profile yet: who we are looking for, kept while they search LinkedIn (15 minutes).
  const FIND_FOR = 15 * 60 * 1000;
  const nameWords = (v) => String(v || "").split(",")[0].toLowerCase().replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter(Boolean);
  function sameName(a, b) {
    const x = nameWords(a), y = nameWords(b);
    return x.length > 1 && y.length > 1 && x[0] === y[0] && x[x.length - 1] === y[y.length - 1];
  }
  async function lookingFor() {
    const f = ((await chrome.storage.session.get("lookingFor").catch(() => ({}))) || {}).lookingFor;
    return f && Date.now() - (f.at || 0) < FIND_FOR ? f : null;
  }
  const openHere = (url) => chrome.tabs.query({ active: true, currentWindow: true })
    .then(([t]) => (t ? chrome.tabs.update(t.id, { url }) : chrome.tabs.create({ url }))).catch(() => {});

  async function findPerson(c, m, btn, row) {
    if (c.linkedin_url) return chrome.tabs.create({ url: c.linkedin_url }).catch(() => {});
    btn.disabled = true;
    btn.textContent = "Looking";
    try {
      const out = await run("person.find", { name: c.name, company_id: m.id });
      const roles = (c.register_roles && c.register_roles.length) ? c.register_roles : (c.on_record && c.title ? [c.title] : []);
      if (out.person && out.person.url) {
        const pp = out.person;
        return showPerson(pp, { kind: "person", url: pp.url, name: pp.name, headline: pp.headline, location: pp.location, title: pp.title,
          company_name: pp.company_name, register_roles: roles });
      }
      row.querySelector(".find-note")?.remove();
      const who = [out.first_name, out.last_name].filter(Boolean).join(" ") || c.name;
      const box = el("div", "find-note");
      box.append(el("p", "", who + " isn't in Outreach yet."));
      if (out.search_url) {
        const go = el("button", "co-quiet", "Search LinkedIn for " + (out.first_name || "them"));
        go.type = "button";
        go.addEventListener("click", async () => {
          await chrome.storage.session.set({ lookingFor: { first: out.first_name, last: out.last_name, company: out.company_name || m.name || "", roles, at: Date.now() } }).catch(() => {});
          openHere(out.search_url);
        });
        box.append(go, el("small", "", "We search their first and last name with the company, then point out the right person here."));
      }
      row.append(box);
    } catch (e) {
      toast(e.message || "Could not look them up");
    }
    btn.disabled = false;
    btn.textContent = "Find";
  }

  function showSearch(people, company) {
    const ready = people.filter((pp) => !pp.saved && pp.company_name).length;
    hero(people.length + (people.length === 1 ? " person" : " people") + " on this page", company ? company + " · People on LinkedIn" : "LinkedIn search", ready + " ready to save", ready ? "" : "warn");
    document.getElementById("page-avatar").textContent = String(people.length);
    const rows = el("div", "card co-search");
    const boxes = [];
    const rowOf = new Map();
    for (const pp of people) {
      const row = el("label", "co-search-row");
      rowOf.set(pp, row);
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
    lookingFor().then((f) => {
      if (!f || !rows.isConnected) return;
      const full = f.first + " " + f.last;
      const hits = people.filter((pp) => sameName(pp.name, full));
      const banner = el("div", "card co-note find-banner");
      if (!hits.length) {
        banner.append(el("p", "", "No one named " + full + " on this page. Check the spelling, or open " + (f.company || "the company") + "'s People tab on LinkedIn."));
        return rows.before(banner);
      }
      banner.append(el("p", "", hits.length === 1 ? "This is likely " + full + (f.company ? " of " + f.company : "") + ". Open their profile to see their details here."
        : hits.length + " people here are called " + full + ". The one at " + (f.company || "their company") + " is the right one."));
      rows.before(banner);
      for (const pp of hits.slice().reverse()) {
        const row = rowOf.get(pp);
        row.classList.add("best");
        if (pp.url) {
          const open = el("button", "co-quiet", "Open profile");
          open.type = "button";
          open.addEventListener("click", (ev) => { ev.preventDefault(); openHere(pp.url); });
          row.append(open);
        }
        rows.prepend(row);
      }
    });
  }

  // Everything useful the reader picked up from the profile you have open, as shown there (text only).
  function pageDetails(li) {
    if (!li) return null;
    const box = el("section", "card co-panel co-seen");
    box.append(el("h3", "", "From their profile"));
    const row = (label, value) => { if (!value) return; const d = el("div", "seen-row"); d.append(el("small", "", label), el("p", "", value)); box.append(d); };
    row("Headline", li.headline);
    if (/\p{L}/u.test(li.location || "")) row("Location", li.location);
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
    if (li.about) {
      const d = el("div", "seen-row");
      const p = el("p", "clamp", li.about);
      d.append(el("small", "", "About"), p);
      if (li.about.length > 220) {
        const more = el("button", "co-link", "Show more");
        more.type = "button";
        more.addEventListener("click", () => { const open = p.classList.toggle("clamp"); more.textContent = open ? "Show more" : "Show less"; });
        d.append(more);
      }
      box.append(d);
    }
    return box.childElementCount > 1 ? box : null;
  }

  function tenure(li, company) {
    const now = ((li && li.experience) || []).find((e) => e && /present|now/i.test(e.when || ""));
    if (!now) return "";
    const y = /(\d+)\s*yrs?/i.exec(now.when), mo = /(\d+)\s*mos?/i.exec(now.when);
    const span = [y ? y[1] + (y[1] === "1" ? " year" : " years") : "", mo ? mo[1] + (mo[1] === "1" ? " month" : " months") : ""].filter(Boolean).join(" ");
    const where = now.company || company;
    return span && where ? span + " at " + where : "";
  }

  // The company tab on a person's profile: their matched company, or a look-up by the company name the profile shows.
  async function companyTab(pp, li) {
    const back = () => showPerson(pp, li);
    const co = pp.company;
    if (co && co.id) return showMatches([co], "domain", 0, back);
    const name = (co && co.name) || pp.company_name || li.company_name || "";
    const host = String(pp.email || "").split("@")[1] || "";
    const domain = /^(gmail|outlook|hotmail|live|yahoo|icloud|me|aol|proton|protonmail)\./i.test(host) ? "" : host;
    const mine = ++cardSeq;
    hero(name || "Their company", "", "", "");
    const none = (text) => {
      const box = el("div", "card co-note");
      const find = el("button", "co-quiet", "Search in Leads");
      find.type = "button";
      find.addEventListener("click", () => openFind(name));
      const other = el("button", "co-quiet", "Search another name");
      other.type = "button";
      other.addEventListener("click", () => { pageName.value = name; pageForm.hidden = false; pageName.focus(); });
      box.append(el("p", "", text), find, other);
      fill(switcher("company", back, null), box);
    };
    if (!name && !domain) return none("Their profile doesn't name a current company.");
    fill(switcher("company", back, null), el("div", "card co-note co-wait", "Looking " + (name || "their company") + " up"));
    try {
      const out = await run("company.lookup", { domain, name });
      if (mine !== cardSeq) return;
      if ((out.matches || []).length) return showMatches(out.matches, out.matched_by, 0, back);
      none(name + " isn't in Outreach yet.");
    } catch (e) { if (mine === cardSeq) none(e.message || "Could not look " + name + " up."); }
  }

  // A short summary of the person from what we hold and what their profile shows: role and time there, place, register roles, email.
  function glance(pp, li, co, place) {
    const box = el("div", "card co-glance");
    const text = el("p");
    box.append(text);
    const company = co ? co.name : pp.company_name || li.company_name || "";
    const role = pp.title || String(li.headline || "").split(/\s+(?:at|@)\s+|\s+\|\s+/)[0];
    const stay = tenure(li, company).replace(/ at .*$/, "");
    const draw = (roles) => {
      const parts = [];
      const lead = [role && company ? role + " at " + company : role || company, stay ? "for " + stay : "", place ? "based in " + place : ""].filter(Boolean).join(", ");
      if (lead) parts.push(lead.charAt(0).toUpperCase() + lead.slice(1) + ".");
      if (roles && roles.length) parts.push("On the official register as " + roles.join(" and ") + ".");
      parts.push(pp.email ? "Work email on file." : pp.email_missed ? "No work email found yet." : pp.can_find_email ? "Their work email can be looked up." : "");
      if (co && co.saved) parts.push("Their company is in your leads.");
      text.textContent = parts.filter(Boolean).join(" ") || "Open their profile on LinkedIn to see more.";
    };
    draw(li.register_roles);
    if (!(li.register_roles && li.register_roles.length)) {
      lookingFor().then((f) => {
        if (!f || !sameName(pp.name || li.name, f.first + " " + f.last)) return;
        draw(f.roles);
        chrome.storage.session.remove("lookingFor").catch(() => {});
      });
    }
    return box;
  }

  function showPerson(pp, li) {
    const co = pp.company || null;
    const role = [pp.title, co ? co.name : pp.company_name].filter(Boolean).join(" · ") || li.headline || "";
    const place = String(pp.location || "").split(",").slice(0, 1).join("").trim();
    hero(pp.name || li.name || "", role, co ? (co.saved ? "In your leads" : "Matched") + (place ? " · " + place : "") : "From this page", co ? "" : "warn");
    const known = [pp.email, pp.phone, pp.title || li.headline, co, pp.location || li.location, (li.experience || []).length, li.about];
    ring(known.filter(Boolean).length, known.length);
    const taskBox = el("div", "co-tasks");
    const kids = [taskBox];
    if (cfg.tool) kids.unshift(switcher("person", null, () => companyTab(pp, li)));
    kids.push(glance(pp, li, co, place));
    if (li.url && /linkedin\.com\/in\//i.test(li.url)) kids.push(linkedInWriter(li));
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
    kids.push(el("h2", "co-h", "Contact"));
    facts.append(emailRow);
    if (cfg.tool) facts.append(phoneRow(pp));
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
    if (cfg.tool && co) kids.push(recordBox(co, pp.title || li.headline || "", true));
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
    const asCompany = () => ({ name: co ? co.name : pp.company_name, email: pp.email || "", phone: co ? co.phone : "", saved: co && co.saved, contact: pp.name || li.name || "" });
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
    if (cfg.tool) {
      const write = square("Write an email", "email");
      write.setAttribute("aria-expanded", "false");
      toggle(write, writePanel);
      squares.push(write);
    }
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

  // The person's own direct or mobile number: asked for once, it arrives a few minutes later; credits only when one arrives.
  function phoneRow(pp) {
    const row = el("div", "fact");
    const cell = el("dd");
    const wrap = el("div", "fv");
    wrap.append(el("dt", "", "Mobile"), cell);
    row.append(icon("phone"), wrap);
    const draw = () => {
      cell.replaceChildren();
      row.querySelector(".cp")?.remove();
      if (pp.phone) {
        const a = el("a", "", pp.phone);
        a.href = "tel:" + pp.phone.replace(/\s+/g, "");
        cell.append(a);
        if (pp.phone_kind) cell.append(el("small", "co-meta", " " + pp.phone_kind.replace(/_/g, " ")));
        row.append(copyButton("Mobile", pp.phone));
      } else if (pp.phone_pending) {
        cell.append(el("span", "co-meta", "Asked. It usually arrives within a few minutes."));
      } else if (pp.phone_missed) {
        cell.append("No number found");
      } else {
        const ask = el("button", "co-quiet", "Find mobile");
        ask.type = "button";
        ask.title = "Asks for their direct or mobile number. Credits are used only if one is found.";
        ask.addEventListener("click", async () => {
          ask.disabled = true; ask.textContent = "Asking";
          try {
            const r = await run("linkedin.person_phone", {}, pp.id);
            if (r.found) { pp.phone = r.phone; pp.phone_kind = r.kind || ""; } else if (r.pending) pp.phone_pending = true; else { pp.phone_missed = true; }
            draw();
            if (!r.found && !r.pending && r.detail) cell.append(el("small", "co-msg", " " + r.detail));
          } catch (e) { ask.disabled = false; ask.textContent = "Find mobile"; cell.append(el("p", "co-err", e.message || "Could not ask.")); }
        });
        cell.append(ask);
      }
    };
    draw();
    return row;
  }

  function reminderPanel(m) {
    const box = el("div", "card co-panel write");
    if (!(m.saved && m.saved.id)) { box.append(el("p", "co-msg", "Save it as a lead first, then set a reminder.")); return box; }
    const what = field("What to do", "Follow up with " + (m.contact || m.name || "them"));
    what.maxLength = 200;
    const when = field("When", "", "datetime-local");
    const d = new Date(Date.now() + 3 * 864e5); d.setHours(9, 30, 0, 0);
    when.value = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    const go = el("button", "co-primary", "Set reminder");
    go.type = "button";
    const msg = el("p", "co-msg");
    go.addEventListener("click", async () => {
      if (!when.value) return when.focus();
      go.disabled = true;
      try {
        await run("lead.followup", { account_id: m.saved.id, due_at: new Date(when.value).toISOString(), what: what.value.trim() });
        msg.textContent = "Set. It shows as the lead's next action in Outreach."; toast("Reminder set");
      } catch (e) { msg.textContent = e.message || "Could not set it."; go.disabled = false; }
    });
    box.append(what, when, go, msg);
    return box;
  }

  function dealPanel(m) {
    const box = el("div", "card co-panel write");
    if (!(m.saved && m.saved.id)) { box.append(el("p", "co-msg", "Save it as a lead first, then open a deal.")); return box; }
    const name = field("Deal name", (m.name || "New deal").slice(0, 160));
    const value = field("Value (£)", "", "number");
    value.min = "0";
    const stage = el("select");
    stage.setAttribute("aria-label", "Stage");
    for (const [v, w] of [["interested", "Interested"], ["meeting", "Meeting booked"], ["won", "Won"], ["lost", "Lost"]]) { const o = el("option", "", w); o.value = v; stage.append(o); }
    const close = field("Expected close date", "", "date");
    const go = el("button", "co-primary", "Open deal");
    go.type = "button";
    const msg = el("p", "co-msg");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        await run("deal.create", { account_id: m.saved.id, name: name.value.trim(), value: Number(value.value || 0), stage: stage.value, close_date: close.value || undefined });
        msg.textContent = "Opened. See it under Leads > Deals."; toast("Deal opened");
      } catch (e) { msg.textContent = e.message || "Could not open it."; go.disabled = false; }
    });
    box.append(name, value, stage, close, go, msg);
    return box;
  }

  // A meeting open in Calendar: who each outside guest is, with a note, a reminder or a deal for each, without leaving the calendar.
  function showMeeting(cal) {
    const guests = cal.guests || [];
    hero(cal.title || "Meeting", cal.when || "Calendar", guests.length + (guests.length === 1 ? " guest" : " guests"), "");
    document.getElementById("page-avatar").textContent = String(guests.length);
    const kids = guests.map((g) => guestCard(g));
    kids.push(el("p", "co-foot", "Only the meeting you have open is read: its title, time and guest addresses."));
    fill(...kids);
  }

  function guestCard(g) {
    const box = el("article", "card guest");
    const head = el("div", "guest-head");
    const who = el("div");
    who.append(el("strong", "", g.name || g.email), el("small", "", g.email));
    head.append(el("span", "avatar-s", initials(g.name || g.email)), who);
    const body = el("div", "guest-body");
    body.append(el("p", "co-meta", "Looking them up…"));
    box.append(head, body);
    run("email.sender", { email: g.email, name: g.name || "" }).then((out) => {
      const co = out.company;
      const m = { id: co ? co.id : "", name: (co && co.name) || (out.saved && out.saved.name) || "", email: g.email, contact: g.name || "",
        saved: out.saved || (co && co.saved) || null, phone: co ? co.phone : "" };
      const line = [co ? co.name : "", out.saved ? "in your leads" + (out.saved.stage ? " · " + out.saved.stage : "") : "not saved yet"].filter(Boolean).join(" · ");
      const kids = [el("p", "co-meta", out.opted_out ? "Opted out: don't add them to campaigns." : line || "Their company isn't known from this address.")];
      if ((out.journeys || []).length) kids.push(el("p", "co-meta", "Journey: " + out.journeys.map((j) => j.name).join(", ")));
      const slot = el("div", "co-slot");
      const row = el("div", "row guest-actions");
      const btns = [];
      const add = (word, build) => {
        const b = el("button", "co-quiet", word);
        b.type = "button";
        b.setAttribute("aria-expanded", "false");
        b.addEventListener("click", () => {
          const open = b.getAttribute("aria-expanded") === "true";
          for (const x of btns) x.setAttribute("aria-expanded", "false");
          b.setAttribute("aria-expanded", String(!open));
          slot.replaceChildren(...(open ? [] : [build(m)]));
        });
        btns.push(b);
        row.append(b);
      };
      if (!m.saved && co) {
        const save = el("button", "co-primary", "Save as lead");
        save.type = "button";
        save.addEventListener("click", async () => {
          save.disabled = true;
          try {
            const r = await run("lead.add", { leads: [{ name: co.name, website: co.website || co.domain || "", phone: co.phone || "", email: g.email, contact_name: g.name || "" }] });
            const got = (r.data || [])[0];
            m.saved = { id: got ? got.id : "", stage: "" };
            save.replaceWith(el("span", "co-meta", "Saved"));
            afterSave(m.saved.id);
            toast("Saved as lead");
          } catch (e) { save.disabled = false; toast(e.message || "Could not save"); }
        });
        row.append(save);
      }
      if (co || m.saved) add("Note", (mm) => { const r = recordBox(mm); return r; });
      add("Reminder", reminderPanel);
      add("Deal", dealPanel);
      if (!out.opted_out) add("Email", writePanel);
      kids.push(row, slot);
      body.replaceChildren(...kids);
    }).catch((e) => body.replaceChildren(el("p", "co-err", e.message || "Could not look them up.")));
    return box;
  }

  async function lookupSalesLead(li) {
    const tip = el("div", "card co-note");
    tip.append(el("p", "", li.name + (li.headline ? ", " + li.headline : "") + ". Sales Navigator doesn't show their public profile address here, so Outreach shows their company. Open their LinkedIn profile to save them as a person and find their email."));
    if (!li.company_name) { pageForm.hidden = false; return fill(tip); }
    if (!cardScreen) return;
    const mine = ++cardSeq;
    fill(el("div", "card co-note co-wait", "Looking up " + li.company_name));
    try {
      if (!(await signedInOr(() => lookupSalesLead(li)))) return;
      const out = await run("company.lookup", { name: li.company_name });
      if (mine !== cardSeq) return;
      showMatches(out.matches || [], out.matched_by, 0);
      card.prepend(tip);
      hero(li.name, li.headline || li.company_name, "Sales Navigator", "");
    } catch (e) { if (mine === cardSeq) note(e.message || "Could not look their company up."); }
  }

  async function lookupMeeting(cal) {
    if (!cardScreen) return;
    ++cardSeq;
    pageForm.hidden = true;
    fill(el("div", "card co-note co-wait", "Looking up your guests"));
    if (!(await signedInOr(() => lookupMeeting(cal)))) return;
    showMeeting(cal);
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
      const place = t.linkedin_action === "message" || t.linkedin_action === "connect" ? placeOnLinkedIn(t.linkedin_action, li.name || "") : null;
      const again = async () => {
        openSheet(again, place);
        sheetBusy();
        try {
          const r = await run("linkedin.task_draft", { page: li }, t.id);
          if (r.text) { draft = r.text; sheetText(r.text, true); label(write, "See draft"); }
          else sheetDraft.replaceChildren(el("p", "co-err", r.reason || "No text could be written."));
        } catch (e) { sheetDraft.replaceChildren(el("p", "co-err", e.message || "Could not write it.")); }
      };
      write.addEventListener("click", () => {
        if (!draft) return again();
        openSheet(again, place);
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

  function ownerRow(saved) {
    const row = el("div", "fact");
    const wrap = el("div", "fv");
    const dd = el("dd");
    wrap.append(el("dt", "", "Looked after by"), dd);
    row.append(icon("lead"), wrap);
    const show = (owner) => {
      dd.replaceChildren(owner && owner.name ? owner.name : "Nobody yet");
      const change = el("button", "co-quiet small", owner ? "Change" : "Take it");
      change.type = "button";
      change.addEventListener("click", async () => {
        if (!owner) {
          change.disabled = true;
          try { const r = await run("lead.owner", { account_id: saved.id, owner_id: "me" }); saved.owner = r.owner; show(r.owner); toast("It's yours"); }
          catch (e) { change.disabled = false; toast(e.message || "Could not change it"); }
          return;
        }
        change.disabled = true;
        let team = [];
        try { team = (await run("lead.owner", { account_id: saved.id, owner_id: owner.id })).team || []; } catch (e) { change.disabled = false; return toast(e.message || "Could not load your team"); }
        const sel = el("select");
        sel.setAttribute("aria-label", "Who looks after it");
        sel.append(Object.assign(el("option", "", "Nobody"), { value: "" }));
        for (const t of team) { const o = el("option", "", t.name); o.value = t.id; o.selected = t.id === owner.id; sel.append(o); }
        sel.addEventListener("change", async () => {
          sel.disabled = true;
          try { const r = await run("lead.owner", { account_id: saved.id, owner_id: sel.value }); saved.owner = r.owner; show(r.owner); toast(r.owner ? "Now looked after by " + r.owner.name : "Nobody looks after it now"); }
          catch (e) { sel.disabled = false; toast(e.message || "Could not change it"); }
        });
        dd.replaceChildren(sel);
      });
      dd.append(" ", change);
    };
    show(saved.owner);
    return row;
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

  function similarCompanies(where) {
    const sim = fold("Similar companies", undefined, false);
    sim.addEventListener("toggle", () => {
      if (!sim.open || sim.dataset.loaded) return;
      sim.dataset.loaded = "1";
      const wait = el("p", "co-foot co-wait small", "Finding companies like this");
      sim.append(wait);
      run("company.similar", where).then((s) => {
        const items = s.companies || [];
        if (!items.length) { wait.className = "co-foot"; wait.textContent = "No similar companies on file yet."; return; }
        const ul = el("ul", "plain people");
        for (const c of items) {
          const li = el("li");
          const who = el("div");
          who.append(el("strong", "", c.name), el("small", "", [c.industry, c.address].filter(Boolean).join(" · ")));
          const look = el("button", "co-quiet", "View");
          look.type = "button";
          look.addEventListener("click", () => lookupByName(c.name));
          li.append(who, look);
          ul.append(li);
        }
        wait.replaceWith(ul);
      }).catch((e) => { wait.className = "co-foot"; wait.textContent = e.message || "Could not find similar companies."; });
    });
    return sim;
  }

  function similarPeople(m, title, where) {
    const role = String(title || "").split(/\s+at\s+|\s*[|·,]\s*/i)[0].trim();
    const box = fold(role ? "People in a similar role" : "Directors at similar companies", undefined, false);
    box.addEventListener("toggle", () => {
      if (!box.open || box.dataset.loaded) return;
      box.dataset.loaded = "1";
      const wait = el("p", "co-foot co-wait small", role ? "Finding people like a " + role + " at similar companies" : "Finding directors at similar companies");
      box.append(wait);
      run("people.similar", { company_id: m.id, title: role, ...where }).then((s) => {
        const items = s.people || [];
        if (!items.length) { wait.className = "co-foot"; wait.textContent = "Nobody like this known nearby yet."; return; }
        const ul = el("ul", "plain people");
        if (role && s.role_matched === false) box.append(el("p", "co-foot", "No one with that role is on file nearby, so these are the directors at similar companies."));
        for (const p of items) {
          const li = el("li");
          const who = el("div");
          who.append(el("strong", "", p.name), el("small", "", [p.title, p.company_name].filter(Boolean).join(" · ") + (p.on_record ? " · official register" : "")));
          li.append(who);
          if (p.id && !p.saved) {
            const save = el("button", "co-quiet", "Save");
            save.type = "button";
            save.addEventListener("click", async () => {
              save.disabled = true;
              try { await run("linkedin.people_save", { ids: [p.id], list_name: "" }); save.replaceWith(el("small", "co-meta", "Saved")); toast("Saved as lead"); }
              catch (e) { save.disabled = false; toast(e.message || "Could not save"); }
            });
            li.append(save);
          } else if (p.saved) li.append(el("small", "co-meta", "In your leads"));
          if (p.linkedin_url) {
            const open = el("a", "co-quiet", "Profile");
            open.href = p.linkedin_url;
            open.target = "_blank";
            open.rel = "noopener";
            li.append(open);
          } else {
            const look = el("button", "co-quiet", "Company");
            look.type = "button";
            look.addEventListener("click", () => lookupByName(p.company_name));
            li.append(look);
          }
          ul.append(li);
        }
        wait.replaceWith(ul);
      }).catch((e) => { wait.className = "co-foot"; wait.textContent = e.message || "Could not find similar people."; });
    });
    return box;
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
  async function lookupByName(name) {
    const mine = ++cardSeq;
    fill(el("div", "card co-note co-wait", "Looking " + name + " up"));
    try {
      const out = await run("company.lookup", { name, loose: 1 });
      if (mine === cardSeq) showMatches(out.matches || [], out.matched_by, 0);
    } catch (e) { if (mine === cardSeq) note(e.message || "Could not look this company up."); }
  }

  // The people known at the company: tick the ones seen on LinkedIn and save them as leads in one go, optionally into a list.
  // One row per person: the register lists someone once per role (director, secretary), so those rows are joined.
  function mergePeople(list) {
    const out = [];
    const byName = new Map();
    for (const c of list) {
      const key = String(c.name || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
      const had = key ? byName.get(key) : null;
      if (had && !had.id && !c.id) {
        if (c.title && !had.title.split(", ").includes(c.title)) had.title = [had.title, c.title].filter(Boolean).join(", ");
        continue;
      }
      const copy = { ...c, title: c.title || "" };
      if (key && !had) byName.set(key, copy);
      out.push(copy);
    }
    return out;
  }
  function linkedInCompanyPage() {
    const li = cardPage && cardPage.linkedin;
    return li && li.kind === "company" ? li : null;
  }

  function peopleFold(m, list) {
    const people = mergePeople(list);
    const fresh = people.filter((c) => c.id && !c.saved);
    const box = fold("People at this company", people.length, false);
    let only = fresh.length > 0;
    const seg = el("div", "seg small");
    const body = el("div");
    const draw = () => {
      seg.replaceChildren();
      seg.hidden = !people.length;
      if (only && !fresh.length) only = false;
      for (const [key, word, n] of [[true, "Not saved yet · " + fresh.length, fresh.length], [false, "Everyone · " + people.length, people.length]]) {
        const b = el("button", "", word);
        b.type = "button";
        b.disabled = !n;
        b.setAttribute("aria-selected", String(only === key));
        b.addEventListener("click", () => { only = key; draw(); });
        seg.append(b);
      }
      const shown = only ? fresh : people;
      const ul = el("ul", "plain people");
      const ticks = [];
      for (const c of shown) {
        const li = el("li");
        const who = el("label", "pick");
        if (c.id && !c.saved) {
          const t = el("input");
          t.type = "checkbox";
          t.value = c.id;
          t.setAttribute("aria-label", "Pick " + c.name);
          ticks.push(t);
          who.append(t);
        }
        const words = el("span");
        const roles = (c.register_roles || []).join(", ");
        const line = c.linkedin_url ? [c.title, c.saved ? "in your leads" : "seen on LinkedIn", roles ? "register: " + roles : ""]
          : [roles || c.title, c.saved ? "in your leads" : "official register"];
        words.append(el("strong", "", c.name), el("small", "", line.filter(Boolean).join(" · ")));
        who.append(words);
        const go = el("button", "co-quiet", c.linkedin_url ? "Profile" : "Find");
        go.type = "button";
        go.title = c.linkedin_url ? "Open their LinkedIn profile" : "Look them up in Outreach first, then on LinkedIn";
        go.addEventListener("click", () => findPerson(c, m, go, li));
        li.append(who, go);
        ul.append(li);
      }
      const kids = [ul.childElementCount ? ul : el("p", "co-foot", people.length ? "Everyone seen here is already in your leads." : "No one at this company is on file yet.")];
      if (ticks.length) {
        const name = el("input", "co-input");
        name.placeholder = "Put them in a list (optional)";
        name.maxLength = 120;
        const save = button("co-primary", "Save picked as leads", "lead");
        save.addEventListener("click", async () => {
          const ids = ticks.filter((t) => t.checked).map((t) => t.value);
          if (!ids.length) return toast("Pick at least one person");
          save.disabled = true;
          try {
            const r = await run("linkedin.people_save", { ids, list_name: name.value.trim() });
            for (const c of people) if (ids.includes(c.id)) c.saved = true;
            fresh.splice(0, fresh.length, ...fresh.filter((c) => !ids.includes(c.id)));
            toast(r.added + " saved as leads");
            draw();
          } catch (e) { save.disabled = false; toast(e.message || "Could not save them"); }
        });
        kids.push(name, save);
      }
      if (people.some((c) => !c.linkedin_url)) kids.push(el("p", "co-foot", "Directors come from the official register. Open a profile to find someone's email."));
      const liPage = linkedInCompanyPage();
      if (liPage) {
        const tab = el("button", "co-quiet", "Add people from their LinkedIn People tab");
        tab.type = "button";
        tab.title = "Opens the company's People tab. Everyone LinkedIn lists there shows here, ready to save.";
        tab.addEventListener("click", () => chrome.tabs.create({ url: liPage.url.replace(/\/+$/, "") + "/people/" }).catch(() => {}));
        kids.push(tab);
      }
      body.replaceChildren(...kids);
    };
    draw();
    box.append(seg, body);
    return box;
  }

  const PART_NAMES = { website: "Website", phone: "Phone", email: "Email", description: "What they do", directors: "Directors", research: "Web research" };
  function recordTags(r, parts) {
    const body = el("div", "rec-tags");
    const kind = r.record === "full" || r.record === "partial" ? r.record : r.record ? "basic" : "";
    if (kind) {
      const scale = el("div", "rec-scale");
      for (const [k, word, span] of [["basic", "Basic", "0-1"], ["partial", "Partial", "2-3"], ["full", "Full", "4-6"]]) {
        const step = el("span", "rec-step" + (k === kind ? " on" : ""), word);
        step.title = span + " of 6 details on file";
        scale.append(step);
      }
      body.append(el("small", "rec-h", "Record"), scale);
    }
    if (parts.length) {
      const have = el("ul", "rec-parts");
      for (const [k, v] of parts) have.append(el("li", v ? "yes" : "no", (v ? "✓ " : "– ") + (PART_NAMES[k] || k)));
      body.append(el("small", "rec-h", "On file · " + parts.filter(([, v]) => v).length + " of " + parts.length), have);
    }
    const tags = [];
    if (r.saved) {
      const stage = String(r.saved.stage || "new").replace(/_/g, " ");
      tags.push(["Stage: " + stage.charAt(0).toUpperCase() + stage.slice(1), "stage"]);
      if (r.saved.owner && r.saved.owner.name) tags.push(["Owner: " + r.saved.owner.name, ""]);
    } else tags.push(["Not in your leads", "muted"]);
    for (const l of r.lists || []) tags.push(["List: " + l.name, ""]);
    for (const j of r.journeys || []) tags.push(["Journey: " + j.name + " · " + j.status, ""]);
    if (r.fit) tags.push(["Fit " + r.fit.score, ""]);
    for (const x of r.signals || []) tags.push([x.label, "hot"]);
    const chips = el("div", "chips");
    for (const [t, tone] of tags) chips.append(el("span", "chip" + (tone ? " " + tone : ""), t));
    body.append(el("small", "rec-h", "Tags"), chips);
    return body;
  }

  // The ring round the picture fills with how much Outreach can show about this company or person.
  function ring(have, of) {
    const av = document.getElementById("page-avatar");
    const pct = of ? Math.round((Math.min(have, of) / of) * 100) : 0;
    av.style.setProperty("--fill", String(pct));
    av.title = of ? have + " of " + of + " details available here" : "";
  }

  // person: shown under someone's profile, where company news and similar companies belong on the Company tab instead.
  function recordBox(m, title, person) {
    const box = el("div", "co-record");
    if (!m || !(m.id || (m.saved && m.saved.id))) return box;
    box.append(el("div", "card co-wait small", "Loading your record"));
    run("lead.record", { company_id: m.id || "", account_id: (m.saved && m.saved.id) || "" }).then((r) => {
      for (const k of ["lists", "journeys", "notes", "activity", "colleagues", "crm"]) r[k] = r[k] || [];
      const kids = [];
      const parts = Object.entries(r.filled || {});
      if (parts.length) ring(parts.filter(([, v]) => v).length, parts.length);
      if (r.fit || r.record) {
        const wrap = el("details", "card rec-box");
        const fit = el("summary", "fitline");
        if (r.fit) {
          const tone = r.fit.score >= 70 ? "" : r.fit.score >= 40 ? " warn" : " bad";
          fit.append(el("span", "score" + tone, String(r.fit.score)), el("span", "", "Fit with your ideal customer"));
          if (r.fit.reasons.length) fit.title = r.fit.reasons.join("\n");
        }
        if (r.record) {
          const kind = r.record === "full" || r.record === "partial" ? r.record : "basic";
          if (!r.fit) fit.append(el("span", "", "Details on file"));
          const tag = el("span", "rec-tier " + kind, kind.charAt(0).toUpperCase() + kind.slice(1) + (r.fit ? " record" : ""));
          tag.title = "What is on file and the tags on this company";
          fit.append(tag);
        }
        wrap.append(fit, recordTags(r, parts));
        kids.push(wrap);
      }
      if ((r.signals || []).length || (r.visits || []).length) {
        const chips = el("div", "chips");
        chips.setAttribute("aria-label", "Why now");
        for (const s of r.signals || []) { const c = el("span", "chip", s.label); c.title = s.detail || ""; chips.append(c); }
        if ((r.visits || []).length) {
          const c = el("span", "chip hot", "Visited your site " + ago(r.visits[0].at));
          c.title = r.visits.map((v) => (v.title || v.url) + " · " + ago(v.at)).join("\n");
          chips.append(c);
        }
        kids.push(chips);
      }
      if (r.saved) {
        const rec = el("dl", "card facts co-facts");
        const stage = r.saved.stage.replace(/_/g, " ");
        rec.append(fact("Stage", stage.charAt(0).toUpperCase() + stage.slice(1), "", true));
        rec.append(fact("Lists", r.lists.length ? r.lists.map((l) => l.name).join(", ") : "Not in a list", "", true));
        rec.append(ownerRow(r.saved));
        if (r.saved.next_action_at) rec.append(fact("Next follow-up", (r.saved.next_action || "Follow up") + " · " + new Date(r.saved.next_action_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }), "", true));
        if (r.journeys.length) rec.append(fact("Journey", r.journeys.map((j) => j.name + " · " + j.status).join(", "), "", true));
        const CHECK = { valid: "Checked, works", invalid: "Reported or checked as wrong", risky: "Might not work", unknown: "Not checked yet" };
        for (const [f, c] of Object.entries(r.checks || {})) {
          if (!c.state) continue;
          const row = fact(f === "phone" ? "Phone check" : "Email check", CHECK[c.state] || c.state, "", true);
          if (c.note) row.title = c.note;
          rec.append(row);
        }
        const all = button("co-quiet see-all", "See all in Outreach", "open");
        all.addEventListener("click", openApp);
        const more = el("div", "row rec-actions");
        const moreSlot = el("div", "co-slot");
        const mm = { ...m, saved: { id: r.saved.id, stage: r.saved.stage }, name: m.name || r.saved.name };
        for (const [word, build] of [["Remind me", reminderPanel], ["Open a deal", dealPanel]]) {
          const b = el("button", "co-quiet", word);
          b.type = "button";
          b.setAttribute("aria-expanded", "false");
          b.addEventListener("click", () => {
            const open = b.getAttribute("aria-expanded") === "true";
            for (const x of more.children) x.setAttribute("aria-expanded", "false");
            b.setAttribute("aria-expanded", String(!open));
            moreSlot.replaceChildren(...(open ? [] : [build(mm)]));
          });
          more.append(b);
        }
        more.prepend(all);
        kids.push(el("h2", "co-h", "Your record"), rec, more, moreSlot);
      } else kids.push(el("h2", "co-h", "Your record"), el("p", "card co-note co-empty", "Not in your leads yet. Save it to give it an owner, a stage and follow-ups."));
      kids.push(el("h2", "co-h", "Notes, activity and more"));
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
      const act = fold("Activity", r.activity.length, false);
      const actList = el("ul", "plain");
      const actItem = (a) => { const li = el("li"); li.append(el("p", "", a.summary || a.kind), el("small", "", [a.kind, ago(a.at)].filter(Boolean).join(" · "))); return li; };
      for (const a of r.activity) actList.append(actItem(a));
      const callForm = el("div", "callform");
      const outcome = el("select");
      outcome.setAttribute("aria-label", "What came of the call");
      for (const [v, w] of [["no_answer", "No answer"], ["voicemail", "Left voicemail"], ["interested", "Spoke: interested"], ["not_now", "Spoke: not now"], ["wrong_number", "Wrong number"], ["do_not_contact", "Asked not to be contacted"]]) {
        const o = el("option", "", w); o.value = v; outcome.append(o);
      }
      const callNote = field("Call note (optional)", "");
      callNote.maxLength = 1000;
      const logCall = el("button", "co-quiet", "Log my call");
      logCall.type = "button";
      logCall.addEventListener("click", async () => {
        logCall.disabled = true;
        try {
          const out = await run("lead.call_log", { company_id: m.id || "", account_id: (m.saved && m.saved.id) || "", outcome: outcome.value, note: callNote.value });
          actList.prepend(actItem({ kind: "call", summary: "You logged a call: " + out.outcome + (callNote.value.trim() ? ". " + callNote.value.trim() : ""), at: new Date().toISOString() }));
          act.querySelector("summary small").textContent = String(actList.childElementCount);
          callNote.value = "";
          toast("Call logged");
        } catch (e) { toast(e.message || "Could not log the call"); }
        logCall.disabled = false;
      });
      callForm.append(el("small", "", "Called them yourself? Log it for the team"), outcome, callNote, logCall);
      act.append(actList, callForm);
      kids.push(act);
      if (r.colleagues.length || linkedInCompanyPage()) kids.push(peopleFold(m, r.colleagues));
      if (m.id && person) kids.push(...likeThis(m, title, true));
      if (m.id && !person) {
        const news = fold("In the news", undefined, false);
        news.addEventListener("toggle", () => {
          if (!news.open || news.dataset.loaded) return;
          news.dataset.loaded = "1";
          const out = el("p", "co-foot", "Looking for recent news…");
          news.append(out);
          const liPage = linkedInCompanyPage();
          if (liPage) { // what Outreach holds comes first; their own LinkedIn posts and events are one click away
            const base = liPage.url.replace(/\/+$/, "");
            const go = el("a", "co-link news-li", "See their posts and events on LinkedIn");
            go.href = base + "/posts/";
            go.target = "_blank";
            go.rel = "noopener noreferrer";
            const count = (liPage.events || []).length;
            news.append(go, ...(count ? [el("small", "co-meta", " " + count + (count === 1 ? " event" : " events") + " listed there")] : []));
          }
          const look = (force) => run("company.news", { company_id: m.id, force: force ? 1 : 0 }).then((n) => {
            if (n.headline) {
              const a = el("a", "", n.headline); a.href = n.url; a.target = "_blank"; a.rel = "noopener noreferrer";
              out.replaceChildren(a, el("small", "", " " + [n.source, n.at ? ago(n.at) : ""].filter(Boolean).join(" · ")));
            } else if (n.skipped === "low_fit") {
              const b = el("button", "co-quiet", "Look for news");
              b.type = "button";
              b.addEventListener("click", () => { out.textContent = "Looking for recent news…"; look(true); });
              out.replaceChildren(el("span", "", "News is looked up by itself for companies that fit your ideal customer well. "), b);
            } else out.textContent = "Nothing recent names this company on the web.";
          }).catch((e) => { out.textContent = e.message || "News could not be loaded."; });
          look(false);
        });
        kids.push(news, ...likeThis(m, title, false));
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
    }).catch((e) => box.replaceChildren(el("p", "co-foot", e.message || "Your record could not be loaded."), ...(m.id ? likeThis(m, title, person) : [])));
    return box;
  }

  function likeThis(m, title, person) {
    const where = { company_id: m.id, industry: m.industry || "", place: m.address || "" };
    const kids = [similarCompanies(where)];
    if (person && title) kids.push(similarPeople(m, title, where));
    kids.push(similarPeople(m, "", where));
    return kids;
  }

  function showMatches(matches, by, i, back) {
    if (!matches.length) {
      const b = el("button", "co-quiet", "Search in Leads");
      b.type = "button";
      b.addEventListener("click", () => openFind(pageName.value.trim() || (cardPage && (companyOf(cardPage) || OutreachPage.hostOf(cardPage.url))) || ""));
      return note("Outreach has no record of this company yet. Check the name above, or search for it in Leads.", b);
    }
    const m = matches[i];
    pageForm.hidden = true;
    const meta = [m.industry, m.address].filter(Boolean).join(" · ");
    const inactive = m.status && !/^active$/i.test(m.status);
    hero(m.name, meta, m.status || (by === "name" ? "Matched by name" : by === "number" ? "Matched by company number" : "Matched by web address"), inactive ? "warn" : (by === "name" && !m.status ? "warn" : ""));
    showLogo(m.id);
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
    if (cfg.tool) {
      const write = square("Write an email", "email");
      write.setAttribute("aria-expanded", "false");
      toggle(write, writePanel);
      squares.push(write);
    }
    if (m.phone) {
      const call = square("Call", "phone");
      call.setAttribute("aria-expanded", "false");
      toggle(call, callPanel);
      squares.push(call);
    }
    squares.push(open);
    const foot = el("div", "co-foot");
    foot.append(el("span", "", by === "name" ? "Matched by name. Check it is the right company." : by === "number" ? "Matched by the company number shown on this website." : "Matched by this page's web address."));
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
    const when = el("select");
    when.setAttribute("aria-label", "When they start");
    for (const [v, w] of [["now", "Start now"], ["later", "Start on a later day…"]]) { const o = el("option", "", w); o.value = v; when.append(o); }
    const at = field("Start at", "", "datetime-local");
    at.hidden = true;
    const showWhen = () => {
      when.hidden = status[sel.value] !== "running";
      at.hidden = when.hidden || when.value !== "later";
      if (!at.hidden && !at.value) { const d = new Date(Date.now() + 864e5); d.setHours(9, 0, 0, 0); at.value = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); }
    };
    when.addEventListener("change", showWhen);
    sel.addEventListener("change", showWhen);
    box.append(sel, email, when, at, go, msg);
    const status = {};
    run("journey.list", {}).then((out) => {
      const list = out.journeys || [];
      if (!list.length) { msg.textContent = "You have no journeys yet. Make one in Leads, then add people here."; sel.hidden = true; email.hidden = true; go.hidden = true; return; }
      for (const j of list) { const o = el("option", "", j.name + (j.status === "running" ? "" : " (" + j.status + ")")); o.value = j.id; sel.append(o); status[j.id] = j.status; }
      go.disabled = false;
      msg.textContent = "";
      showWhen();
    }).catch((e) => { msg.textContent = e.message || "Could not load your journeys."; sel.hidden = true; email.hidden = true; when.hidden = true; go.hidden = true; });
    go.addEventListener("click", async () => {
      go.disabled = true;
      msg.textContent = "Adding";
      try {
        const later = !at.hidden && at.value ? new Date(at.value) : null;
        const out = await run("journey.add", { people: [{ email: email.value.trim(), company: m.name, lead_id: (m.saved && m.saved.id) || "" }], start_at: later ? later.toISOString() : undefined }, sel.value);
        if (out.added) msg.textContent = later ? "Added. They start on " + later.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) + "." : status[sel.value] === "running" ? "Added. It starts with the journey's next step." : "Added. It starts when you start the journey.";
        else { const why = Object.keys(out.skipped || {}).find((k) => out.skipped[k]); msg.textContent = WHY[why] || "Nobody was added."; go.disabled = false; }
      } catch (e) { msg.textContent = e.message || "Could not add."; go.disabled = false; }
    });
    return box;
  }

  // A one-off email from your connected mailbox, sent through Outreach so it is logged on the lead.
  function writePanel(m) {
    const box = el("div", "card co-panel write");
    const to = field("To", m.email || "", "email");
    const subject = field("Subject", "");
    subject.maxLength = 300;
    const body = el("textarea", "co-input");
    body.placeholder = "Write your message. {{firstName}} and {{company}} are filled in for you.";
    body.setAttribute("aria-label", "Message");
    body.rows = 6;
    body.maxLength = 10000;
    const own = el("label", "set-row");
    const tick = el("input");
    tick.type = "checkbox";
    own.append(tick, el("span", "", "This is a person's own address (they agreed to hear from us)"));
    const from = el("select");
    from.setAttribute("aria-label", "Send from");
    from.hidden = true;
    run("mailbox.list", {}).then((out) => {
      const boxes = (out.data || []).filter((b) => b.can_send);
      if (!boxes.length) { msg.textContent = "Connect a mailbox in Outreach to send from here."; go.disabled = true; return; }
      for (const b of boxes) { const o = el("option", "", "From " + b.email + " · " + (b.daily_cap - b.sent_today) + " left today"); o.value = b.id; from.append(o); }
      from.hidden = boxes.length < 2;
    }).catch(() => {});
    const tools = el("div", "write-tools");
    const tpl = el("select");
    tpl.setAttribute("aria-label", "Start from a template");
    tpl.append(Object.assign(el("option", "", "Start from a template"), { value: "" }));
    tpl.hidden = true;
    const book = el("button", "co-quiet", "Add my booking link");
    book.type = "button";
    book.hidden = true;
    let templates = [];
    const insertAt = (text, gap) => {
      const at = body.selectionStart ?? body.value.length;
      const add = (gap && at && !/\s$/.test(body.value.slice(0, at)) ? "\n\n" : "") + text;
      body.value = body.value.slice(0, at) + add + body.value.slice(at);
      body.focus();
      body.selectionStart = body.selectionEnd = at + add.length;
    };
    const snip = el("select");
    snip.setAttribute("aria-label", "Insert a snippet");
    const snipEdit = el("div", "snips");
    snipEdit.hidden = true;
    const drawSnips = async () => {
      const list = await snippets();
      snip.replaceChildren(Object.assign(el("option", "", "Insert a snippet"), { value: "" }));
      list.forEach((x, i) => { const o = el("option", "", x.name); o.value = String(i); snip.append(o); });
      snip.append(Object.assign(el("option", "", list.length ? "Edit snippets…" : "Make a snippet…"), { value: "edit" }));
      const rows = list.map((x, i) => {
        const row = el("div", "snip");
        const t = el("span");
        t.append(el("strong", "", x.name), el("small", "", x.text.slice(0, 80)));
        const del = el("button", "co-quiet", "Remove");
        del.type = "button";
        del.addEventListener("click", async () => { list.splice(i, 1); await saveSnippets(list); drawSnips(); });
        row.append(t, del);
        return row;
      });
      const name = field("Short name, e.g. Pricing line", "");
      name.maxLength = 40;
      const text = el("textarea", "co-input");
      text.placeholder = "The text it puts in your email";
      text.setAttribute("aria-label", "Snippet text");
      text.maxLength = 2000;
      text.rows = 3;
      const add = el("button", "co-quiet", "Save snippet");
      add.type = "button";
      add.addEventListener("click", async () => {
        if (!name.value.trim() || !text.value.trim()) return toast("Give it a name and some text");
        list.push({ name: name.value.trim(), text: text.value });
        await saveSnippets(list.slice(-30));
        toast("Snippet saved");
        drawSnips();
      });
      const done = el("button", "co-quiet", "Done");
      done.type = "button";
      done.addEventListener("click", () => { snipEdit.hidden = true; });
      snipEdit.replaceChildren(el("h4", "", "Your snippets"), ...rows, name, text, add, done);
    };
    drawSnips();
    snip.addEventListener("change", async () => {
      const v = snip.value;
      snip.value = "";
      if (v === "edit") { snipEdit.hidden = false; return; }
      const x = (await snippets())[Number(v)];
      if (x) insertAt(x.text, false);
    });
    const logTo = el("div", "write-log");
    run("email.kit", { account_id: (m.saved && m.saved.id) || "" }).then((k) => {
      for (const c of (m.saved && m.saved.id && k.crm) || []) {
        const row = el("label", "set-row");
        const t = el("input");
        t.type = "checkbox";
        t.dataset.provider = c.provider;
        row.append(t, el("span", "", "Also log it in " + c.name));
        logTo.append(row);
      }
      templates = k.templates || [];
      for (const t of templates) { const o = el("option", "", t.name); o.value = t.id; tpl.append(o); }
      tpl.hidden = !templates.length;
      if (k.booking_link) {
        book.hidden = false;
        book.addEventListener("click", () => insertAt("Pick a time that suits you: " + k.booking_link + "\n", true));
      }
    }).catch(() => {});
    tpl.addEventListener("change", () => {
      const t = templates.find((x) => x.id === tpl.value);
      if (!t) return;
      if (t.subject) subject.value = t.subject;
      body.value = t.body;
    });
    tools.append(tpl, snip, book);
    const timing = el("div", "write-when");
    const when = el("select");
    when.setAttribute("aria-label", "When to send");
    for (const [v, w] of [["now", "Send now"], ["later", "Send later…"]]) { const o = el("option", "", w); o.value = v; when.append(o); }
    const at = field("Send at", "", "datetime-local");
    at.hidden = true;
    when.addEventListener("change", () => {
      at.hidden = when.value !== "later";
      if (!at.hidden && !at.value) { const d = new Date(Date.now() + 864e5); d.setHours(9, 0, 0, 0); at.value = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); }
      go.textContent = when.value === "later" ? "Schedule" : "Send";
    });
    const nudge = el("select");
    nudge.setAttribute("aria-label", "Remind me if there's no reply");
    for (const [v, w] of [["", "No reminder"], ["2", "Remind me in 2 days"], ["4", "Remind me in 4 days"], ["7", "Remind me in a week"]]) { const o = el("option", "", w); o.value = v; nudge.append(o); }
    nudge.hidden = !(m.saved && m.saved.id);
    timing.append(when, at, nudge);
    const go = el("button", "co-primary", "Send");
    go.type = "button";
    const msg = el("p", "co-msg");
    msg.setAttribute("role", "status");
    go.addEventListener("click", async () => {
      if (!to.value.trim() || !subject.value.trim() || !body.value.trim()) { msg.textContent = "Fill in who it goes to, a subject and the message."; return; }
      const later = when.value === "later" && at.value ? new Date(at.value) : null;
      if (later && later < new Date()) { msg.textContent = "Pick a time in the future."; return; }
      go.disabled = true;
      msg.textContent = later ? "Scheduling" : "Sending";
      const first = (m.contact || "").split(" ")[0] || "";
      try {
        const out = await run("email.send", { to: to.value.trim(), subject: subject.value.trim(), body: body.value, first_name: first, company: m.name || "",
          mailbox_id: from.value || undefined, to_is_a_person: tick.checked, send_at: later ? later.toISOString() : undefined });
        const base = later ? new Date(out.send_at || later) : new Date();
        if (nudge.value && m.saved && m.saved.id) {
          await run("lead.followup", { account_id: m.saved.id, due_at: new Date(base.getTime() + Number(nudge.value) * 864e5).toISOString(), what: "No reply yet to: " + subject.value.trim() }).catch(() => {});
        }
        const logged = [];
        for (const t of logTo.querySelectorAll("input:checked")) {
          if (later) break;
          await run("crm.push", { account_id: m.saved.id, provider: t.dataset.provider }).then((r) => logged.push(r.crm)).catch(() => {});
        }
        msg.textContent = later ? "Scheduled for " + base.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) + ". Cancel it from the home screen." : "Sent. Opens and clicks are tracked on the lead." + (logged.length ? " Logged in " + logged.join(" and ") + "." : "");
        toast(later ? "Email scheduled" : "Email sent");
      } catch (e) { msg.textContent = e.message || "Could not send it."; go.disabled = false; }
    });
    when.addEventListener("change", () => { logTo.hidden = when.value === "later"; });
    box.append(from, to, tools, snipEdit, subject, body, own, timing, logTo, go, msg);
    return box;
  }

  async function snippets() {
    return ((await chrome.storage.local.get("snippets").catch(() => ({}))) || {}).snippets || [];
  }
  async function saveSnippets(list) {
    await chrome.storage.local.set({ snippets: list }).catch(() => toast("Could not save your snippets"));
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
    const fresh = field("New list name", "");
    fresh.maxLength = 80;
    fresh.hidden = true;
    box.append(sel, fresh, add);
    const NEW = "__new";
    run("list.list", {}).then((out) => {
      for (const l of out.lists || []) { const o = el("option", "", l.name || "Untitled list"); o.value = l.id; sel.append(o); }
      const o = el("option", "", "+ New list…");
      o.value = NEW;
      sel.append(o);
      if (sel.options.length === 1) { fresh.hidden = false; add.textContent = "Make list"; }
      add.disabled = false;
    }).catch(() => { box.hidden = true; });
    sel.addEventListener("change", () => { fresh.hidden = sel.value !== NEW; add.textContent = sel.value === NEW ? "Make list" : "Add to list"; if (!fresh.hidden) fresh.focus(); });
    add.addEventListener("click", async () => {
      if (sel.value === NEW && !fresh.value.trim()) return fresh.focus();
      add.disabled = true;
      try {
        if (sel.value === NEW) {
          const out = await run("list.create", { name: fresh.value.trim(), ids: [leadId] });
          const o = el("option", "", fresh.value.trim()); o.value = (out.list && out.list.id) || ""; sel.prepend(o);
          sel.value = o.value; fresh.hidden = true; fresh.value = "";
        } else await run("list.edit", { add: [leadId] }, sel.value);
        add.textContent = "Added"; toast("Added to list");
      } catch (e) { add.disabled = false; add.textContent = "Could not add. Try again"; }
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
    return OutreachPage.companyName(p);
  }
  // A LinkedIn company page that reached us only as a plain page (its reader had not answered yet): still treated as that company.
  function asLinkedIn(p) {
    if (!cfg.linkedin || !p || !p.url || p.linkedin || p.mail || p.crm || p.calendar) return p;
    const m = /^https:\/\/(?:[a-z]+\.)?linkedin\.com\/company\/([^/?#]+)/i.exec(p.url);
    if (!m) return p;
    const name = String(p.heading || p.title || "").replace(/^\(\d+\+?\)\s*/, "").split(/\s*[:|]\s+/)[0].trim();
    return name ? { ...p, linkedin: { kind: "company", url: "https://www.linkedin.com/company/" + m[1], name, website: "" } } : p;
  }

  const IDLE = {
    mail: "Open an email to see who sent it.", calendar: "Open a meeting to see who the guests are.", crm: "Open a contact or company record to see what Outreach holds on it.",
    linkedin: "Open a person's or company's page to see them here.", none: "No company to look up on this page. Open a company's website, a LinkedIn profile or an email.",
  };
  let idleTimer = 0;
  function showIdle(p) {
    clearTimeout(idleTimer);
    cardSeq += 1;
    closeSheet();
    pageClear.hidden = true;
    pageForm.hidden = false;
    pageName.value = "";
    cardPage = null;
    pageBox.hidden = cfg.tool;
    if (p.reading) {
      fill(el("div", "card co-note co-wait", "Reading this page"));
      idleTimer = setTimeout(() => showIdle({ ...p, reading: false }), 8000);
      return;
    }
    document.body.classList.remove("card-only");
    if (!cfg.tool) { hero(OutreachPage.hostOf(p.url) || "This page", "", "", ""); return note("This page isn't a company's own website. Type a company name above to look it up."); }
    card.hidden = true;
    showHome(IDLE[p.idle] || IDLE.none);
  }

  let shownPage;
  function showPage(p) {
    shownPage = p;
    clearTimeout(idleTimer);
    p = asLinkedIn(p);
    if (p && p.selection && p.selection.length > 80) p = { ...p, selection: "" };
    if (p && p.url && !p.linkedin && !p.mail && !p.calendar && !p.crm && !p.selection) {
      const kind = OutreachPage.kind(p.url);
      if (p.idle || (kind !== "site" && !onLinkedIn(p))) {
        document.body.classList.toggle("card-only", Boolean(cfg.tool && p.reading));
        if (p.reading) homeBox.hidden = true;
        return showIdle({ ...p, idle: p.idle || (IDLE[kind] ? kind : "none") });
      }
    }
    if (cfg.tool) {
      const focused = Boolean(p && p.url && (p.linkedin || p.mail || p.calendar || p.crm)); // a person, email, meeting or CRM record open: only its card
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
    if (cfg.linkedin && p.calendar) { pageName.value = ""; return lookupMeeting(p.calendar); }
    if (cfg.linkedin && p.crm && p.crm.email) { pageName.value = ""; return lookupSender({ email: p.crm.email, name: p.crm.name || "" }); }
    if (cfg.linkedin && p.crm && p.crm.kind === "company" && p.crm.name) { pageName.value = p.crm.name; return lookupCompany({ url: p.crm.website || "", title: p.crm.name }, p.crm.name); }
    if (cfg.linkedin && p.crm) { pageName.value = ""; pageForm.hidden = false; return note((p.crm.name || "This contact") + ": no email address shows on this record, so Outreach can't tell who they are. Type their company above to look it up."); }
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "search") { pageName.value = ""; return lookupSearch(p.linkedin); }
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "sales_lead") { pageName.value = p.linkedin.company_name || ""; return lookupSalesLead(p.linkedin); }
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "sales_company") { pageName.value = p.linkedin.name; return lookupCompany({ url: p.linkedin.website || "", title: p.linkedin.name }, p.linkedin.name); }
    if (cfg.linkedin && p.linkedin && p.linkedin.kind === "company") { pageName.value = p.linkedin.name || ""; return lookupLinkedInCompany(p, p.linkedin); }
    pageName.value = companyOf(p);
    if (!pageName.value && onLinkedIn(p)) {
      pageForm.hidden = false;
      return note("This is a person's profile. Type their company above to look it up.");
    }
    lookupCompany(p, pageName.value, Boolean(p.selection) && pageName.value === p.selection);
  }
  document.getElementById("page-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const company = pageName.value.trim();
    if (!company) return;
    if (cardPage || cfg.tool) lookupCompany(cardPage || { url: "" }, company, true);
    if (cfg.tool) return;
    if ((current === "leadgen" || current === "leads") && !frame.hidden && frame.contentWindow) frame.contentWindow.postMessage({ source: "outreach-loader", type: "find", company }, host);
    else { pendingFind = company; choose((cfg.screens || []).includes("leads") && !(cfg.screens || []).includes("leadgen") ? "leads" : "leadgen"); }
  });
  pageClear.addEventListener("click", () => { pageBox.hidden = true; pageClear.hidden = true; card.hidden = true; closeSheet(); cardSeq += 1; chrome.storage.session.set({ page: null }).catch(() => {}); });

  // Our own build's home, when no person or email is open: find a saved lead, today's LinkedIn tasks and your newest leads.
  const homeBox = document.getElementById("home");
  let homeSeq = 0;
  let homeAt = 0;
  function followUps() {
    const box = el("div", "followups");
    const bar = el("div", "seg small");
    const whenSel = el("select");
    whenSel.setAttribute("aria-label", "Which follow-ups");
    for (const [v, w] of [["week", "Due this week"], ["today", "Due today"], ["overdue", "Overdue"], ["all", "Any time"]]) { const o = el("option", "", w); o.value = v; whenSel.append(o); }
    const list = el("div");
    let who = "mine";
    const btns = [["mine", "Mine"], ["everyone", "Everyone's"]].map(([v, w]) => {
      const b = el("button", "", w);
      b.type = "button";
      b.setAttribute("aria-selected", String(v === who));
      b.addEventListener("click", () => { who = v; for (const x of btns) x.setAttribute("aria-selected", String(x === b)); load(); });
      return b;
    });
    bar.append(...btns);
    const load = async () => {
      list.replaceChildren(el("p", "empty co-wait small", "Loading"));
      try {
        const out = await run("followup.list", { who, when: whenSel.value });
        const items = out.data || [];
        if (!items.length && who === "mine" && !load.switched) { load.switched = true; who = "everyone"; for (const x of btns) x.setAttribute("aria-selected", String(x === btns[1])); return load(); }
        if (!items.length) return list.replaceChildren(el("p", "empty", who === "mine" ? "Nothing for you here. Use Remind me on a lead to add one." : "No follow-ups due."));
        list.replaceChildren(rows(items, (f) => {
          const wrap = el("div", "mbox");
          const t = el("span");
          const due = new Date(f.due_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
          t.append(el("strong", "", f.name), el("small", "", f.next_action + " · " + due + (who === "everyone" && f.owner ? " · " + f.owner : "")));
          const done = el("button", "co-quiet", "Done");
          done.type = "button";
          done.addEventListener("click", async () => {
            done.disabled = true;
            try { await run("followup.done", {}, f.account_id); wrap.replaceChildren(el("small", "co-meta", "Done: " + f.name)); toast("Marked done"); }
            catch (e) { done.disabled = false; toast(e.message || "Could not mark it done"); }
          });
          const look = el("button", "co-quiet", "Open");
          look.type = "button";
          look.addEventListener("click", () => lookupByName(f.name));
          wrap.append(el("span", f.overdue ? "dot warn" : "dot"), t, look, done);
          return wrap;
        }));
      } catch (e) { list.replaceChildren(el("p", "empty", e.message || "Could not load your follow-ups.")); }
    };
    whenSel.addEventListener("change", load);
    const head = el("div", "followbar");
    head.append(bar, whenSel);
    box.append(head, list);
    load();
    return box;
  }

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
  // A sending mailbox's health: whether it can send, today's use against its daily limit, and its sender records (SPF, DKIM).
  function mailboxRow(b) {
    const wrap = el("div", "mbox");
    const s = el("span");
    const good = b.can_send && b.spf === "ok" && b.dkim !== "missing";
    s.append(el("strong", "", b.email), el("small", "", b.can_send ? b.sent_today + " of " + b.daily_cap + " sent today" : (b.reason || "Can't send right now")));
    const recs = el("small", "", "SPF " + (b.spf === "ok" ? "✓" : "missing") + " · DKIM " + (b.dkim === "ok" ? "✓" : b.dkim));
    s.append(recs);
    const check = el("button", "co-quiet", "Check");
    check.type = "button";
    check.title = "Checks the mailbox's sender records again";
    check.addEventListener("click", async () => {
      check.disabled = true;
      try {
        const r = await run("mailbox.check_dns", {}, b.id);
        const m = r.mailbox || r;
        recs.textContent = "SPF " + (m.spf === "ok" ? "✓" : "missing") + " · DKIM " + (m.dkim === "ok" ? "✓" : m.dkim || "missing");
        toast("Checked");
      } catch (e) { toast(e.message || "Could not check it"); }
      check.disabled = false;
    });
    wrap.append(el("span", "dot" + (good ? "" : " warn")), s, check);
    return wrap;
  }

  // The Outreach button on web pages: on or off everywhere, and the sites where it was hidden with ×.
  async function launcherSettings() {
    const shell = fold("Settings", undefined, false);
    const box = el("div", "co-panel launcher-set");
    shell.append(box);
    const draw = async () => {
      const s = await chrome.storage.local.get(["launcherOff", "launcherHidden", "gmailOff", "calendarOff", "defaultList", "notifyOff", "notifyOpens", "crmOff"]).catch(() => ({}));
      const hidden = s.launcherHidden || [];
      const toggle = (on, text, key, onMeansTrue) => {
        const row = el("label", "set-row");
        const tick = el("input");
        tick.type = "checkbox";
        tick.checked = on;
        tick.addEventListener("change", async () => { await chrome.storage.local.set({ [key]: onMeansTrue ? tick.checked : !tick.checked }); draw(); });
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
      const kids = [pick, toggle(!s.launcherOff, "Show the Outreach button on web pages", "launcherOff"),
        toggle(!s.gmailOff, "Show who sent the email open in Gmail", "gmailOff"), toggle(!s.calendarOff, "Show who the guests are in Calendar meetings", "calendarOff"),
        toggle(!s.crmOff, "Show what Outreach holds on the record open in your CRM", "crmOff")];
      if (chrome.notifications) {
        kids.push(toggle(!s.notifyOff, "Tell me on my desktop when someone replies or visits my site from an email", "notifyOff"));
        if (!s.notifyOff) kids.push(toggle(!!s.notifyOpens, "Also when they open an email (some mail apps open every email, so expect a few false ones)", "notifyOpens", true));
      }
      const skip = el("form", "set-skip");
      const site = field("Leave a site alone, e.g. mybank.co.uk", "");
      const addSite = el("button", "co-quiet", "Add");
      addSite.type = "submit";
      skip.append(site, addSite);
      skip.addEventListener("submit", async (e) => {
        e.preventDefault();
        const d = site.value.trim().toLowerCase().replace(/^[a-z]+:\/\//, "").replace(/^www\./, "").split(/[/?#:]/)[0];
        if (!/^[a-z0-9.-]+\.[a-z]{2,}$/.test(d)) return toast("Type a site like example.com");
        if (!hidden.includes(d)) await chrome.storage.local.set({ launcherHidden: [...hidden, d] });
        draw();
      });
      kids.push(el("small", "set-label", "Sites Outreach leaves alone (no button, nothing read)"), skip);
      if (hidden.length) {
        const ul = el("ul", "sites");
        for (const h of hidden) {
          const li = el("li");
          const x = el("button", "cp", "×");
          x.type = "button";
          x.setAttribute("aria-label", "Stop leaving " + h + " alone");
          x.addEventListener("click", async () => { await chrome.storage.local.set({ launcherHidden: hidden.filter((v) => v !== h) }); draw(); });
          li.append(el("span", "", h), x);
          ul.append(li);
        }
        kids.push(ul);
      }
      const credits = el("p", "set-note");
      run("wallet", {}, undefined, "account").then((w) => {
        const parts = (w.wallets || []).map((x) => x.label + ": " + Math.max(0, Math.round(x.balance)) + (x.low ? " (running low)" : ""));
        if (parts.length) credits.textContent = "Credits left · " + parts.join(" · ");
      }).catch(() => {});
      const stopReading = el("button", "co-quiet", "Stop reading pages");
      stopReading.type = "button";
      stopReading.addEventListener("click", () => OutreachConsent.withdraw());
      kids.push(el("small", "set-label", "You agreed that Outreach reads the pages you open. If you stop, you are signed out here and asked again next time."), stopReading);
      kids.push(credits, el("p", "set-note", "Drag the button to move it along either edge. Press × on it to hide it on that site."));
      box.replaceChildren(...kids);
    };
    shell.addEventListener("toggle", () => { if (shell.open && !box.childElementCount) draw(); });
    return shell;
  }

  const homeHint = el("p", "home-hint");
  async function showHome(hint) {
    homeHint.textContent = typeof hint === "string" ? hint : "";
    homeHint.hidden = !homeHint.textContent;
    if (homeBox.contains(homeHint) && Date.now() - homeAt < 60000) { homeBox.hidden = false; return; } // loaded a moment ago
    const mine = ++homeSeq;
    homeBox.hidden = false;
    if (!(await tokenFor(cardScreen))) { try { await signIn(cardScreen, false); } catch (e) { /* asked for below */ } }
    if (mine !== homeSeq) return;
    if (!(await tokenFor(cardScreen))) {
      return homeBox.replaceChildren(signInCard("Use your Outreach account to see leads, emails and tasks on the pages you work on.", showHome));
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
      results.replaceChildren(el("p", "empty co-wait small", "Searching"));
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
    const waitHead = el("h2", "", "Waiting to send");
    const waitBox = el("div");
    waitHead.hidden = true;
    const mailHead = el("h2", "", "Your mailboxes");
    const mailBox = el("div");
    mailHead.hidden = true;
    const settings = await launcherSettings();
    if (mine !== homeSeq) return;
    homeAt = Date.now();
    homeBox.replaceChildren(homeHint, form, results, el("h2", "", "Due today"), tasksBox, el("h2", "", "Follow-ups"), followUps(), el("h2", "", "Recent leads"), recentBox, waitHead, waitBox, mailHead, mailBox, open, settings);
    run("email.scheduled", {}).then((out) => {
      if (mine !== homeSeq || !(out.data || []).length) return;
      waitHead.hidden = false;
      waitBox.replaceChildren(rows(out.data, (w) => {
        const wrap = el("div", "mbox");
        const t = el("span");
        t.append(el("strong", "", w.subject || "(no subject)"), el("small", "", "To " + w.to + " · " + new Date(w.send_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })));
        const stop = el("button", "co-quiet", "Cancel");
        stop.type = "button";
        stop.addEventListener("click", async () => {
          stop.disabled = true;
          try { await run("email.unschedule", {}, w.id); wrap.replaceChildren(el("small", "co-meta", "Cancelled: " + (w.subject || w.to))); toast("Cancelled"); }
          catch (e) { stop.disabled = false; toast(e.message || "Could not cancel"); }
        });
        wrap.append(el("span", "dot"), t, stop);
        return wrap;
      }));
    }).catch(() => {});
    run("mailbox.list", {}).then((out) => {
      if (mine !== homeSeq || !(out.data || []).length) return;
      mailHead.hidden = false;
      mailBox.replaceChildren(rows(out.data, mailboxRow));
    }).catch(() => {});
    tasksBox.append(el("p", "empty co-wait small", "Loading"));
    recentBox.append(el("p", "empty co-wait small", "Loading"));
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
  let tabSeq = 0;
  const stored = await chrome.storage.session.get(null).catch(() => ({}));
  for (const k of Object.keys(stored)) if (k.startsWith("t:")) tokens[k.slice(2)] = stored[k];
  if (cfg.linkedin) await readActiveTab().catch(() => {}); // so a card kept from an earlier tab is never shown first
  chrome.storage.onChanged.addListener((changes, area) => { if (area === "session" && changes.page && !document.hidden) showPage(changes.page.newValue); });
  showPage(((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page); // after the remembered sign-ins are loaded, so the card doesn't ask to sign in again

  // Our own build: ask the tab you are looking at for its LinkedIn or Gmail page whenever the panel opens or you switch tabs. A tab
  // opened before the extension was installed has no reader yet, so it is added then (only on LinkedIn and Gmail).
  // Any other website (our own build may read all sites): the same few facts the toolbar click reads, so the panel follows your tab.
  async function readOtherPage(tab, mine, held) {
    const site = OutreachPage.hostOf(tab.url);
    if (held && held.url && !held.idle && (held.url === tab.url.split("#")[0] || (!held.selection && OutreachPage.hostOf(held.url) === site))) return; // another page of the same website
    try {
      const [out] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["page_facts.js"] });
      if (mine === tabSeq) await chrome.storage.session.set({ page: out && out.result ? { ...out.result, selection: "", at: Date.now() } : null });
    } catch (e) { if (mine === tabSeq) await chrome.storage.session.set({ page: null }); }
  }

  const LINKEDIN_RECORD = /linkedin\.com\/(?:(in|company)\/([^/?#]+)|search\/results\/people|sales\/(?:lead|company)\/)/i;
  const recordKey = (url) => { const m = LINKEDIN_RECORD.exec(url || ""); return m ? (m[1] ? m[1] + "/" + m[2] : String(url).split("#")[0]).toLowerCase() : ""; };
  const MAIL_OPEN = /#.+\/[A-Za-z0-9]{12,}/;

  async function readActiveTab() {
    if (!cfg.linkedin || document.hidden) return; // each tab has its own panel: only the one on screen reads
    const mine = ++tabSeq;
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true }).catch(() => []);
    const held = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
    const { launcherHidden } = (await chrome.storage.local.get("launcherHidden").catch(() => ({}))) || {};
    if (mine !== tabSeq) return;
    const url = (tab && tab.url) || "";
    const site = OutreachPage.hostOf(url);
    const kind = OutreachPage.kind(url);
    const put = (page) => chrome.storage.session.set({ page: page && { ...page, at: Date.now() } });
    if (!site || site === OutreachPage.hostOf(host) || OutreachPage.listed(site, launcherHidden || [])) return held ? put(null) : undefined;
    if (kind === "site") return readOtherPage(tab, mine, held);
    if (kind === "home" || kind === "hide") return held && held.url === url.split("#")[0] ? undefined : put({ url: url.split("#")[0], idle: "none" });

    const same = held && !held.idle && (kind === "linkedin" ? held.linkedin && recordKey(held.linkedin.url) === recordKey(url)
      : kind === "mail" ? held.mail && held.mail.url === url : kind === "calendar" ? held.calendar : held.crm && held.url === url.split("#")[0]);
    const open = kind === "linkedin" ? recordKey(url) : kind === "mail" ? MAIL_OPEN.test(url) : true;
    if (!same) await put({ url, idle: kind, reading: Boolean(open) && (kind === "linkedin" || kind === "mail") });
    if (!open || mine !== tabSeq) return;
    try {
      await chrome.tabs.sendMessage(tab.id, { type: kind + "-read-now" });
    } catch (e) {
      if (!/receiving end does not exist/i.test(String(e && e.message))) return;
      const js = { linkedin: ["linkedin_reader.js", "linkedin.js"], mail: ["gmail.js"], calendar: ["calendar.js"], crm: ["crm.js"] }[kind];
      await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: js }).catch(() => {});
    }
  }
  if (cfg.linkedin) {
    chrome.tabs.onActivated.addListener(() => { readActiveTab(); });
    document.addEventListener("visibilitychange", async () => {
      if (document.hidden) return;
      const before = JSON.stringify(shownPage);
      await readActiveTab();
      const now = ((await chrome.storage.session.get("page").catch(() => ({}))) || {}).page;
      if (JSON.stringify(shownPage) === before && JSON.stringify(now) !== before) showPage(now);
    });
    chrome.tabs.onUpdated.addListener((id, info, tab) => { if (tab.active && (info.url || info.status === "complete")) readActiveTab(); });
  }

  if (cfg.tool) { // our own build: a tool beside the pages you work on; the full app only ever opens in its own tab
    const showFocus = (f) => { if (f && f.email && Date.now() - (f.at || 0) < 120000) { chrome.storage.session.remove("focus").catch(() => {}); lookupSender({ email: f.email, name: "" }); } };
    chrome.storage.onChanged.addListener((changes, area) => { if (area === "session" && changes.focus) showFocus(changes.focus.newValue); });
    setTimeout(() => chrome.storage.session.get("focus").then((s) => showFocus(s && s.focus)).catch(() => {}), 700); // after the open tab has been read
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
