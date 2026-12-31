import { createPortal } from "react-dom";
import { useHeadSlot, useRoomyHead, useWideHead } from "../../hub/headSlot";
import { cloneElement, useCallback, useState, useEffect, useRef, useMemo } from "react";
import { NOTICE_EVENT, notice } from "../../utils/notice";
import { leaveFirst } from "../../utils/leaveGuard";
import { WRITE_EMAIL_EVENT } from "../../utils/writeEmail";
import { OPEN_JOURNEY_EVENT } from "../../utils/openJourney";
import { api } from "../../api/apiClient";
import { DRAFT_EVENT, takePendingDraft } from "../../utils/draftHandoff";
import {
  Search,
  Building2,
  ExternalLink,
  ChevronLeft,
  Filter,
  CheckCircle2,
  TrendingUp,
  LayoutGrid,
  Megaphone,
  Send,
  RefreshCw,
  Plus,
  ArrowRight,
  SlidersHorizontal,
  Check,
  LogOut,
  Activity,
  Globe,
  Tag,
  MessageSquare,
  List,
  Lock,
  Mail,
  Database,
  Cpu,
  Bot,
  Shield,
  FileSpreadsheet,
  Upload,
  Workflow,
  FileUp, CalendarClock, CreditCard, MapPin, UsersRound, BarChart3, UserCheck } from "lucide-react";
import { PluginHeader, PluginSidebar } from "../../hub/PluginShell";
import { AppChrome } from "../../app/ui";
import { MobileNavBackdrop, MobileNavButton, useMobileNav } from "../../components/MobileNav";
import { NAV_TEXT, C, FONT_DISPLAY, FONT_BODY, HUB_PAPER } from "../../tokens";
import { APPS } from "../../hub/apps";
import { navigateHash, onRouteChange, replaceHash, routeHash } from "../../utils/route";
import { SubscriptionPage } from "../../team/SubscriptionPage";
import { usePluginAccess } from "../../components/PluginAccessGate";
import { MailboxesView, useOutreachData } from "./OutreachViews";
import { Compose, MailView } from "./MailView";
import { AccountPanel, AccountsView, AddAccountForm, useLeadAccounts } from "./AccountsViews";
import { FindLeadsView } from "./FindLeadsView";
import { OwnAiModels } from "../../components/AiModels";
import { AssistantButton, AssistantPanel, assistantHasChat, usePanelOpen } from "./AssistantPanel";
import { WORKFLOWS_HEADER, workflowsOpenNow } from "../../workflows/openWorkflows";
import { ActionMenu } from "./ActionMenu";
import { ACTIONS_SLOT, ListsView, useLeadLists } from "./Lists";
import { NewCampaign } from "./CampaignSimple";
import { JourneysView } from "./JourneysView";
import { WEBSITE_VIEWS, WebsiteLeadsView } from "./WebsiteLeads";
import { DealsView } from "./DealsView";
import { TerritoryView } from "./territory/TerritoryView";
import { RetentionReview } from "./RetentionReview";
import { MemberList } from "./MemberList";
import { DataAccess } from "./DataAccess";
import { TeamActivity } from "./team/TeamActivity";
import { isRegionalManagerOnly, isRegionalManagerRole } from "./team/teamLogic";
import { AdministrationView } from "./admin/AdministrationView";
import { AccessNotice, useAccessNotice } from "./AccessNotice";
import { accessFlags, EXPORT_OFF_LINE, savedAccessText } from "./accessLogic";
import { useBrand } from "../../brand/BrandContext";
import { ImportMatchView } from "./ImportMatch";
import { MonthlyChangesView } from "./MonthlyChanges";
import { ConnectorsView } from "./ConnectorsView";
import { canUseRecords, isAdminOperator } from "./importMatchLogic";
import { lastList, pendingList, returnToList } from "./openList";
import { addTarget } from "./accounts/addTarget";
import { CompanyPage } from "./CompanyPage";
import { CompanyProfilePage } from "./CompanyProfilePage";
import MeetingHoursView from "./MeetingHoursView";
import { SavedPeople, SavedTabs, peopleOf } from "./SavedPeople";
import { takeOpenLead } from "../../connections/ConnectedHome";
import { openWorkflows } from "../../workflows/openWorkflows";
import { EmbedPlanNotice, onlyEmbedViews, useEmbedViews } from "../../embed/EmbedContext";
import { Banner, Toast } from "../../app/ui";
import { toneOf, toastMs } from "../../app/notify";

const LEADS_ACCENT = APPS.find((a) => a.id === "leadgen")?.accent; // the app's own colour, on its icon only (hub/apps.js)



const SAVED_VIEWS = ["saved_people", "saved_companies", "lists"];
// Every screen this plugin can show. Any other address under #/leadgen/ gets a "Page not found" instead of a blank page.
const KNOWN_VIEWS = ["find_leads", "lists", "territory", "saved_people", "saved_companies", "account", "company", "outreach", "mail", "mailboxes", "website_leads", "inbound_forms", "visitors", "deals", "import_match", "changes", "retention", "member_list", "data_access", "administration", "business", "meeting_hours", "subscription", "assistant", "connectors", "my_models", "team"];

export default function LeadGenerationPlugin({
  operator,
  onBackToHub,
  onLogout,
  accountBar,
  profile,
}) {
  const normalizeLeadgenView = (raw) => {
    if (!raw) return "find_leads";
    if (raw === "campaigns" || raw === "email" || raw.startsWith("email/") || raw === "sequences" || raw === "find_email") return "outreach";
    if (raw === "warmup") return "mailboxes";
    if (raw === "contacts") return "saved_people";
    if (raw === "dossiers" || raw === "accounts") return "saved_companies";
    if (raw === "suppression" || raw === "replies") return "mail";
    if (raw === "forms" || raw === "inbound") return "inbound_forms";
    if (raw === "copilot" || raw === "scout" || raw === "import_export" || raw === "today") return "find_leads";
    return raw;
  };

  const { hasPlan, loading: planLoading } = usePluginAccess("leadgen");
  const { memberSuppression } = useBrand();
  const access = accessFlags(operator, null);
  const showDataAccess = isAdminOperator(operator); // the screen and its menu item are for admins only
  // Team activity (plan 17, D3) is for admins and regional managers. Someone who is only a regional manager sees that page and nothing else:
  // no Find Leads, Lists or My territory actions (D1).
  const managerOnly = isRegionalManagerOnly(operator);
  const showTeam = isAdminOperator(operator) || (operator?.roles || []).some(isRegionalManagerRole);
  const isLocked = !planLoading && !hasPlan;

  const headSlot = useHeadSlot();
  const wideHead = useWideHead();
  const roomyHead = useRoomyHead(); // the tabs need more room in the bar than Find Leads' tools
  const [view, setViewNow] = useState(() => {
    if (managerOnly) return "team";
    try {
      const hash = routeHash().replace(/^#\/?/, "");
      const parts = hash.split("/");
      if (parts[0] === "leadgen" && parts[1] === "company" && parts[2]) return "company";
      if (parts[0] === "leadgen" && parts[1] === "lead" && parts[2]) return "saved_companies"; // a link to one saved company: the page opens over this
      if (parts[0] === "leadgen" && parts[1]) return normalizeLeadgenView(parts[1] === "company" ? "find_leads" : parts[1]);
      if (parts[0] === "emailoutreach") return "outreach";
      const saved = localStorage.getItem("aivhub_leadgen_view") || "find_leads";
      return normalizeLeadgenView(saved === "company" ? "find_leads" : saved);
    } catch (_) {
      return "find_leads";
    }
  });
  const setView = useCallback((next) => leaveFirst(() => setViewNow(next)), []);
  const [companyId, setCompanyId] = useState(() => { try { const p = routeHash().replace(/^#\/?/, "").split("/"); return p[0] === "leadgen" && p[1] === "company" ? p[2] || "" : ""; } catch (_) { return ""; } }); // the company page being shown
  const cameFrom = useRef("find_leads"); // where the company page's back button goes
  const [assistantSeed, setAssistantSeed] = useState(null); // a message the assistant sends when opened from a page ("Ask AI" on a company)
  const [accountPageId, setAccountPageId] = useState(""); // the saved company whose full profile page is shown
  const openAccountPage = async (id) => {
    cameFrom.current = view === "account" || view === "company" ? cameFrom.current : view;
    setOpenAccount(null);
    let register = "";
    try { register = (await api.accountRegisterPage(id)).business_record_id || ""; } catch (_) { /* the company's own page still opens */ }
    if (register) { setCompanyId(register); setView("company"); return; } // the same page the Find Leads window gives, with what you gave us added
    setAccountPageId(id);
    setView("account");
  };
  // Back from a company or its full profile: to where the person was, and if that was a list, to inside that list.
  const goBack = (fallback) => { const v = cameFrom.current && cameFrom.current !== "account" ? cameFrom.current : fallback; if (v === "lists") returnToList(); setView(v); };
  const openCompany = (id) => { cameFrom.current = view === "company" ? cameFrom.current : view; setCompanyId(id); setView("company"); };
  const askAbout = (message) => { setAssistantSeed({ id: Date.now(), text: message }); setAssistantOpen(true); };
  const nav = useMobileNav(view);
  const trail = useRef([]);
  const prevPage = useRef(view);
  const goingBack = useRef(false);
  const [trailLen, setTrailLen] = useState(0);
  useEffect(() => {
    if (prevPage.current === view) return;
    if (!goingBack.current) trail.current = [...trail.current, prevPage.current].slice(-20);
    goingBack.current = false;
    prevPage.current = view;
    setTrailLen(trail.current.length);
  }, [view]);
  const goPrev = () => {
    const v = trail.current[trail.current.length - 1];
    trail.current = trail.current.slice(0, -1);
    setTrailLen(trail.current.length);
    if (!v) return;
    goingBack.current = true;
    if (v === "lists") returnToList();
    setView(v);
  };
  const embedViews = useEmbedViews(); // set when this app is shown inside a partner's page: only those pages
  // Find Leads keeps its search once opened (its results and a drawn map area are still there when the user comes back from another tab),
  // but it draws nothing while another page is open (see `shown` in find/FindLeadsSearch).
  const [findOpened, setFindOpened] = useState(view === "find_leads");
  useEffect(() => { if (view === "find_leads") setFindOpened(true); }, [view]);

  // Any navigation that might carry an old/legacy tab id (a child view's onGo/onOpen callback,
  // or a saved deep link) must go through this, not the raw setter -- see normalizeLeadgenView.
  const goImport = () => { setFindOpened(true); setView("find_leads"); setImportAsk(Date.now()); if (window.innerWidth <= 820) setAssistantOpen(false); };
  const goTo = (raw) => setView(normalizeLeadgenView(raw));
  // "Open this list" from the assistant: the Lists page opens on that list, even when Lists is already the page on screen.
  const [listsKey, setListsKey] = useState(0);
  const openList = (id) => { pendingList.id = id ? String(id) : ""; setListsKey((k) => k + 1); setView("lists"); };

  // Leaving the full-screen assistant for another tab docks it in the right corner, so the chat carries on beside the page.
  const lastView = useRef(view);
  useEffect(() => {
    if (lastView.current === "assistant" && view !== "assistant" && assistantHasChat() && window.innerWidth > 820) setAssistantOpen(true);
    lastView.current = view;
  }, [view]);

  useEffect(() => {
    try {
      if (view !== "company" && view !== "account" && KNOWN_VIEWS.includes(view)) localStorage.setItem("aivhub_leadgen_view", view);
      const target = view === "company" && companyId ? `#/leadgen/company/${companyId}` : `#/leadgen/${view}`;
      if (routeHash() !== target) {
        replaceHash(target);
      }
    } catch (_) {}
  }, [view, companyId]);

  useEffect(() => {
    const onHash = () => {
      try {
        const hash = routeHash().replace(/^#\/?/, "");
        const parts = hash.split("/");
        if (parts[0] === "leadgen" && parts[1] === "company" && parts[2]) {
          if (parts[2] !== companyId) setCompanyId(parts[2]);
          if (view !== "company") setView("company");
        } else if (parts[0] === "leadgen" && parts[1] === "lead" && parts[2]) {
          openAccountPage(decodeURIComponent(parts[2])); // a bell notification for a saved company
        } else if (parts[0] === "leadgen" && parts[1]) {
          const norm = normalizeLeadgenView(parts[1]);
          if (norm === "lists" && (view === "company" || view === "account")) returnToList(); // back out of a company: into the list it was opened from
          if (norm !== view) setView(norm);
        } else if (parts[0] === "emailoutreach") {
          setView("outreach");
        }
      } catch (_) {}
    };
    return onRouteChange(onHash);
  }, [view, companyId, setView]);
  const [openAccount, setOpenAccount] = useState(null); // the saved account shown in the side panel
  useEffect(() => { if (view === "account" && !accountPageId) setView("saved_companies"); }, [view, accountPageId, setView]); // a reload has no company to show
  useEffect(() => { // opened from a link (#/leadgen/lead/<id>), for instance from the bell: show that company
    try { const p = routeHash().replace(/^#\/?/, "").split("/"); if (p[0] === "leadgen" && p[1] === "lead" && p[2]) openAccountPage(decodeURIComponent(p[2])); } catch (_) {}
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (managerOnly && view !== "team") setView("team"); }, [managerOnly, view, setView]); // a regional manager stays on Team activity (D1)
  const [toastMessage, setToastMessage] = useState(null);
  const [reviewWaiting, setReviewWaiting] = useState(0); // records waiting for a person to confirm; shown beside Import & match
  useEffect(() => {
    if (isLocked || embedViews || !canUseRecords(operator)) return;
    api.getReviewQueue({ status: "open", limit: 1 }).then((r) => setReviewWaiting(r.total || 0)).catch(() => {});
  }, [isLocked, embedViews, operator]);
  const [showAddModal, setShowAddModal] = useState(false);
  const [addToList, setAddToList] = useState(null); // the list that was open when "Add a row" was pressed: the new company goes into it
  const openAddForm = (list) => { setAddToList(list && list.id ? { id: list.id, name: list.name } : null); setShowAddModal(true); };
  const [assistantOpen, setAssistantOpen] = usePanelOpen("leads"); // the AI assistant panel beside the page; stays open over a refresh
  const [journeyId, setJourneyId] = useState(""); // a journey to open on the Journeys page (from the chat)
  const [journeyList, setJourneyList] = useState(""); // a list to start a new journey with (from Lists)
  const [journeyFrom, setJourneyFrom] = useState(""); // where that list was chosen, said on the campaign page
  const startJourney = (listId, from = "from the list you opened") => { setWizard(null); setJourneyId(""); setJourneyList(listId || ""); setJourneyFrom(from); setView("outreach"); };
  const openJourney = (id) => { setWizard(null); setJourneyList(""); setJourneyId(id); setView("outreach"); };
  const [importAsk, setImportAsk] = useState(0); // bumped to open the spreadsheet import inside Find Leads
  const [screenFilters, setScreenFilters] = useState({}); // the filters on the Find Leads screen right now: the assistant's follow-ups refine these
  const [incoming, setIncoming] = useState(null); // a search the assistant sends to Find Leads: { id, filters, meta: { asked, total } }
  useEffect(() => { // the browser extension asks Find Leads to look for the company on the page the person is reading
    const onFind = (e) => {
      const company = String((e.detail && e.detail.company) || "").trim();
      if (company) { setIncoming({ id: Date.now(), filters: { name_contains: company } }); setFindOpened(true); setView("find_leads"); }
    };
    window.addEventListener("outreach-find", onFind);
    if (window.__outreachFind) { onFind({ detail: { company: window.__outreachFind } }); window.__outreachFind = ""; } // asked before this app loaded
    return () => window.removeEventListener("outreach-find", onFind);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // a draft the assistant (or "Get started") opened while the person was elsewhere: it waited for Leads to start
    const take = () => {
      const d = takePendingDraft();
      if (d) { setIncoming({ id: Date.now(), filters: d.filters || {}, meta: d.meta }); setFindOpened(true); setView("find_leads"); }
    };
    take();
    window.addEventListener(DRAFT_EVENT, take); // and one sent while Leads is already open
    return () => window.removeEventListener(DRAFT_EVENT, take);
  }, [setView]);

  const toastTimer = useRef(0);
  const showToast = useCallback((msg, opt) => {
    clearTimeout(toastTimer.current);
    if (!msg) { setToastMessage(null); return; }
    const tone = toneOf(msg, opt);
    setToastMessage({ text: msg, tone });
    toastTimer.current = setTimeout(() => setToastMessage(null), toastMs(msg, tone));
  }, []);
  useEffect(() => {
    const onNotice = (e) => showToast(e.detail);
    window.addEventListener(NOTICE_EVENT, onNotice);
    return () => { window.removeEventListener(NOTICE_EVENT, onNotice); clearTimeout(toastTimer.current); };
  }, [showToast]);
  const listsStore = useLeadLists(showToast);
  const store = useLeadAccounts(showToast, listsStore.reload);
  const savedNotice = useAccessNotice((store.accessNotice || listsStore.accessNotice) ? savedAccessText(access.districts) : "");
  const savedPeopleCount = useMemo(() => peopleOf(store.accounts).length, [store.accounts]);
  const outreach = useOutreachData();
  // Home links straight to a company: open its panel once the companies have loaded.
  const [wantedLead, setWantedLead] = useState(() => takeOpenLead());
  useEffect(() => {
    const onOpen = (ev) => setWantedLead((ev && ev.detail) || "");
    window.addEventListener("aivhub:open-lead", onOpen);
    return () => window.removeEventListener("aivhub:open-lead", onOpen);
  }, []);
  useEffect(() => {
    if (!wantedLead || store.loading) return;
    const hit = store.accounts.find((a) => a.id === wantedLead);
    if (hit) setOpenAccount(hit);
    setWantedLead("");
  }, [wantedLead, store.loading, store.accounts]);
  const [wizard, setWizard] = useState(null); // { listId } while the new-campaign steps are open
  // Which campaign view Mail opens on, when something asked for one: a link to the replies or the do-not-email list,
  // or a mailbox's "View sent".
  const [inboxStart, setInboxStart] = useState(() => {
    try {
      const part = routeHash().replace(/^#\/?/, "").split("/")[1];
      return part === "replies" ? { sub: "replies" } : part === "suppression" ? { sub: "suppression" } : null;
    } catch (_) {
      return null;
    }
  });

  // A new message to one address, asked for from anywhere (the email shortcut on a list row): Mail opens with it filled in.
  // It opens as a popup over the current page; closing keeps the text in Drafts, Discard throws it away.
  const [quickMail, setQuickMail] = useState(null); // { to, boxes } while the popup is open
  useEffect(() => {
    const onWrite = (e) => {
      const to = String(e.detail || "");
      if (!to) return;
      if (embedViews && !embedViews.includes("mail")) { window.location.href = `mailto:${to}`; return; }
      api.mailMailboxes()
        .then((r) => {
          const boxes = r.mailboxes || [];
          if (!boxes.length) { window.location.href = `mailto:${to}`; return; }
          setQuickMail({ to, boxes });
        })
        .catch(() => { window.location.href = `mailto:${to}`; });
    };
    window.addEventListener(WRITE_EMAIL_EVENT, onWrite);
    return () => window.removeEventListener(WRITE_EMAIL_EVENT, onWrite);
  }, [embedViews]);

  // "Open this journey" from a company's bottom bar, in the side panel or the Find Leads drawer: close the panel and show it on Journeys.
  useEffect(() => {
    const onOpen = (e) => {
      const id = String(e.detail || "");
      setOpenAccount(null);
      if (id) openJourney(id); else startJourney();
    };
    window.addEventListener(OPEN_JOURNEY_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_JOURNEY_EVENT, onOpen);
  });

  // Pages of the app: the everyday work in the menu, grouped by what you are doing (find leads, engage them, win deals, automate), and the
  // setup under Settings. The AI Assistant is the header's button
  // (the same chat); only a partner's embed, which has no header of ours, lists it as a page.
  const allNavItems = onlyEmbedViews([
    ...(embedViews ? [{ id: "assistant", label: "AI Assistant", short: "Ask", icon: Bot, group: "Leads", embedIds: ["assistant"] }] : []),
    { id: "find_leads", label: "Find Leads", short: "Find", icon: Search, group: "Leads" },
    { id: "lists", label: "Lists", short: "Lists", icon: List, count: store.accounts.length || null, group: "Leads", embedIds: ["lists", "saved_people", "saved_companies"] }, // Companies and People are tabs on the same page
    { id: "website_leads", label: "Forms & visitors", short: "Forms", icon: UserCheck, group: "Leads", title: "People who filled in your forms or visited your website", embedIds: WEBSITE_VIEWS },
    { id: "territory", label: "My territory", short: "Territory", icon: MapPin, group: "Leads", title: "Who you may contact in your postcode districts, and how" },
    { id: "outreach", label: "Email campaigns", icon: Megaphone, group: "Engage" },
    { id: "mail", label: "Email Center", icon: Mail, group: "Engage", embedIds: ["mail", "mailboxes"] }, // its Email accounts page is under Settings
    { id: "meeting_hours", label: "Meetings", icon: CalendarClock, group: "Engage", title: "Your meetings, everything else planned, and the hours people can book" },
    { id: "deals", label: "Deals", icon: BarChart3, group: "Win deals", title: "Your deal pipeline, its report, and sending it to your CRM" },
    ...(embedViews ? [] : showTeam ? [{ id: "team", label: "Team activity", short: "Team", icon: UsersRound, group: "Win deals", title: "What each advisor logged, for their regional manager" }]
      : [{ id: "team", label: "My activity", short: "Activity", icon: BarChart3, group: "Win deals", title: "What you logged: businesses contacted, visits, calls, letters and follow-ups" }]),
    { id: "workflows", label: "Workflows", icon: Workflow, group: "Automate", title: "When something happens, do something automatically" },
    { id: "business", label: "Company profile", icon: Building2, group: "Settings", title: "What the AI may say about you, and who your ideal customer is" },
    { id: "mailboxes", label: "Email accounts", icon: Mail, group: "Settings", title: "Connect the email accounts you send from, warm them up and check their health" },
    { id: "connectors", label: "Data sources", short: "Sources", icon: Database, group: "Settings", title: "Where your leads' data comes from, and what's switched on" },
    ...(embedViews ? [] : [{ id: "my_models", label: "My AI models", short: "Models", icon: Cpu, group: "Settings", title: "AI models you add with your own key. Only you can see and use them" }]),
    ...(showDataAccess ? [{ id: "administration", label: "Administration", icon: Shield, group: "Settings", title: "Users, roles and what each person can see and do" }] : []),
    { id: "subscription", label: "Plan & credits", icon: CreditCard, group: "Settings", title: "Your Leads plan and credits" },
  ], embedViews);
  const sidebarPages = new Set(allNavItems.flatMap((item) => [item.id, ...(item.embedIds || [])])); // a page opened from the menu has no Back
  const navItems = managerOnly ? allNavItems.filter((item) => item.id === "team") : allNavItems;
  const [leadsGroup, engageGroup, winGroup, automateGroup, setupGroup] = [["Leads"], ["Engage"], ["Win deals"], ["Automate"], ["Settings"]].map(([label]) => ({
    label,
    items: navItems.filter((item) => item.group === label).map((item) => ({
      id: item.id,
      label: item.label,
      short: item.short,
      icon: item.icon,
      external: item.external,
      count: item.count,
      active: view === item.id || (item.id === "administration" && view === "data_access") || (item.id === "lists" && SAVED_VIEWS.includes(view)) || (item.id === "website_leads" && WEBSITE_VIEWS.includes(view)),
      locked: isLocked && item.id !== "subscription",
      title: isLocked && item.id !== "subscription" ? "Choose a plan or top up to unlock this" : `Open ${item.label}`,
      onClick: () => {
        if (isLocked && item.id !== "subscription") {
          showToast("Choose a plan or buy a top-up to unlock Leads.");
          return;
        }
        if (item.id === "workflows") {  // one page for the whole company, not a Leads screen
          openWorkflows({ from: "leads", event: "campaign.reply" });
          return;
        }
        if (item.id === "lists") {
          setView(SAVED_VIEWS.includes(view) ? view : "lists");
          return;
        }
        if (item.id === "mail") {
          setInboxStart(null);
          // Opens on Mail, or on Email accounts when that is the only half this screen may show (Email accounts is under Settings)
          setView(embedViews && !embedViews.includes("mail") ? "mailboxes" : "mail");
          return;
        }
        setView(item.id);
      },
    })),
  }));

  const viewTitles = {
    assistant: { title: "AI Assistant", desc: "Ask in plain words. It reads your companies, email campaigns and mailboxes, and does nothing that costs credits until you confirm." },
    find_leads: { title: "Find Leads", desc: "Every company on the register, best profiles first. Filter them, or ask the AI Assistant." },
    saved_people: { title: "Lists · All people", desc: "Every person at the companies you saved: who they are, how to reach them, and where each company stands." },
    saved_companies: { title: "Lists · All companies", desc: "Every company you saved or imported, whichever list it is in. Check and improve them, then start an email campaign." },
    lists: { title: "Lists", desc: "Everything you save or import lands in a list. Get contact details, fix what is wrong, then start an email campaign." },
    territory: { title: "My territory", desc: "Every business in your postcode districts, and whether you may visit, write, call or email it. The rules are checked on the server." },
    team: showTeam ? { title: "Team activity", desc: "What each advisor logged: visits, calls, letters, email permissions and follow-ups." }
      : { title: "My activity", desc: "What you logged in your territory: businesses contacted, visits, calls, letters, email permissions and follow-ups." },
    outreach: { title: "Email campaigns", desc: "Emails, calls and tasks in order. It stops for anyone who replies, books or opts out." },
    mail: { title: "Email Center", desc: "Read and answer your email, and see what your campaigns sent." },
    deals: { title: "Deals", desc: "Every deal by stage, and what you have won." },
    website_leads: { title: "Forms & visitors", desc: "" },
    inbound_forms: { title: "Forms & visitors", desc: "" },
    visitors: { title: "Forms & visitors", desc: "" },
    import_match: { title: "Import & match", desc: "Upload your customer records, match them to the Companies House register, and confirm the ones we are not sure about." },
    changes: { title: "Monthly changes", desc: "What changed each month at the companies you follow: status, name, address, directors and insolvency notices." },
    connectors: { title: "Data sources", desc: "Where company details come from, and what is switched on for you." },
    my_models: { title: "My AI models", desc: "AI models you add with your own key. Only you can see and use them." },
    retention: { title: "Review old contacts", desc: "Companies nobody has contacted for 12 months. Keep what you need and delete the rest." },
    mailboxes: { title: "Email accounts", desc: "The accounts your campaigns send from." },
    data_access: { title: "Data access", desc: "Choose what each person in your organisation can see and do. Admins always see everything." },
    administration: { title: "Administration", desc: "Who can sign in, and what each person can see and do." },
    member_list: { title: "Member list", desc: "Companies on this list never appear as prospects." },
    business: { title: "Company profile", desc: "Set this up once. AI uses it in every email, and it ranks the companies you find." },
    meeting_hours: { title: "Meetings", desc: "Your meetings beside everything else planned, what clashes, and the hours people can book." },
    subscription: { title: "Plan & credits", desc: "What you have left, and what each thing costs." },
  };

  return (
    <div className={nav.open ? "app-shell is-nav-open" : "app-shell"} style={{ display: "flex", height: "100vh", background: HUB_PAPER, fontFamily: FONT_BODY, overflow: "hidden" }}>
      <MobileNavBackdrop nav={nav} />
      
      <AppChrome />
      <PluginSidebar appId="leadgen" name="Leads" icon={Search} accent={LEADS_ACCENT} groups={embedViews ? [leadsGroup, engageGroup, winGroup, automateGroup, setupGroup] : [leadsGroup, engageGroup, winGroup, automateGroup]} settings={embedViews ? null : setupGroup.items} wallet="leadgen" operator={operator}
        onOpenPlan={() => setView("subscription")} onHome={onBackToHub} onLogout={onLogout} refreshKey={view} nav={nav} tabs={["find_leads", "lists", "outreach", "mail"]} />

      {/* ----------------- RIGHT WORKSPACE AREA ----------------- */}
      <div className="app-main" style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0, height: "100vh" }}>
        
        <PluginHeader assistant={false} nav={nav} onBack={trailLen > 0 && !sidebarPages.has(view) && view !== "company" && view !== "account" ? goPrev : null} slot={(view === "find_leads" || SAVED_VIEWS.includes(view) || view === "administration" || view === "team" || view === "territory" || view === "meeting_hours" || WEBSITE_VIEWS.includes(view)) && !isLocked} title={viewTitles[view]?.title || "Leads"} sub={view === "find_leads" ? "" : viewTitles[view]?.desc || ""}
          accountBar={accountBar ? cloneElement(accountBar, { wallet: !isLocked || view === "subscription" ? "leadgen" : null, app: "Leads", onOpenPlan: () => setView("subscription") }) : null}>
          {!isLocked && !embedViews && !managerOnly && view !== "assistant" ? <AssistantButton open={assistantOpen} onClick={() => setAssistantOpen((v) => !v)} /> : null}
        </PluginHeader>

        {/* Main Content Area */}
        <div className={view === "find_leads" ? "app-page fl-fit" : "app-page"} style={view === "assistant" ? { flex: 1, minHeight: 0, overflow: "hidden", padding: 0, display: "flex" } : (view === "outreach" && !wizard && !embedViews) || (view === "territory" && !managerOnly) ? { flex: 1, minHeight: 0, overflow: "hidden", padding: "16px 24px 8px", display: "flex", flexDirection: "column" } : { flex: 1, overflowY: "auto", padding: "20px 24px 24px" }}>
          {isLocked && embedViews ? <EmbedPlanNotice app="Leads" /> : isLocked && view !== "subscription" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <Banner tone="info" icon={Lock} title="Subscription required">Choose a plan or buy a top-up below to unlock Leads.</Banner>
              <SubscriptionPage wallet="leadgen" back="/leadgen/subscription" />
            </div>
          ) : (
            <>
          {(findOpened || view === "find_leads") && (
            <div className="fl-host" style={view === "find_leads" ? undefined : { display: "none" }}><FindLeadsView shown={view === "find_leads"} access={access} isAdmin={isAdminOperator(operator)} store={store} listsStore={listsStore} onGo={goTo} incoming={incoming} onFilters={setScreenFilters} importAsk={importAsk} onAskAssistant={() => setAssistantOpen(true)} onOpenCompany={openCompany} onCampaign={startJourney} /></div>
          )}


          {view === "assistant" && !embedViews && (
            <AssistantPanel screenFilters={screenFilters} webOff={access.limited} page open onClose={() => goTo("find_leads")} onGo={goTo} store={store} onImport={goImport}
              lists={listsStore.lists.map((l) => ({ id: l.id, name: l.name, count: (l.ids || []).length }))}
              onOpenList={openList} onCampaign={startJourney} onOpenJourney={openJourney} onOpenCompany={openCompany} seed={assistantSeed}
              onShowResults={(filters, meta) => { setIncoming({ id: Date.now(), filters, meta }); setFindOpened(true); setView("find_leads"); }} />
          )}

          {SAVED_VIEWS.includes(view) && (() => {
            // Bringing companies in: a file, or one typed by hand. Where a file can't be imported (All people, a partner's embed) only the second is left.
            const addOne = { label: "Add one company", icon: Plus, title: "Type in one company yourself", onClick: () => openAddForm(addTarget(listsStore.lists, lastList.id, view)) };
            const tabs = (
              <>
                <SavedTabs view={view} onChange={setView} counts={{ lists: listsStore.lists.length, saved_companies: store.accounts.length, saved_people: savedPeopleCount }} />
                <span style={{ flex: 1 }} />
                {view !== "saved_people" && !embedViews ? (
                  <ActionMenu label="Import" icon={Upload} title="Bring companies in from a file, or type one in" items={[{ label: "Import a file", icon: Upload, title: "Import a spreadsheet of companies into your lists", onClick: goImport }, addOne]} />
                ) : <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title={addOne.title} onClick={addOne.onClick}><Plus size={14} /> {addOne.label}</button>}
                <div id={ACTIONS_SLOT} style={{ display: "contents" }} />
              </>
            );
            // On a wide screen the tabs and their buttons sit in the top bar, so the page starts right under it.
            if (headSlot && wideHead && roomyHead && !isLocked) return createPortal(<div style={{ display: "flex", alignItems: "center", gap: 8, width: "100%", marginLeft: 14, minWidth: 0 }}>{tabs}</div>, headSlot);
            return <div style={{ marginBottom: 14, display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>{tabs}</div>;
          })()}

          {view === "saved_people" && <SavedPeople store={store} onOpen={setOpenAccount} onGo={goTo} />}

          {(view === "saved_companies" || view === "lists") ? <AccessNotice message={savedNotice.first ? savedAccessText(access.districts) : ""} /> : null}
          {(view === "saved_companies" || view === "lists") && access.exportOff ? <p role="status" style={{ margin: "0 0 10px", fontSize: 13, color: "#4B5260" }}>{EXPORT_OFF_LINE}</p> : null}

          {view === "saved_companies" && <AccountsView canExport={isAdminOperator(operator) || !access.exportOff} store={store} listsStore={listsStore} onOpen={setOpenAccount} onAdd={openAddForm} onGo={goTo} onCampaign={startJourney} onOpenJourney={openJourney} />}

          {view === "lists" && <ListsView key={listsKey} canExport={isAdminOperator(operator) || !access.exportOff} store={store} listsStore={listsStore} onGo={goTo} onOpen={setOpenAccount} onAdd={openAddForm} onCampaign={startJourney} onOpenJourney={openJourney} />}

          {view === "account" && accountPageId && (store.accounts.find((a) => a.id === accountPageId)
            ? <AccountPanel key={accountPageId} page account={store.accounts.find((a) => a.id === accountPageId)} store={store} listsStore={listsStore}
                onClose={() => goBack("saved_companies")} onOpenRegister={openCompany} />
            : <div style={{ padding: 24 }}>{store.loading ? "Loading…" : "That company is no longer in your account."}</div>)}
          {view === "company" && companyId && (
            <CompanyPage key={companyId} id={companyId} store={store} onBack={() => goBack("find_leads")} onGo={goTo} onAskAi={askAbout} onOpenJourney={openJourney} />
          )}

          {view === "outreach" && (wizard
            ? <NewCampaign store={store} listsStore={listsStore} outreach={outreach} initialListId={wizard.listId}
                onOpenBusiness={() => { setWizard(null); setView("business"); }} onOpenMailboxes={() => { setWizard(null); setView("mailboxes"); }} onOpenLists={() => { setWizard(null); setView("lists"); }}
                onCancel={() => setWizard(null)} onDone={() => { setWizard(null); outreach.reloadCampaigns(); }} />
            : <JourneysView outreach={outreach} listsStore={listsStore} onGo={goTo} onAskAssistant={() => setAssistantOpen(true)} onGuided={() => setWizard({ listId: "" })}
                initialId={journeyId} initialListId={journeyList} listFrom={journeyFrom} onConsumed={() => setJourneyList("")} />)}

          {quickMail ? (
            <Compose boxes={quickMail.boxes} start={{ mailbox_id: quickMail.boxes[0].id, to: quickMail.to }}
              onClose={(drafted) => { setQuickMail(null); if (drafted) notice("Kept in Drafts."); }}
              onSent={() => { setQuickMail(null); notice("Sent."); }} />
          ) : null}
          {view === "mail" && <MailView operator={operator} outreach={outreach} start={inboxStart} onOpenMailboxes={() => setView("mailboxes")} key={inboxStart ? `${inboxStart.sub}${inboxStart.mailboxId || ""}` : "mail"} />}

          {view === "mailboxes" && <MailboxesView outreach={outreach} onViewSent={(id) => { setInboxStart({ sub: "sent", mailboxId: id }); setView("mail"); }} />}
          {view === "territory" && !managerOnly && <TerritoryView isAdmin={isAdminOperator(operator)} onGiveArea={showDataAccess ? () => setView("administration") : null} toast={showToast} userKey={String(operator?.id || operator?.email || "")} />}
          {view === "team" && <TeamActivity toast={showToast} own={!showTeam} onGiveArea={showDataAccess ? () => setView("administration") : null} onShowInTerritory={(tile) => {
            try { sessionStorage.setItem("territory.own.tile", tile); sessionStorage.setItem("territory.own.q", ""); } catch (_) { /* private mode */ }
            setView("territory");
          }} />}
          {view === "deals" && <DealsView accounts={store.accounts} accountsLoading={store.loading} onFind={() => setView("find_leads")} onOpenLead={async (id) => { setWantedLead(id); setView("saved_companies"); }} />}
          {WEBSITE_VIEWS.includes(view) && <WebsiteLeadsView view={view} onView={setView} toast={showToast} onOpenLead={async (id) => { await Promise.all([store.reload(), listsStore.reload()]); setWantedLead(id); setView("saved_companies"); }} />}
          {view === "import_match" && !embedViews && canUseRecords(operator) && <ImportMatchView operator={operator} toast={showToast} onReviewCount={setReviewWaiting} />}
          {view === "changes" && !embedViews && canUseRecords(operator) && <MonthlyChangesView toast={showToast} />}
          {view === "connectors" && !embedViews && <ConnectorsView />}
          {view === "my_models" && !embedViews && <div style={{ maxWidth: 820 }}><OwnAiModels personal /></div>}
          {view === "retention" && !embedViews && <RetentionReview toast={showToast} onGo={goTo} />}
          {view === "business" && <CompanyProfilePage />}
          {view === "meeting_hours" && !embedViews && <MeetingHoursView operator={operator} store={store} />}
          {view === "member_list" && memberSuppression && operator?.is_admin && <MemberList toast={showToast} />}
          {view === "data_access" && showDataAccess && <DataAccess />}
          {view === "administration" && showDataAccess && <AdministrationView operator={operator} />}

          {(!KNOWN_VIEWS.includes(view) || ((view === "data_access" || view === "administration") && !showDataAccess)) && (
            <div role="alert" style={{ padding: "48px 16px", display: "grid", gap: 10, justifyItems: "start", maxWidth: 520 }}>
              <h2 style={{ margin: 0, fontSize: 20 }}>Page not found</h2>
              <p style={{ margin: 0, color: "#4B5260" }}>There is no page at this address. It may have moved, or the link may be mistyped.</p>
              <button type="button" className="ui-btn ui-btn--primary" onClick={() => setView("find_leads")}>Back to Find Leads</button>
            </div>
          )}
          {view === "subscription" && operator?.is_admin && <SubscriptionPage wallet="leadgen" back="/leadgen/subscription" />}
            </>
          )}
        </div>

      </div>

      {!isLocked && !embedViews && !managerOnly && view !== "assistant" ? (
        <AssistantPanel screenFilters={screenFilters} webOff={access.limited} workspace={() => ({ screen: workflowsOpenNow() ? WORKFLOWS_HEADER[0] : (viewTitles[view]?.title || "") })} open={assistantOpen} onClose={() => setAssistantOpen(false)} onGo={goTo} store={store} onImport={goImport} onExpand={() => { setAssistantOpen(false); setView("assistant"); }}
          lists={listsStore.lists.map((l) => ({ id: l.id, name: l.name, count: (l.ids || []).length }))}
          onOpenList={openList} onCampaign={startJourney} onOpenJourney={openJourney} onOpenCompany={openCompany} seed={assistantSeed}
          onShowResults={(filters, meta) => { setIncoming({ id: Date.now(), filters, meta }); setFindOpened(true); setView("find_leads"); if (window.innerWidth <= 820) setAssistantOpen(false); }}
          // A search asked in the side panel always opens Find Leads beside it with that search, from any screen: the answer's "the first
          // few are on screen now" is then true, and the panel and the list show the same search (tester, 13 Dec: it stayed on Data sources).
          onSearch={(filters, meta) => {
            if (meta?.reset) { if (lastView.current === "find_leads") setIncoming({ id: Date.now(), filters, meta }); return; } // a new, empty chat clears the list only where you are
            setIncoming({ id: Date.now(), filters, meta });
            setFindOpened(true);
            if (lastView.current !== "find_leads") setView("find_leads");
          }} />
      ) : null}

      {openAccount && <AccountPanel key={openAccount.id} account={openAccount} store={store} listsStore={listsStore} onClose={() => setOpenAccount(null)} onOpenPage={openAccountPage} />}

      {showAddModal && <AddAccountForm store={store} list={addToList} lists={listsStore.lists} onClose={() => setShowAddModal(false)} />}

      {/* Toast */}
      <Toast message={toastMessage?.text} tone={toastMessage?.tone} onClose={() => setToastMessage(null)} />

    </div>
  );
}
