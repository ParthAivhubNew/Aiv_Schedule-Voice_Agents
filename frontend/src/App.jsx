import JobDock from "./hub/JobDock";
import HumanCallHost from "./hub/HumanCallHost";
import { SupportWidgetBridge } from "./hub/SupportWidgetBridge";
import { openSupport } from "./hub/openSupport";
import { HelpPage } from "./help/HelpPage";
import { PricingPage } from "./pricing/PricingPage";
import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api/apiClient";
import { AUTH_LOST_EVENT, authStorage, hasSession, PASSWORD_CHANGE_EVENT, restoreSession } from "./api/authStore";
import { WebSocketClient } from "./api/wsClient";
import { INITIAL_COMMON_AI_CONFIG, INITIAL_COMPANY_PROFILE, INITIAL_FAQ, INITIAL_KNOWLEDGE_SOURCES, INITIAL_SERVICES, syncCommonAiWithBackend } from "./app/constants";
import { callingPageFromTarget, dedupeNotifications, notificationLinkHash, resolveNotificationTarget } from "./tokens";
import { AppChrome } from "./app/ui";
import { AgentWidget } from "./agent/AgentWidget";
import { WorkflowsPage } from "./workflows/WorkflowsPage";
import { OPEN_EVENT as OPEN_WORKFLOWS } from "./workflows/openWorkflows";
import { Loader } from "./app/Loader";
import { SessionGuard } from "./hub/SessionGuard";
import { ChangePasswordScreen } from "./hub/ChangePasswordScreen";
import { LoginScreen } from "./hub/LoginScreen";
import { AppHome } from "./hub/AppHome";
import { UniversalCallNotificationBanner } from "./hub/PluginHub";
import { SettingsPage } from "./hub/SettingsPage";
import { CommandPalette } from "./hub/CommandPalette";
import { settingsHashForConnections, settingsHashForTeam } from "./hub/settingsPages";
import { AccountBar } from "./hub/AccountBar";
import { ListHandoffPrompt } from "./hub/ListHandoffPrompt";
import { DuplicatesNotice } from "./hub/DuplicatesNotice";
import { OrgSettingsProvider } from "./org/orgSettings";
import { CalcomAdminModal } from "./plugins/calendar/CalcomAdminModal";
import { CommonAiConfigModal } from "./settings/CommonAiConfigModal";
import { InstallPrompt } from "./components/InstallPrompt";
import { ROUTE_EVENT, navigateHash, onRouteChange, replaceHash, routeHash } from "./utils/route";
import { leaveFirst } from "./utils/leaveGuard";
import { isDomMoveError } from "./utils/domGuard";
import { isRegionalManagerOnly } from "./plugins/leadgen/team/teamLogic";

// Each app's code loads the first time it is opened, so sign-in and Home come up fast on a phone.
// A release made while this page was open replaces those files: reload once to fetch the new ones.
const RELOADED = "outreach_app_reload";
function lazyApp(load, name) {
  return lazy(() => load().then(
    (m) => {
      try { sessionStorage.removeItem(RELOADED); } catch (_) {}
      return { default: name ? m[name] : m.default };
    },
    (err) => {
      let again = false;
      try { again = !sessionStorage.getItem(RELOADED); sessionStorage.setItem(RELOADED, "1"); } catch (_) {}
      if (again) {
        window.location.reload();
        return new Promise(() => {});
      }
      throw err;
    },
  ));
}
const LeadGenerationPlugin = lazyApp(() => import("./plugins/leadgen/LeadGenerationPlugin"));
const SocialWorkspaceGate = lazyApp(() => import("./plugins/scheduler/SocialWorkspace"), "SocialWorkspaceGate");
const CallingWorkspace = lazyApp(() => import("./plugins/voice/calling/CallingWorkspace"), "CallingWorkspace");
const CompanyProfileView = lazyApp(() => import("./plugins/voice/CompanyProfileView"), "CompanyProfileView");
const ProviderConfigView = lazyApp(() => import("./settings/ProviderConfigView"), "ProviderConfigView");
const CalcomSchedulerPlugin = lazyApp(() => import("./plugins/calendar/CalcomSchedulerPlugin"), "CalcomSchedulerPlugin");

function AppLoading() {
  return (
    <div style={{ height: "100%", display: "flex", alignItems: "center", justifyContent: "center" }}>
      <Loader label="Opening" />
    </div>
  );
}

function CallingRoot(props) {
  // AI and carrier keys are run by Outreach: only its own organisation sees that page.
  return (
    <CallingWorkspace
      {...props}
      aiKeysPanel={props.operator?.is_platform_org && (
        <Suspense fallback={<AppLoading />}>
        <ProviderConfigView
          embedded
          notifications={props.notifications || []}
          setNotifications={props.setNotifications || (() => {})}
          commonAi={props.commonAi}
          setCommonAi={props.setCommonAi}
          profile={props.profile}
          setProfile={props.setProfile}
        />
        </Suspense>
      )}
      companyPanel={
        <Suspense fallback={<AppLoading />}>
        <CompanyProfileView
          embedded
          profile={props.profile}
          setProfile={props.setProfile}
          notifications={props.notifications || []}
          setNotifications={props.setNotifications || (() => {})}
          sources={props.knowledgeSources}
          setSources={props.setKnowledgeSources}
          services={props.services}
          setServices={props.setServices}
          faq={props.faq}
          setFaq={props.setFaq}
        />
        </Suspense>
      }
    />
  );
}

/* ─── Graceful Error Boundary to prevent blank screens ─── */
class SafeErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }
  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }
  componentDidCatch(error, errorInfo) {
    console.error("[SafeErrorBoundary] Caught error:", error, errorInfo);
    // A translator or extension moved React's nodes: redraw the section once by itself instead of
    // showing the card. A second such error within a minute shows the card as before.
    if (isDomMoveError(error) && Date.now() - (this.lastAutoRetry || 0) > 60000) {
      this.lastAutoRetry = Date.now();
      console.warn("[SafeErrorBoundary] Redrawing the section after a DOM node was moved outside React.");
      this.setState({ hasError: false, error: null });
    }
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: 32, background: "#fff", borderRadius: 16, border: "1px solid #e2e8f0", margin: 24, maxWidth: 640 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
            <span style={{ fontSize: 22 }}>⚠️</span>
            <h3 style={{ margin: 0, color: "#0f172a", fontSize: 16 }}>{this.props.label || "View"} Recovery</h3>
          </div>
          <p style={{ color: "#64748b", fontSize: 13, marginBottom: 16, lineHeight: 1.5 }}>
            {this.props.label || "This section"} encountered a temporary display issue: {this.state.error?.message || "Unknown display state"}.
          </p>
          <button
            type="button"
            onClick={() => {
              this.setState({ hasError: false, error: null });
              if (this.props.onReset) this.props.onReset();
            }}
            style={{ padding: "8px 18px", borderRadius: 8, background: "#0f172a", color: "#fff", border: "none", cursor: "pointer", fontWeight: 600, fontSize: 13 }}
          >
            Reload Section
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function savedOperator() {
  try {
    const saved = authStorage().getItem("aivhub_operator");
    // An operator without sign-in tokens (older app version) must sign in again.
    return saved && hasSession() ? JSON.parse(saved) : null;
  } catch (_) {
    return null;
  }
}

function isHelpPath() {
  try {
    const p = window.location.pathname || "";
    if (p.startsWith("/help")) return true;
    const h = window.location.hash || "";
    if (h.startsWith("#/help")) return true;
  } catch (_) {}
  return false;
}

// The public price list, open to anyone (signed in or not).
function isPricingPath() {
  try {
    return (window.location.pathname || "").replace(/\/+$/, "") === "/pricing";
  } catch (_) {
    return false;
  }
}

// Sign-in gate: nothing of the app mounts (or calls the API) until the user is signed in and
// has a password of their own.
export default function App() {
  const [onHelp, setOnHelp] = useState(() => isHelpPath());
  const [onPricing, setOnPricing] = useState(() => isPricingPath());
  useEffect(() => {
    const check = () => { setOnHelp(isHelpPath()); setOnPricing(isPricingPath()); };
    window.addEventListener("popstate", check);
    window.addEventListener("outreach-route", check);
    return () => {
      window.removeEventListener("popstate", check);
      window.removeEventListener("outreach-route", check);
    };
  }, []);

  const [session, setSession] = useState(() => {
    const op = savedOperator();
    return op ? { operator: op, key: op.id + ":" + Date.now() } : null;
  });
  const [mustChangePassword, setMustChangePassword] = useState(() => Boolean(session && session.operator.must_change_password));
  const [restoring, setRestoring] = useState(() => !session); // a new tab: look for the shared sign-in before showing the sign-in page

  useEffect(() => {
    if (!restoring) return undefined;
    let live = true;
    restoreSession().then((op) => {
      if (!live) return;
      if (op) {
        setMustChangePassword(Boolean(op.must_change_password));
        setSession({ operator: op, key: op.id + ":" + Date.now() });
      }
      setRestoring(false);
    });
    return () => { live = false; };
  }, [restoring]);

  useEffect(() => {
    const lost = () => {
      setSession(null);
      setMustChangePassword(false);
    };
    const needChange = () => setMustChangePassword(true);
    window.addEventListener(AUTH_LOST_EVENT, lost);
    window.addEventListener(PASSWORD_CHANGE_EVENT, needChange);
    return () => {
      window.removeEventListener(AUTH_LOST_EVENT, lost);
      window.removeEventListener(PASSWORD_CHANGE_EVENT, needChange);
    };
  }, []);

  const signOut = () => {
    api.logout();
    setSession(null);
    setMustChangePassword(false);
  };

  if (onHelp) {
    return <HelpPage />;
  }
  if (onPricing) {
    return <PricingPage />;
  }

  if (!session && restoring) return <AppChrome />;
  if (!session) {
    return (
      <>
      <AppChrome />
      <LoginScreen
        onLogin={(op) => {
          try { authStorage().setItem("aivhub_operator", JSON.stringify(op)); } catch (_) {}
          setMustChangePassword(Boolean(op && op.must_change_password));
          setSession({ operator: op, key: op.id + ":" + Date.now() });
        }}
      />
      </>
    );
  }
  if (mustChangePassword) {
    return (
      <ChangePasswordScreen
        operator={session.operator}
        onDone={(me) => {
          try { authStorage().setItem("aivhub_operator", JSON.stringify(me)); } catch (_) {}
          setMustChangePassword(false);
          setSession({ operator: me, key: me.id + ":" + Date.now() });
        }}
        onLogout={signOut}
      />
    );
  }
  return <MainApp key={session.key} onSignedOut={signOut} />;
}

const WORKFLOWS_PATH = "/workflows";

function MainApp({ onSignedOut }) {
  const [operator, setOperator] = useState(() => savedOperator());

  // Refresh who I am and what I can see (roles may have changed since sign-in).
  const operatorId = operator && operator.id;
  // The Workflows page opens over whatever is on screen (from the hub, a plugin's sidebar or the assistant) and closes back to it.
  // Workflows need a live plan or credits in at least one app; with none the page does not open (the server refuses it too).
  const [workflowsCtx, setWorkflowsCtx] = useState(null);
  const [workflowsLocked, setWorkflowsLocked] = useState(false);
  // Workflows has its own address, /workflows, while it is open, so a refresh or a shared link lands on it. Closing puts the address back
  // to the screen underneath. The address is changed without telling the plugins, so none of them reacts to a path that is not theirs.
  const workflowsBack = useRef("/");
  const closeWorkflows = useCallback(() => {
    setWorkflowsCtx(null);
    if (window.location.pathname.replace(/\/+$/, "") === WORKFLOWS_PATH) {
      window.history.replaceState(null, "", workflowsBack.current);
      window.dispatchEvent(new Event(ROUTE_EVENT));
    }
  }, []);
  useEffect(() => {
    const onWorkflowsPath = () => window.location.pathname.replace(/\/+$/, "") === WORKFLOWS_PATH;
    const show = (detail) => {
      if (!onWorkflowsPath()) {
        workflowsBack.current = `${window.location.pathname}${window.location.search}` || "/";
        window.history.pushState(null, "", WORKFLOWS_PATH);
      }
      setWorkflowsCtx(detail);
    };
    const tryOpen = (detail) => {
      api.getBillingAccess().then((res) => {
        const covered = Object.values(res?.has_active_plan || {});
        if (covered.length && !covered.some(Boolean)) {
          setWorkflowsLocked(true);
          if (onWorkflowsPath()) window.history.replaceState(null, "", workflowsBack.current);
        } else show(detail);
      }).catch(() => show(detail));  // a failed check is not "no plan"; the server still refuses without one
    };
    const open = (e) => tryOpen(e.detail || {});
    // Back and Forward: leaving /workflows closes the page; coming back to it opens it again.
    const onPop = () => { if (onWorkflowsPath()) tryOpen({}); else setWorkflowsCtx(null); };
    window.addEventListener(OPEN_WORKFLOWS, open);
    window.addEventListener("popstate", onPop);
    if (onWorkflowsPath()) tryOpen({});
    return () => { window.removeEventListener(OPEN_WORKFLOWS, open); window.removeEventListener("popstate", onPop); };
  }, []);
  // Only Outreach's own organisation manages AI and carrier keys; clients never see those screens.
  const platformOrg = Boolean(operator && operator.is_platform_org);
  useEffect(() => {
    if (!operatorId) return;
    api.getMe().then((me) => {
      if (!me) return;
      setOperator((prev) => ({ ...(prev || {}), ...me }));
      try { authStorage().setItem("aivhub_operator", JSON.stringify(me)); } catch (_) {}
    }).catch(() => {});
  }, [operatorId]);

  const parseRoute = () => {
    try {
      const hash = routeHash().replace(/^#\/?/, "");
      if (!hash) return { plugin: null, subView: null };
      const parts = hash.split("/");
      let p = parts[0];
      let subView = parts.slice(1).join("/") || null;
      if (p === "emailoutreach") {
        // Plan A: redirect #/emailoutreach/* to #/leadgen/sequences or subview
        p = "leadgen";
        const emailSub = subView || "sequences";
        subView = emailSub === "subscription" ? "subscription" : emailSub;
        replaceHash(`#/leadgen/${subView}`);
      }
      const valid = ["voice", "scheduler", "leadgen", "calcom", "settings"];
      if (valid.includes(p)) {
        return { plugin: p, subView };
      }
      return { plugin: null, subView: null };
    } catch (_) {
      return { plugin: null, subView: null };
    }
  };

  // Only resume a plugin when the URL itself names one (e.g. a bookmarked/shared
  // #/voice/list link). A bare link with no hash always opens the clean hub,
  // even if this browser previously used a plugin.
  const [plugin, showPlugin] = useState(() => parseRoute().plugin);
  const pluginRef = useRef(plugin);
  pluginRef.current = plugin;
  const setPlugin = useCallback((next) => (next === pluginRef.current ? undefined : leaveFirst(() => showPlugin(next))), []);

  const [visitedPlugins, setVisitedPlugins] = useState(() => {
    const init = parseRoute().plugin;
    return init && init !== "settings" ? [init] : [];
  });

  const [returnPlugin, setReturnPlugin] = useState(() => {
    try {
      return sessionStorage.getItem("aivhub_return_plugin") || null;
    } catch (_) {
      return null;
    }
  });

  const [liveCalls, setLiveCalls] = useState([]);
  const [dismissedCallIds, setDismissedCallIds] = useState([]);
  const prevLiveCallIdsRef = useRef(new Set());

  // Voice opens on its list the first time only; coming back to it later leaves it where the user was.
  const visitedRef = useRef(visitedPlugins);
  visitedRef.current = visitedPlugins;

  // Someone who is only a regional manager lands on Team activity in Leads, not on Home (plan 17, D1).
  const managerOnly = isRegionalManagerOnly(operator);
  useEffect(() => {
    if (managerOnly && !plugin) {
      replaceHash("#/leadgen/team");
      setPlugin("leadgen");
    }
  }, [managerOnly, plugin]);

  // Track visited plugins so DOM and state are preserved across switches
  useEffect(() => {
    if (plugin && plugin !== "settings" && !visitedPlugins.includes(plugin)) {
      setVisitedPlugins((prev) => [...prev, plugin]);
    }
  }, [plugin, visitedPlugins]);
  // Settings is a page of its own (plan 13): its Back row returns to the app, or Home, you opened it from.
  const [settingsFrom, setSettingsFrom] = useState(null);
  useEffect(() => { if (plugin !== "settings") setSettingsFrom(plugin); }, [plugin]);

  // Each app is its own download. Once the person is signed in and the page is quiet, fetch the others in the background
  // so switching apps does not stop on "Opening…". A failed fetch is ignored here; opening the app retries it.
  useEffect(() => {
    if (!operator) return undefined;
    const warm = () => {
      [() => import("./plugins/leadgen/LeadGenerationPlugin"), () => import("./plugins/voice/calling/CallingWorkspace"), () => import("./plugins/scheduler/SocialWorkspace")]
        .forEach((load, i) => setTimeout(() => load().catch(() => {}), i * 1500));
    };
    const idle = window.requestIdleCallback ? window.requestIdleCallback(warm, { timeout: 4000 }) : setTimeout(warm, 2000);
    return () => { if (window.cancelIdleCallback && window.requestIdleCallback) window.cancelIdleCallback(idle); else clearTimeout(idle); };
  }, [!!operator]); // eslint-disable-line react-hooks/exhaustive-deps

  const playIncomingChime = () => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(587.33, now); // D5
      osc.frequency.setValueAtTime(880, now + 0.15); // A5
      gain.gain.setValueAtTime(0.15, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.6);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.6);
    } catch (_) {}
  };

  const triggerCallNotification = (call) => {
    if (call && (call.state === "human" || call.mission === "Human call")) return; // a call the person places themselves is not announced to them
    try {
      playIncomingChime();
      if ("Notification" in window) {
        const callerName = call.prospect || call.caller || call.phone || "Inbound caller";
        if (Notification.permission === "granted") {
          new Notification("📞 Inbound Call in Progress", {
            body: `${callerName} is on call with AI Operator. Click to jump to call.`,
            icon: "/favicon.png",
          });
        } else if (Notification.permission !== "denied") {
          Notification.requestPermission().then((p) => {
            if (p === "granted") {
              new Notification("📞 Inbound Call in Progress", {
                body: `${callerName} is on call with AI Operator. Click to jump to call.`,
                icon: "/favicon.png",
              });
            }
          });
        }
      }
    } catch (_) {}
  };

  // The assistant asked for a person: chime and a desktop notification, and the banner comes back
  // even if the call's earlier banner was dismissed.
  const needsPersonAlertedRef = useRef(new Set());
  const alertNeedsPerson = (call) => {
    const id = call.id || call.call_sid;
    setDismissedCallIds((prev) => prev.filter((x) => x !== id));
    try {
      playIncomingChime();
      const body = `${call.prospect || "A caller"}${call.flag ? `: ${call.flag}` : ""}. Open the call to take over.`;
      if ("Notification" in window) {
        const show = () => new Notification("A call needs you now", { body, icon: "/favicon.png", requireInteraction: true });
        if (Notification.permission === "granted") show();
        else if (Notification.permission !== "denied") Notification.requestPermission().then((p) => { if (p === "granted") show(); });
      }
    } catch (_) {}
  };

  const refreshLiveCalls = async () => {
    try {
      const lc = await api.getLiveCalls();
      if (Array.isArray(lc)) {
        setLiveCalls((prev) => {
          // Reconcile with optimistic calls
          const backendIds = new Set(lc.map((c) => c.id || c.call_sid).filter(Boolean));
          const backendCarrierSids = new Set(lc.map((c) => c.carrier_sid || c.carrierSid || c.carrier_call_id).filter(Boolean));

          const remainingOptimistic = (prev || []).filter((p) => {
            if (!p._isOptimistic) return false;
            const pid = p.id || p.call_sid;
            const pCarrierSid = p.carrier_sid || p.carrierSid || p.carrier_call_id;
            if (pid && backendIds.has(pid)) return false;
            if (pCarrierSid && backendCarrierSids.has(pCarrierSid)) return false;
            if (Date.now() - (p._createdAt || 0) > 30000) return false;
            return true;
          });

          return [...remainingOptimistic, ...lc];
        });

        const active = lc.filter((c) => !c.ended && c.state !== "ended" && c.state !== "failed" && c.state !== "canceled");
        active.forEach((c) => {
          const cid = c.id || c.call_sid;
          if (cid && !prevLiveCallIdsRef.current.has(cid)) {
            prevLiveCallIdsRef.current.add(cid);
            triggerCallNotification(c);
          }
          if (cid && c.needsPerson && !needsPersonAlertedRef.current.has(cid)) {
            needsPersonAlertedRef.current.add(cid);
            alertNeedsPerson(c);
          }
        });
      }
    } catch (_) {}
  };

  // Global real-time WebSocket listener + poll fallback across ALL plugins
  useEffect(() => {
    let ws = null;
    try {
      ws = new WebSocketClient(
        null,
        (msg) => {
          if (msg && msg.type) {
            refreshLiveCalls();
            if (msg.type === "call_created" || msg.type === "call_started") {
              const data = msg.data || {};
              const callId = data.id || data.callId || data.carrierSid || "";
              if (callId && !prevLiveCallIdsRef.current.has(callId)) {
                prevLiveCallIdsRef.current.add(callId);
                triggerCallNotification(data);
              }
            }
            if (["call_ended", "booking_confirmed", "call_updated"].includes(msg.type)) {
              window.dispatchEvent(new CustomEvent("aivhub_refresh_logs"));
            }
          }
        },
        () => console.log("[LiveCalls] WebSocket linked to CallHub"),
        () => console.log("[LiveCalls] WebSocket disconnected")
      );
    } catch (_) {}

    refreshLiveCalls();

    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        refreshLiveCalls();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("focus", onVisibilityChange);

    // Fallback sync every 3s
    // Only while the page is visible, and only every 30 s while the live connection is healthy.
    let tick = 0;
    const interval = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      tick += 1;
      if (ws && ws.readyState === 1 && tick % 10 !== 0) return;
      refreshLiveCalls();
    }, 3000);

    return () => {
      if (ws) ws.close();
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("focus", onVisibilityChange);
    };
  }, []);

  const handleJumpToVoice = (call) => {
    // 1. Dispatch save draft event so active forms in any plugin flush
    try {
      window.dispatchEvent(new CustomEvent("aivhub_save_draft", { detail: { plugin } }));
    } catch (_) {}

    // 2. Remember current plugin for seamless one-click return with preserved state
    if (plugin && plugin !== "voice") {
      setReturnPlugin(plugin);
      try { sessionStorage.setItem("aivhub_return_plugin", plugin); } catch (_) {}
    }

    // 3. Set target voice view to live
    try {
      localStorage.setItem("aivhub_voice_view", "live");
      navigateHash("#/voice/live");
    } catch (_) {}

    // 4. Switch to voice plugin
    setPlugin("voice");

    // 5. Fire view override event in case VoiceOperatorApp is already mounted
    setTimeout(() => {
      try {
        window.dispatchEvent(new CustomEvent("aivhub_set_voice_view", { detail: "live" }));
      } catch (_) {}
    }, 50);
  };

  const handleReturnToPlugin = (targetPlugin) => {
    const dest = targetPlugin || returnPlugin;
    if (dest) {
      setPlugin(dest);
      setReturnPlugin(null);
      try { sessionStorage.removeItem("aivhub_return_plugin"); } catch (_) {}
    }
  };

  // Global helper to switch plugins from any modal
  useEffect(() => {
    window.__aivhub_switch_plugin = (p) => {
      if (p === "voice" && !visitedRef.current.includes("voice")) {
        try {
          localStorage.setItem("aivhub_voice_view", "list");
          navigateHash("#/voice/list");
        } catch (_) {}
        setTimeout(() => {
          try {
            window.dispatchEvent(new CustomEvent("aivhub_set_voice_view", { detail: "list" }));
          } catch (_) {}
        }, 0);
      }
      setPlugin(p);
    };
    return () => { delete window.__aivhub_switch_plugin; };
  }, []);

  // Keep plugin state, localStorage, and URL in sync
  useEffect(() => {
    try {
      if (plugin) {
        localStorage.setItem("aivhub_active_plugin", plugin);
        const route = parseRoute();
        if (route.plugin !== plugin || (plugin === "voice" && !route.subView)) {
          const sub = (
            plugin === "voice" ? (localStorage.getItem("aivhub_voice_view") || "list") :
            plugin === "leadgen" ? localStorage.getItem("aivhub_leadgen_view") :
            plugin === "emailoutreach" ? localStorage.getItem("aivhub_email_view") :
            plugin === "calcom" ? localStorage.getItem("aivhub_calcom_view") : null
          );
          const target = sub ? `#/${plugin}/${sub}` : (plugin === "voice" ? "#/voice/list" : `#/${plugin}`);
          navigateHash(target);
        }
      } else {
        localStorage.removeItem("aivhub_active_plugin");
        if (routeHash() && routeHash() !== "#/" && routeHash() !== "#" && routeHash() !== `#${WORKFLOWS_PATH}`) {
          replaceHash("");
        }
      }
    } catch (_) {}
  }, [plugin]);

  // Handle browser back and forward buttons
  useEffect(() => {
    const onHashChange = () => {
      if (routeHash() === `#${WORKFLOWS_PATH}`) return; // the Workflows page sits over whatever is open; it does not switch app
      const route = parseRoute();
      if (route.plugin !== plugin) {
        setPlugin(route.plugin);
      }
    };
    return onRouteChange(onHashChange);
  }, [plugin]);
  const [profile, setProfile] = useState(() => {
    try {
      const saved = localStorage.getItem("aivhub_company_profile");
      const parsed = saved ? JSON.parse(saved) : INITIAL_COMPANY_PROFILE;
      if (parsed && (parsed.callerId === "+44 20 7946 0912" || (parsed.callerId || "").includes("79460912"))) {
        parsed.callerId = "";
      }
      return parsed;
    } catch (_) {
      return INITIAL_COMPANY_PROFILE;
    }
  });
  const [knowledgeSources, setKnowledgeSources] = useState(() => {
    try {
      const saved = localStorage.getItem("aivhub_sources");
      return saved ? JSON.parse(saved) : INITIAL_KNOWLEDGE_SOURCES;
    } catch (_) {
      return INITIAL_KNOWLEDGE_SOURCES;
    }
  });
  const [services, setServices] = useState(() => {
    try {
      const saved = localStorage.getItem("aivhub_services");
      return saved ? JSON.parse(saved) : INITIAL_SERVICES;
    } catch (_) {
      return INITIAL_SERVICES;
    }
  });
  const [faq, setFaq] = useState(() => {
    try {
      const saved = localStorage.getItem("aivhub_faq");
      return saved ? JSON.parse(saved) : INITIAL_FAQ;
    } catch (_) {
      return INITIAL_FAQ;
    }
  });
  const [commonAi, setCommonAi] = useState(() => {
    try {
      const saved = localStorage.getItem("aivhub_common_ai");
      if (!saved) return INITIAL_COMMON_AI_CONFIG;
      const parsed = JSON.parse(saved);
      return {
        ...INITIAL_COMMON_AI_CONFIG,
        ...parsed,
        providers: (Array.isArray(parsed.providers) && parsed.providers.length > 0)
          ? parsed.providers
          : INITIAL_COMMON_AI_CONFIG.providers,
        leadgenLayers: { ...INITIAL_COMMON_AI_CONFIG.leadgenLayers, ...(parsed.leadgenLayers || {}) },
        emailLayers: { ...INITIAL_COMMON_AI_CONFIG.emailLayers, ...(parsed.emailLayers || {}) },
        voiceLayers: { ...INITIAL_COMMON_AI_CONFIG.voiceLayers, ...(parsed.voiceLayers || {}) },
        customConnections: Array.isArray(parsed.customConnections) ? parsed.customConnections : [],
        subscription: { ...INITIAL_COMMON_AI_CONFIG.subscription, ...(parsed.subscription || {}) },
        channelDirectives: { ...INITIAL_COMMON_AI_CONFIG.channelDirectives, ...(parsed.channelDirectives || {}) },
        futurePlugins: Array.isArray(parsed.futurePlugins) ? parsed.futurePlugins : INITIAL_COMMON_AI_CONFIG.futurePlugins,
      };
    } catch (_) {
      return INITIAL_COMMON_AI_CONFIG;
    }
  });
  const [showCommonAiModal, setShowCommonAiModal] = useState(false);
  const [showCalcomAdminModal, setShowCalcomAdminModal] = useState(false);
  const [calcomInitialTab, setCalcomInitialTab] = useState("accounts");
  // Lets screens such as Calling -> Schedule open the Calendar & meetings window on a given tab.
  useEffect(() => {
    const open = (ev) => { setCalcomInitialTab((ev && ev.detail) || "accounts"); setShowCalcomAdminModal(true); };
    window.addEventListener("aivhub:open-calendar-settings", open);
    return () => window.removeEventListener("aivhub:open-calendar-settings", open);
  }, []);
  // Lets any screen open a Settings section by its old Users-window tab, e.g. Find Leads' "See rules" opens Company rules.
  useEffect(() => {
    const open = (ev) => navigateHash(settingsHashForTeam((ev && ev.detail) || "users"));
    window.addEventListener("aivhub:open-team-settings", open);
    return () => window.removeEventListener("aivhub:open-team-settings", open);
  }, []);
  // "Connections" (how Leads, Voice and Social work together) opens from the menu and from any screen that links to it.
  useEffect(() => {
    const open = (ev) => navigateHash(settingsHashForConnections((ev && ev.detail) || ""));
    window.addEventListener("aivhub:open-connections", open);
    return () => window.removeEventListener("aivhub:open-connections", open);
  }, []);
  const [commonAiTab, setCommonAiTab] = useState("leadgen");
  const [commonAiScope, setCommonAiScope] = useState(null);

  // Sync commonAi changes to localStorage
  useEffect(() => {
    try {
      localStorage.setItem("aivhub_common_ai", JSON.stringify(commonAi));
    } catch (_) {}
  }, [commonAi]);

  // Load live company profile and knowledge from backend on mount
  useEffect(() => {
    async function loadBackendProfile() {
      try {
        const p = await api.getProfile();
        if (p && p.name) {
          setProfile((prev) => {
            const merged = { ...prev, ...p };
            if (merged.callerId === "+44 20 7946 0912" || (merged.callerId || "").includes("79460912")) {
              merged.callerId = p.callerId || p.caller_id || "";
            }
            try { localStorage.setItem("aivhub_company_profile", JSON.stringify(merged)); } catch (_) {}
            return merged;
          });
        }
        if (platformOrg) try {
          const hub = await api.getTelephonyHub();
          if (hub && hub.phoneNumber) {
            setProfile((prev) => {
              if (!prev.callerId || prev.callerId.includes("79460912")) {
                const updated = { ...prev, callerId: hub.phoneNumber };
                try { localStorage.setItem("aivhub_company_profile", JSON.stringify(updated)); } catch (_) {}
                return updated;
              }
              return prev;
            });
          }
        } catch (_) {}
      } catch (_) {}
      try {
        const s = await api.getSources();
        // The organisation's real sources, even none: never the demo list.
        if (Array.isArray(s)) {
          setKnowledgeSources(s);
          try { localStorage.setItem("aivhub_sources", JSON.stringify(s)); } catch (_) {}
        }
      } catch (_) {}
      try {
        const sv = await api.getServices();
        if (sv && Array.isArray(sv) && sv.length) {
          setServices(sv);
          try { localStorage.setItem("aivhub_services", JSON.stringify(sv)); } catch (_) {}
        }
      } catch (_) {}
      try {
        const f = await api.getFaqs();
        if (f && Array.isArray(f) && f.length) {
          setFaq(f);
          try { localStorage.setItem("aivhub_faq", JSON.stringify(f)); } catch (_) {}
        }
      } catch (_) {}
      if (platformOrg) try {
        const [conns, hub] = await Promise.all([
          api.getConnections().catch(() => []),
          api.getTelephonyHub().catch(() => null),
        ]);
        if (Array.isArray(conns) || hub) {
          setCommonAi((prev) => syncCommonAiWithBackend(prev, conns || [], hub));
        }
      } catch (_) {}
    }
    loadBackendProfile();
  }, [platformOrg]);

  const handleLogout = () => {
    try {
      authStorage().removeItem("aivhub_operator");
      sessionStorage.removeItem("aivhub_return_plugin");
      localStorage.removeItem("aivhub_active_plugin");
      replaceHash("");
    } catch (_) {}
    setVisitedPlugins([]);
    setReturnPlugin(null);
    setOperator(null);
    showPlugin(null);
    onSignedOut();
  };

  const askLogout = () => leaveFirst(handleLogout);

  const handleBackToHub = () => {
    try {
      localStorage.removeItem("aivhub_active_plugin");
      localStorage.setItem("aivhub_voice_view", "list");
      navigateHash("");
    } catch (_) {}
    setPlugin(null);
  };

  const handlePickPlugin = (p) => {
    if (p === "voice" && !visitedPlugins.includes("voice")) {
      try {
        localStorage.setItem("aivhub_voice_view", "list");
        navigateHash("#/voice/list");
      } catch (_) {}
      setTimeout(() => {
        try {
          window.dispatchEvent(new CustomEvent("aivhub_set_voice_view", { detail: "list" }));
        } catch (_) {}
      }, 0);
    }
    setPlugin(p);
  };

  // The bell is the same in every app, so the list lives here (Voice adds to it).
  const [notifications, setNotifications] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("aivhub_calling_v1_notes") || "[]");
      return dedupeNotifications(Array.isArray(saved) ? saved : []);
    } catch (_) {
      return [];
    }
  });
  useEffect(() => {
    try { localStorage.setItem("aivhub_calling_v1_notes", JSON.stringify(dedupeNotifications(notifications))); } catch (_) {}
  }, [notifications]);
  // Things that happen on the server (posts going live, comments, videos, bookings) reach the bell here, in every app.
  // Each server note is added once; ones already seen stay gone after "Clear all".
  useEffect(() => {
    if (!operator) return undefined;
    const KEY = "aivhub_seen_server_notes";
    const pull = () => {
      api.getNotifications().then((list) => {
        if (!Array.isArray(list)) return;
        let seen = null;
        try { seen = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (_) {}
        const firstRun = !Array.isArray(seen);
        const known = new Set(firstRun ? [] : seen);
        const cutoff = Date.now() - 3 * 24 * 3600 * 1000;
        const fresh = list.filter((n) => n && n.id && !known.has(n.id) && (!firstRun || !n.at || Date.parse(n.at) > cutoff));
        list.forEach((n) => n && n.id && known.add(n.id));
        try { localStorage.setItem(KEY, JSON.stringify([...known].slice(-400))); } catch (_) {}
        if (!fresh.length) return;
        setNotifications((prev) => dedupeNotifications([...fresh.map((n) => ({ ...n, unread: true })), ...prev]).slice(0, 80));
      }).catch(() => {});
    };
    pull();
    const t = window.setInterval(pull, 60000);
    return () => window.clearInterval(t);
  }, [operator && operator.id]);
  const openNotification = (note, meta) => {
    if (note?.link?.app === "support") { openSupport({ ticket: note.link.ticket }); return; }
    const own = notificationLinkHash(note); // a notification that says where it goes (a company in Leads) goes there, not to a Voice page
    if (own) { navigateHash(own); return; }
    const page = (meta && meta.page) || callingPageFromTarget(resolveNotificationTarget(note).targetView);
    navigateHash(`#/voice/${page}`);
  };

  const handleUpdateOperator = (updater) => {
    setOperator((prev) => {
      const next = typeof updater === "function" ? updater(prev) : updater;
      try {
        if (next) {
          authStorage().setItem("aivhub_operator", JSON.stringify(next));
        } else {
          authStorage().removeItem("aivhub_operator");
        }
      } catch (_) {}
      return next;
    });
  };

  if (!operator) return null;

  const openSettings = () => navigateHash("#/settings");
  const openProfileSettings = () => navigateHash("#/settings/profile");
  const openTeamSettings = (tab) => navigateHash(settingsHashForTeam(typeof tab === "string" ? tab : "users"));
  const APP_NAMES = { leadgen: "Leads", voice: "Voice", scheduler: "Social", calcom: "Calendar" };
  const settingsBack = settingsFrom
    ? { name: APP_NAMES[settingsFrom] || "the app", onClick: () => setPlugin(settingsFrom) }
    : { name: "Home", onClick: handleBackToHub };

  const accountBar = (
    <AccountBar
      operator={operator}
      notifications={notifications}
      setNotifications={setNotifications}
      onNavigate={openNotification}
      menu={{
        onLogout: askLogout,
        commonAi,
        onOpenCommonAi: platformOrg ? (tab) => { if (tab) setCommonAiTab(tab); setCommonAiScope(null); setShowCommonAiModal(true); } : null,
        onOpenTeamUsers: openTeamSettings,
        onOpenProfileSettings: openProfileSettings,
        onOpenSettings: openSettings,
      }}
    />
  );
  
  return (
    <OrgSettingsProvider>
      <SessionGuard onTimeout={handleLogout} busy={liveCalls.length > 0} />
      <ListHandoffPrompt plugin={plugin} />
      <DuplicatesNotice />
      <AgentWidget />
      {workflowsCtx ? <WorkflowsPage context={workflowsCtx} canEdit={Boolean(operator?.is_admin || (operator?.permissions || {}).company === "full")} onClose={closeWorkflows} /> : null}
      {workflowsLocked ? (
        <div role="dialog" aria-modal="true" aria-label="Workflows need a plan" onClick={() => setWorkflowsLocked(false)}
          style={{ position: "fixed", inset: 0, zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16, background: "rgba(15,23,42,0.45)" }}>
          <div onClick={(e) => e.stopPropagation()} style={{ maxWidth: 400, width: "100%", boxSizing: "border-box", padding: 22, borderRadius: 14, background: "#fff", boxShadow: "0 12px 40px rgba(15,23,42,0.25)", fontFamily: "inherit" }}>
            <div style={{ fontSize: 16, fontWeight: 600, color: "#0F172A", marginBottom: 6 }}>Workflows need a plan</div>
            <div style={{ fontSize: 13.5, color: "#475569", lineHeight: 1.5, marginBottom: 16 }}>Choose a plan or buy a top-up in Leads, Voice or Social, then Workflows unlock.</div>
            <button type="button" className="ui-btn ui-btn--primary" onClick={() => setWorkflowsLocked(false)}>Got it</button>
          </div>
        </div>
      ) : null}
      {plugin === "settings" && (
        <SafeErrorBoundary label="Settings" onReset={handleBackToHub}>
          <SettingsPage operator={operator} setOperator={handleUpdateOperator} accountBar={accountBar} from={settingsBack} onHome={handleBackToHub} />
        </SafeErrorBoundary>
      )}
      {!plugin && (
        <SafeErrorBoundary label="Plugin Hub" onReset={handleBackToHub}>
          <AppHome
            operator={operator}
            onPick={handlePickPlugin}
            onLogout={askLogout}
            commonAi={commonAi}
            onOpenCommonAi={platformOrg ? (tab) => { if (tab) setCommonAiTab(tab); setCommonAiScope(null); setShowCommonAiModal(true); } : null}
            onOpenProfileSettings={openProfileSettings}
            onOpenSettings={openSettings}
          />
        </SafeErrorBoundary>
      )}

      {visitedPlugins.map((p) => (
        <div
          key={p}
          className="plugin-frame"
          style={{
            display: plugin === p ? "block" : "none",
            height: "100vh",
            width: "100%",
            overflow: "hidden",
          }}
        >
          <Suspense fallback={<AppLoading />}>
          {p === "leadgen" && (
            <SafeErrorBoundary label="Leads" onReset={handleBackToHub}>
              <LeadGenerationPlugin
                accountBar={accountBar}
                notifications={notifications}
                setNotifications={setNotifications}
                operator={operator}
                onBackToHub={handleBackToHub}
                onLogout={askLogout}
                profile={profile}
                commonAi={commonAi}
              />
            </SafeErrorBoundary>
          )}

          {p === "scheduler" && (
            <SafeErrorBoundary label="Social" onReset={handleBackToHub}>
              <SocialWorkspaceGate
                accountBar={accountBar}
                notifications={notifications}
                setNotifications={setNotifications}
                operator={operator}
                onBackToHub={handleBackToHub}
                onLogout={askLogout}
                profile={profile}
                setProfile={setProfile}
                knowledgeSources={knowledgeSources}
                setKnowledgeSources={setKnowledgeSources}
                commonAi={commonAi}
              />
            </SafeErrorBoundary>
          )}

          {p === "voice" && (
            <SafeErrorBoundary label="Voice" onReset={handleBackToHub}>
              <CallingRoot
                accountBar={accountBar}
                notifications={notifications}
                setNotifications={setNotifications}
                operator={operator}
                onBackToHub={handleBackToHub}
                onLogout={askLogout}
                profile={profile}
                setProfile={setProfile}
                knowledgeSources={knowledgeSources}
                setKnowledgeSources={setKnowledgeSources}
                services={services}
                setServices={setServices}
                faq={faq}
                setFaq={setFaq}
                commonAi={commonAi}
                setCommonAi={setCommonAi}
                onOpenCommonAi={platformOrg ? () => { setCommonAiTab("voice"); setCommonAiScope("voice"); setShowCommonAiModal(true); } : null}
                returnPlugin={returnPlugin}
                onReturnToPlugin={handleReturnToPlugin}
                liveCalls={liveCalls}
                setLiveCalls={setLiveCalls}
                refreshLiveCalls={refreshLiveCalls}
              />
            </SafeErrorBoundary>
          )}

          {p === "calcom" && (
            <SafeErrorBoundary label="Cal.com Scheduler" onReset={handleBackToHub}>
              <CalcomSchedulerPlugin
                accountBar={accountBar}
                notifications={notifications}
                setNotifications={setNotifications}
                operator={operator}
                onBackToHub={handleBackToHub}
                onLogout={askLogout}
                profile={profile}
                commonAi={commonAi}
                onOpenCommonAi={() => { setCalcomInitialTab("settings"); setShowCalcomAdminModal(true); }}
              />
            </SafeErrorBoundary>
          )}
          </Suspense>
        </div>
      ))}
      {operator ? <JobDock /> : null}
      {operator ? <CommandPalette operator={operator} /> : null}
      {operator ? <HumanCallHost /> : null}

      {/* Universal Floating Incoming Call Banner across ALL Plugins */}
      <UniversalCallNotificationBanner
        activeCalls={liveCalls.filter(
          (c) => !c.ended && c.state !== "ended" && c.state !== "failed" && c.state !== "canceled" && c.state !== "human" && c.mission !== "Human call" && !dismissedCallIds.includes(c.id || c.call_sid)
        )}
        currentPlugin={plugin}
        onJumpToVoice={handleJumpToVoice}
        onDismissCall={(cid) => setDismissedCallIds((prev) => [...prev, cid])}
      />


      <CommonAiConfigModal
        isOpen={platformOrg && showCommonAiModal}
        onClose={() => { setShowCommonAiModal(false); setCommonAiScope(null); }}
        commonAi={commonAi}
        setCommonAi={setCommonAi}
        initialTab={commonAiTab}
        scopePlugin={commonAiScope}
        operator={operator}
        onOpenCalcomAdmin={(tab) => { setCalcomInitialTab(tab || "accounts"); setShowCalcomAdminModal(true); }}
        onNavigateToPlugin={(pId) => {
          setShowCommonAiModal(false);
          setCommonAiScope(null);
          if (pId === "voice") {
            try {
              localStorage.setItem("aivhub_voice_view", "list");
              navigateHash("#/voice/list");
            } catch (_) {}
            setTimeout(() => {
              try {
                window.dispatchEvent(new CustomEvent("aivhub_set_voice_view", { detail: "list" }));
              } catch (_) {}
            }, 0);
          }
          setPlugin(pId);
        }}
      />

      <CalcomAdminModal
        isOpen={showCalcomAdminModal}
        onClose={() => setShowCalcomAdminModal(false)}
        operator={operator}
        initialTab={calcomInitialTab}
      />

      <InstallPrompt />
      <SupportWidgetBridge operator={operator} />
    </OrgSettingsProvider>
  );
}
