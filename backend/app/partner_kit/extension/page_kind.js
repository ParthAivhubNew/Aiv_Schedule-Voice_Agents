(function (root) {
  "use strict";
  // Entries match whole host labels; one ending in a dot covers every country ending (yahoo. = yahoo.co.uk).
  const WORK = { mail: [], calendar: [], linkedin: ["linkedin.com"],
    crm: ["app.hubspot.com", "app-eu1.hubspot.com", "lightning.force.com", "my.salesforce.com", "pipedrive.com"] };
  const HOME = ["bing.com", "duckduckgo.com", "yahoo.", "ecosia.org", "yandex.", "baidu.com", "brave.com", "startpage.com", "perplexity.ai",
    "outlook.com", "outlook.live.com", "outlook.office.com", "outlook.office365.com", "live.com", "office.com", "sharepoint.com", "proton.me", "icloud.com",
    "notion.so", "slack.com", "trello.com", "asana.com", "atlassian.net", "monday.com", "airtable.com", "figma.com", "canva.com", "dropbox.com", "zoom.us",
    "github.com", "gitlab.com", "stackoverflow.com", "chatgpt.com", "openai.com", "claude.ai",
    "yell.com", "yelp.", "checkatrade.com", "trustpilot.com", "tripadvisor.", "freeindex.co.uk", "thomsonlocal.com", "endole.co.uk", "opencorporates.com",
    "company-information.service.gov.uk", "crunchbase.com", "glassdoor.", "indeed.", "rightmove.co.uk", "zoopla.co.uk"];
  const HIDE = ["youtube.com", "youtu.be", "netflix.com", "twitch.tv", "vimeo.com", "tiktok.com", "spotify.com", "soundcloud.com", "disneyplus.com",
    "primevideo.com", "iplayer.co.uk", "facebook.com", "instagram.com", "x.com", "twitter.com", "threads.net", "threads.com", "reddit.com", "pinterest.",
    "snapchat.com", "discord.com", "whatsapp.com", "telegram.org", "messenger.com", "quora.com", "medium.com", "wikipedia.org", "bbc.co.uk", "bbc.com",
    "theguardian.com", "dailymail.co.uk", "sky.com", "cnn.com", "nytimes.com", "amazon.", "ebay.", "etsy.com", "vinted.", "gumtree.com"];
  const PLAIN = /\b(limited|ltd|llp|plc|inc|llc|the|company|co|uk|group)\b/g;

  const listed = (host, list) => list.some((e) => (e.endsWith(".") ? ("." + host).includes("." + e) : host === e || host.endsWith("." + e)));
  const hostOf = (url) => { try { const u = new URL(url); return /^https?:$/.test(u.protocol) ? u.hostname.toLowerCase().replace(/^www\./, "") : ""; } catch (e) { return ""; } };
  const squash = (s) => String(s || "").toLowerCase().replace(/&/g, " and ").replace(PLAIN, " ").replace(/[^a-z0-9]/g, "");

  // "site" may be a company; "home" and "hide" never are (on "hide" our own build closes the panel too).
  function kind(url) {
    const host = hostOf(url);
    if (!host || !host.includes(".") || /^[\d.]+$/.test(host) || host.startsWith("[")) return "home";
    for (const [name, list] of Object.entries(WORK)) if (listed(host, list)) return name;
    return listed(host, HIDE) ? "hide" : listed(host, HOME) ? "home" : "site";
  }

  function fits(name, url) {
    const names = [squash(name), squash(String(name || "").replace(/&|\band\b/gi, " "))].filter((n) => n.length >= 3);
    return hostOf(url).split(".").slice(0, -1).map(squash).some((l) => l.length >= 3 && names.some((n) => l.includes(n) || (l.length >= 4 && n.includes(l))));
  }

  // The name a website gives itself, only when its web address agrees.
  function companyName(p) {
    if (kind(p.url) !== "site") return "";
    const parts = String(p.title || "").split(/\s+[|\u2013\u2014:-]\s+/);
    return ([p.org, p.site, ...parts].map((x) => String(x || "").trim()).find((x) => x && x.length <= 120 && fits(x, p.url))) || "";
  }

  function add(more) {
    for (const [name, list] of Object.entries(more)) (WORK[name] || (name === "hide" ? HIDE : HOME)).push(...list);
  }

  root.OutreachPage = { add, kind, hostOf, fits, companyName, listed };
})(globalThis);
