// Sign-in tokens.
// The access token is short-lived and sent on every request; the refresh token gets a new one
// when it expires. In a browser tab they live in sessionStorage, so closing the tab signs out.
// In the installed phone app (home-screen icon) they live in localStorage, so the user stays
// signed in between launches.

const ACCESS_KEY = "outreach_access_token";
const REFRESH_KEY = "outreach_refresh_token";
const OPERATOR_KEY = "aivhub_operator";
export const AUTH_LOST_EVENT = "outreach-auth-lost";
export const PASSWORD_CHANGE_EVENT = "outreach-password-change";
export const SESSION_SET_EVENT = "outreach-session-set"; // a person just signed in: the brand and policy are read for their account

function isInstalledApp() {
  try {
    return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  } catch (_) {
    return false;
  }
}

// Storage that holds the sign-in for this launch mode.
export function authStorage() {
  return isInstalledApp() ? localStorage : sessionStorage;
}

function read(key) {
  try {
    return authStorage().getItem(key) || "";
  } catch (_) {
    return "";
  }
}

function write(key, value) {
  try {
    if (value) authStorage().setItem(key, value);
    else {
      sessionStorage.removeItem(key);
      localStorage.removeItem(key);
    }
  } catch (_) {}
}

// Inside a partner's page the token comes from the partner's server, lives only in memory, and is renewed by asking
// that page (see src/embed). Nothing is written to storage.
let embedAuth = null;

export function setEmbedAuth(auth) {
  embedAuth = auth;
}

export function getAccessToken() {
  return embedAuth ? embedAuth.token : read(ACCESS_KEY);
}

export function setSession({ access_token, refresh_token, operator } = {}) {
  if (access_token) write(ACCESS_KEY, access_token);
  if (refresh_token) write(REFRESH_KEY, refresh_token);
  if (operator) write(OPERATOR_KEY, JSON.stringify(operator));
  if (access_token && operator) {
    try { window.dispatchEvent(new Event(SESSION_SET_EVENT)); } catch (_) { /* no window: nothing is listening */ }
  }
}

// Personal data kept in this browser for convenience. It is removed on sign-out so it never outlives the session.
const PERSONAL_KEYS = ["aivhub_company_profile", "aivhub_sources", "aivhub_services", "aivhub_faq", "aivhub_calling_v1_notes",
  "aivhub_find_first", "aivhub_twilio_sid", "aivhub_twilio_token", "aivhub_common_ai"];

export function clearPersonalData() {
  try {
    PERSONAL_KEYS.forEach((k) => {
      localStorage.removeItem(k);
      sessionStorage.removeItem(k);
    });
  } catch (_) {}
}

export function clearSession() {
  write(ACCESS_KEY, "");
  write(REFRESH_KEY, "");
  write(OPERATOR_KEY, "");
  clearPersonalData();
}

// A new tab has no tokens of its own but the browser still holds the sign-in cookie: ask for a session with it.
// Resolves to the operator, or null when nobody is signed in.
export async function restoreSession() {
  if (embedAuth || read(ACCESS_KEY)) return null;
  try {
    const res = await fetch("/api/auth/refresh", { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "outreach" }, body: "{}" });
    if (!res.ok) return null;
    const data = await res.json();
    setSession(data);
    return data.operator || null;
  } catch (_) {
    return null;
  }
}

// Who is signed in, by id ("" for nobody), so what is kept for one person can be dropped when someone else signs in.
export function signedInId() {
  try { return String(JSON.parse(read(OPERATOR_KEY) || "null")?.id ?? ""); } catch (_) { return ""; }
}

export function hasSession() {
  return Boolean(read(ACCESS_KEY) && read(REFRESH_KEY));
}

// Adds the access token to a URL for things that cannot send headers
// (<audio src>, download links, WebSockets).
export function withToken(url) {
  const token = getAccessToken();
  if (!token) return url;
  return `${url}${url.includes("?") ? "&" : "?"}access_token=${encodeURIComponent(token)}`;
}

let refreshing = null;

// Gets a new access token with the refresh token. Several callers share one request.
export function refreshSession() {
  if (embedAuth) return embedAuth.refresh();
  if (refreshing) return refreshing;
  // With no token of its own (a new tab) the browser's shared cookie is used; the header tells the server this is our page asking.
  const refresh_token = read(REFRESH_KEY);
  refreshing = fetch("/api/auth/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "outreach" },
    body: JSON.stringify(refresh_token ? { refresh_token } : {}),
  })
    .then(async (res) => {
      if (!res.ok) return false;
      const data = await res.json();
      setSession(data);
      return true;
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export function announceAuthLost() {
  clearSession();
  try {
    window.dispatchEvent(new Event(AUTH_LOST_EVENT));
  } catch (_) {}
}

export const ACCESS_OFF_LINE = "Your access has been switched off. Ask your administrator.";

// True when a refused request says this person's access was switched off (403, code access_off).
export function isAccessOff(body) {
  if (!body || typeof body !== "object") return false;
  const d = body.detail;
  return body.code === "access_off" || (!!d && typeof d === "object" && d.code === "access_off");
}

// Back to sign-in, with the server's sentence waiting for the sign-in screen to show.
export function announceAccessOff(body) {
  const d = body && body.detail;
  const sentence = typeof d === "string" ? d : d && typeof d === "object" && d.message ? d.message : ACCESS_OFF_LINE;
  try {
    sessionStorage.setItem("aivhub_signout_reason", "access_off");
    sessionStorage.setItem("aivhub_signout_message", sentence);
  } catch (_) { /* the screen then shows the default sentence */ }
  announceAuthLost();
}

export function announcePasswordChange() {
  try {
    window.dispatchEvent(new Event(PASSWORD_CHANGE_EVENT));
  } catch (_) {}
}
