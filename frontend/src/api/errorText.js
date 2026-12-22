const NETWORK_WORDING = /failed to fetch|networkerror|load failed|network request failed|err_/i;

export function isNetworkError(err) {
  return !!err && (err.name === "TypeError" || err instanceof TypeError) && NETWORK_WORDING.test(String(err.message || ""));
}

export function networkErrorText({ isGet = true, isAuth = false, offline = false } = {}) {
  if (offline) return "You're offline. Check your internet connection, then try again.";
  if (isAuth) {
    return "We couldn't reach the server to sign you in. Refresh the page (Ctrl+Shift+R, or Cmd+Shift+R on Mac) and try again. "
      + "If it keeps happening, try another browser or network: a work firewall, VPN or browser extension may be blocking the site.";
  }
  if (isGet) return "We couldn't reach the server. Check your connection and refresh the page.";
  return "We couldn't reach the server, so this may not have been saved. Check your connection, refresh the page and look before trying again.";
}

export function statusErrorText(status, { isGet = true } = {}) {
  switch (status) {
    case 400: return "Something in that request wasn't right. Check the details and try again.";
    case 401: return "Your session ended. Please sign in again.";
    case 403: return "You don't have access to this. Ask your admin if you need it.";
    case 404: return "We couldn't find that. It may have been deleted or moved.";
    case 405: return "This page is out of date. Refresh it (Ctrl+Shift+R, or Cmd+Shift+R on Mac) and try again.";
    case 408: return "That took too long. Try again.";
    case 409: return "This was changed somewhere else. Refresh the page and try again.";
    case 413: return "Upload too large (413). Record 30–60 seconds; the app compresses audio before send.";
    case 422: return "Some details are missing or not valid. Check the form and try again.";
    case 429: return "Too many attempts in a short time. Wait a minute and try again.";
    case 502:
    case 503:
    case 504:
      return isGet ? "The server didn't answer. Try again in a minute."
        : "The server took too long to answer, so we can't tell whether it was saved. Look at the business before trying again.";
    default:
      if (status >= 500) return "Something went wrong on our side. Try again in a minute.";
      return `Request failed with status ${status}`;
  }
}
