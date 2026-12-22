// The Outreach button on the edge of the pages you visit: click it to open the side panel for that page, drag it along either edge,
// or press × to hide it on that site. It reads nothing itself and adds nothing else to the page (it lives in its own shadow root).
(function () {
  "use strict";
  if (window.top !== window || globalThis.__outreachLauncherOn || !document.documentElement) return;
  globalThis.__outreachLauncherOn = true;
  const site = location.hostname.replace(/^www\./, "");
  if (!site) return;

  chrome.storage.local.get(["launcherHidden", "launcherOff", "launcherSpot", "outreachHost"]).then((s) => {
    const hidden = s.launcherHidden || [];
    let own = "";
    try { own = new URL(s.outreachHost || "").hostname.replace(/^www\./, ""); } catch (e) { /* not signed in yet */ }
    if (s.launcherOff || hidden.some((d) => site === d || site.endsWith("." + d)) || (own && own === site)) return;
    draw(s.launcherSpot || { side: "right", top: 40 });
  }).catch(() => {});

  function draw(spot) {
    const host = document.createElement("div");
    host.setAttribute("data-outreach", "launcher");
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `<style>
      :host { all: initial; }
      .l { position: fixed; z-index: 2147483646; display: flex; align-items: center; gap: 2px; font: 600 12px system-ui, sans-serif; touch-action: none; user-select: none; }
      .b { width: 38px; height: 38px; display: grid; place-items: center; background: #152329; border: 0; cursor: grab; box-shadow: 0 6px 18px -6px rgba(0,0,0,.45); }
      .right .b { border-radius: 12px 0 0 12px; } .left .b { border-radius: 0 12px 12px 0; }
      .b:active { cursor: grabbing; }
      .x { position: absolute; top: -6px; left: -6px; z-index: 1; width: 16px; height: 16px; box-sizing: border-box; display: grid; place-items: center; padding: 0;
           border-radius: 50%; border: 1px solid rgba(255,255,255,.7); color: #2a3a40; cursor: pointer; opacity: 0; transition: opacity .15s, transform .15s;
           background: radial-gradient(circle at 32% 28%, #fff 0 18%, #eef2f3 45%, #c9d3d6 100%);
           box-shadow: 0 2px 4px rgba(0,0,0,.28), 0 1px 1px rgba(0,0,0,.18), inset 0 -1.5px 2px rgba(0,0,0,.14), inset 0 1px 1px rgba(255,255,255,.9); }
      .x svg { display: block; width: 7px; height: 7px; }
      .x:hover { transform: scale(1.12); }
      .x:active { transform: scale(.94); box-shadow: 0 1px 2px rgba(0,0,0,.25), inset 0 1px 2px rgba(0,0,0,.2); }
      .left .x { left: auto; right: -5px; }
      .l:hover .x, .x:focus-visible { opacity: 1; }
    </style>
    <div class="l"><button class="x" type="button" aria-label="Hide Outreach on this site" title="Hide on this site"><svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2 2l6 6M8 2L2 8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></button>
    <button class="b" type="button" aria-label="Open Outreach" title="Open Outreach (drag to move)">
      <svg width="20" height="20" viewBox="2 2 38 38" aria-hidden="true"><g fill="#90E3CF"><path d="M5 23A14 14 0 0 1 23 5l-4.7 4.7A8 8 0 1 0 30.3 21.7l4.7-4.7A14 14 0 1 1 5 23Z"/><path d="M23 3h14v14l-5-5-10 10-4-4 10-10Z"/></g></svg>
    </button></div>`;
    const box = root.querySelector(".l");
    const btn = root.querySelector(".b");
    const place = (p) => {
      box.className = "l " + p.side;
      box.style.left = p.side === "left" ? "0" : "auto";
      box.style.right = p.side === "right" ? "0" : "auto";
      box.style.top = Math.min(92, Math.max(4, p.top)) + "%";
    };
    place(spot);

    let drag = null;
    btn.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, moved: false }; btn.setPointerCapture(e.pointerId); });
    btn.addEventListener("pointermove", (e) => {
      if (!drag) return;
      if (!drag.moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 5) return;
      drag.moved = true;
      box.style.top = Math.min(innerHeight - 40, Math.max(0, e.clientY - 19)) + "px";
      box.style.left = Math.min(innerWidth - 40, Math.max(0, e.clientX - 19)) + "px";
      box.style.right = "auto";
    });
    btn.addEventListener("pointerup", (e) => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      if (!moved) { chrome.runtime.sendMessage({ type: "open-panel" }).catch(() => {}); return; }
      spot = { side: e.clientX < innerWidth / 2 ? "left" : "right", top: Math.round((Math.max(0, e.clientY - 19) / innerHeight) * 100) };
      place(spot);
      chrome.storage.local.set({ launcherSpot: spot }).catch(() => {});
    });
    root.querySelector(".x").addEventListener("click", async () => {
      host.remove();
      const s = await chrome.storage.local.get("launcherHidden").catch(() => ({}));
      const list = Array.from(new Set([...(s.launcherHidden || []), site])).slice(-500);
      chrome.storage.local.set({ launcherHidden: list }).catch(() => {});
    });
    chrome.storage.onChanged.addListener((c, area) => {
      if (area !== "local") return;
      if (c.launcherSpot && c.launcherSpot.newValue) { spot = c.launcherSpot.newValue; place(spot); }
      if ((c.launcherOff && c.launcherOff.newValue) || (c.launcherHidden && (c.launcherHidden.newValue || []).includes(site))) host.remove();
    });
    document.documentElement.appendChild(host);
  }
})();
