import {
  announceAuthLost,
  announcePasswordChange,
  announceAccessOff,
  isAccessOff,
  getAccessToken,
  withToken,
  refreshSession,
  setSession,
  clearSession,
} from "./authStore";
import { postEventStream } from "./sseStream";
import { aiModelHeader } from "./aiModelPick";
import { announceDuplicates } from "../utils/duplicateNotice";
import { announceCompanyChanged } from "./companySync";
import { isNetworkError, networkErrorText, statusErrorText } from "./errorText";
import { askConfirm } from "../utils/ask";

const API_BASE = "/api";

// In-flight GET request deduplication map to prevent redundant concurrent fetches
const inFlightGetRequests = new Map();

export async function apiRequest(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}`;
  const { timeoutMs, signal: outerSignal, asBlob, withHeaders, ...fetchOptions } = options;
  const isGet = (!fetchOptions.method || fetchOptions.method.toUpperCase() === 'GET');

  // Deduplicate identical concurrent GET requests
  if (isGet && !outerSignal && !timeoutMs) {
    const existingPromise = inFlightGetRequests.get(url);
    if (existingPromise) {
      return existingPromise;
    }
  }

  const headers = {
    'Content-Type': 'application/json',
    ...(fetchOptions.headers || {}),
  };

  const isAuthCall = /^\/auth\/(login|refresh)$/.test(endpoint.startsWith('/') ? endpoint : `/${endpoint}`);

  if (fetchOptions.body && typeof fetchOptions.body === 'object' && !(fetchOptions.body instanceof FormData) && !(fetchOptions.body instanceof Blob)) {
    fetchOptions.body = JSON.stringify(fetchOptions.body);
  }

  if (fetchOptions.body instanceof FormData) {
    delete headers['Content-Type'];
  }

  const executeFetch = async () => {
    const controller = new AbortController();
    let timedOut = false;
    let timer = null;
    if (timeoutMs && timeoutMs > 0) {
      timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, timeoutMs);
    }
    if (outerSignal) {
      if (outerSignal.aborted) controller.abort();
      else outerSignal.addEventListener("abort", () => controller.abort(), { once: true });
    }

    try {
      const send = () => {
        const token = getAccessToken();
        const h = { ...headers, ...aiModelHeader() };
        if (token && !isAuthCall) h.Authorization = `Bearer ${token}`;
        return fetch(url, { ...fetchOptions, headers: h, signal: controller.signal });
      };
      let response = await send();

      // Expired access token: get a new one once and retry. No valid session: back to sign-in.
      if (response.status === 401 && !isAuthCall) {
        if (await refreshSession()) {
          response = await send();
        }
        if (response.status === 401) {
          announceAuthLost();
          throw new Error("Your session ended. Please sign in again.");
        }
      }
      if (response.status === 403 && !isAuthCall) {
        const peek = await response.clone().json().catch(() => ({}));
        if (peek && peek.code === "password_change_required") announcePasswordChange();
        else if (isAccessOff(peek)) announceAccessOff(peek);
      }

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        const genericMsg = statusErrorText(response.status, { isGet });
        let msg = genericMsg;
        if (typeof errData.detail === 'string') {
          msg = errData.detail;
        } else if (Array.isArray(errData.detail)) {
          msg = errData.detail.map(d => (d.msg ? `${d.loc ? d.loc.slice(-1)[0] + ': ' : ''}${d.msg}` : JSON.stringify(d))).join('; ');
        } else if (errData.detail && typeof errData.detail === 'object') {
          msg = errData.detail.message || JSON.stringify(errData.detail);
        } else if (errData.error) {
          msg = typeof errData.error === 'string' ? errData.error : JSON.stringify(errData.error);
        }
        const apiErr = new Error(msg);
        apiErr.status = response.status;
        apiErr.code = (errData.detail && errData.detail.code) || errData.code || "";
        apiErr.generic = msg === genericMsg;
        throw apiErr;
      }

      // withHeaders: the caller also needs the file name and counts the server sends in headers.
      if (asBlob && withHeaders) return { blob: await response.blob(), headers: response.headers };
      return asBlob ? await response.blob() : await response.json();
    } catch (error) {
      if (timedOut) {
        throw new Error("Request timed out — backend may be restarting or unreachable. Try again.");
      }
      if (error && (error.name === "AbortError" || error.message === "The user aborted a request.")) {
        throw error;
      }
      if (isNetworkError(error)) {
        const offline = typeof navigator !== "undefined" && navigator.onLine === false;
        const netErr = new Error(networkErrorText({ isGet, isAuth: url.startsWith(`${API_BASE}/auth/`), offline }));
        netErr.code = "network";
        netErr.cause = error;
        console.error(`API Error on ${url}:`, error);
        throw netErr;
      }
      console.error(`API Error on ${url}:`, error);
      throw error;
    } finally {
      if (timer) clearTimeout(timer);
    }
  };

  if (isGet && !outerSignal && !timeoutMs) {
    const p = executeFetch().finally(() => {
      // Clear from in-flight cache shortly after resolution
      setTimeout(() => {
        if (inFlightGetRequests.get(url) === p) {
          inFlightGetRequests.delete(url);
        }
      }, 1000);
    });
    inFlightGetRequests.set(url, p);
    return p;
  }

  return executeFetch();
}

// Low call minutes: the server warns before a call (or list) that may be cut short. The user
// can call anyway; the call then ends when the minutes run out, with a wrap-up a minute before.
const confirmShortCall = (send) => async (payload) => {
  try {
    return await send(payload);
  } catch (e) {
    if (e.code !== 'LOW_MINUTES' || typeof window === 'undefined') throw e;
    if (!(await askConfirm({ title: "Call anyway?", body: e.message, confirm: "Call anyway" }))) {
      const stop = new Error('Call not placed. Top up Voice credits in Plans & credits for longer calls.');
      stop.code = 'CANCELLED';
      throw stop;
    }
    return send({ ...payload, accept_capped: true });
  }
};

export const api = {
  // Auth & Team
  login: async (username, password, remember = false) => {
    const res = await apiRequest('/auth/login', { method: 'POST', body: { username, password, remember } });
    try { if (res?.remember) localStorage.setItem('aivhub_remember', '1'); else localStorage.removeItem('aivhub_remember'); } catch (_) {}
    setSession(res);
    return res;
  },
  logout: async () => {
    try { await apiRequest('/auth/logout', { method: 'POST' }); } catch (_) {}
    try { localStorage.removeItem('aivhub_remember'); } catch (_) {}
    clearSession();
  },
  getMe: () => apiRequest('/auth/me'),
  getSessionPolicy: () => apiRequest('/auth/session-policy'),
  saveSessionPolicy: (idle_minutes, max_hours) => apiRequest('/auth/session-policy', { method: 'PUT', body: { idle_minutes, max_hours } }),
  getSignupConfig: () => apiRequest('/auth/signup-config'),
  getPricing: () => apiRequest('/auth/pricing'),
  signup: (data) => apiRequest('/auth/signup', { method: 'POST', body: data }),
  forgotPassword: (email) => apiRequest('/auth/forgot-password', { method: 'POST', body: { email } }),
  resetPassword: (token, password) => apiRequest('/auth/reset-password', { method: 'POST', body: { token, password } }),
  resendVerification: (email) => apiRequest('/auth/resend-verification', { method: 'POST', body: { email } }),
  firebaseSignIn: async (idToken) => {
    const res = await apiRequest('/auth/firebase', { method: 'POST', body: { idToken } });
    setSession(res);
    return res;
  },
  getOnboarding: () => apiRequest('/auth/onboarding'),
  getCredits: () => apiRequest('/credits'),
  getLeadCredits: () => apiRequest('/credits/leads'),
  getWalletGlance: (wallet) => apiRequest(`/credits/wallet/${encodeURIComponent(wallet)}`),
  getNumbersOverview: () => apiRequest('/telnyx/overview'),
  getNumberRequirements: (country, numberType) => apiRequest(`/telnyx/requirements?country=${encodeURIComponent(country)}&number_type=${encodeURIComponent(numberType)}`),
  submitVerification: ({ entityType, texts, addresses, files }) => {
    const form = new FormData();
    form.append('entity_type', entityType);
    form.append('texts', JSON.stringify(texts || {}));
    form.append('addresses', JSON.stringify(addresses || {}));
    Object.entries(files || {}).forEach(([id, file]) => form.append(`doc_${id}`, file, file.name));
    return apiRequest('/telnyx/verification', { method: 'POST', body: form, timeoutMs: 120000 });
  },
  searchNumbers: ({ locality = '', areaCode = '', country = 'GB', numberType = 'local' }) =>
    apiRequest(`/telnyx/numbers/search?country=${country}&number_type=${numberType}&locality=${encodeURIComponent(locality)}&area_code=${encodeURIComponent(areaCode)}`),
  setAllowedCountries: (countries) => apiRequest('/telnyx/allowed-countries', { method: 'PUT', body: { countries } }),
  orderNumber: (n) => apiRequest('/telnyx/numbers/order', { method: 'POST', body: { phoneNumber: n.phoneNumber } }),
  releaseNumber: (id) => apiRequest(`/telnyx/numbers/${encodeURIComponent(id)}/release`, { method: 'POST' }),
  requestWhatsapp: (id) => apiRequest(`/wa/numbers/${encodeURIComponent(id)}/request`, { method: 'POST' }),
  checkWhatsapp: (id) => apiRequest(`/wa/numbers/${encodeURIComponent(id)}/check`, { method: 'POST' }),
  whatsappOff: (id) => apiRequest(`/wa/numbers/${encodeURIComponent(id)}/off`, { method: 'POST' }),
  getWaStatus: () => apiRequest('/wa/status'),
  getWaThreads: () => apiRequest('/wa/threads'),
  getWaThread: (id) => apiRequest(`/wa/threads/${encodeURIComponent(id)}`),
  sendWa: (id, payload) => apiRequest(`/wa/threads/${encodeURIComponent(id)}/send`, { method: 'POST', body: payload }),
  patchWaThread: (id, data) => apiRequest(`/wa/threads/${encodeURIComponent(id)}`, { method: 'PATCH', body: data }),
  startWaThread: (data) => apiRequest('/wa/threads', { method: 'POST', body: data }),
  getBillingOverview: () => apiRequest('/billing/overview'),
  getBillingAccess: () => apiRequest('/billing/access'),
  getEmbedSession: () => apiRequest('/embed/session'),
  getCreditHistory: (userId, page = 1, size = 25) => apiRequest(`/credits/people/${encodeURIComponent(userId)}/history?page=${page}&size=${size}`),
  getCreditPeople: (days = 30, userId = '') => apiRequest(`/credits/people?days=${days}&user_id=${encodeURIComponent(userId)}`),
  setCreditCap: (userId, cap, kind = 'monthly') => apiRequest(`/credits/people/${encodeURIComponent(userId)}/cap`, { method: 'PUT', body: kind === 'daily' ? { daily_cap: cap } : { monthly_cap: cap } }),
  getPartnerLinkUsage: (linkId, days = 30, userId = '') => apiRequest(`/partners/links/${encodeURIComponent(linkId)}/usage?days=${days}&user_id=${encodeURIComponent(userId)}`),
  getCreditUsage: (month, wallet = '') => apiRequest(`/credits/usage?month=${encodeURIComponent(month)}&wallet=${encodeURIComponent(wallet)}`),
  startCheckout: (plans, topups, back = '/', quantities = {}) => apiRequest('/billing/checkout', { method: 'POST', body: { plans, topups, back, quantities } }),
  openBillingPortal: (back = '/') => apiRequest('/billing/portal', { method: 'POST', body: { back } }),
  getLivePlans: () => apiRequest('/billing/subscriptions'),
  changePlan: (plan) => apiRequest('/billing/plan', { method: 'POST', body: { plan } }),
  cancelPlan: (wallet, cancel = true, reason = '', note = '') => apiRequest('/billing/cancel', { method: 'POST', body: { wallet, cancel, reason, note } }),
  getBillingEvents: (orgId = '') => apiRequest(`/admin-api/billing-events${orgId ? `?org_id=${encodeURIComponent(orgId)}` : ''}`),
  updateMe: (data) => apiRequest('/auth/me', { method: 'PATCH', body: data }),
  uploadMyAvatar: (file) => {
    const form = new FormData();
    form.append('file', file, file.name);
    return apiRequest('/auth/me/avatar', { method: 'POST', body: form, timeoutMs: 60000 });
  },
  deleteMyAvatar: () => apiRequest('/auth/me/avatar', { method: 'DELETE' }),
  supportEmbed: () => apiRequest('/support/embed', { method: 'POST', timeoutMs: 30000 }),
  supportTickets: () => apiRequest('/support/tickets', { timeoutMs: 30000 }),
  supportTicket: (number) => apiRequest(`/support/tickets/${encodeURIComponent(number)}`, { timeoutMs: 40000 }),
  createSupportTicket: ({ subject, description, priority, where, files = [] }) => {
    const form = new FormData();
    form.append('subject', subject);
    form.append('description', description);
    form.append('priority', priority || 'MEDIUM');
    form.append('where', where || '');
    files.forEach((f) => form.append('files', f, f.name));
    return apiRequest('/support/tickets', { method: 'POST', body: form, timeoutMs: 90000 });
  },
  replySupportTicket: (number, { message, files = [] }) => {
    const form = new FormData();
    form.append('message', message || '');
    files.forEach((f) => form.append('files', f, f.name));
    return apiRequest(`/support/tickets/${encodeURIComponent(number)}/messages`, { method: 'POST', body: form, timeoutMs: 90000 });
  },
  getMySessions: () => apiRequest('/auth/me/sessions'),
  endMySession: (id) => apiRequest(`/auth/me/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  signOutOtherSessions: () => apiRequest('/auth/me/sessions/sign-out-others', { method: 'POST' }),
  getMyNotifications: () => apiRequest('/auth/me/notifications'),
  setMyNotifications: (events) => apiRequest('/auth/me/notifications', { method: 'PUT', body: { events } }),
  changePassword: (current_password, new_password) =>
    apiRequest('/auth/change-password', { method: 'POST', body: { current_password, new_password } }),
  getSections: () => apiRequest('/auth/sections'),
  getUsers: () => apiRequest('/auth/users'),
  checkUsername: (name, email = '') => apiRequest(`/auth/users/username-check?name=${encodeURIComponent(name)}${email ? `&email=${encodeURIComponent(email)}` : ''}`),
  createUser: (data) => apiRequest('/auth/users', { method: 'POST', body: data }),
  updateUser: (id, data) => apiRequest(`/auth/users/${encodeURIComponent(id)}`, { method: 'PATCH', body: data }),
  deleteUser: (id) => apiRequest(`/auth/users/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  resetUserPassword: (id, password, mustChange = true) => apiRequest(`/auth/users/${encodeURIComponent(id)}/reset-password`, { method: 'POST', ...(password ? { body: { password, must_change: mustChange } } : {}) }),
  getRoles: () => apiRequest('/auth/roles'),
  createRole: (data) => apiRequest('/auth/roles', { method: 'POST', body: data }),
  updateRole: (id, data) => apiRequest(`/auth/roles/${encodeURIComponent(id)}`, { method: 'PUT', body: data }),
  deleteRole: (id) => apiRequest(`/auth/roles/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getNumbers: () => apiRequest('/numbers'),
  estimateNumberCheck: (items) => apiRequest('/number-check/estimate', { method: 'POST', body: { items }, timeoutMs: 60000 }),
  runNumberCheck: (items) => apiRequest('/number-check/run', { method: 'POST', body: { items }, timeoutMs: 180000 }),
  tpsEstimate: (numbers, wallet) => apiRequest('/tps-check/estimate', { method: 'POST', body: { numbers, wallet }, timeoutMs: 60000 }),
  tpsRun: (numbers, wallet) => apiRequest('/tps-check/run', { method: 'POST', body: { numbers, wallet }, timeoutMs: 180000 }),
  addNumber: (data) => apiRequest('/numbers', { method: 'POST', body: data }),
  updateNumber: (id, data) => apiRequest(`/numbers/${encodeURIComponent(id)}`, { method: 'PATCH', body: data }),
  assignNumber: (id, operator_ids) => apiRequest(`/numbers/${encodeURIComponent(id)}/assignments`, { method: 'PUT', body: { operator_ids } }),
  deleteNumber: (id) => apiRequest(`/numbers/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getShare: (section) => apiRequest(`/auth/share/${encodeURIComponent(section)}`),
  setShare: (section, user_levels) => apiRequest('/auth/share', { method: 'PUT', body: { section, user_levels } }),

  // Missions
  getMissions: () => apiRequest('/missions'),
  createMission: (payload) => apiRequest('/missions', { method: 'POST', body: payload }),
  parseSpreadsheet: (formData) => apiRequest('/missions/upload-parse', { method: 'POST', body: formData }),

  // Prospects & Registry
  getProspects: () => apiRequest('/prospects'),
  getRegistry: () => apiRequest('/prospects/registry'),

  // Calls
  getLiveCalls: (opts = {}) => apiRequest(opts.includeEnded ? '/calls/live?include_ended=true' : '/calls/live'),
  endLiveCall: (callId) => apiRequest(`/calls/live/${callId}/end`, { method: 'POST' }),
  deleteLiveCall: (callId) => apiRequest(`/calls/live/${callId}`, { method: 'DELETE' }),
  clearLiveCalls: () => apiRequest('/calls/live', { method: 'DELETE' }),
  toggleListen: (callId) => apiRequest(`/calls/live/${callId}/listen`, { method: 'POST' }),
  toggleTakeover: (callId) => apiRequest(`/calls/live/${callId}/takeover`, { method: 'POST' }),
  handBackCall: (callId, note = '') => apiRequest(`/calls/live/${callId}/handback`, { method: 'POST', body: { note } }),
  summarizeLiveCall: (callId) => apiRequest(`/calls/live/${callId}/summary`, { method: 'POST' }),
  emailLiveCallSummary: (callId) => apiRequest(`/calls/live/${callId}/email-summary`, { method: 'POST' }),
  summarizeLoggedCall: (logId) => apiRequest(`/calls/logs/${logId}/summary`, { method: 'POST' }),
  emailLoggedCallSummary: (logId) => apiRequest(`/calls/logs/${logId}/email-summary`, { method: 'POST' }),
  confirmBooking: (callId) => apiRequest(`/calls/live/${callId}/confirm-booking`, { method: 'POST' }),
  getCallLogs: () => apiRequest('/calls/logs'),
  dialOutbound: confirmShortCall((payload) => apiRequest('/calls/outbound/dial', { method: 'POST', body: payload })),
  dialOutboundBatch: confirmShortCall((payload) => apiRequest('/calls/outbound/batch', { method: 'POST', body: payload })),
  getCarrierPlugins: () => apiRequest('/calls/outbound/carriers'),

  // LiveKit WebRTC Voice Engine
  getLiveKitStatus: () => apiRequest('/livekit/status'),
  getLiveKitConfig: () => apiRequest('/livekit/config'),
  createLiveKitToken: (payload) => apiRequest('/livekit/token', { method: 'POST', body: payload }),

  // Meetings
  getMeetings: () => apiRequest('/meetings'),
  logOutcome: (meetingId, payload) => apiRequest(`/meetings/${meetingId}/outcome`, { method: 'POST', body: payload }),
  saveMeetingTranscript: (meetingId, transcript) => apiRequest(`/meetings/${meetingId}/transcript`, { method: 'POST', body: { transcript } }),

  // Schedule
  getSchedule: () => apiRequest('/schedule'),
  createScheduleItem: (payload) => apiRequest('/schedule', { method: 'POST', body: payload }),
  getScheduleItem: (id) => apiRequest(`/schedule/${id}`),
  updateScheduleItem: (id, payload) => apiRequest(`/schedule/${id}`, { method: 'PATCH', body: payload }),
  deleteScheduleItem: (id) => apiRequest(`/schedule/${id}`, { method: 'DELETE' }),
  getWhatsappStatus: () => apiRequest('/schedule/whatsapp-status'),
  getMeetingLinks: () => apiRequest('/meeting-links/status'),
  startMeetingLink: (provider) => apiRequest(`/meeting-links/${provider}/start`),
  disconnectMeetingLink: (provider) => apiRequest(`/meeting-links/${provider}`, { method: 'DELETE' }),
  sendScheduleWhatsapp: (id, payload) => apiRequest(`/schedule/${id}/whatsapp`, { method: 'POST', body: payload || {} }),

  // Profile & Knowledge (RAG & Crawler)
  getProfile: () => apiRequest('/profile'),
  updateProfile: (profile) => apiRequest('/profile', { method: 'PUT', body: profile }),
  getOrgSettings: () => apiRequest('/profile/org'),
  saveOrgSettings: (payload) => apiRequest('/profile/org', { method: 'PUT', body: payload }),
  getAgentStudio: () => apiRequest('/voice-studio'),
  saveAgentStudioMe: (data) => apiRequest('/voice-studio/me', { method: 'PUT', body: data }),
  saveAgentStudioCompany: (data) => apiRequest('/voice-studio/company', { method: 'PUT', body: data }),
  setCampaignScript: (missionId, templateId) => apiRequest(`/voice-studio/campaigns/${encodeURIComponent(missionId)}`, { method: 'PUT', body: { templateId } }),
  addVoiceClone: ({ file, name, language, gender, consent, refText = '' }) => {
    const form = new FormData();
    form.append('audio', file);
    Object.entries({ name, language, gender, consent: consent ? 'true' : 'false', refText }).forEach(([k, v]) => form.append(k, v));
    return apiRequest('/voice-studio/clones', { method: 'POST', body: form, timeoutMs: 120000 });
  },
  deleteVoiceClone: (id) => apiRequest(`/voice-studio/clones/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  agentStudioVoicePreview: (voice) => apiRequest(`/voice-studio/preview?voice=${encodeURIComponent(voice)}`, { asBlob: true, timeoutMs: 30000 }),
  agentStudioTestCall: (templateId = '') => apiRequest('/voice-studio/test-call', { method: 'POST', body: { templateId }, timeoutMs: 30000 }),
  getSources: () => apiRequest('/profile/sources'),
  addSource: (source) => apiRequest('/profile/sources', { method: 'POST', body: source }),
  uploadSource: (file, name = '') => {
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('name', name);
    return apiRequest('/profile/sources/upload', { method: 'POST', body: form, timeoutMs: 120000 });
  },
  resyncSource: (sourceId) => apiRequest(`/profile/sources/${sourceId}/resync`, { method: 'POST' }),
  deleteSource: (sourceId) => apiRequest(`/profile/sources/${sourceId}`, { method: 'DELETE' }),
  getSourceChunks: (sourceId) => apiRequest(`/profile/sources/${sourceId}/chunks`),
  testKnowledgeQuery: (query, topK = 3) => apiRequest('/profile/sources/test-query', { method: 'POST', body: { query, top_k: topK } }),
  getServices: () => apiRequest('/profile/services'),
  saveServices: (services) => apiRequest('/profile/services', { method: 'PUT', body: { services } }),
  getFaqs: () => apiRequest('/profile/faqs'),
  saveFaqs: (faqs) => apiRequest('/profile/faqs', { method: 'PUT', body: { faqs } }),
  getNotifications: () => apiRequest('/profile/notifications'),

  // Connections & Key Testing
  getConnections: () => apiRequest('/connections'),
  addConnection: (conn) => apiRequest('/connections', { method: 'POST', body: conn }),
  testConnection: (payload) => apiRequest('/connections/test', { method: 'POST', body: payload, timeoutMs: 15000 }),
  testAndSaveConnection: (payload) => apiRequest('/connections/test-and-save', { method: 'POST', body: payload, timeoutMs: 20000 }),
  clearConnectionKey: (payload) => apiRequest('/connections/clear-key', { method: 'POST', body: payload, timeoutMs: 12000 }),
  connectionUsage: ({ id, layer, provider }) => apiRequest(`/connections/usage?${new URLSearchParams(Object.entries({ id, layer, provider }).filter(([, v]) => v)).toString()}`),
  updateConnectionConfig: (payload) => apiRequest('/connections/update-config', { method: 'POST', body: payload }),
  getTelnyxAssistantSettings: () => apiRequest('/connections/telnyx-assistant-settings'),
  saveTelnyxAssistantSettings: (payload) => apiRequest('/connections/telnyx-assistant-settings', { method: 'POST', body: payload }),
  dialViaTelnyxAssistant: confirmShortCall((payload) => apiRequest('/telnyx-assistant/dial', { method: 'POST', body: payload, timeoutMs: 15000 })),
  resetDemoData: () => apiRequest('/connections/reset-demo-data', { method: 'POST' }),
  getTelephonyHub: () => apiRequest('/connections/telephony-hub'),
  provisionTelephonyHub: (payload) => apiRequest('/connections/telephony-hub/provision', { method: 'POST', body: payload }),
  getActiveStack: () => apiRequest('/connections/telephony-hub/select-stack'),
  selectActiveStack: (payload) => apiRequest('/connections/telephony-hub/select-stack', { method: 'POST', body: payload }),
  testTelephonyPing: () => apiRequest('/connections/telephony-hub/test-ping', { method: 'POST' }),
  getVoiceLibrary: () => apiRequest('/voices/library'),
  addLibraryVoice: (payload) => apiRequest('/voices', { method: 'POST', body: payload }),
  removeLibraryVoice: (id) => apiRequest(`/voices/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  setCallVoice: (kind, ref) => apiRequest('/voices/active', { method: 'POST', body: { kind, ref } }),
  getVoiceCatalog: (provider) => apiRequest(`/voices/catalog/${encodeURIComponent(provider)}`, { timeoutMs: 20000 }),

  // AI Lead Radar & Enrichment
  enrichProspect: (payload) => apiRequest('/enrichment/enrich-prospect', { method: 'POST', body: payload }),
  discoverAccounts: (payload) => apiRequest('/enrichment/discover-accounts', { method: 'POST', body: payload, timeoutMs: 90000 }),
  // Leads saved accounts (stored per company on the server)
  listLeadAccounts: () => apiRequest('/leads/accounts'),
  // A Voice call list enriched through Leads: rows saved as companies, then read back with the check's result
  registerSearch: (q) => apiRequest(`/leads/register-search?q=${encodeURIComponent(q)}`),
  linkCallList: (rows, listName) => apiRequest('/leads/call-list/link', { method: 'POST', body: { rows, list_name: listName || '' }, timeoutMs: 120000 }),
  pullCallList: (ids) => apiRequest('/leads/call-list/pull', { method: 'POST', body: { ids }, timeoutMs: 60000 }),
  getContactPoints: (companyId) => apiRequest(`/leads/companies/${encodeURIComponent(companyId)}/contact-points?_=${Date.now()}`),
  previewLeadAccounts: (accounts) => apiRequest('/leads/accounts', { method: 'POST', body: { accounts, dry_run: true, on_existing: 'skip' } }),
  saveLeadAccounts: (accounts, listName, onExisting, listId) => apiRequest('/leads/accounts', { method: 'POST', body: { accounts, list_name: listName || '', ...(listId ? { list_id: listId } : {}), ...(onExisting ? { on_existing: onExisting } : {}) } })
    .then((r) => { if (r && r.duplicates_total > 0) announceDuplicates({ kind: 'save', total: r.duplicates_total, pairs: r.duplicates || [] }); return r; }),
  updateLeadAccount: (id, changes) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}`, { method: 'PATCH', body: changes }),
  accountRegisterPage: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/register`, { method: 'POST' }),
  deleteLeadAccounts: (ids, doNotContact = false) => apiRequest('/leads/accounts/bulk-delete', { method: 'POST', body: { ids, do_not_contact: doNotContact } }),
  deleteLeadAccount: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  searchCompanies: (body, opts = {}) => apiRequest('/leads/search', { method: 'POST', body, timeoutMs: 40000, signal: opts.signal }),
  searchSelectAll: (body) => apiRequest('/leads/search/ids', { method: 'POST', body, timeoutMs: 90000 }),
  findCompanyWebsite: (id, kind = 'website', hint = '') => apiRequest(`/leads/companies/${encodeURIComponent(id)}/find-website`, { method: 'POST', body: { kind, hint }, timeoutMs: 60000 }),
  revealMany: (ids) => apiRequest('/leads/companies/reveal-many', { method: 'POST', body: { ids } }),
  revealContact: (id, kind) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/reveal`, { method: 'POST', body: { kind } }),
  chooseContact: (id, body) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/choose`, { method: 'POST', body }),
  findSocial: (id, network, hint = '') => apiRequest(`/leads/companies/${encodeURIComponent(id)}/find-social`, { method: 'POST', body: { network, hint }, timeoutMs: 60000 }),
  findLinkedin: (id, body = {}) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/find-linkedin`, { method: 'POST', body, timeoutMs: 60000 }),
  industries: () => apiRequest('/leads/industries', { timeoutMs: 30000 }),
  exclusionSuggestions: () => apiRequest('/leads/exclusion-suggestions'),
  understandFilters: (text, filters) => apiRequest('/leads/understand', { method: 'POST', body: { text, filters }, timeoutMs: 40000 }),
  searchCountPart: (body) => apiRequest('/leads/search/count-part', { method: 'POST', body, timeoutMs: 40000 }),
  searchSummary: (body) => apiRequest('/leads/search/summary', { method: 'POST', body, timeoutMs: 40000 }),
  geocodePostcode: (postcode) => apiRequest(`/leads/geocode-postcode?postcode=${encodeURIComponent(postcode)}`),
  accountLogo: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/logo`, { asBlob: true, timeoutMs: 20000 }),
  companyLogo: (id) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/logo`, { asBlob: true, timeoutMs: 20000 }),
  searchPeople: (body, opts = {}) => apiRequest('/leads/people/search', { method: 'POST', body, timeoutMs: 45000, signal: opts.signal }),
  areaData: () => apiRequest('/leads/area-data'),
  townDistricts: (town, includeClosed = false) => apiRequest(`/leads/districts?town=${encodeURIComponent(town)}&include_closed=${includeClosed}`),
  areaCount: (body) => apiRequest('/leads/search/area-count', { method: 'POST', body, timeoutMs: 60000 }),
  geocodeCompanies: (ids) => apiRequest('/leads/geocode', { method: 'POST', body: { ids }, timeoutMs: 40000 }),
  companyProfile: (id) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/profile`, { timeoutMs: 120000 }),
  companyAddToJourney: (id, journeyId) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/add-to-journey`, { method: 'POST', body: { journey_id: journeyId } }),
  // Notes on a company or a person at it. companyId is a company store id, accountId a saved company's id; either or both.
  leadNotes: ({ companyId = '', accountId = '' }) => apiRequest(`/leads/notes?company_id=${encodeURIComponent(companyId)}&account_id=${encodeURIComponent(accountId)}`),
  addLeadNoteEntry: ({ companyId = '', accountId = '', person = '', text }) => apiRequest('/leads/notes', { method: 'POST', body: { company_id: companyId, account_id: accountId, person, text } }),
  deleteLeadNote: (id) => apiRequest(`/leads/notes/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  leadNoteCounts: (companyIds, personKeys) => apiRequest('/leads/notes/counts', { method: 'POST', body: { company_ids: companyIds, person_keys: personKeys } }),
  companyJourneys: ({ companyId = '', accountId = '' }) => apiRequest(`/leads/company-journeys?company_id=${encodeURIComponent(companyId)}&account_id=${encodeURIComponent(accountId)}`),
  journeyAdd: ({ companyId = '', accountId = '', journeyId }) => apiRequest('/leads/journey-add', { method: 'POST', body: { company_id: companyId, account_id: accountId, journey_id: journeyId } }),
  companyContacts: (id, body) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/contacts`, { method: 'POST', body, timeoutMs: 120000 }),
  // body: { name (as the register gives it), first_name, last_name }. Kept for the organisation; a repeat for the same person is free.
  findPersonEmail: (id, body) => apiRequest(`/leads/companies/${encodeURIComponent(id)}/person-email`, { method: 'POST', body, timeoutMs: 90000 }),
  researchLeadAccount: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/research`, { method: 'POST', timeoutMs: 120000 }),
  quickCheckLeadAccount: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/quick-check`, { method: 'POST' }),
  checkEndedLeadAccounts: (ids) => apiRequest('/leads/accounts/ended-check', { method: 'POST', body: { ids } }),
  // Check companies (Saved Accounts): validate a list against our records, the registers and the web
  companyCheckSources: () => apiRequest('/leads/checks/sources'),
  estimateCompanyCheck: (body) => apiRequest('/leads/checks/estimate', { method: 'POST', body, timeoutMs: 30000 }),
  checkLeadAccount: (id) => apiRequest(`/leads/checks/account/${encodeURIComponent(id)}`, { method: 'POST', timeoutMs: 120000 }),
  startCompanyCheck: (body) => apiRequest('/leads/checks', { method: 'POST', body, timeoutMs: 30000 }),
  latestCompanyCheck: () => apiRequest('/leads/checks/latest'),
  checkPicks: () => apiRequest('/leads/checks/picks'),
  activeJobs: () => apiRequest('/jobs/active'),
  // Calls a person makes from the browser (Voice > Call list > Call > Call myself)
  humanCallConfig: () => apiRequest('/human-calls/config'),
  humanCallsMine: () => apiRequest('/human-calls/mine'),
  startHumanCall: (body) => apiRequest('/human-calls/start', { method: 'POST', body, timeoutMs: 30000 }),
  humanCallConnected: (ref, body) => apiRequest(`/human-calls/${encodeURIComponent(ref)}/connected`, { method: 'POST', body }),
  endHumanCall: (ref, body) => apiRequest(`/human-calls/${encodeURIComponent(ref)}/end`, { method: 'POST', body: body || {} }),
  humanCallTranscript: (ref) => apiRequest(`/human-calls/${encodeURIComponent(ref)}/transcript`),
  retryHumanCallTranscript: (ref) => apiRequest(`/human-calls/${encodeURIComponent(ref)}/transcribe`, { method: 'POST' }),
  humanCallAudioUrl: (ref) => withToken(`${API_BASE}/human-calls/${encodeURIComponent(ref)}/audio`),
  /** A piece of the call's recording (raw audio bytes). */
  uploadHumanCallAudio: (ref, blob) => apiRequest(`/human-calls/${encodeURIComponent(ref)}/audio`, {
    method: 'POST', body: blob, headers: { 'Content-Type': blob.type || 'audio/webm' }, timeoutMs: 60000 }),
  /** Ends the call when the tab is closing: a normal request would be cancelled. */
  endHumanCallOnExit: (ref) => {
    try {
      fetch(`${API_BASE}/human-calls/${encodeURIComponent(ref)}/end`, {
        method: 'POST', keepalive: true, body: '{}',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${getAccessToken()}` } });
    } catch { /* the sweep closes it */ }
  },
  answerCheckPick: (accountId, body) => apiRequest(`/leads/checks/picks/${encodeURIComponent(accountId)}`, { method: 'POST', body }),
  acceptBestCheckPicks: (body) => apiRequest('/leads/checks/picks/best', { method: 'POST', body }),
  getCompanyCheck: (id) => apiRequest(`/leads/checks/${encodeURIComponent(id)}`),
  pauseCompanyCheck: (id) => apiRequest(`/leads/checks/${encodeURIComponent(id)}/pause`, { method: 'POST' }),
  resumeCompanyCheck: (id) => apiRequest(`/leads/checks/${encodeURIComponent(id)}/resume`, { method: 'POST' }),
  listLeadLists: () => apiRequest('/leads/lists'),
  createLeadList: (name, ids) => apiRequest('/leads/lists', { method: 'POST', body: { name, ids } }),
  assignLeadListOwner: (id, operatorId) => apiRequest(`/leads/lists/${encodeURIComponent(id)}/owner`, { method: 'POST', body: { operator_id: operatorId } }),
  updateLeadList: (id, changes) => apiRequest(`/leads/lists/${encodeURIComponent(id)}`, { method: 'PATCH', body: changes })
    .then((r) => { if (r && r.already > 0) announceDuplicates({ kind: 'list', total: r.already, items: r.already_items || [] }); return r; }),
  // Inbound: web forms
  listInboundForms: () => apiRequest('/inbound/forms'),
  createInboundForm: (name) => apiRequest('/inbound/forms', { method: 'POST', body: { name } }),
  getInboundForm: (id) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}`),
  saveInboundForm: (id, changes) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}`, { method: 'PUT', body: changes }),
  publishInboundForm: (id) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}/publish`, { method: 'POST' }),
  unpublishInboundForm: (id) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}/unpublish`, { method: 'POST' }),
  collectInboundForm: (id, on) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}/collect`, { method: 'POST', body: { on } }),
  rotateInboundFormKey: (id) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}/rotate-key`, { method: 'POST' }),
  deleteInboundForm: (id) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  listInboundSubmissions: (id) => apiRequest(`/inbound/forms/${encodeURIComponent(id)}/submissions`),
  listAllInboundSubmissions: () => apiRequest('/inbound/submissions'),
  approveInboundSubmission: (id) => apiRequest(`/inbound/submissions/${encodeURIComponent(id)}/approve`, { method: 'POST' }),
  blockInboundSubmission: (id) => apiRequest(`/inbound/submissions/${encodeURIComponent(id)}/block`, { method: 'POST' }),
  // Import & match, review queue and monthly changes (customer records matched to the register)
  uploadRecordImport: (file) => {
    const form = new FormData();
    form.append('file', file, file.name);
    return apiRequest('/records/imports', { method: 'POST', body: form, timeoutMs: 300000 });
  },
  listRecordImports: () => apiRequest('/records/imports'),
  // Exports: admin-only on the server. The file comes back with its headers (name, rows, values left out).
  previewExport: (body) => apiRequest('/exports/preview', { method: 'POST', body, timeoutMs: 120000 }),
  downloadExport: (body) => apiRequest('/exports', { method: 'POST', body, asBlob: true, withHeaders: true, timeoutMs: 300000 }),
  previewSalesforce: (id, body) => apiRequest(`/records/imports/${encodeURIComponent(id)}/salesforce/preview`, { method: 'POST', body, timeoutMs: 120000 }),
  downloadSalesforce: (id, body) => apiRequest(`/records/imports/${encodeURIComponent(id)}/salesforce.csv`, { method: 'POST', body, asBlob: true, withHeaders: true, timeoutMs: 300000 }),
  // Shown live, never kept: no-store, and a timeout so the GET is not shared with another caller.
  getGoogleView: (companyId) => apiRequest(`/leads/companies/${encodeURIComponent(companyId)}/google-view`, { cache: 'no-store', timeoutMs: 30000 }),
  searchGoogleGroup: (filters) => apiRequest('/leads/search/google-group', { method: 'POST', body: { filters }, cache: 'no-store', timeoutMs: 30000 }),
  // My territory (api/territory.py). `forQ` is "" or "?for=<advisor id>" (admins looking at one advisor's territory).
  getTerritory: (query = '') => apiRequest(`/territory${query}`, { timeoutMs: 90000 }),
  getTerritoryPeople: () => apiRequest('/territory/people'),
  // The "Today" tab: ten businesses to contact first, made each morning; and how many of them were contacted.
  getTerritoryToday: (forQ = '') => apiRequest(`/territory/today${forQ}`, { timeoutMs: 120000, cache: 'no-store' }),
  getTerritoryTodayReport: (days = 7) => apiRequest(`/territory/today/report?days=${days}`),
  getTerritoryNew: (page = 1, forQ = '', size = 10) => apiRequest(`/territory/new${forQ ? forQ + '&' : '?'}page=${page}&size=${size}`),
  getTerritoryBusiness: (id, forQ = '') => apiRequest(`/territory/business/${encodeURIComponent(id)}${forQ}`, { cache: 'no-store' }),
  territoryGoogle: (id, forQ = '') => apiRequest(`/territory/business/${encodeURIComponent(id)}/google${forQ}`, { method: 'POST', timeoutMs: 30000 }),
  territoryTpsAllEstimate: (forQ = '') => apiRequest(`/territory/check-tps-all/estimate${forQ}`, { method: 'POST', body: {} }),
  territoryTpsAll: (after = '', forQ = '') => apiRequest(`/territory/check-tps-all${forQ}`, { method: 'POST', body: { after }, timeoutMs: 170000 }),
  territoryCheckTps: (id, body, forQ = '') => apiRequest(`/territory/business/${encodeURIComponent(id)}/check-tps${forQ}`, { method: 'POST', body, timeoutMs: 60000 }),
  territoryPermission: (id, body, forQ = '') => apiRequest(`/territory/business/${encodeURIComponent(id)}/permissions${forQ}`, { method: 'POST', body }),
  territoryActivity: (id, body, forQ = '') => apiRequest(`/territory/business/${encodeURIComponent(id)}/activities${forQ}`, { method: 'POST', body }),
  territoryDoNotContact: (id, body, forQ = '') => apiRequest(`/territory/business/${encodeURIComponent(id)}/do-not-contact${forQ}`, { method: 'POST', body }),
  // Your own entry, within 24 hours (plan 17, C7).
  territoryEditActivity: (activityId, body) => apiRequest(`/territory/activities/${encodeURIComponent(activityId)}`, { method: 'PATCH', body }),
  // Your own logged activity as a CSV (plan 17, C9); `range` is "" or "?from=YYYY-MM-DD&to=YYYY-MM-DD".
  downloadTerritoryActivity: (range = '') => apiRequest(`/territory/activities.csv${range}`, { asBlob: true, timeoutMs: 120000 }),
  territoryDeleteActivity: (activityId) => apiRequest(`/territory/activities/${encodeURIComponent(activityId)}`, { method: 'DELETE' }),
  // Per-person data access (admins only)
  getDataAccess: () => apiRequest('/org/data-access'),
  getPlatformProvided: () => apiRequest('/connections/platform-provided'),
  getConnectors: () => apiRequest('/leadgen/connectors'),
  getConnectorCounts: () => apiRequest('/leadgen/connectors/counts'),
  testConnector: (id) => apiRequest(`/leadgen/connectors/${encodeURIComponent(id)}/test`, { method: 'POST' }),
  getLeadSources: () => apiRequest('/leadgen/sources'),
  getLeadSourcesSummary: () => apiRequest('/leadgen/sources/summary'),
  getOwnKeys: () => apiRequest('/own-keys'),
  saveOwnKey: (provider, payload) => apiRequest(`/own-keys/key/${encodeURIComponent(provider)}`, { method: 'POST', body: payload, timeoutMs: 25000 }),
  testOwnKey: (provider, payload) => apiRequest(`/own-keys/key/${encodeURIComponent(provider)}/test`, { method: 'POST', body: payload, timeoutMs: 25000 }),
  removeOwnKey: (provider) => apiRequest(`/own-keys/key/${encodeURIComponent(provider)}`, { method: 'DELETE' }),
  saveOwnAi: (payload) => apiRequest('/own-keys/ai', { method: 'POST', body: payload, timeoutMs: 40000 }),
  removeOwnAi: () => apiRequest('/own-keys/ai', { method: 'DELETE' }),
  getAiModels: () => apiRequest('/own-keys/models', { timeoutMs: 20000 }),
  addAiModel: (payload) => apiRequest('/own-keys/models', { method: 'POST', body: payload, timeoutMs: 40000 }),
  setDefaultAiModel: (id) => apiRequest('/own-keys/models/default', { method: 'POST', body: { id } }),
  removeAiModel: (id) => apiRequest(`/own-keys/models/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  saveOwnByo: (id, payload) => apiRequest(`/own-keys/byo/${encodeURIComponent(id)}`, { method: 'POST', body: payload, timeoutMs: 25000 }),
  removeOwnByo: (id) => apiRequest(`/own-keys/byo/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  saveDataProvider: (id, payload) => apiRequest(`/own-keys/data/${encodeURIComponent(id)}`, { method: 'POST', body: payload, timeoutMs: 25000 }),
  removeDataProvider: (id) => apiRequest(`/own-keys/data/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  setDataAccess: (operatorId, body) => apiRequest(`/org/data-access/${encodeURIComponent(operatorId)}`, { method: 'PUT', body }),
  previewAreas: (districts) => apiRequest('/org/data-access/preview', { method: 'POST', body: { districts } }),
  previewDataAccess: (operatorId) => apiRequest(`/org/data-access/${encodeURIComponent(operatorId)}/preview`),
  getRecordImport: (id) => apiRequest(`/records/imports/${encodeURIComponent(id)}`),
  // The organisation's own exclusion list (admins only)
  getExclusions: () => apiRequest('/org/exclusions'),
  addExclusions: (body) => apiRequest('/org/exclusions', { method: 'POST', body }),
  changeExclusion: (id, body) => apiRequest(`/org/exclusions/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  removeExclusion: (id) => apiRequest(`/org/exclusions/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  previewExclusions: (body) => apiRequest('/org/exclusions/preview', { method: 'POST', body, timeoutMs: 60000 }),
  getExclusionHistory: () => apiRequest('/org/exclusions/history'),
  getSearchLog: (page = 1, size = 10) => apiRequest(`/leads/assistant/search-log?page=${encodeURIComponent(page)}&size=${encodeURIComponent(size)}`),
  getAuditSummary: (days = 30) => apiRequest(`/leads/assistant/audit-summary?days=${encodeURIComponent(days)}`),
  getRecordImportRows: (id, { status = '', limit = 50, offset = 0 } = {}) =>
    apiRequest(`/records/imports/${encodeURIComponent(id)}/rows?status=${encodeURIComponent(status)}&limit=${limit}&offset=${offset}`),
  downloadRecordDuplicates: (id) => apiRequest(`/records/imports/${encodeURIComponent(id)}/duplicates.csv`, { asBlob: true, timeoutMs: 120000 }),
  getMatchSettings: () => apiRequest('/records/settings'),
  saveMatchSettings: (auto, review) => apiRequest('/records/settings', { method: 'PUT', body: { auto, review } }),
  getReviewQueue: ({ importId = '', status = 'open', limit = 50, offset = 0 } = {}) =>
    apiRequest(`/review-queue?import=${encodeURIComponent(importId)}&status=${encodeURIComponent(status)}&limit=${limit}&offset=${offset}`),
  decideReview: (rowId, decision, companyNumber = '') =>
    apiRequest(`/review-queue/${encodeURIComponent(rowId)}/decision`, { method: 'POST', body: companyNumber ? { decision, company_number: companyNumber } : { decision } }),
  listChangeReports: () => apiRequest('/change-reports'),
  runChangeReport: (start, end) => apiRequest('/change-reports/run', { method: 'POST', body: { start, end }, timeoutMs: 120000 }),
  downloadChangeReport: (id) => apiRequest(`/change-reports/${encodeURIComponent(id)}/rows.csv`, { asBlob: true, timeoutMs: 120000 }),
  // Working together: Lead Gen + Voice + Social
  getPluginLinks: () => apiRequest('/together/availability'),
  getConnectionRules: () => apiRequest('/together/rules'),
  saveConnectionRules: (rules) => apiRequest('/together/rules', { method: 'PUT', body: { rules } }),
  getConnectionLeads: () => apiRequest('/together/leads'),
  getPipeline: () => apiRequest('/together/pipeline'),
  // Phase 6: the Today strip. Phase 7c: the legitimate interests assessment.
  getToday: () => apiRequest('/together/today'),
  getLia: () => apiRequest('/leads/lia'),
  saveLia: (body) => apiRequest('/leads/lia', { method: 'PUT', body }),
  getLiaFile: () => apiRequest('/leads/lia.txt', { asBlob: true }),
  getNextActions: (limit = 5) => apiRequest(`/together/next-actions?limit=${limit}`),
  getAgenda: ({ date = '', focus = '' } = {}) => apiRequest(`/together/agenda?date=${encodeURIComponent(date)}&focus=${encodeURIComponent(focus)}`),
  // A time limit also skips the one-second reuse of reads, so a booking or cancelling shows at once
  getCalendar: (start, end) => apiRequest(`/together/calendar?start=${start}&end=${end}`, { timeoutMs: 30000 }),
  getAgendaMonth: (month) => apiRequest(`/together/agenda-month?month=${encodeURIComponent(month)}`),
  searchEverything: (q) => apiRequest(`/together/search?q=${encodeURIComponent(q)}`),
  getInbox: () => apiRequest('/together/inbox'),
  getConnectionChecklist: () => apiRequest('/together/checklist'),
  getWeeklySummary: () => apiRequest('/together/weekly-summary'),
  sendWeeklySummary: () => apiRequest('/together/weekly-summary/send', { method: 'POST' }),
  backfillConnections: (dryRun = true) => apiRequest(`/together/backfill?dry_run=${dryRun}`, { method: 'POST', timeoutMs: 120000 }),
  // A unique query keeps the client from reusing a read made a moment ago: a list read right after a save must show the save.
  getWorkflows: () => apiRequest(`/together/workflows?_=${Date.now()}`),
  saveWorkflows: (workflows) => apiRequest('/together/workflows', { method: 'PUT', body: { workflows } }),
  workflowRuns: (workflowId = '', status = '') => apiRequest(`/together/workflow-runs?limit=60${workflowId ? `&workflow_id=${encodeURIComponent(workflowId)}` : ''}${status ? `&status=${encodeURIComponent(status)}` : ''}`),
  retryWorkflowRun: (id) => apiRequest(`/together/workflow-runs/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
  cancelWorkflowRun: (id) => apiRequest(`/together/workflow-runs/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  approveWorkflowRun: (id, action) => apiRequest(`/together/workflow-runs/${encodeURIComponent(id)}/approve`, { method: 'POST', body: { action } }),
  testWorkflow: (workflow, leadId = '', force = []) => apiRequest('/together/workflows/test', { method: 'POST', body: { workflow, lead_id: leadId, force } }),
  getWorkflowTestCompanies: () => apiRequest('/together/workflows/test-companies'),
  getMyWorkflows: () => apiRequest(`/together/my-workflows?_=${Date.now()}`),
  saveMyWorkflows: (workflows) => apiRequest('/together/my-workflows', { method: 'PUT', body: { workflows } }),
  testMyWorkflow: (workflow, force = []) => apiRequest('/together/my-workflows/test', { method: 'POST', body: { workflow, force } }),
  myWorkflowRuns: (workflowId = '', status = '') => apiRequest(`/together/my-workflows/runs?_=${Date.now()}${workflowId ? `&workflow_id=${encodeURIComponent(workflowId)}` : ''}`)
    .then((r) => ({ runs: status ? r.runs.filter((x) => x.status === status) : r.runs })),
  cancelMyWorkflowRun: (id) => apiRequest(`/together/my-workflows/runs/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  setAdvisorWorkflowEnabled: (id, enabled) => apiRequest(`/together/advisor-workflows/${encodeURIComponent(id)}/enabled`, { method: 'PUT', body: { enabled } }),
  getDoNotContact: () => apiRequest('/compliance/do-not-contact'),
  addDoNotContact: (body) => apiRequest('/compliance/do-not-contact', { method: 'POST', body }),
  removeDoNotContact: (id) => apiRequest(`/compliance/do-not-contact/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  // The time in the address keeps the client from reusing a read made a second ago: a timeline read right after a change must show it.
  getTimeline: (id, kinds = '') => apiRequest(`/contacts/${encodeURIComponent(id)}/timeline?_=${Date.now()}${kinds ? `&kinds=${encodeURIComponent(kinds)}` : ''}`),
  getDuplicates: () => apiRequest('/contacts/duplicates'),
  mergeContacts: (keepId, mergeIds) => apiRequest('/contacts/merge', { method: 'POST', body: { keep_id: keepId, merge_ids: mergeIds } }),
  resolveSuggestion: (leadId, suggestionId, accept) => apiRequest(`/leads/accounts/${encodeURIComponent(leadId)}/suggestions/${encodeURIComponent(suggestionId)}`, { method: 'POST', body: { accept } }),
  setLeadStage: (leadId, stage, note = '') => apiRequest(`/leads/accounts/${encodeURIComponent(leadId)}/stage`, { method: 'POST', body: { stage, note } }),
  addLeadNote: (leadId, text) => apiRequest(`/leads/accounts/${encodeURIComponent(leadId)}/notes`, { method: 'POST', body: { text } }),
  previewListCalls: (id, body = {}) => apiRequest(`/leads/lists/${encodeURIComponent(id)}/call-preview`, { method: 'POST', body }),
  callList: (id, body = {}) => apiRequest(`/leads/lists/${encodeURIComponent(id)}/call`, { method: 'POST', body, timeoutMs: 60000 }),
  previewCalls: (body) => apiRequest('/leads/accounts/call-preview', { method: 'POST', body }),
  callCompanies: (body) => apiRequest('/leads/accounts/call', { method: 'POST', body, timeoutMs: 60000 }),
  previewCallOne: (id, body = {}) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/call-preview`, { method: 'POST', body }),
  callNow: (id, body = {}) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/call-now`, { method: 'POST', body, timeoutMs: 60000 }),
  getSlotsByEmail: (email) => apiRequest(`/leads/slots-by-email?email=${encodeURIComponent(email)}`),
  getFailedEvents: () => apiRequest('/together/failed-events'),
  retryFailedEvent: (id) => apiRequest(`/together/failed-events/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
  getBookingLink: (leadId = '') => apiRequest(`/leads/booking-link?lead_id=${encodeURIComponent(leadId)}`),
  getLeadSlots: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/slots`),
  bookFromLead: (body) => apiRequest('/meetings/from-lead', { method: 'POST', body }),
  markNoShow: (meetingId) => apiRequest(`/meetings/${encodeURIComponent(meetingId)}/no-show`, { method: 'POST' }),
  getProofBlocks: () => apiRequest('/leads/proof-blocks'),
  getPostEngagers: (postId) => apiRequest(`/social/posts/${encodeURIComponent(postId)}/engagers`, { timeoutMs: 30000 }),
  refreshPostEngagers: (postId) => apiRequest(`/social/posts/${encodeURIComponent(postId)}/engagers/refresh`, { method: 'POST', timeoutMs: 60000 }),
  addPostEngagers: (postId, people) => apiRequest(`/social/posts/${encodeURIComponent(postId)}/engagers`, { method: 'POST', body: { people } }),
  engagersToList: (ids, listName) => apiRequest('/social/engagers/to-list', { method: 'POST', body: { ids, list_name: listName } }),
  getAudience: () => apiRequest('/social/audience'),
  getCommentCounts: () => apiRequest('/social/engagers/summary', { timeoutMs: 30000 }),
  getPostBookingLink: (postId, slug) => apiRequest(`/social/posts/${encodeURIComponent(postId)}/booking-link`, { method: 'POST', body: slug ? { slug } : {} }),
  getPostBookings: (postId) => apiRequest(`/social/posts/${encodeURIComponent(postId)}/bookings`),
  getBookingCredit: () => apiRequest('/social/booking-credit'),
  makeEventPost: (body) => apiRequest('/social/event-post', { method: 'POST', body, timeoutMs: 30000 }),
  getObjections: () => apiRequest('/social/objections'),
  makeObjectionPost: (key) => apiRequest('/social/objection-post', { method: 'POST', body: { key }, timeoutMs: 30000 }),
  makeRecapPost: (meetingId, permission) => apiRequest('/social/recap-post', { method: 'POST', body: { meeting_id: meetingId, permission }, timeoutMs: 30000 }),
  makeTopicPost: (title, why, postId = '') => apiRequest('/social/topic-post', { method: 'POST', body: { title, why, post_id: postId }, timeoutMs: 30000 }),
  getTopicIdeas: () => apiRequest('/social/topic-ideas'),
  getBestTimes: () => apiRequest('/social/best-times'),
  getSharePreview: (listId) => apiRequest(`/social/share-preview?list_id=${encodeURIComponent(listId)}`),
  sharePostToList: (postId, listId, note = '', leadIds = []) => apiRequest(`/social/posts/${encodeURIComponent(postId)}/share-to-list`, { method: 'POST', body: { list_id: listId, note, lead_ids: leadIds }, timeoutMs: 60000 }),
  deleteLeadList: (id) => apiRequest(`/leads/lists/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  acceptCheckFixes: (ids, fields) => apiRequest('/leads/checks/fixes/accept', { method: 'POST', body: { ids, fields: fields || [] }, timeoutMs: 60000 }),
  cancelCompanyCheck:(id) => apiRequest(`/leads/checks/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  deepSearchLeadAccount: (id) => apiRequest(`/leads/accounts/${encodeURIComponent(id)}/deep-search`, { method: 'POST', timeoutMs: 30000 }),
  fillContactGaps: (payload, extra = {}) => apiRequest('/enrichment/fill-gaps', { method: 'POST', body: payload, signal: extra.signal }),
  assistantAsk: (body) => apiRequest('/leads/assistant/ask', { method: 'POST', body, timeoutMs: 15000 }),
  assistantStream: (body, onEvent, signal) => postEventStream('/leads/assistant/ask/stream', body, onEvent, { signal }),
  agentRuns: () => apiRequest('/agent/runs'),
  agentStart: (id) => apiRequest(`/agent/runs/${encodeURIComponent(id)}/start`, { method: 'POST' }),
  agentPause: (id) => apiRequest(`/agent/runs/${encodeURIComponent(id)}/pause`, { method: 'POST' }),
  agentResume: (id) => apiRequest(`/agent/runs/${encodeURIComponent(id)}/resume`, { method: 'POST' }),
  agentCancel: (id) => apiRequest(`/agent/runs/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  agentGate: (id, action) => apiRequest(`/agent/runs/${encodeURIComponent(id)}/gate`, { method: 'POST', body: { action } }),
  agentApprove: (id, action) => apiRequest(`/agent/runs/${encodeURIComponent(id)}/approve`, { method: 'POST', body: { action } }),
  agentLimit: () => apiRequest('/agent/limit'),
  setAgentLimit: (cap) => apiRequest('/agent/limit', { method: 'PUT', body: { cap } }),
  pluginAssistantStream: (plugin, body, onEvent, signal) => postEventStream(`/assistant/${encodeURIComponent(plugin)}/ask/stream`, body, onEvent, { signal }),
  assistantProfileFromSite: (url) => apiRequest('/leads/assistant/profile-from-site', { method: 'POST', body: { url }, timeoutMs: 60000 }),
  assistantFeedback: (body) => apiRequest('/assistant/feedback', { method: 'POST', body }),
  assistantFeedbackLesson: (id) => apiRequest(`/assistant/feedback/${encodeURIComponent(id)}/lesson`, { method: 'POST' }),
  copilotChat: (payload) => apiRequest('/enrichment/copilot-chat', { method: 'POST', body: payload }),
  chatHistory: (plugin) => apiRequest(`/enrichment/chats/${plugin}`),
  saveChatHistory: (plugin, chat) => apiRequest(`/enrichment/chats/${plugin}`, { method: 'PUT', body: chat }),
  deleteChatHistory: (plugin, id) => apiRequest(`/enrichment/chats/${plugin}/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  leadsChats: () => apiRequest('/enrichment/leads-chats'),
  saveLeadsChat: (chat) => apiRequest('/enrichment/leads-chats', { method: 'PUT', body: chat }),
  deleteLeadsChat: (id) => apiRequest(`/enrichment/leads-chats/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  openChat: (payload) => apiRequest('/enrichment/copilot-chat', { method: 'POST', body: payload }),

  // Analytics
  getAnalytics: () => apiRequest('/analytics'),
  getUsageQuotas: () => apiRequest('/analytics/usage'),

  // Post Scheduler & Visual Generator
  getPosts: () => apiRequest('/scheduler/posts'),
  createPost: (payload) => apiRequest('/scheduler/posts/create', { method: 'POST', body: payload }),
  deletePost: (postId) => apiRequest(`/scheduler/posts/${postId}`, { method: 'DELETE' }),
  editPost: (postId, changes) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}`, { method: 'PATCH', body: changes }),
  listPostVersions: (postId) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/versions`),
  restorePostVersion: (postId, versionId) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/versions/${encodeURIComponent(versionId)}/restore`, { method: 'POST' }),
  getBrandVoice: () => apiRequest('/scheduler/brand-voice'),
  saveBrandVoice: (data) => apiRequest('/scheduler/brand-voice', { method: 'PUT', body: data }),
  getChatThreads: () => apiRequest('/scheduler/chat-threads'),
  saveChatThread: (id, data) => apiRequest(`/scheduler/chat-threads/${encodeURIComponent(id)}`, { method: 'PUT', body: data }),
  deleteChatThread: (id) => apiRequest(`/scheduler/chat-threads/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  chatPlan: (payload, options = {}) => apiRequest('/scheduler/chat-plan', { 
    method: 'POST', 
    body: typeof payload === 'string' ? { text: payload } : payload,
    ...options
  }),
  generateImage: (payload) => apiRequest('/scheduler/generate-image', { 
    method: 'POST', 
    body: typeof payload === 'string' ? { prompt: payload } : payload 
  }),
  queueGeneration: (payload) => apiRequest('/scheduler/generate', { method: 'POST', body: payload }),
  retryGeneration: (payload) => apiRequest('/scheduler/generate/retry', { method: 'POST', body: payload }),
  generationProgress: () => apiRequest('/scheduler/generate/progress', { timeoutMs: 10000 }),
  resumeGeneration: (action) => apiRequest('/scheduler/generate/resume', { method: 'POST', body: { action } }),
  getApprovalStatus: () => apiRequest('/scheduler/approval/status'),
  resendApprovalEmails: () => apiRequest('/scheduler/approval/resend', { method: 'POST' }),
  listSchedules: () => apiRequest('/scheduler/schedules'),
  previewSchedule: (payload) => apiRequest('/scheduler/schedules/preview', { method: 'POST', body: payload }),
  createSchedule: (payload) => apiRequest('/scheduler/schedules', { method: 'POST', body: payload }),
  saveSchedule: (id, payload) => apiRequest(`/scheduler/schedules/${encodeURIComponent(id)}`, { method: 'PUT', body: payload }),
  setScheduleStatus: (id, status) => apiRequest(`/scheduler/schedules/${encodeURIComponent(id)}/status`, { method: 'POST', body: { status } }),
  deleteSchedule: (id) => apiRequest(`/scheduler/schedules/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getSocialOverview: () => apiRequest('/scheduler/overview'),
  getSocialInsights: ({ days = 30, channel = '', account = '' } = {}) => apiRequest(`/scheduler/insights?days=${days}&channel=${encodeURIComponent(channel)}&account=${encodeURIComponent(account)}`),
  syncSocialInsights: () => apiRequest('/scheduler/insights/sync', { method: 'POST', timeoutMs: 120000 }),
  getPostResults: (postId) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/results`),
  postResultsLink: (postId) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/results/link`, { method: 'POST', body: {} }),
  sendPostResults: (postId, body) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/results/send`, { method: 'POST', body }),
  // Media library
  getMediaLibrary: ({ kind = '', q = '', tag = '' } = {}) => apiRequest(`/scheduler/library?kind=${kind}&q=${encodeURIComponent(q)}&tag=${encodeURIComponent(tag)}`),
  uploadMedia: (files, tags = '') => {
    const form = new FormData();
    Array.from(files).forEach((f) => form.append('files', f));
    form.append('tags', tags);
    return apiRequest('/scheduler/library/upload', { method: 'POST', body: form, timeoutMs: 600000 });
  },
  importMediaUrl: (url) => apiRequest('/scheduler/library/import-url', { method: 'POST', body: { url }, timeoutMs: 120000 }),
  editMedia: (id, changes) => apiRequest(`/scheduler/library/${encodeURIComponent(id)}`, { method: 'PATCH', body: changes }),
  deleteMedia: (id, force = false) => apiRequest(`/scheduler/library/${encodeURIComponent(id)}${force ? '?force=true' : ''}`, { method: 'DELETE' }),
  // How this company's AI pictures look
  getImageSettings: () => apiRequest('/scheduler/image-settings'),
  saveImageSettings: (body) => apiRequest('/scheduler/image-settings', { method: 'PUT', body }),
  // The brand kit: logo, colour and footer on every post picture
  getBrandKit: () => apiRequest('/scheduler/brand-kit'),
  saveBrandKit: (kit) => apiRequest('/scheduler/brand-kit', { method: 'PUT', body: kit }),
  brandKitFromWebsite: (url, text = '') => apiRequest('/scheduler/brand-kit/website', { method: 'POST', body: { url, text }, timeoutMs: 90000 }),
  uploadBrandDocuments: (files) => {
    const form = new FormData();
    for (const f of files) form.append('files', f);
    return apiRequest('/scheduler/brand-kit/documents', { method: 'POST', body: form, timeoutMs: 120000 });
  },
  previewPostBrand: (postId) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/brand-preview`, { method: 'POST', timeoutMs: 30000 }),
  postBrandLayout: (postId) => apiRequest(`/scheduler/posts/${encodeURIComponent(postId)}/brand-layout`, { method: 'POST', timeoutMs: 30000 }),
  saveNetworkLogo: (platform, logo) => apiRequest(`/scheduler/brand-kit/networks/${encodeURIComponent(platform)}`, { method: 'PUT', body: { logo } }),
  previewBrandKit: (body) => apiRequest('/scheduler/brand-kit/preview', { method: 'POST', body, timeoutMs: 30000 }),
  uploadBrandLogo: (file) => {
    const form = new FormData();
    form.append('file', file);
    return apiRequest('/scheduler/brand-logo', { method: 'POST', body: form, timeoutMs: 60000 });
  },
  // AI video clips
  getVideos: (postId = '') => apiRequest(`/scheduler/videos?postId=${encodeURIComponent(postId)}`),
  makeVideo: (body) => apiRequest('/scheduler/videos', { method: 'POST', body }),
  getVideo: (id) => apiRequest(`/scheduler/videos/${encodeURIComponent(id)}`),
  // Bulk import
  getImportTemplate: () => apiRequest('/scheduler/import/template'),
  checkImport: (file) => {
    const form = new FormData();
    form.append('file', file);
    return apiRequest('/scheduler/import/check', { method: 'POST', body: form, timeoutMs: 60000 });
  },
  commitImport: (rows, approve) => apiRequest('/scheduler/import/commit', { method: 'POST', body: { rows, approve }, timeoutMs: 600000 }),
  // Reports
  listReports: () => apiRequest('/scheduler/reports'),
  getReportHistory: () => apiRequest('/scheduler/reports/history'),
  createReport: (body) => apiRequest('/scheduler/reports', { method: 'POST', body }),
  saveReport: (id, body) => apiRequest(`/scheduler/reports/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  deleteReport: (id) => apiRequest(`/scheduler/reports/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  previewReport: (id) => apiRequest(`/scheduler/reports/${encodeURIComponent(id)}/preview`, { timeoutMs: 60000 }),
  sendReport: (id, to) => apiRequest(`/scheduler/reports/${encodeURIComponent(id)}/send`, { method: 'POST', body: to ? { to } : {}, timeoutMs: 120000 }),
  // Listening
  // A timeout makes a read fresh: without one, the same read within a second gets the earlier answer.
  getListening: () => apiRequest('/scheduler/listening', { timeoutMs: 30000 }),
  createListenTopic: (body) => apiRequest('/scheduler/listening/topics', { method: 'POST', body, timeoutMs: 90000 }),
  saveListenTopic: (id, body) => apiRequest(`/scheduler/listening/topics/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  deleteListenTopic: (id) => apiRequest(`/scheduler/listening/topics/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  checkListenTopic: (id) => apiRequest(`/scheduler/listening/topics/${encodeURIComponent(id)}/check`, { method: 'POST', timeoutMs: 90000 }),
  getMentions: ({ kind = '', status = '', limit = 10, offset = 0 } = {}) => apiRequest(`/scheduler/listening/mentions?kind=${kind}&status=${status}&limit=${limit}&offset=${offset}`, { timeoutMs: 30000 }),
  suggestListenPhrases: () => apiRequest('/scheduler/listening/phrases', { method: 'POST', timeoutMs: 60000 }),
  suggestMentionReply: (id) => apiRequest(`/scheduler/listening/mentions/${encodeURIComponent(id)}/reply`, { method: 'POST', timeoutMs: 60000 }),
  markMentions: (ids, status) => apiRequest('/scheduler/listening/mentions/status', { method: 'POST', body: { ids, status } }),
  markAllMentions: ({ topic = '', source = '', kind = '', fromStatus = '' } = {}, status) => apiRequest('/scheduler/listening/mentions/status', { method: 'POST', body: { all: true, topic, source, kind, from_status: fromStatus, status } }),
  mentionsToLeads: (ids) => apiRequest('/scheduler/listening/mentions/leads', { method: 'POST', body: { ids } }),
  // Tracked links, test mode, learned style
  getLookExamples: () => apiRequest('/scheduler/settings/look-examples'),
  getSocialExtras: () => apiRequest('/scheduler/settings/extras'),
  saveSocialExtras: (body) => apiRequest('/scheduler/settings/extras', { method: 'PUT', body }),
  learnBrandStyle: () => apiRequest('/scheduler/brand-voice/learn', { method: 'POST', timeoutMs: 120000 }),
  saveLearnedStyle: (body) => apiRequest('/scheduler/brand-voice/learned', { method: 'PUT', body }),
  getSocialAccounts: (refresh = false) => apiRequest(`/scheduler/accounts${refresh ? '?refresh=true' : ''}`),
  deleteSocialAccount: (id) => apiRequest(`/scheduler/accounts/${id}`, { method: 'DELETE' }),
  getLinkedinPageChoice: (choice) => apiRequest(`/scheduler/accounts/linkedin-pages/${encodeURIComponent(choice)}`),
  connectLinkedinPages: (choice, body) => apiRequest(`/scheduler/accounts/linkedin-pages/${encodeURIComponent(choice)}`, { method: 'POST', body, timeoutMs: 120000 }),
  makeDefaultSocialAccount: (id) => apiRequest(`/scheduler/accounts/${id}/default`, { method: 'POST' }),
  publishPost: (postId, payload) => apiRequest(`/scheduler/posts/${postId}/publish`, { method: 'POST', body: payload || {} }),
  getSocialOauthApps: () => apiRequest('/scheduler/oauth/apps'),
  getTelegramSetup: () => apiRequest('/scheduler/telegram/setup'),
  connectTelegram: (channel) => apiRequest('/scheduler/telegram/connect', { method: 'POST', body: { channel } }),
  startSocialOauth: (platform, frontend) => apiRequest(`/scheduler/oauth/${platform}/start${frontend ? `?frontend=${encodeURIComponent(frontend)}` : ''}`),

  // Dedicated Process Logs (Multi-Subsystem)
  getCompliance: () => apiRequest('/profile/compliance'),
  saveCompliance: (data) => apiRequest('/profile/compliance', { method: 'PUT', body: data }),
  getCallingAnalytics: (days = 30) => apiRequest(`/analytics/overview?days=${encodeURIComponent(days)}`),
  getProcessLogs: (params = {}) => {
    const query = new URLSearchParams(params).toString();
    return apiRequest(`/logs${query ? `?${query}` : ''}`);
  },
  getSubsystemsStats: () => apiRequest('/logs/subsystems'),
  getRawFileLogs: (subsystem, lines = 100) => apiRequest(`/logs/raw/${subsystem}?lines=${lines}`),
  clearLogs: (subsystem) => apiRequest(`/logs${subsystem ? `?subsystem=${subsystem}` : ''}`, { method: 'DELETE' }),

  // Cal.com & Meeting Scheduler
  getCalcomOverview: () => apiRequest('/calcom/overview'),
  getCalcomEventTypes: () => apiRequest('/calcom/event-types'),
  createCalcomEventType: (payload) => apiRequest('/calcom/event-types', { method: 'POST', body: payload }),
  deleteCalcomEventType: (id) => apiRequest(`/calcom/event-types/${id}`, { method: 'DELETE' }),
  getCalcomSlots: (date, eventTypeSlug = '15-min-discovery') => apiRequest(`/calcom/slots?date=${encodeURIComponent(date)}&event_type_slug=${encodeURIComponent(eventTypeSlug)}`),
  getCalcomBookings: () => apiRequest('/calcom/bookings'),
  checkMeetingTime: (date, time) => apiRequest(`/calcom/check?date=${encodeURIComponent(date)}&time=${encodeURIComponent(time)}`),
  getMeetingDay: (date) => apiRequest(`/calcom/day?date=${encodeURIComponent(date)}`, { timeoutMs: 30000 }),
  bookCalcomMeeting: (payload) => apiRequest('/calcom/book', { method: 'POST', body: payload }),
  rescheduleCalcomBooking: (bookingId, date, time, reason = '') => apiRequest(`/calcom/bookings/${bookingId}/reschedule`, { method: 'POST', body: { date, time, reason } }),
  cancelCalcomBooking: (bookingId, reason = 'Cancelled by user') => apiRequest(`/calcom/bookings/${bookingId}/cancel`, { method: 'POST', body: { reason } }),
  getCalcomIcsUrl: (bookingId) => `/api/calcom/bookings/${bookingId}/ics`,
  getCalcomSettings: () => apiRequest('/calcom/settings'),
  saveCalcomSettings: (payload) => apiRequest('/calcom/settings', { method: 'POST', body: payload, timeoutMs: 30000 }),
  testCalcomConnection: () => apiRequest('/calcom/test-connection', { method: 'POST' }),
  syncCalcomEventTypes: () => apiRequest('/calcom/sync-event-types', { method: 'POST', timeoutMs: 30000 }),
  getCalcomAccounts: () => apiRequest('/calcom/accounts'),
  saveCalcomAccount: (payload) => apiRequest('/calcom/accounts', { method: 'POST', body: payload }),
  deleteCalcomAccount: (id) => apiRequest(`/calcom/accounts/${id}`, { method: 'DELETE' }),
  testCalcomAccount: (id) => apiRequest(`/calcom/accounts/${id}/test`, { method: 'POST' }),
  getCalcomInvitePreview: (query = 'role=attendee') => apiRequest(`/calcom/invite-preview?${query}`),
  saveCalcomInviteTemplate: (payload) => apiRequest('/calcom/invite-template', { method: 'POST', body: payload }),

  calcom: {
    getOverview: () => apiRequest('/calcom/overview'),
    getEventTypes: () => apiRequest('/calcom/event-types'),
    createEventType: (payload) => apiRequest('/calcom/event-types', { method: 'POST', body: payload }),
    deleteEventType: (id) => apiRequest(`/calcom/event-types/${id}`, { method: 'DELETE' }),
    getSlots: (date, eventTypeSlug = '15-min-discovery') => apiRequest(`/calcom/slots?date=${encodeURIComponent(date)}&event_type_slug=${encodeURIComponent(eventTypeSlug)}`),
    getBookings: () => apiRequest('/calcom/bookings'),
    bookMeeting: (payload) => apiRequest('/calcom/book', { method: 'POST', body: payload }),
    rescheduleBooking: (bookingId, date, time, reason = '') => apiRequest(`/calcom/bookings/${bookingId}/reschedule`, { method: 'POST', body: { date, time, reason } }),
    cancelBooking: (bookingId, reason = 'Cancelled by user') => apiRequest(`/calcom/bookings/${bookingId}/cancel`, { method: 'POST', body: { reason } }),
    getIcsUrl: (bookingId) => `/api/calcom/bookings/${bookingId}/ics`,
    getSettings: () => apiRequest('/calcom/settings'),
    saveSettings: (payload) => apiRequest('/calcom/settings', { method: 'POST', body: payload, timeoutMs: 30000 }),
    testConnection: () => apiRequest('/calcom/test-connection', { method: 'POST' }),
    syncEventTypes: () => apiRequest('/calcom/sync-event-types', { method: 'POST', timeoutMs: 30000 })
  },

  // Conversation Templates & Dynamic Prompts
  getCallLists: () => apiRequest('/call-lists'),
  getCallList: (id) => apiRequest(`/call-lists/${encodeURIComponent(id)}`),
  saveCallList: (body) => apiRequest('/call-lists', { method: 'POST', body }),
  updateCallList: (id, body) => apiRequest(`/call-lists/${encodeURIComponent(id)}`, { method: 'PUT', body }),
  duplicateCallList: (id) => apiRequest(`/call-lists/${encodeURIComponent(id)}/duplicate`, { method: 'POST' }),
  deleteCallList: (id) => apiRequest(`/call-lists/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  importCallLists: (lists) => apiRequest('/call-lists/import', { method: 'POST', body: { lists } }),
  // A timeout skips the one-second GET reuse, so a list read right after a change is never the old one.
  listCallSchedules: () => apiRequest('/call-schedules', { timeoutMs: 30000 }),
  callScheduleSlots: (start, end) => apiRequest(`/call-schedules/slots?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`, { timeoutMs: 30000 }),
  previewCallSchedule: (payload) => apiRequest('/call-schedules/preview', { method: 'POST', body: payload }),
  createCallSchedule: (payload) => apiRequest('/call-schedules', { method: 'POST', body: payload, timeoutMs: 60000 }),
  saveCallSchedule: (id, payload) => apiRequest(`/call-schedules/${encodeURIComponent(id)}`, { method: 'PUT', body: payload }),
  setCallScheduleStatus: (id, status) => apiRequest(`/call-schedules/${encodeURIComponent(id)}/status`, { method: 'POST', body: { status } }),
  deleteCallSchedule: (id) => apiRequest(`/call-schedules/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getConversationTemplates: (direction) => apiRequest(`/conversation-templates/${direction ? `?call_direction=${encodeURIComponent(direction)}` : ''}`),
  getConversationTemplate: (id) => apiRequest(`/conversation-templates/${id}`),
  createConversationTemplate: (payload) => apiRequest('/conversation-templates/', { method: 'POST', body: payload }),
  updateConversationTemplate: (id, payload) => apiRequest(`/conversation-templates/${id}`, { method: 'PUT', body: payload }),
  deleteConversationTemplate: (id) => apiRequest(`/conversation-templates/${id}`, { method: 'DELETE' }),
  previewConversationTemplate: (id, sampleData) => apiRequest(`/conversation-templates/${id}/preview`, { method: 'POST', body: sampleData || {} }),

  // 5-Point Universal Diagnostics
  runVoiceAndBookingDiagnostics: () => apiRequest('/diagnostics/test-voice-and-booking', { method: 'POST' }),

  // Email outreach: mailboxes, warmup, campaigns, finding emails, replies, do-not-email list
  emailOverview: () => apiRequest('/email/overview'),
  emailMailboxes: () => apiRequest('/email/mailboxes'),
  emailConnectMailbox: (body) => apiRequest('/email/mailboxes', { method: 'POST', body, timeoutMs: 60000 }),
  emailUpdateMailbox: (id, body) => apiRequest(`/email/mailboxes/${id}`, { method: 'PATCH', body, timeoutMs: 60000 }),
  emailAddAlias: (id, address, name = '') => apiRequest(`/email/mailboxes/${id}/aliases`, { method: 'POST', body: { address, name } }),
  emailRemoveAlias: (id, address) => apiRequest(`/email/mailboxes/${id}/aliases?address=${encodeURIComponent(address)}`, { method: 'DELETE' }),
  emailDeleteMailbox: (id) => apiRequest(`/email/mailboxes/${id}`, { method: 'DELETE' }),
  emailTestMailbox: (id) => apiRequest(`/email/mailboxes/${id}/test`, { method: 'POST', timeoutMs: 60000 }),
  emailCheckDns: (id, dkimSelector) => apiRequest(`/email/mailboxes/${id}/dns-check`, { method: 'POST', body: dkimSelector ? { dkim_selector: dkimSelector } : {}, timeoutMs: 30000 }),
  emailSkipWarning: (id, kind) => apiRequest(`/email/mailboxes/${id}/skip-warning`, { method: 'POST', body: { kind } }),
  emailDkimOverride: (id, allow) => apiRequest(`/email/mailboxes/${id}/dkim-override`, { method: 'POST', body: { allow } }),
  emailWarmup: (id, action) => apiRequest(`/email/mailboxes/${id}/warmup`, { method: 'POST', body: { action }, timeoutMs: 30000 }),
  emailCampaigns: () => apiRequest('/email/campaigns'),
  emailCampaign: (id) => apiRequest(`/email/campaigns/${id}`),
  emailCreateCampaign: (body) => apiRequest('/email/campaigns', { method: 'POST', body }),
  emailUpdateCampaign: (id, body) => apiRequest(`/email/campaigns/${id}`, { method: 'PUT', body }),
  emailCampaignStatus: (id, status) => apiRequest(`/email/campaigns/${id}/status`, { method: 'POST', body: { status } }),
  // Designed emails: the brand, which campaigns use it, a preview that is the real message, a test send to the sender's own mailbox
  getEmailDesign: () => apiRequest(`/email/design?_=${Date.now()}`),
  saveEmailBrand: (brand) => apiRequest('/email/design/brand', { method: 'PUT', body: { brand } }),
  setEmailCampaignDesign: (id, on) => apiRequest(`/email/design/campaigns/${encodeURIComponent(id)}`, { method: 'PUT', body: { on } }),
  previewEmailDesign: (body) => apiRequest('/email/design/preview', { method: 'POST', body }),
  testSendEmailDesign: (body) => apiRequest('/email/design/test-send', { method: 'POST', body }),
  emailDeleteCampaign: (id) => apiRequest(`/email/campaigns/${id}`, { method: 'DELETE' }),
  emailAddLeads: (id, leads) => apiRequest(`/email/campaigns/${id}/leads`, { method: 'POST', body: { leads } }),
  emailRemoveLead: (id, leadId) => apiRequest(`/email/campaigns/${id}/leads/${leadId}`, { method: 'DELETE' }),
  // Journeys: paths of emails, calls and tasks (the email campaign engine, plus manual steps and rules)
  journeys: () => apiRequest('/journeys'),
  journeyTemplates: () => apiRequest('/journeys/templates'),
  journey: (id) => apiRequest(`/journeys/${id}`),
  journeyCreate: (body) => apiRequest('/journeys', { method: 'POST', body }),
  journeyFromTemplate: (key, name = '') => apiRequest('/journeys/from-template', { method: 'POST', body: { key, name } }),
  journeyDraft: (body) => apiRequest('/journeys/draft', { method: 'POST', body, timeoutMs: 90000 }),
  journeySteps: (id, steps) => apiRequest(`/journeys/${id}/steps`, { method: 'PUT', body: { steps } }),
  journeySettings: (id, body) => apiRequest(`/journeys/${id}/settings`, { method: 'PATCH', body }),
  journeyChanges: (id, changes) => apiRequest(`/journeys/${id}/changes`, { method: 'POST', body: { changes } }),
  journeyStatus: (id, status) => apiRequest(`/journeys/${id}/status`, { method: 'POST', body: { status } }),
  journeyPeople: (id, body) => apiRequest(`/journeys/${id}/people`, { method: 'POST', body }),
  journeyRemovePerson: (id, enrollmentId) => apiRequest(`/journeys/${id}/people/${enrollmentId}`, { method: 'DELETE' }),
  journeyPreview: (id, enrollmentId = '', stepKey = '') => apiRequest(`/journeys/${id}/preview?enrollment_id=${encodeURIComponent(enrollmentId)}&step_key=${encodeURIComponent(stepKey)}`),
  journeySuggestions: (id) => apiRequest(`/journeys/${id}/suggestions`),
  journeyClone: (id) => apiRequest(`/journeys/${id}/clone`, { method: 'POST' }),
  journeyDelete: (id) => apiRequest(`/journeys/${id}`, { method: 'DELETE' }),
  journeyTasks: (params = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null && v !== false));
    return apiRequest(`/journeys/tasks${q.toString() ? `?${q}` : ''}`);
  },
  journeyTaskDone: (id, outcome = '') => apiRequest(`/journeys/tasks/${id}/done`, { method: 'POST', body: { outcome } }),
  journeyTaskSkip: (id) => apiRequest(`/journeys/tasks/${id}/skip`, { method: 'POST' }),
  deals: (stage = '') => apiRequest(`/deals${stage ? `?stage=${stage}` : ''}`),
  dealAdd: (body) => apiRequest('/deals', { method: 'POST', body }),
  dealEdit: (id, body) => apiRequest(`/deals/${id}`, { method: 'PATCH', body }),
  dealReport: (days = 90) => apiRequest(`/deals/report?days=${days}`),
  crmStatus: () => apiRequest('/crm'),
  crmConnect: (provider) => apiRequest(`/crm/${provider}/connect`),
  crmSync: (provider) => apiRequest(`/crm/${provider}/sync`, { method: 'POST' }),
  crmDisconnect: (provider) => apiRequest(`/crm/${provider}`, { method: 'DELETE' }),
  siteTracker: () => apiRequest('/site/tracker'),
  siteTrackerSave: (changes) => apiRequest('/site/tracker', { method: 'PUT', body: changes }),
  siteVisitors: (days = 30) => apiRequest(`/site/visitors?days=${days}`),
  callQuestions: (days = 90) => apiRequest(`/site/call-questions?days=${days}`),
  leadsByLinkedIn: (url) => apiRequest(`/leads/linkedin-address?url=${encodeURIComponent(url)}`),
  journeyTaskDraft: (id, page = null) => apiRequest(`/journeys/tasks/${id}/draft`, { method: 'POST', body: { page } }),
  journeyApprovals: (journey = '') => apiRequest(`/journeys/approvals${journey ? `?journey=${encodeURIComponent(journey)}` : ''}`),
  journeyApprovalEdit: (id, body) => apiRequest(`/journeys/approvals/${id}`, { method: 'PATCH', body }),
  journeyApprove: (id) => apiRequest(`/journeys/approvals/${id}/approve`, { method: 'POST' }),
  journeyApproveAll: (journey = '') => apiRequest('/journeys/approvals/approve-all', { method: 'POST', body: { journey } }),
  // The ideal customer and the fit score
  getIcp: () => apiRequest('/leads/icp'),
  saveIcp: (body) => apiRequest('/leads/icp', { method: 'PUT', body }),
  draftIcp: (website = '') => apiRequest('/leads/icp/draft', { method: 'POST', body: { website }, timeoutMs: 60000 }),
  sicCodes: (q) => apiRequest(`/leads/sic-codes?q=${encodeURIComponent(q)}`),
  // Phase 4: saved searches and the radius filter
  radiusDistricts: (postcode, miles) => apiRequest(`/leads/radius-districts?postcode=${encodeURIComponent(postcode)}&miles=${encodeURIComponent(miles)}`),
  savedSearches: () => apiRequest('/leads/saved-searches'),
  saveSearch: (body) => apiRequest('/leads/saved-searches', { method: 'POST', body, timeoutMs: 60000 }),
  updateSavedSearch: (id, body) => apiRequest(`/leads/saved-searches/${id}`, { method: 'PATCH', body }),
  deleteSavedSearch: (id) => apiRequest(`/leads/saved-searches/${id}`, { method: 'DELETE' }),
  runSavedSearch: (id) => apiRequest(`/leads/saved-searches/${id}/run`, { method: 'POST', timeoutMs: 60000 }),
  companyNews: (id) => apiRequest(`/leads/companies/${id}/news`),
  // Who may get email (worked out free from the register), consent and retention
  leadEligibility: (id) => apiRequest(`/leads/eligibility/${id}`),
  leadEligibilityChoose: (id, body) => apiRequest(`/leads/eligibility/${id}/choose`, { method: 'POST', body }),
  leadEligibilityCounts: (listId = '') => apiRequest(`/leads/eligibility${listId ? `?list_id=${encodeURIComponent(listId)}` : ''}`),
  consentOptions: () => apiRequest('/leads/consent'),
  consentDeclare: (body) => apiRequest('/leads/consent', { method: 'POST', body }),
  consentProof: (file) => {
    const form = new FormData();
    form.append('file', file);
    return apiRequest('/leads/consent/proof', { method: 'POST', body: form });
  },
  retentionList: () => apiRequest('/leads/retention'),
  retentionDelete: (ids = []) => apiRequest('/leads/retention/delete', { method: 'POST', body: { ids } }),
  // Phase 7: customers withdraw their own consent answers; permission to call with AI-voiced calls
  consentWithdraw: (id, reason = '') => apiRequest(`/leads/consent/${encodeURIComponent(id)}/withdraw`, { method: 'POST', body: { reason } }),
  callPermissions: () => apiRequest('/voice/call-permissions/list'),
  callPermissionFor: (number) => apiRequest(`/voice/call-permissions?number=${encodeURIComponent(number)}`),
  callPermissionWording: ({ company = '', number = '', product = '' } = {}) => apiRequest(`/voice/call-permissions/wording?${new URLSearchParams({ company, number, product })}`),
  callPermissionRecord: (body) => apiRequest('/voice/call-permissions', { method: 'POST', body }),
  callPermissionWithdraw: (id, method = '') => apiRequest(`/voice/call-permissions/${encodeURIComponent(id)}/withdraw`, { method: 'POST', body: { method } }),
  emailFind: (body) => apiRequest('/email/find', { method: 'POST', body, timeoutMs: 90000 }),
  emailSent: (params = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null && v !== undefined));
    return apiRequest(`/email/messages${q.toString() ? `?${q}` : ''}`);
  },
  emailSentOne: (id) => apiRequest(`/email/messages/${encodeURIComponent(id)}`),
  mailMailboxes: () => apiRequest('/email/mail/mailboxes'),
  mailCounts: (mailboxId = '') => apiRequest(`/email/mail/counts${mailboxId ? `?mailbox_id=${encodeURIComponent(mailboxId)}` : ''}`),
  mailMessages: ({ folder = 'inbox', mailbox_id = '', q = '', unread = false, starred = false, attachments = false, offset = 0 } = {}) => {
    const p = new URLSearchParams({ folder });
    if (mailbox_id) p.set('mailbox_id', mailbox_id);
    if (q) p.set('q', q);
    if (unread) p.set('unread', 'true');
    if (starred) p.set('starred', 'true');
    if (attachments) p.set('attachments', 'true');
    if (offset) p.set('offset', String(offset));
    return apiRequest(`/email/mail/messages?${p}`);
  },
  mailSelectAll: (body) => apiRequest('/email/mail/messages/ids', { method: 'POST', body }),
  mailMessage: (id) => apiRequest(`/email/mail/messages/${encodeURIComponent(id)}`),
  mailThread: (key, folder = '') => apiRequest(`/email/mail/threads/${encodeURIComponent(key)}${folder ? `?folder=${encodeURIComponent(folder)}` : ''}`),
  mailActions: (ids, action, opts = {}) => apiRequest('/email/mail/actions', { method: 'POST', body: { ids, action, ...opts } }),
  mailSync: (mailbox_id = '', force = false) => apiRequest('/email/mail/sync', { method: 'POST', body: { mailbox_id, force }, timeoutMs: 120000 }),
  mailSaveDraft: (data) => apiRequest('/email/mail/drafts', { method: 'POST', body: data }),
  mailDraftFiles: (id, files) => {
    const form = new FormData();
    files.forEach((f) => form.append('files', f, f.name));
    return apiRequest(`/email/mail/drafts/${encodeURIComponent(id)}/files`, { method: 'POST', body: form, timeoutMs: 120000 });
  },
  mailDraftFileRemove: (id, index, name) => apiRequest(`/email/mail/drafts/${encodeURIComponent(id)}/files/${index}?name=${encodeURIComponent(name)}`, { method: 'DELETE' }),
  mailSend: (data, files = []) => {
    const form = new FormData();
    form.append('payload', JSON.stringify(data));
    files.forEach((f) => form.append('files', f, f.name));
    return apiRequest('/email/mail/send', { method: 'POST', body: form, timeoutMs: 120000 });
  },
  mailAttachment: (id, index) => apiRequest(`/email/mail/messages/${encodeURIComponent(id)}/attachments/${index}`, { asBlob: true }),
  emailReplies: (category) => apiRequest(`/email/replies${category ? `?category=${encodeURIComponent(category)}` : ''}`),
  emailReplyCategory: (id, category) => apiRequest(`/email/replies/${id}/category`, { method: 'POST', body: { category } }),
  emailSuppressions: () => apiRequest('/email/suppression'),
  emailAddSuppression: (email) => apiRequest('/email/suppression', { method: 'POST', body: { email } }),
  emailRemoveSuppression: (id) => apiRequest(`/email/suppression/${id}`, { method: 'DELETE' }),
  emailTemplates: () => apiRequest('/email/templates'),
  emailCreateTemplate: (body) => apiRequest('/email/templates', { method: 'POST', body }),
  emailUpdateTemplate: (id, body) => apiRequest(`/email/templates/${id}`, { method: 'PUT', body }),
  emailDeleteTemplate: (id) => apiRequest(`/email/templates/${id}`, { method: 'DELETE' }),
  emailGetWritingProfile: () => apiRequest('/email/ai/profile'),
  emailSaveWritingProfile: (body) => apiRequest('/email/ai/profile', { method: 'PUT', body }),
  emailAiSequence: (body) => apiRequest('/email/ai/sequence', { method: 'POST', body, timeoutMs: 90000 }),
  emailAiRefine: (body) => apiRequest('/email/ai/refine', { method: 'POST', body, timeoutMs: 60000 }),
  emailAiPersonalise: (account_ids) => apiRequest('/email/ai/personalise', { method: 'POST', body: { account_ids }, timeoutMs: 180000 }),
  emailAiDraft: (body) => apiRequest('/email/ai/draft', { method: 'POST', body, timeoutMs: 45000 }),

  // Developer API Keys
  getDeveloperKeys: () => apiRequest('/developer/keys'),
  createDeveloperKey: (body) => apiRequest('/developer/keys', { method: 'POST', body }),
  updateDeveloperKey: (id, body) => apiRequest(`/developer/keys/${id}`, { method: 'PATCH', body }),
  revokeDeveloperKey: (id) => apiRequest(`/developer/keys/${id}`, { method: 'DELETE' }),

  // Developer Webhooks
  getDeveloperWebhooks: () => apiRequest('/developer/webhooks'),
  createDeveloperWebhook: (body) => apiRequest('/developer/webhooks', { method: 'POST', body }),
  updateDeveloperWebhook: (id, body) => apiRequest(`/developer/webhooks/${id}`, { method: 'PATCH', body }),
  deleteDeveloperWebhook: (id) => apiRequest(`/developer/webhooks/${id}`, { method: 'DELETE' }),
  testDeveloperWebhook: (id) => apiRequest(`/developer/webhooks/${id}/test`, { method: 'POST' }),
  getDeveloperWebhookLogs: (id) => apiRequest(`/developer/webhooks/${id}/logs`),

  // Partner programme
  getPartner: () => apiRequest('/partner'),
  startPartner: (body) => apiRequest('/partner/start', { method: 'POST', body }),
  applyPartner: (body) => apiRequest('/partner/apply', { method: 'POST', body }),
  acceptPartnerTerms: () => apiRequest('/partner/accept-terms', { method: 'POST' }),
  savePartnerSettings: (body) => apiRequest('/partner/settings', { method: 'PUT', body }),
  rotatePartnerWebhookSecret: () => apiRequest('/partner/webhook-secret/rotate', { method: 'POST' }),
  rotatePartnerSecret: () => apiRequest('/partner/secret/rotate', { method: 'POST' }),
  savePartnerTheme: (body) => apiRequest('/partner/theme', { method: 'PUT', body }),
  requestPartnerLive: () => apiRequest('/partner/request-live', { method: 'POST' }),
  downloadPartnerKit: (stack) => apiRequest(`/partner/starter-kit?stack=${encodeURIComponent(stack)}`, { asBlob: true }),
  getPartnerWallet: () => apiRequest('/partner/wallet'),
  givePartnerCredits: (id, body) => apiRequest(`/partner/links/${encodeURIComponent(id)}/credits`, { method: 'POST', body }),
  getPartnerLinks: (status = '') => apiRequest(`/partner/links${status ? `?status=${status}` : ''}`),
  disconnectPartnerLink: (id) => apiRequest(`/partner/links/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getPartnerConnections: () => apiRequest('/partner/connections'),
  disconnectPartnerConnection: (id) => apiRequest(`/partner/connections/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};

// Anything that looks something up, opens a contact or saves a pick changes the company for every screen showing it: say so once, here.
const CHANGES_COMPANY = {
  findCompanyWebsite: (a, r) => ({ ids: [a[0]], company: r?.company }),
  findSocial: (a, r) => ({ ids: [a[0]], company: r?.company }),
  findLinkedin: (a, r) => ({ ids: [a[0]], company: r?.company }),
  findPersonEmail: (a, r) => ({ ids: [a[0]], company: r?.company }),
  chooseContact: (a, r) => ({ ids: [a[0]], company: r?.company }),
  answerCheckPick: (a, r) => (r?.company_id ? { ids: [r.company_id], company: r.company } : null),
  revealContact: (a, r) => ({ ids: [a[0]], company: r?.company }),
  companyContacts: (a) => (a[1] && a[1].include_web ? { ids: [a[0]] } : null),
  getGoogleView: (a, r) => (r && r.credits_charged > 0 ? { ids: [a[0]] } : null),
};
Object.entries(CHANGES_COMPANY).forEach(([name, changed]) => {
  const original = api[name];
  if (typeof original !== "function") return;
  api[name] = async (...args) => {
    const result = await original(...args);
    const c = changed(args, result);
    if (c) announceCompanyChanged(c.ids, c.company || null, name);
    return result;
  };
});
const revealManyOriginal = api.revealMany;
api.revealMany = async (...args) => {
  const result = await revealManyOriginal(...args);
  (result?.companies || []).forEach((co) => announceCompanyChanged([co.id], co, "revealMany"));
  return result;
};
