// The staff admin portal's own API client. Staff tokens are kept apart from client sign-ins
// (own sessionStorage key) and only ever sent to /api/admin-api.

const TOKEN_KEY = "outreach_staff_token";
const STAFF_KEY = "outreach_staff";
export const STAFF_SIGNED_OUT = "outreach-staff-signed-out";

function read(key) {
  try {
    return sessionStorage.getItem(key) || "";
  } catch (_) {
    return "";
  }
}

export function savedStaff() {
  try {
    return read(TOKEN_KEY) ? JSON.parse(read(STAFF_KEY) || "null") : null;
  } catch (_) {
    return null;
  }
}

export function saveSession(token, staff) {
  try {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(STAFF_KEY, JSON.stringify(staff));
  } catch (_) {}
}

export function signOut() {
  try {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(STAFF_KEY);
  } catch (_) {}
  window.dispatchEvent(new Event(STAFF_SIGNED_OUT));
}

function putFile(path, file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", `/api/admin-api${path}`);
    const token = read(TOKEN_KEY);
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText || "{}"); } catch (_) { /* not JSON, e.g. a proxy error page */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(data.detail || (xhr.status === 413 ? "The server or a proxy in front of it refused a file that large. Put it in the server's imports folder instead." : `Upload failed (${xhr.status})`)));
    };
    xhr.onerror = () => reject(new Error("The upload was interrupted. For very large files, put them in the server's imports folder instead."));
    xhr.send(file);
  });
}

async function request(path, { method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = read(TOKEN_KEY);
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`/api/admin-api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && token && !/^\/(login|2fa\/confirm)$/.test(path)) {
    signOut();
    throw new Error("Your staff session ended. Please sign in again.");
  }
  if (!res.ok) {
    // A detail object (e.g. the margin guard's {code, message, items}) keeps its fields on the error as `info`.
    const info = data.detail && typeof data.detail === "object" && !Array.isArray(data.detail) ? data.detail : null;
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : info ? info.message : data.detail;
    throw Object.assign(new Error(detail || `Request failed (${res.status})`), { status: res.status, info });
  }
  return data;
}

const q = encodeURIComponent;

export const adminApi = {
  login: (email, password, code) => request("/login", { method: "POST", body: { email, password, code: code || null } }),
  confirm2fa: (ticket, code) => request("/2fa/confirm", { method: "POST", body: { ticket, code } }),
  acceptInvite: (token, password) => request("/invite/accept", { method: "POST", body: { token, password } }),
  removeStaff: (id) => request(`/staff/${q(id)}`, { method: "DELETE" }),
  resendInvite: (id) => request(`/staff/${q(id)}/invite`, { method: "POST" }),
  me: () => request("/me"),
  dashboard: (includeAivhub = true) => request(`/dashboard?include_aivhub=${includeAivhub}`),
  platform: () => request("/platform"),
  configCheck: () => request("/config-check"),
  clients: (includeAivhub = true, includeArchived = false) => request(`/clients?include_aivhub=${includeAivhub}&include_archived=${includeArchived}`),
  client: (id) => request(`/clients/${q(id)}`),
  setClientStatus: (id, status) => request(`/clients/${q(id)}/status`, { method: "POST", body: { status } }),
  deleteClient: (id, confirmName) => request(`/clients/${q(id)}?confirm_name=${q(confirmName)}`, { method: "DELETE" }),
  previewAward: (id, body) => request(`/clients/${q(id)}/credit-awards/preview`, { method: "POST", body }),
  approveAward: (pendingId, confirm) => request(`/credit-awards/${q(pendingId)}/approve`, { method: "POST", body: { confirm } }),
  cancelAward: (pendingId) => request(`/credit-awards/${q(pendingId)}/cancel`, { method: "POST" }),
  awards: ({ orgId = "", month = "" } = {}) => request(`/credit-awards?org_id=${q(orgId)}&month=${q(month)}`),
  resetUserPassword: (orgId, userId) => request(`/clients/${q(orgId)}/users/${q(userId)}/reset-password`, { method: "POST" }),
  setEnforce: (id, enforce) => request(`/clients/${q(id)}/enforce`, { method: "PUT", body: { enforce } }),
  attachNumber: (orgId, e164) => request(`/clients/${q(orgId)}/numbers/attach`, { method: "POST", body: { e164 } }),
  telnyxAccountNumbers: () => request("/telnyx-account-numbers"),
  setWhatsapp: (orgId, numberId, enabled) => request(`/clients/${q(orgId)}/numbers/${q(numberId)}/whatsapp`, { method: "POST", body: { enabled } }),
  queue: () => request("/verifications"),
  plans: () => request("/plans"),
  billingEvents: (orgId = "") => request(`/billing-events${orgId ? `?org_id=${q(orgId)}` : ""}`),
  sendBillingReport: (year, month) => request("/billing-report/send", { method: "POST", body: { year, month } }),
  createPlan: (body) => request("/plans", { method: "POST", body }),
  updatePlan: (id, body) => request(`/plans/${q(id)}`, { method: "PUT", body }),
  syncPlan: (id) => request(`/plans/${q(id)}/sync-stripe`, { method: "POST" }),
  stripePrices: () => request("/stripe-prices"),
  sellStripePrice: (priceId, wallet, credits) => request("/plans/from-stripe", { method: "POST", body: { priceId, wallet, credits } }),
  telnyxCosts: (month) => request(`/telnyx-costs?month=${q(month)}`),
  voiceCheck: (month) => request(`/voice-reconciliation?month=${q(month)}`),
  runVoiceCheck: (month) => request(`/voice-reconciliation/run?month=${q(month)}`, { method: "POST" }),
  rates: () => request("/rates"),
  setRates: (rates, extra = {}) => request("/rates", { method: "PUT", body: { rates, ...extra } }),
  margins: () => request("/margins"),
  setMarginSettings: (body) => request("/margin-settings", { method: "PUT", body }),
  revenue: (month, includeAivhub = false) => request(`/revenue?month=${q(month)}&include_aivhub=${includeAivhub}`),
  revenueClients: (month, includeInternal = false) => request(`/revenue/clients?month=${q(month)}&include_internal=${includeInternal}`),
  fixedCosts: (month) => request(`/fixed-costs?month=${q(month)}`),
  addFixedCost: (body) => request("/fixed-costs", { method: "POST", body }),
  removeFixedCost: (id) => request(`/fixed-costs/${q(id)}`, { method: "DELETE" }),
  breakEven: (month) => request(`/break-even?month=${q(month)}`),
  providers: () => request("/providers"),
  demoOrgs: () => request("/demo-orgs"),
  createDemoOrg: (body) => request("/demo-orgs", { method: "POST", body }),
  extendDemoOrg: (id, days) => request(`/demo-orgs/${q(id)}/extend`, { method: "POST", body: { days } }),
  reinviteDemoOrg: (id) => request(`/demo-orgs/${q(id)}/invite`, { method: "POST" }),
  testProvider: (id) => request(`/providers/${q(id)}/test`, { method: "POST" }),
  customProviders: () => request("/providers/custom"),
  providerBudgets: () => request("/provider-budgets"),
  retention: () => request("/retention"),
  saveRetention: (body) => request("/retention", { method: "PUT", body }),
  runRetention: () => request("/retention/run", { method: "POST" }),
  saveProviderBudget: (id, body) => request(`/provider-budgets/${q(id)}`, { method: "PUT", body }),
  saveCustomProvider: (body) => request("/providers/custom", { method: "PUT", body }),
  removeCustomProvider: (id) => request(`/providers/custom/${q(id)}`, { method: "DELETE" }),
  partners: () => request("/partners"),
  approvePartnerApplication: (id, note = "") => request(`/partners/applications/${q(id)}/approve`, { method: "POST", body: { note } }),
  rejectPartnerApplication: (id, note = "") => request(`/partners/applications/${q(id)}/reject`, { method: "POST", body: { note } }),
  setPartnerStatus: (id, status) => request(`/partners/${q(id)}/status`, { method: "POST", body: { status } }),
  setPartnerAdminScreens: (id, enabled) => request(`/partners/${q(id)}/admin-screens`, { method: "POST", body: { enabled } }),
  developerAccess: (orgId = "") => request(`/developer-access?org_id=${q(orgId)}`),
  revokeKey: (id) => request(`/developer-access/keys/${q(id)}/revoke`, { method: "POST" }),
  disableWebhook: (id) => request(`/developer-access/webhooks/${q(id)}/disable`, { method: "POST" }),
  emailFinderReport: (days = 7) => request(`/email-finder-report?days=${q(days)}`),
  setEmailFinderOrder: (order) => request("/email-finder-order", { method: "PUT", body: { order } }),
  fitWeights: () => request("/fit-weights"),
  setFitWeights: (weights) => request("/fit-weights", { method: "PUT", body: { weights } }),
  consentList: (orgId = "") => request(`/consent?org_id=${q(orgId)}`),
  revokeConsent: (id, reason) => request(`/consent/${q(id)}/revoke`, { method: "POST", body: { reason } }),
  // The proof is a private file, so it is fetched with the staff token and saved from memory (a plain link would carry no sign-in).
  consentProof: async (id, fallbackName = "proof") => {
    const token = read(TOKEN_KEY);
    const res = await fetch(`/api/admin-api/consent/${q(id)}/proof`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
    if (!res.ok) throw new Error(((await res.json().catch(() => ({}))).detail) || `Request failed (${res.status})`);
    const name = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(res.headers.get("content-disposition") || "")?.[1];
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = name ? decodeURIComponent(name) : fallbackName;
    a.click();
    URL.revokeObjectURL(url);
  },
  sessionPolicy: () => request("/session-policy"),
  setSessionPolicy: (idle_minutes, max_hours) => request("/session-policy", { method: "PUT", body: { idle_minutes, max_hours } }),
  webSearch: () => request("/web-search"),
  setWebSearch: (deepseek) => request("/web-search", { method: "PUT", body: { deepseek } }),
  unitCosts: () => request("/unit-costs"),
  setUnitCosts: (body) => request("/unit-costs", { method: "PUT", body }),
  platformKeys: () => request("/platform-keys"),
  tpsScreening: () => request("/tps-screening"),
  saveTpsScreening: (api_key) => request("/tps-screening/save", { method: "POST", body: { api_key } }),
  testTpsScreening: () => request("/tps-screening/test", { method: "POST" }),
  clearTpsScreening: () => request("/tps-screening/clear", { method: "POST" }),
  savePlatformKey: (body) => request("/platform-keys/save", { method: "POST", body }),
  clearPlatformKey: (body) => request("/platform-keys/clear", { method: "POST", body }),
  savePlatformAssistant: (body) => request("/platform-keys/assistant", { method: "POST", body }),
  copyPlatformKey: (fromGroup, toGroup, providerName) => request("/platform-keys/copy", { method: "POST", body: { from_group: fromGroup, to_group: toGroup, provider_name: providerName } }),
  platformMailbox: () => request("/platform-mailbox"),
  logoJob: () => request("/logos"),
  setLogoJob: (body) => request("/logos", { method: "POST", body }),
  blockedLogos: () => request("/logos/blocked"),
  unblockLogo: (host) => request(`/logos/blocked/${q(host)}`, { method: "DELETE" }),
  savePlatformMailbox: (body) => request("/platform-mailbox", { method: "PUT", body }),
  clearPlatformMailbox: () => request("/platform-mailbox", { method: "DELETE" }),
  testPlatformMailbox: () => request("/platform-mailbox/test", { method: "POST" }),
  alerts: () => request("/alerts"),
  alertSeen: (id) => request(`/alerts/${encodeURIComponent(id)}/seen`, { method: "POST" }),
  platformAi: (scope = "scheduler") => request(`/platform-ai/${q(scope)}`),
  voiceCatalogue: () => request("/voice-catalogue"),
  setVoiceCatalogue: (body) => request("/voice-catalogue", { method: "PUT", body }),
  setPlatformAi: (scopeOrBody, maybeBody) => {
    const scope = typeof scopeOrBody === "string" ? scopeOrBody : "scheduler";
    const body = typeof scopeOrBody === "string" ? maybeBody : scopeOrBody;
    return request(`/platform-ai/${q(scope)}`, { method: "PUT", body });
  },
  logs: (orgId = "") => request(`/logs?limit=300${orgId ? `&org_id=${q(orgId)}` : ""}`),
  staff: () => request("/staff"),
  addStaff: (body) => request("/staff", { method: "POST", body }),
  patchStaff: (id, body) => request(`/staff/${q(id)}`, { method: "PATCH", body }),
  platformBalances: () => request("/platform-balances"),
  saveBalanceChecklist: (checklist) => request("/platform-balances/checklist", { method: "POST", body: { checklist } }),
  providerUsage: (provider, month) => request(`/provider-usage?provider=${q(provider)}&month=${q(month)}`),
  vendorCosts: (month) => request(`/vendor-costs?month=${q(month)}`),
  apollo: ({ days = 30, purpose = "", key = "", limit = 10, offset = 0 } = {}) => request(`/apollo?days=${days}&purpose=${q(purpose)}&key=${q(key)}&limit=${limit}&offset=${offset}`),
  addApolloKey: (body) => request("/apollo/keys", { method: "POST", body }),
  removeApolloKey: (id) => request(`/apollo/keys/${q(id)}`, { method: "DELETE" }),
  tavily: ({ days = 30, purpose = "", key = "", limit = 10, offset = 0 } = {}) => request(`/tavily?days=${days}&purpose=${q(purpose)}&key=${q(key)}&limit=${limit}&offset=${offset}`),
  registryFeeds: ({ limit = 10, offset = 0, source = "" } = {}) => request(`/registry-feeds?limit=${limit}&offset=${offset}&source=${q(source)}`),
  saveRegistryKey: (body) => request("/registry-feeds/keys", { method: "POST", body }),
  runRegistryJob: (body) => request("/registry-feeds/run", { method: "POST", body }),
  addTavilyKey: (body) => request("/tavily/keys", { method: "POST", body }),
  removeTavilyKey: (id) => request(`/tavily/keys/${q(id)}`, { method: "DELETE" }),
  socialOauthApps: () => request("/social-oauth-apps"),
  saveSocialOauthApp: (platform, body) => request(`/social-oauth-apps/${q(platform)}`, { method: "PUT", body }),
  meetingApps: () => request("/meeting-apps"),
  assistantFeedback: (days = 30) => request(`/assistant-feedback?days=${Number(days) || 30}`),
  setAssistantFeedbackStatus: (id, status) => request(`/assistant-feedback/${q(id)}`, { method: "PUT", body: { status } }),
  saveMeetingApp: (provider, body) => request(`/meeting-apps/${q(provider)}`, { method: "PUT", body }),
  modelPricing: () => request("/model-pricing"),
  saveModelPrice: (id, priceIn, priceOut, billing = "") => request(`/model-pricing/${q(id)}`, { method: "PUT", body: { priceIn, priceOut, billing } }),
  modelPricingMonthlyCost: (month) => request(`/model-pricing/monthly-cost?month=${q(month)}`),
  complianceNotice: () => request("/compliance/notice"),
  saveComplianceNotice: (body) => request("/compliance/notice", { method: "PUT", body }),
  optOuts: (search = "") => request(`/compliance/opt-outs?q=${q(search)}`),
  addOptOut: (body) => request("/compliance/opt-outs", { method: "POST", body }),
  removeOptOut: (id) => request(`/compliance/opt-outs/${q(id)}`, { method: "DELETE" }),
  dataSources: () => request("/data-sources"),
  createDataSource: (body) => request("/data-sources", { method: "POST", body }),
  updateDataSource: (id, body) => request(`/data-sources/${q(id)}`, { method: "PUT", body }),
  deleteDataSource: (id) => request(`/data-sources/${q(id)}`, { method: "DELETE" }),
  controlDataSource: (id, action) => request(`/data-sources/${q(id)}/${q(action)}`, { method: "POST" }),
  startDataSource: (id, queries) => request(`/data-sources/${q(id)}/start`, { method: "POST", body: { queries } }),
  dataSourceRuns: (id) => request(`/data-sources/${q(id)}/runs`),
  startPeopleJob: (id, body) => request(`/data-sources/${q(id)}/start`, { method: "POST", body: { job: "people", ...body } }),
  peopleStatus: (id) => request(`/data-sources/${q(id)}/people-status`),
  dataSourceFiles: (id) => request(`/data-sources/${q(id)}/files`),
  deleteDataSourceFile: (id, name) => request(`/data-sources/${q(id)}/files/${q(name)}`, { method: "DELETE" }),
  previewDataSource: (id) => request(`/data-sources/${q(id)}/preview`, { method: "POST" }),
  // Streams the file as the raw body (XHR, for upload progress): register files run to gigabytes.
  uploadDataSourceFile: (id, file, onProgress) => putFile(`/data-sources/${q(id)}/files?name=${q(file.name)}`, file, onProgress),
  uploadPostcodeFile: (file, prefix, onProgress) => putFile(`/registry-feeds/postcode-file?name=${q(file.name)}&prefix=${q(prefix)}`, file, onProgress),

  brands: () => request("/brands"),
  createBrand: (body) => request("/brands", { method: "POST", body }),
  editBrand: (id, body) => request(`/brands/${q(id)}`, { method: "PATCH", body }),
  deleteBrand: (id) => request(`/brands/${q(id)}`, { method: "DELETE" }),
  setBrandPolicy: (id, policy) => request(`/brands/${q(id)}/policy`, { method: "PUT", body: policy }),
  ruleSets: () => request("/rule-sets"),
  addBrandDomain: (id, host) => request(`/brands/${q(id)}/domains`, { method: "POST", body: { host } }),
  removeBrandDomain: (id, domainId) => request(`/brands/${q(id)}/domains/${q(domainId)}`, { method: "DELETE" }),
  brandOrganizations: () => request("/brand-organizations"),
  linkBrandOrg: (id, orgId) => request(`/brands/${q(id)}/organizations/${q(orgId)}`, { method: "PUT" }),
  unlinkBrandOrg: (id, orgId) => request(`/brands/${q(id)}/organizations/${q(orgId)}`, { method: "DELETE" }),
  businessRecords: (search = "", limit = 100, offset = 0) => request(`/business-records?q=${q(search)}&limit=${limit}&offset=${offset}`),
};
