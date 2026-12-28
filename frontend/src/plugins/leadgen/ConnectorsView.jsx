import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, RefreshCw, Search, X, XCircle } from "lucide-react";
import { api } from "../../api/apiClient";
import { openSupport } from "../../hub/openSupport";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { ConnectorPricing } from "./ConnectorPricing";
import { OWN_KEY_TARGET, OwnKeyForm } from "./OwnKeyForm";
import { DATA_PROVIDER_FORMS, DataProviderForm, OwnAiForm } from "./ConnectForms";
import { Pill } from "../../app/ui";
import { Loader, Spinner } from "../../app/Loader";
import { GoogleG } from "./SourceMark";
import {
  AirtableLogo, ApolloLogo, AwsS3Logo, BigQueryLogo, CharityCommissionLogo, CompaniesHouseLogo, CqcLogo, CsvLogo, CustomLlmLogo, DeepSeekLogo, DirectorMatchLogo, DossierAiLogo, DynamicsLogo,
  BLabLogo, DunBradstreetLogo, ExperianLogo, FsaLogo, GenderPayGapLogo, HubspotLogo, IcoLogo, InboundIntentLogo, MarketLocationLogo, NhsLogo, OpenAiLogo, OrdnanceSurveyLogo, OscrLogo, PipedriveLogo, PostgresLogo,
  SalesforceLogo, SnowflakeLogo, TavilyLogo, TpsLogo, WebCrawlerLogo, ZohoLogo, letterLogo,
} from "./ConnectorLogos";
import { byGroup, countLine, filterConnectors, kindLabels, savedShareText, shortDate, summary, TONE_COLOURS, toneOf, withCounts } from "./connectorsLogic";

// The Leads Connectors screen (plan 10, Phase 3). Everything on it comes from GET /leadgen/connectors: each connector's status, counts
// and whether it can be tested. Nothing is kept in the browser, and the Test button shows the server's real result, failures included.

const text = { fontFamily: FONT_BODY };
const head = { fontFamily: FONT_DISPLAY };

const LOGOS = {
  companies_house: CompaniesHouseLogo, fsa: FsaLogo, cqc: CqcLogo, tps: TpsLogo, postcode: OrdnanceSurveyLogo, charity: CharityCommissionLogo,
  gpg: GenderPayGapLogo, ico: IcoLogo, oscr: OscrLogo, nhs: NhsLogo, register: letterLogo("R"), experian: ExperianLogo, dun_bradstreet: DunBradstreetLogo, b_lab: BLabLogo, market_location: MarketLocationLogo, licensed: letterLogo("BD"),
  scrape: WebCrawlerLogo, research: DossierAiLogo, email: letterLogo("@"), phone: letterLogo("#"), web: WebCrawlerLogo, custom_ai: CustomLlmLogo,
  people: DirectorMatchLogo, google: ({ size }) => <span style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", width: size, height: size }}><GoogleG size={Math.round(size * 0.7)} title="Google" /></span>, csv: CsvLogo, form: InboundIntentLogo, salesforce: SalesforceLogo, hubspot: HubspotLogo,
  dynamics365: DynamicsLogo, zoho_crm: ZohoLogo, pipedrive: PipedriveLogo, bigquery: BigQueryLogo, postgres: PostgresLogo, snowflake: SnowflakeLogo,
  s3_lake: AwsS3Logo, airtable: AirtableLogo, apollo: ApolloLogo, tavily: TavilyLogo, openai: OpenAiLogo, deepseek: DeepSeekLogo,
};
// The e-mail finders we run for the client. A coloured tile with the service's initial, until its official mark is added.
const mark = (letters, bg, fg = C.onAccent) => function MarkLogo({ size = 24 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" role="img" aria-label={letters} xmlns="http://www.w3.org/2000/svg">
      <rect width="32" height="32" rx="7" fill={bg} />
      <text x="16" y="21.5" textAnchor="middle" fontSize="15" fontWeight="700" fill={fg} fontFamily="Arial, sans-serif">{letters}</text>
    </svg>
  );
};
const FINDER_LOGOS = {
  hunter: mark("H", C.red), findymail: mark("F", C.teal), icypeas: mark("I", C.cobalt), leadmagic: mark("L", C.pillSoonInk), bettercontact: mark("B", C.ink),
  telnyx: mark("T", C.green), provero: mark("P", C.cobaltDeep), // the number check and TPS screening services, named to clients (owner request 2026-12-07)
};
LOGOS.telnyx = FINDER_LOGOS.telnyx;
LOGOS.provero = FINDER_LOGOS.provero;
const BLANK_LOGO = letterLogo("·");
export const Logo = ({ name, size = 32 }) => {
  const L = LOGOS[name] || BLANK_LOGO;
  return <L size={size} />;
};

// A count the server is still working out (recordsPending): a small spinner where the number goes, until useSlowCounts puts the number in.
export function PendingRecords({ size = 11, word = true }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 4, whiteSpace: "nowrap" }}>
      <Spinner size={size} label="Counting records" />{word ? "records" : null}
    </span>
  );
}

const COUNT_TRIES = 8; // each request waits up to 25 s on the server, so this is a few minutes before the number is left off

// The list shows at once; counts too slow for it come marked recordsPending and are fetched here, then put in place (withCounts).
export function useSlowCounts(data, setData) {
  const waiting = Boolean(data?.connectors?.some((c) => c.recordsPending));
  useEffect(() => {
    if (!waiting) return undefined;
    let alive = true;
    (async () => {
      for (let i = 0; i < COUNT_TRIES; i += 1) {
        let res;
        try {
          res = await api.getConnectorCounts();
        } catch (_) {
          break; // couldn't be read: the number is left off, as for a count the server doesn't have
        }
        if (!alive) return;
        if (!res?.pending) {
          setData((d) => withCounts(d, res?.counts));
          return;
        }
      }
      if (alive) setData((d) => withCounts(d, {}));
    })();
    return () => {
      alive = false;
    };
  }, [waiting, setData]);
}

export function StatusPill({ c }) {
  return <Pill tone={toneOf(c.status)}>{c.statusLabel}</Pill>; // good, warn, bad, muted or soon: the shared Pill's tones
}

function Card({ c, onOpen, saved }) {
  const t = TONE_COLOURS[toneOf(c.status)];
  const counts = countLine(c, saved);
  return (
    <button type="button" onClick={() => onOpen(c.id)} className="connector-card"
      style={{ ...text, textAlign: "left", background: C.surface, border: `1px solid ${c.status === "connected" ? t.border : C.border}`, borderRadius: 8,
        padding: "16px", display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12, cursor: "pointer", minHeight: 108, boxSizing: "border-box",
        boxShadow: "0 1px 2px rgba(0,0,0,0.03)" }}>
      <span style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, minWidth: 0, width: "100%" }}>
        <span style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
          <span style={{ flexShrink: 0, display: "flex" }}><Logo name={c.logo} size={40} /></span>
          <span style={{ ...head, fontSize: 13, fontWeight: 600, color: C.ink, overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", lineHeight: 1.3 }} title={c.name}>{c.name}</span>
        </span>
        <ArrowRight size={14} aria-hidden="true" style={{ color: C.slateLight, flexShrink: 0 }} />
      </span>
      {Array.isArray(c.via) && c.via.length ? (
        <span style={{ display: "flex", alignItems: "center", gap: 4 }} aria-label={`Running through ${c.via.map((v) => v.name).join(", ")}`}>
          {c.via.map((v) => { const L = FINDER_LOGOS[v.id] || BLANK_LOGO; return <span key={v.id} title={v.name} style={{ display: "inline-flex" }}><L size={20} /></span>; })}
        </span>
      ) : null}
      <span style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: "4px 8px", minWidth: 0 }}>
        <StatusPill c={c} />
        {c.updatedText && c.status !== "connected" ? <span style={{ fontSize: 11, color: C.slate, whiteSpace: "nowrap" }}>{c.updatedText}</span> : null}
        {c.recordsPending ? <span style={{ fontSize: 11, color: C.slate }}><PendingRecords /></span> : null}
        {counts ? <span style={{ fontSize: 11, color: C.slate, maxWidth: "100%" }}>{counts}</span> : null}
      </span>
    </button>
  );
}

function Fact({ label, value }) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <span style={{ fontSize: 11.5, color: C.slate, fontWeight: 600 }}>{label}</span>
      <span style={{ fontSize: 14, color: C.ink, fontWeight: 600 }}>{value}</span>
    </div>
  );
}

export function TestResult({ result }) {
  if (!result) return null;
  const tone = result.ok ? TONE_COLOURS.good : result.refused ? TONE_COLOURS.muted : TONE_COLOURS.bad;
  const Icon = result.ok ? CheckCircle2 : result.refused ? AlertTriangle : XCircle;
  return (
    <div role="status" style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13, lineHeight: 1.45, padding: "10px 12px", borderRadius: 8, background: tone.bg, color: tone.ink }}>
      <Icon size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 1 }} />
      <span>{result.detail}</span>
    </div>
  );
}

// An account admin can save the organisation's own key for a provider (OwnKeyForm), or its own account details for a licensed data
// supplier (DataProviderForm). Both are tested or sealed by the server and never shown again.
function OwnDetails({ c, onChanged }) {
  const [own, setOwn] = useState(null);
  const loadOwn = useCallback(() => api.getOwnKeys().then((r) => setOwn(r || {})).catch(() => setOwn({})), []);
  useEffect(() => {
    if (DATA_PROVIDER_FORMS[c.id] || c.id === "own_ai") loadOwn();
  }, [c.id, loadOwn]);
  if (c.id === "own_ai" && own) return <OwnAiForm key={c.id} status={own.ai} onChanged={() => { loadOwn(); onChanged?.(); }} />;
  if (OWN_KEY_TARGET[c.id] && c.keySource && c.keySource !== "checking") {
    return <OwnKeyForm connector={c} source={c.keySource} onChanged={onChanged} />;
  }
  if (DATA_PROVIDER_FORMS[c.id] && own) {
    return <DataProviderForm key={c.id} id={c.id} status={own.data?.[c.id]} onChanged={() => { loadOwn(); onChanged?.(); }} />;
  }
  return null;
}

export function ConnectorDetail({ c, kinds, canTest, onClose, onChanged, initialResult = null, saved = null }) {
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState(initialResult);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const runTest = async () => {
    setTesting(true);
    setResult(null);
    try {
      setResult(await api.testConnector(c.id));
    } catch (err) {
      setResult({ ok: false, detail: err?.message || "The check couldn't be run. Try again later." });
    } finally {
      setTesting(false);
    }
  };
  const gives = kindLabels(c, kinds);
  const num = (n) => (typeof n === "number" ? n.toLocaleString("en-GB") : null);
  const showPricing = c.pricing && (c.status === "coming_soon" || c.group === "keys");
  return (
    <div role="dialog" aria-modal="true" aria-label={c.name} onClick={onClose}
      style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,.45)", zIndex: 60, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div onClick={(e) => e.stopPropagation()}
        style={{ ...text, background: C.surface, borderRadius: 14, width: "min(640px, 100%)", maxHeight: "90vh", overflowY: "auto", padding: 22, display: "flex", flexDirection: "column", gap: 16 }}>
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12, minWidth: 0 }}>
            <Logo name={c.logo} size={40} />
            <div style={{ minWidth: 0 }}>
              <h2 style={{ ...head, margin: 0, fontSize: 18, color: C.ink }}>{c.name}</h2>
              <div style={{ marginTop: 4 }}><StatusPill c={c} /></div>
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 36 }}><X size={16} /></button>
        </div>
        <p style={{ margin: 0, fontSize: 13.5, color: C.textInk, lineHeight: 1.5 }}>{c.desc}</p>
        {Array.isArray(c.via) && c.via.length ? (
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: C.slate, marginBottom: 6 }}>Services we run it through</div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {c.via.map((v) => { const L = FINDER_LOGOS[v.id] || BLANK_LOGO; return (
                <span key={v.id} style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "4px 10px 4px 4px", borderRadius: 999, border: `1px solid ${C.border}`, fontSize: 12.5, fontWeight: 600, color: C.textInk }}><L size={22} />{v.name}</span>
              ); })}
            </div>
          </div>
        ) : null}
        {c.statusText ? <div style={{ fontSize: 13, color: C.textInk, background: C.neutralBg, border: `1px solid ${C.border}`, borderRadius: 8, padding: "10px 12px", lineHeight: 1.5 }}>{c.statusText}</div> : null}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: 12 }}>
          <Fact label="Records" value={c.recordsPending ? <PendingRecords size={14} word={false} /> : num(c.records)} />
          <Fact label="Your saved companies" value={c.leads ? (saved?.total ? `${num(c.leads)} of ${num(saved.total)}` : num(c.leads)) : null} />
          <Fact label="Look-ups, last 30 days" value={typeof c.uses30d === "number" ? num(c.uses30d) : null} />
          <Fact label="Last updated" value={shortDate(c.lastSyncedAt)} />
        </div>
        {c.leads && savedShareText(c, saved) ? <p style={{ margin: 0, fontSize: 12.5, color: C.slate, lineHeight: 1.5 }}>{savedShareText(c, saved)}</p> : null}
        {gives.length ? (
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: C.slate, marginBottom: 6 }}>{c.status === "coming_soon" ? "It would give you" : "It gives you"}</div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {gives.map((g) => <span key={g} style={{ fontSize: 12, fontWeight: 600, padding: "3px 10px", borderRadius: 999, background: C.neutralSoft, color: C.textInk }}>{g}</span>)}
            </div>
          </div>
        ) : null}
        {c.testable ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {canTest ? (
              <div>
                <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ minHeight: 36 }} onClick={runTest} disabled={testing}>
                  <RefreshCw size={14} aria-hidden="true" /> {testing ? "Checking…" : "Test connection"}
                </button>
              </div>
            ) : <div style={{ fontSize: 12.5, color: C.slate }}>An account admin can test this connection.</div>}
            <TestResult result={result} />
          </div>
        ) : null}
        {canTest ? <OwnDetails c={c} onChanged={onChanged} /> : null}
        {c.askable ? (
          <div>
            <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" style={{ minHeight: 36 }} onClick={() => openSupport()}>
              {c.status === "coming_soon" ? "Ask for it" : "Ask to switch this on"}
            </button>
          </div>
        ) : null}
        {showPricing ? <ConnectorPricing id={c.pricing} /> : null}
      </div>
    </div>
  );
}

export function ConnectorsView({ initialData = null }) {
  const [data, setData] = useState(initialData);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!initialData);
  const [group, setGroup] = useState("all");
  const [kind, setKind] = useState("all");
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await api.getConnectors());
    } catch (err) {
      setError(err?.message || "The connectors couldn't be loaded. Try again.");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    if (!initialData) load();
  }, [initialData, load]);
  useSlowCounts(data, setData);

  const list = useMemo(() => data?.connectors || [], [data]);
  const shown = useMemo(() => filterConnectors(list, { group, kind, query }), [list, group, kind, query]);
  const groups = useMemo(() => byGroup(shown, data?.groups), [shown, data]);
  const totals = summary(list);
  const open = list.find((c) => c.id === openId) || null;
  const close = useCallback(() => setOpenId(null), []);
  const pill = (id, label) => (
    <button key={id} type="button" onClick={() => setGroup(id)} aria-pressed={group === id}
      style={{ ...text, fontSize: 12.5, fontWeight: 600, padding: "6px 12px", borderRadius: 999, cursor: "pointer", minHeight: 32,
        border: `1px solid ${group === id ? C.ink : C.border}`, background: group === id ? C.ink : C.surface, color: group === id ? C.onAccent : C.textInk }}>
      {label}
    </button>
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18, minHeight: "100%", ...text }}>
      <div className="ui-card" style={{ padding: "20px 24px", background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, display: "flex", flexDirection: "column", gap: 12 }}>
        <div>
          <h1 style={{ ...head, fontSize: 22, fontWeight: 700, color: C.ink, margin: 0 }}>Data sources</h1>
          <p style={{ fontSize: 13, color: C.slate, margin: "4px 0 0" }}>Where your leads' data comes from, and what's switched on for your account.</p>
        </div>
        {data ? (
          <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap", fontSize: 12.5, padding: "10px 14px", background: C.neutralBg, borderRadius: 8, border: `1px solid ${C.borderLight}` }}>
            <span style={{ color: TONE_COLOURS.good.ink, fontWeight: 600 }}>{totals.connected} connected</span>
            {totals.attention ? <span style={{ color: TONE_COLOURS.warn.ink, fontWeight: 600 }}>{totals.attention} need a look</span> : null}
            <span style={{ color: C.slate }}>{totals.soon} not connected</span>
            <span style={{ color: C.slateLight, marginLeft: "auto" }}>{data.countsAt ? `Counts from ${shortDate(data.countsAt)}` : "Record counts are being worked out"}</span>
          </div>
        ) : null}
      </div>

      {loading && !data ? (
        <div style={{ minHeight: "52vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
          <Loader label="Loading your data sources" />
        </div>
      ) : null}
      {error ? (
        <div role="alert" style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", fontSize: 13, padding: "12px 14px", borderRadius: 8,
          background: TONE_COLOURS.bad.bg, color: TONE_COLOURS.bad.ink }}>
          <span>{error}</span>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={load}>Try again</button>
        </div>
      ) : null}

      {data ? (
        <>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {pill("all", "All")}
              {(data.groups || []).map((g) => pill(g.id, g.label))}
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <label style={{ fontSize: 12.5, color: C.slate, display: "flex", alignItems: "center", gap: 6 }}>
                Data they provide
                <select value={kind} onChange={(e) => setKind(e.target.value)} style={{ ...text, fontSize: 13, minHeight: 34, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 8px" }}>
                  <option value="all">Any</option>
                  {(data.kinds || []).map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
                </select>
              </label>
              <span style={{ position: "relative", display: "inline-flex", alignItems: "center" }}>
                <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, color: C.slateLight }} />
                <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search connectors" aria-label="Search connectors" name="connector-search" autoComplete="off" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other"
                  style={{ ...text, fontSize: 13, minHeight: 34, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 10px 0 30px", width: 200, maxWidth: "100%" }} />
              </span>
            </div>
          </div>
          {groups.length ? groups.map((g) => (
            <section key={g.id} aria-label={g.label}>
              <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: ".04em", textTransform: "uppercase", color: C.slate, margin: "2px 0 8px" }}>{g.label}</div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(max(215px, calc((100% - 48px) / 5)), 1fr))", gap: 12 }}>
                {g.items.map((c) => <Card key={c.id} c={c} onOpen={setOpenId} saved={data?.saved} />)}
              </div>
            </section>
          )) : (
            <div style={{ fontSize: 13, color: C.slate, padding: "24px 12px", textAlign: "center", border: `1px dashed ${C.border}`, borderRadius: 10 }}>
              No connector matches. Clear the search or pick another filter.
            </div>
          )}
        </>
      ) : null}

      {open ? <ConnectorDetail c={open} kinds={data?.kinds} canTest={Boolean(data?.canTest)} onClose={close} onChanged={load} saved={data?.saved} /> : null}
    </div>
  );
}

export default ConnectorsView;
