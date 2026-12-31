(function () {
  try {
    if (window.__aivSite) return;
    window.__aivSite = 1;
    var HIT = __HIT__, FORM = __FORM__, TAG = __TAG__;
    var store = window.localStorage, vid = store.getItem("aiv_vid");
    if (!vid) { vid = Math.random().toString(36).slice(2) + Date.now().toString(36); store.setItem("aiv_vid", vid); }
    var tag = new URLSearchParams(location.search).get(TAG);
    if (tag) store.setItem("aiv_tag", tag);
    tag = tag || store.getItem("aiv_tag") || "";

    var send = function (to, body) {
      var b = JSON.stringify(body);
      if (navigator.sendBeacon && navigator.sendBeacon(to, new Blob([b], { type: "text/plain" }))) return;
      fetch(to, { method: "POST", body: b, keepalive: true, mode: "no-cors" }).catch(function () {});
    };
    var here = function () { return location.origin + location.pathname; };
    var last = "";
    var hit = function (ref) {
      last = here();
      send(HIT, { vid: vid, tag: tag, url: location.href.split("#")[0], title: document.title, ref: ref });
    };
    hit(document.referrer);

    // Sites that change page without reloading: wait a moment so the new title is there.
    var moved = function () {
      setTimeout(function () { try { if (here() !== last) hit(last); } catch (e) {} }, 300);
    };
    ["pushState", "replaceState"].forEach(function (name) {
      var was = history[name];
      history[name] = function () { var out = was.apply(this, arguments); moved(); return out; };
    });
    window.addEventListener("popstate", moved);
    if (!FORM) return;

    var EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
    var PRIVATE = /passw|card.?(number|no\b|holder)|credit.?card|debit.?card|\bcv[vc]2?\b|security.?code/i;
    var SKIP = { hidden: 1, password: 1, file: 1, submit: 1, button: 1, reset: 1, image: 1 };
    var clip = function (v, n) { return String(v == null ? "" : v).replace(/\s+/g, " ").trim().slice(0, n); };
    var labelOf = function (el) {
      var l = el.labels && el.labels[0];
      return clip(el.getAttribute("aria-label") || (l && l.textContent) || el.placeholder || "", 80);
    };
    var post = function (form, fields) {
      if (fields.some(function (f) { return EMAIL.test(f.v); })) send(FORM, { vid: vid, url: here(), form: form, fields: fields.slice(0, 40) });
    };

    var read = function (form) {
      var out = [], els = form.elements;
      for (var i = 0; i < els.length; i++) {
        var el = els[i], type = (el.type || "").toLowerCase(), auto = el.getAttribute("autocomplete") || "", label = labelOf(el);
        var key = clip(el.getAttribute("name") || el.id || el.getAttribute("formcontrolname") || label, 80);
        if (type === "password" || /^cc-/.test(auto) || PRIVATE.test(key + " " + label)) return null;
        if (SKIP[type] || el.disabled || !key || !("value" in el) || el.tagName === "OUTPUT") continue;
        if ((type === "checkbox" || type === "radio") && !el.checked) continue;
        var v = type === "checkbox" && (el.value === "on" || el.value === "true") ? "yes" : el.value;
        if (el.tagName === "SELECT") v = el.value ? Array.prototype.map.call(el.selectedOptions, function (o) { return o.text; }).join(", ") : "";
        v = clip(v, 500);
        if (v) out.push({ k: key, l: label, t: el.tagName === "TEXTAREA" ? "textarea" : type, a: auto, v: v });
      }
      return out;
    };
    document.addEventListener("submit", function (ev) {
      try {
        var form = ev.target;
        if (!form || form.tagName !== "FORM" || form.hasAttribute("data-aiv-ignore")) return;
        var fields = read(form), head = form.querySelector("h1,h2,h3,h4,legend");
        if (fields) post({ id: clip(form.getAttribute("id"), 120), name: clip(form.getAttribute("name"), 120), title: clip(form.getAttribute("aria-label") || (head && head.textContent), 80) }, fields);
      } catch (e) {}
    }, true);

    // HubSpot's embedded forms can sit in a frame of their own, where the listener above cannot see them; they announce each answer instead.
    var fromHubSpot = function (id, list) {
      var fields = (list || []).filter(function (f) { return f && f.name && !/(^|\/)hs_/.test(f.name); })
        .map(function (f) { return { k: clip(String(f.name).split("/").pop(), 80), l: "", t: "", a: "", v: clip(Array.isArray(f.value) ? f.value.join(", ") : f.value, 500) }; });
      if (!fields.some(function (f) { return PRIVATE.test(f.k); })) post({ id: clip(id, 120), name: "", title: "" }, fields.filter(function (f) { return f.v; }));
    };
    window.addEventListener("message", function (ev) {
      try {
        var d = ev.data;
        if (!d || d.type !== "hsFormCallback" || d.eventName !== "onFormSubmit") return;
        if (ev.origin !== location.origin && !/\.(hsforms|hubspot)\.(com|net)$/.test(new URL(ev.origin).hostname)) return;
        var got = d.data && d.data.submissionValues ? d.data.submissionValues : d.data;
        fromHubSpot(d.id, Array.isArray(got) ? got : Object.keys(got || {}).map(function (k) { return { name: k, value: got[k] }; }));
      } catch (e) {}
    });
    window.addEventListener("hs-form-event:on-submission:success", function (ev) {
      try {
        window.HubSpotFormsV4.getFormFromEvent(ev).getFormFieldValues().then(function (list) { fromHubSpot(ev.detail && ev.detail.formId, list); }).catch(function () {});
      } catch (e) {}
    });
  } catch (e) {}
})();
