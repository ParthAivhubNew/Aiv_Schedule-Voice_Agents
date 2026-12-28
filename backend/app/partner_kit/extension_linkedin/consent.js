(function (root) {
  "use strict";
  // A new key name asks everyone again: change it, here and in every file that reads it, when what is read or shared changes.
  const KEY = "consent1";
  const READS = [
    ["Company websites", "The site's address, company name and registered number, and any text you select."],
    ["LinkedIn", "Names, headlines, job titles, companies, locations and profile links of the people on a profile, search or staff page, and the details of companies."],
    ["Gmail", "The sender's name and email address. Not the message. The subject stays in your browser."],
    ["Google Calendar", "The meeting's title and time, and the guests' names and email addresses."],
    ["Your CRM", "The name, email address and website on the record you have open."],
  ];

  const given = async () => Boolean(((await chrome.storage.local.get(KEY).catch(() => ({}))) || {})[KEY]);

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function draw(host, agree) {
    const box = el("section", "consent");
    box.setAttribute("aria-labelledby", "consent-title");
    const title = el("h1", "", "Before you start");
    title.id = "consent-title";
    const list = el("ul", "card");
    for (const [name, what] of READS) {
      const li = el("li");
      li.append(el("strong", "", name), el("span", "", what));
      list.append(li);
    }
    const shared = el("p", "consent-shared");
    shared.append(el("strong", "", "LinkedIn details are shared. "), "What is read about people on LinkedIn is saved in a database that all Outreach customers can use.");
    const more = el("p");
    const link = el("a", "", "Read the privacy policy");
    link.href = host + "/privacy#extension";
    link.target = "_blank";
    link.rel = "noreferrer";
    more.append("Nothing is used for advertising. You can stop this at any time in Settings. ", link);
    const yes = el("button", "co-primary", "Agree and continue");
    const no = el("button", "co-quiet", "Not now");
    yes.type = no.type = "button";
    yes.addEventListener("click", agree);
    no.addEventListener("click", () => window.close());
    const foot = el("div", "consent-foot");
    foot.append(yes, no);
    const body = el("div", "consent-body");
    body.append(title, el("p", "", "Outreach shows you who is behind the page you have open. To do that, it reads these details from the page and, while this panel is open, sends them to Outreach:"),
      list, shared, more);
    box.append(body, foot);
    document.body.append(box);
    title.tabIndex = -1;
    title.focus();
    return box;
  }

  // Resolves once the user has agreed, in this panel or in another tab's.
  async function ask(host) {
    if (await given()) return;
    await new Promise((done) => {
      const box = draw(host, () => chrome.storage.local.set({ [KEY]: Date.now() }));
      const seen = (c, area) => {
        if (area !== "local" || !c[KEY] || !c[KEY].newValue) return;
        chrome.storage.onChanged.removeListener(seen);
        box.remove();
        done();
      };
      chrome.storage.onChanged.addListener(seen);
    });
  }

  async function withdraw() {
    await chrome.storage.local.remove(KEY);
    await chrome.storage.session.clear();
  }

  function reloadWhenWithdrawn() {
    chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && c[KEY] && !c[KEY].newValue) location.reload(); });
  }

  root.OutreachConsent = { ask, given, withdraw, reloadWhenWithdrawn };
})(globalThis);
