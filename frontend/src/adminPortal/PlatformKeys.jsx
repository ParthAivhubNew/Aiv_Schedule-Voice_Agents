import React, { useEffect, useState } from "react";
import { Loader } from "../app/Loader";
import { C } from "../tokens";
import { adminApi } from "./adminApi";
import { Note, PageTitle, Pill, btn, card, heading, input, mono, useAction, useLoad } from "./ui";
import { PlatformAi } from "./PlatformAi";
import { DataSourceFiles } from "./DataSourceFiles";
import { DataCompliance } from "./DataCompliance";
import { ApolloKeys } from "./ApolloKeys";
import { TavilyKeys } from "./TavilyKeys";
import { TpsScreening } from "./TpsScreening";
import { RegistryFeeds } from "./RegistryFeeds";
import { CompanyLogos } from "./CompanyLogos";
import { ConsentDeclarations } from "./ConsentDeclarations";
import { FitWeights } from "./FitWeights";
import { askYes, askText } from "../utils/ask";

const NEEDS_PHONE = ["Telephony", "Messaging"];
const blank = { key: "", model: "", baseUrl: "", phone: "" };
const isTelnyx = (name) => (name || "").toLowerCase().includes("telnyx");

// LLM is the one group every plugin needs its own copy of; IMAGE is Post Scheduler-only today.
// Each plugin owns its keys independently -- nothing is shared automatically. "Copy from" on a
// group card is the only way one plugin's saved key ever reaches another, and only when asked.
// Telnyx powers the whole Voice call stack (telephony, LLM, STT and TTS) through one key, so it
// gets its own block below instead of appearing as "one more provider" inside these groups.
const VOICE_GROUPS = ["Telephony", "Speech-to-Text", "Text-to-Speech", "Voice Orchestration", "Embeddings", "Messaging", "LLM:voice"];
const LEADGEN_GROUPS = ["Email Finder", "Business Discovery", "LLM:leadgen"];
const SCHEDULER_GROUPS = ["LLM:scheduler", "IMAGE:scheduler", "VIDEO:scheduler"];
// group -> the other plugins' groups sharing the same base name, for the "Copy from" button.
const COPY_SIBLINGS = {
  "LLM:voice": [["LLM:leadgen", "Leads"], ["LLM:scheduler", "Social"]],
  "LLM:leadgen": [["LLM:voice", "Voice"], ["LLM:scheduler", "Social"]],
  "LLM:scheduler": [["LLM:voice", "Voice"], ["LLM:leadgen", "Leads"]],
};
const GROUP_TITLES = { "LLM:scheduler": "Writing keys (Social)", "IMAGE:scheduler": "Image keys (Social)", "VIDEO:scheduler": "Video keys (Social)" };
const friendlyGroupName = (g) => GROUP_TITLES[g] || g.replace(/:(voice|leadgen|scheduler)$/, (_, s) => ` (${s[0].toUpperCase()}${s.slice(1)}-only)`);

// Staff tick this to have company web searches try DeepSeek's search first, on the DeepSeek key already saved.
function WebSearchToggle({ canEdit }) {
  const [state, err, reload] = useLoad(adminApi.webSearch);
  const [msg, run] = useAction(reload);
  const on = Boolean(state?.deepseek);
  return (
    <div style={{ ...card, display: "grid", gap: 4 }}>
      <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13.5, fontWeight: 600, cursor: canEdit ? "pointer" : "default" }}>
        <input type="checkbox" checked={on} disabled={!canEdit || !state} onChange={(e) => run(() => adminApi.setWebSearch(e.target.checked), e.target.checked ? "AI web search is on." : "AI web search is off.")} />
        Use DeepSeek for web search
      </label>
      <div style={{ fontSize: 12.5, color: C.slate }}>
        Company website, phone and contact searches try DeepSeek first, using the DeepSeek key already saved here. It is charged to that DeepSeek balance per successful search ($0.75 per 1,000); a search that finds nothing costs nothing. If it returns nothing, the usual search takes over.
      </div>
      {err ? <Note error>{err}</Note> : null}
      {msg.text ? <Note error={msg.error}>{msg.text}</Note> : null}
    </div>
  );
}

export function PlatformKeys({ canEdit }) {
  const [activeTab, setActiveTab] = useState("voice");
  const [data, err, reload] = useLoad(adminApi.platformKeys);
  const [msg, run] = useAction(reload);
  const [open, setOpen] = useState("");
  const [draft, setDraft] = useState(blank);
  const [extra, setExtra] = useState({});
  const [assistant, setAssistant] = useState({ assistant_id: "", public_key: "" });

  useEffect(() => {
    if (data) setAssistant({ assistant_id: data.assistant.assistantId || "", public_key: data.assistant.publicKey || "" });
  }, [data]);

  if (!data) return <><PageTitle title="Platform keys & AI" /><Note error>{err}</Note></>;

  const edit = (group, item) => {
    setOpen(`${group}|${item.name}`);
    setDraft({ key: "", model: item.model || "", baseUrl: item.baseUrl || "", phone: item.phone || "" });
  };

  const save = (group, provider) => run(() => {
    if (!isTelnyx(provider) && !draft.baseUrl.trim()) {
      throw new Error("Base URL is required -- every connection here is brought by you, nothing is guessed.");
    }
    return adminApi.savePlatformKey({
      layer: group, provider, api_key: draft.key.trim() || null, model: draft.model.trim() || null,
      base_url: draft.baseUrl.trim() || null, phone: draft.phone.trim() || null,
    }).then((r) => { setOpen(""); return r; });
  }, `${provider}: key tested and saved.`);

  const form = (group, provider) => (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
      <input aria-label={`${provider} key`} type="password" autoComplete="off" placeholder="New key (empty = re-test the saved one)"
        value={draft.key} onChange={(e) => setDraft({ ...draft, key: e.target.value })} style={{ ...input, ...mono, flex: "2 1 240px" }} />
      <input aria-label={`${provider} model`} placeholder="Model name (optional)" value={draft.model}
        onChange={(e) => setDraft({ ...draft, model: e.target.value })} style={{ ...input, flex: "1 1 160px" }} />
      <input aria-label={`${provider} base URL`} placeholder={isTelnyx(provider) ? "Base URL (optional)" : "Base URL (required -- bring your own)"} value={draft.baseUrl}
        onChange={(e) => setDraft({ ...draft, baseUrl: e.target.value })} style={{ ...input, flex: "1 1 220px" }} />
      {NEEDS_PHONE.includes(group) && (
        <input aria-label={`${provider} phone`} placeholder="Phone number (optional)" value={draft.phone}
          onChange={(e) => setDraft({ ...draft, phone: e.target.value })} style={{ ...input, flex: "1 1 150px" }} />
      )}
      <button type="button" style={btn(true)} onClick={() => save(group, provider)}>Test and save</button>
      <button type="button" style={btn(false)} onClick={() => setOpen("")}>Cancel</button>
    </div>
  );

  const copyFrom = (toGroup, fromGroup, providerName) =>
    run(() => adminApi.copyPlatformKey(fromGroup, toGroup, providerName), `Copied ${providerName} from ${fromGroup}.`);

  const clear = (name, id) => run(() => adminApi.clearPlatformKey({ id }), `${name}: key removed.`);

  const keyRow = (group, it) => {
    const id = `${group}|${it.name}`;
    return (
      <div key={it.id} style={{ borderTop: `1px solid ${C.border}`, padding: "8px 0" }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontWeight: 600, minWidth: 180 }}>{it.name}</span>
          {it.status === "connected" ? <Pill tone="green">Key saved</Pill> : <Pill>No key</Pill>}
          {it.apiKeyMasked && <span style={mono}>{it.apiKeyMasked}</span>}
          {it.model && <span style={{ fontSize: 12, color: C.slate }}>{it.model}</span>}
          {it.baseUrl && <span style={{ fontSize: 12, color: C.slate }}>{it.baseUrl}</span>}
          {canEdit && open !== id && (
            <span style={{ marginLeft: "auto", display: "flex", gap: 6 }}>
              <button type="button" style={btn(false)} onClick={() => edit(group, it)}>{it.status === "connected" ? "Change" : "Set key"}</button>
              {it.status === "connected" && (
                <button type="button" style={btn(false)} onClick={async () => {
                  if (await askYes(`Remove the ${it.name} key? Every client stops using it.`)) clear(it.name, it.id);
                }}>Remove</button>
              )}
            </span>
          )}
        </div>
        {open === id && form(group, it.name)}
      </div>
    );
  };

  const renderGroupCards = (groupNames) => {
    const byName = Object.fromEntries(data.groups.map((g) => [g.group, g]));
    const groups = groupNames.map((n) => byName[n]).filter(Boolean);
    if (!groups.length) return null;
    return (
      <div style={{ display: "grid", gap: 12 }}>
        {groups.map((g) => {
          // Only keys that were actually saved: unset preset names are not shown, so nothing implies a fixed provider list.
          const items = g.items.filter((it) => !isTelnyx(it.name) && it.status === "connected");
          return (
            <div key={g.group} style={card}>
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                <div style={{ fontWeight: 700 }}>{friendlyGroupName(g.group)}</div>
                {(COPY_SIBLINGS[g.group] || []).map(([fromGroup, label]) => (
                  <button key={fromGroup} type="button" style={{ ...btn(false), fontSize: 11, padding: "3px 8px" }}
                    title={`Copy a saved key from ${label} into this plugin, when you ask for it -- never automatic.`}
                    onClick={async () => {
                      const provider = await askText({ title: `Copy a key from ${label}`, label: "Provider, by its exact name", placeholder: "e.g. OpenAI", confirm: "Copy" });
                      if (provider) copyFrom(g.group, fromGroup, provider.trim());
                    }}>
                    Copy from {label}
                  </button>
                ))}
              </div>
              {!items.length && open !== `${g.group}|+` ? <div style={{ fontSize: 12.5, color: C.slate, marginTop: 6 }}>No key saved yet. Add the provider you use.</div> : null}
              {items.map((it) => keyRow(g.group, it))}
              {canEdit && (open === `${g.group}|+` ? (
                <div style={{ borderTop: `1px solid ${C.border}`, paddingTop: 8 }}>
                  <input aria-label={`${g.group} new provider`} placeholder="Provider name" value={extra[g.group] || ""}
                    onChange={(e) => setExtra({ ...extra, [g.group]: e.target.value })} style={{ ...input, minWidth: 220 }} />
                  {form(g.group, (extra[g.group] || "").trim())}
                </div>
              ) : (
                <button type="button" style={{ ...btn(false), marginTop: 8 }} onClick={() => { setOpen(`${g.group}|+`); setDraft(blank); }}>Add a key</button>
              ))}
            </div>
          );
        })}
      </div>
    );
  };

  const telnyxItem = (Object.fromEntries(data.groups.map((g) => [g.group, g]))["Telephony"]?.items || []).find((it) => isTelnyx(it.name));

  const tabs = [
    { id: "voice", label: "Voice" },
    { id: "leadgen", label: "Leads" },
    { id: "scheduler", label: "Social" },
    { id: "datasources", label: "Data Sources" },
    { id: "logos", label: "Company logo download" },
  ];

  return (
    <>
      <PageTitle title="Platform Keys & AI" sub="Configure AI routing and provider keys per plugin. Clients never see or hold these keys." />
      <div style={{ display: "flex", gap: 8, margin: "14px 0 18px", borderBottom: `1px solid ${C.border}`, paddingBottom: 8, flexWrap: "wrap" }}>
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            style={{
              ...btn(activeTab === t.id),
              padding: "7px 14px",
              fontSize: 13,
              borderRadius: 8,
              background: activeTab === t.id ? C.ink : "transparent",
              color: activeTab === t.id ? "#fff" : C.textInk,
              borderColor: activeTab === t.id ? C.ink : C.border,
            }}
            onClick={() => setActiveTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <Note error={msg.error}>{msg.text}</Note>

      {activeTab === "voice" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div style={heading}>Telnyx (the whole call stack)</div>
          <div style={{ ...card, display: "grid", gap: 10 }}>
            <div style={{ fontSize: 12.5, color: C.slate }}>
              One Telnyx key powers telephony, call reasoning, speech-to-text and text-to-speech together. This is Aivhub's own managed stack, not a bring-your-own connection.
            </div>
            {telnyxItem ? keyRow("Telephony", telnyxItem) : canEdit && (
              open === "Telephony|Telnyx" ? (
                <div>{form("Telephony", "Telnyx")}</div>
              ) : (
                <button type="button" style={btn(false)} onClick={() => { setOpen("Telephony|Telnyx"); setDraft(blank); }}>Set Telnyx key</button>
              )
            )}
            <VoiceStackStatus stack={data.voiceStack} />
          </div>

          <div style={heading}>Telnyx AI Assistant</div>
          <div style={{ ...card, display: "grid", gap: 8 }}>
            <div style={{ fontSize: 12.5, color: C.slate }}>
              {data.assistant.managed ? "Each user gets their own assistant automatically (TELNYX_MANAGED_ASSISTANTS is on). The ID below is only a fallback."
                : "Calls use this one assistant. Turn on TELNYX_MANAGED_ASSISTANTS for one assistant per user."}
            </div>
            <input aria-label="Assistant ID" placeholder="Assistant ID" value={assistant.assistant_id} disabled={!canEdit}
              onChange={(e) => setAssistant({ ...assistant, assistant_id: e.target.value })} style={{ ...input, ...mono }} />
            <input aria-label="Public key" placeholder="Telnyx account public key (for webhook signatures)" value={assistant.public_key} disabled={!canEdit}
              onChange={(e) => setAssistant({ ...assistant, public_key: e.target.value })} style={{ ...input, ...mono }} />
            {canEdit && (
              <button type="button" style={{ ...btn(true), justifySelf: "start" }} onClick={() => run(() => adminApi.savePlatformAssistant(assistant), "Saved.")}>
                Save assistant
              </button>
            )}
          </div>

          <div style={heading}>Conversation AI Routing</div>
          <div style={{ fontSize: 12.5, color: C.slate }}>
            Pick which saved LLM key powers call reasoning and conversation understanding for the Voice plugin.
          </div>
          <PlatformAi canEdit={canEdit} scope="voice" showCatalogue={true} />

          <div style={heading}>Voice & Telephony Keys</div>
          {renderGroupCards(VOICE_GROUPS)}
        </div>
      )}

      {activeTab === "leadgen" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div style={heading}>Reasoning AI Routing</div>
          <div style={{ fontSize: 12.5, color: C.slate }}>
            Pick which saved LLM key powers prospect research, waterfall enrichment, and company analysis.
          </div>
          <PlatformAi canEdit={canEdit} scope="leadgen" showCatalogue={false} />

          <div style={heading}>TPS and CTPS screening</div>
          <TpsScreening canEdit={canEdit} />

          <div style={heading}>Apollo</div>
          <ApolloKeys canEdit={canEdit} />

          <div style={heading}>Tavily</div>
          <TavilyKeys canEdit={canEdit} />

          <div style={heading}>Official registers</div>
          <RegistryFeeds canEdit={canEdit} />

          <div style={heading}>Email Finder & Discovery Keys</div>
          <WebSearchToggle canEdit={canEdit} />
          {renderGroupCards(LEADGEN_GROUPS)}

          <div style={heading}>Fit score points</div>
          <FitWeights canEdit={canEdit} />

          <div style={heading}>Consent declarations</div>
          <ConsentDeclarations canEdit={canEdit} />
        </div>
      )}

      {activeTab === "datasources" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div style={heading}>Data Sources</div>
          <DataSources canEdit={canEdit} />

          <div style={heading}>Privacy notice & opt-outs</div>
          <DataCompliance canEdit={canEdit} />

          <div style={heading}>Scraped Data</div>
          <BusinessRecordsBrowser />
        </div>
      )}

      {activeTab === "logos" && <CompanyLogos canEdit={canEdit} />}

      {activeTab === "scheduler" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div style={heading}>Social AI</div>
          <PlatformAi canEdit={canEdit} scope="scheduler" showCatalogue={false} showKeys={false} />

          <div style={heading}>Writing, Image & Video Keys</div>
          {renderGroupCards(SCHEDULER_GROUPS)}

          <div style={heading}>Social OAuth Apps</div>
          <SocialOAuthApps canEdit={canEdit} />
        </div>
      )}

      {activeTab === "voice" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div style={heading}>Meeting Apps (Google Meet, Teams, Zoom)</div>
          <MeetingApps canEdit={canEdit} />
        </div>
      )}
    </>
  );
}

// Google / Microsoft / Zoom developer apps behind the "Connect" buttons in the Schedule window.
function MeetingApps({ canEdit }) {
  const [data, err, reload] = useLoad(adminApi.meetingApps);
  const [msg, run] = useAction(reload);
  const [open, setOpen] = useState("");
  const [draft, setDraft] = useState({ clientId: "", clientSecret: "" });

  if (!data) return <Note error={err}>{err}</Note>;
  const save = (provider, label) => run(() => {
    if (!draft.clientId.trim()) throw new Error("Client ID is required.");
    return adminApi.saveMeetingApp(provider, draft).then((r) => { setOpen(""); return r; });
  }, `${label}: app saved. Organisations can now click Connect.`);

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ fontSize: 12.5, color: C.slate }}>
        One app per provider, shared by every organisation. Create it in the provider's developer portal and register
        the callback URL shown below.
      </div>
      <Note error={msg.error}>{msg.text}</Note>
      {(data.apps || []).map((a) => (
        <div key={a.provider} style={{ ...card, display: "grid", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <div style={{ fontWeight: 700 }}>{a.label}</div>
            {a.configured ? <Pill tone="green">Configured{a.clientIdHint ? `: ${a.clientIdHint}` : ""}</Pill> : <Pill>Not set up</Pill>}
          </div>
          <div style={mono}>Callback URL: {a.callbackUrl}</div>
          {canEdit && (open === a.provider ? (
            <div style={{ display: "grid", gap: 6, maxWidth: 420 }}>
              <input aria-label={`${a.label} client id`} placeholder="Client ID" value={draft.clientId}
                onChange={(e) => setDraft({ ...draft, clientId: e.target.value })} style={input} />
              <input aria-label={`${a.label} client secret`} type="password"
                placeholder={a.hasSecret ? "New secret (empty = keep saved one)" : "Client secret"}
                value={draft.clientSecret} onChange={(e) => setDraft({ ...draft, clientSecret: e.target.value })} style={input} />
              <div style={{ display: "flex", gap: 6 }}>
                <button type="button" style={btn(true)} onClick={() => save(a.provider, a.label)}>Save</button>
                <button type="button" style={btn(false)} onClick={() => setOpen("")}>Cancel</button>
              </div>
            </div>
          ) : (
            <button type="button" style={{ ...btn(false), justifySelf: "start" }}
              onClick={() => { setOpen(a.provider); setDraft({ clientId: "", clientSecret: "" }); }}>
              {a.configured ? "Replace" : "Set up"}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
}

const OAUTH_LABELS = { linkedin: "LinkedIn (personal profiles)", linkedin_page: "LinkedIn company pages", x: "X", facebook: "Facebook", instagram: "Instagram", threads: "Threads", reddit: "Reddit", telegram: "Telegram" };

// The one shared developer-app registration (Client ID/Secret) behind every organisation's
// "Connect LinkedIn/Facebook/..." button -- staff-only. Organisations only ever see whether
// it's configured, never these values (see SocialWorkspace.jsx's read-only status check).
function SocialOAuthApps({ canEdit }) {
  const [data, err, reload] = useLoad(adminApi.socialOauthApps);
  const [msg, run] = useAction(reload);
  const [open, setOpen] = useState("");
  const [draft, setDraft] = useState({ clientId: "", clientSecret: "", configId: "" });

  if (!data) return <Note error={err}>{err}</Note>;
  const platforms = (data.platforms || []).filter((p) => p !== "instagram");
  const appFor = (p) => (data.apps || []).find((a) => a.platform === p) || {};

  const save = (platform) => run(() => {
    if (platform === "telegram" ? !draft.clientSecret.trim() : !draft.clientId.trim() || !draft.clientSecret.trim()) {
      throw new Error(platform === "telegram" ? "Paste the bot token from @BotFather." : "Client ID and Client Secret are both required.");
    }
    return adminApi.saveSocialOauthApp(platform, {
      clientId: draft.clientId.trim(),
      clientSecret: draft.clientSecret.trim(),
      configId: draft.configId.trim(),
      redirectUri: (data.defaultCallback || {})[platform] || "",
    }).then((r) => { setOpen(""); return r; });
  }, `${OAUTH_LABELS[platform] || platform}: app saved. Organisations can now click Connect.`);

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ fontSize: 12.5, color: C.slate }}>
        One Client ID + Secret per network, shared by every organisation's "Connect" button. Paste these from each
        network's own developer portal; register the callback URL shown below there too.
      </div>
      <Note error={msg.error}>{msg.text}</Note>
      {platforms.map((p) => {
        const app = appFor(p);
        const isOpen = open === p;
        const isFacebook = p === "facebook";
        const isTelegram = p === "telegram";
        const callback = (data.defaultCallback || {})[p] || app.callbackUrl || "";
        return (
          <div key={p} style={{ ...card, display: "grid", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
              <div style={{ fontWeight: 700 }}>{OAUTH_LABELS[p] || p}{isFacebook ? " (also powers Instagram)" : ""}</div>
              {app.configured ? <Pill tone="green">Configured{app.clientIdHint ? `: ${app.clientIdHint}` : ""}</Pill> : <Pill>Not set up</Pill>}
            </div>
            {isTelegram ? (
              <div style={{ fontSize: 12, color: C.slate }}>A bot from @BotFather. Customers add it as an admin of their channel; no callback URL is needed.</div>
            ) : (
              <div style={mono}>Callback URL: {callback}</div>
            )}
            {p === "linkedin_page" ? (
              <div style={{ fontSize: 12, color: C.slate }}>Needs its own LinkedIn app with only the Community Management API product, approved by LinkedIn. Do not reuse the personal profiles app.</div>
            ) : null}
            {p === "threads" && callback ? (
              <div style={mono}>
                Uninstall callback: {callback.replace(/\/callback$/, "/deauthorize")}<br />
                Delete callback: {callback.replace(/\/callback$/, "/data-deletion")}
              </div>
            ) : null}
            {canEdit && (isOpen ? (
              <div style={{ display: "grid", gap: 6, maxWidth: 420 }}>
                {!isTelegram && (
                  <input aria-label={`${p} client id`} placeholder="Client ID" value={draft.clientId}
                    onChange={(e) => setDraft({ ...draft, clientId: e.target.value })} style={input} />
                )}
                <input aria-label={`${p} client secret`} type="password"
                  placeholder={isTelegram ? "Bot token from @BotFather" : app.hasSecret ? "New secret (empty = keep saved one)" : "Client secret"}
                  value={draft.clientSecret} onChange={(e) => setDraft({ ...draft, clientSecret: e.target.value })} style={input} />
                {isFacebook && (
                  <input aria-label="Facebook Login for Business Configuration ID" placeholder="Facebook Login for Business -- Configuration ID (optional)"
                    value={draft.configId} onChange={(e) => setDraft({ ...draft, configId: e.target.value })} style={input} />
                )}
                <div style={{ display: "flex", gap: 6 }}>
                  <button type="button" style={btn(true)} onClick={() => save(p)}>Save</button>
                  <button type="button" style={btn(false)} onClick={() => setOpen("")}>Cancel</button>
                </div>
              </div>
            ) : (
              <button type="button" style={{ ...btn(false), justifySelf: "start" }}
                onClick={() => { setOpen(p); setDraft({ clientId: "", clientSecret: "", configId: "" }); }}>
                {app.configured ? "Replace" : "Set up"}
              </button>
            ))}
          </div>
        );
      })}
    </div>
  );
}

const emptyDataSource = { name: "", kind: "api", baseUrl: "", authType: "none", apiKey: "", config: "{}", providesFields: "", maxConcurrentRequests: 2, minDelayMs: 1000, status: "active" };

// Every website/API the platform pulls public company data from (see BusinessRecord) -- staff
// only. Companies House ships pre-configured as the first row; adding a second source here is a
// form, never a deploy. Keys are staff-entered and never shown to organisations.
function DataSources({ canEdit }) {
  const [data, err, reload] = useLoad(adminApi.dataSources);
  const [msg, run] = useAction(reload);
  const [open, setOpen] = useState("");
  const [draft, setDraft] = useState(emptyDataSource);
  const [testResult, setTestResult] = useState({});
  const [startOpen, setStartOpen] = useState("");
  const [startQueries, setStartQueries] = useState("");
  const [runsOpen, setRunsOpen] = useState("");
  const [runsData, setRunsData] = useState({});
  const [filesOpen, setFilesOpen] = useState("");
  const sources = data?.sources || [];

  // While a run is actually in progress, refresh its panel every couple of seconds so progress
  // is visible live instead of needing a manual Hide/Runs click to see anything update. Must run
  // on every render (not after the "!data" return below) -- a hook skipped on some renders and
  // not others breaks React's Rules of Hooks and crashes the whole page.
  useEffect(() => {
    if (!runsOpen) return undefined;
    const current = sources.find((s) => s.id === runsOpen);
    if (!current || current.runState !== "running") return undefined;
    const id = setInterval(async () => {
      const r = await adminApi.dataSourceRuns(runsOpen);
      setRunsData((d) => ({ ...d, [runsOpen]: r.runs || [] }));
      reload();
    }, 2500);
    return () => clearInterval(id);
  }, [runsOpen, sources, reload]);

  // A reload/hard-refresh wipes which panel was manually opened (that's just browser state) --
  // this re-opens Runs for whichever source the SERVER says is actually active, so progress
  // stays visible across a refresh instead of looking like it vanished.
  useEffect(() => {
    const active = sources.find((s) => s.runState === "running" || s.runState === "paused");
    if (active && runsOpen !== active.id) {
      setRunsOpen(active.id);
      adminApi.dataSourceRuns(active.id).then((r) => setRunsData((d) => ({ ...d, [active.id]: r.runs || [] })));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sources.map((s) => s.runState).join(",")]);

  if (!data) return <Note error={err}>{err}</Note>;

  // A source that imports a whole dataset (index page, file links, a paged API, or uploaded files)
  // rather than searching one term at a time.
  const isBulk = (s) => !!(s.config?.bulk_index_url || s.config?.bulk_paged_url || (s.config?.bulk_file_urls || []).length || s.config?.bulk_mode);

  const startRun = (s) => run(async () => {
    let queries = [];
    if (!isBulk(s)) {
      queries = startQueries.split("\n").map((q) => q.trim()).filter(Boolean);
      if (!queries.length) throw new Error("Enter at least one search term, one per line.");
    }
    const r = await adminApi.startDataSource(s.id, queries);
    setStartOpen("");
    setStartQueries("");
    setRunsOpen(s.id); // jump straight to watching it, so it's obvious something's happening
    const runs = await adminApi.dataSourceRuns(s.id);
    setRunsData((d) => ({ ...d, [s.id]: runs.runs || [] }));
    return r;
  }, `Started -- working through the list now. Watch it below, or "docker compose logs -f backend" on the server.`);

  const toggleRuns = async (s) => {
    if (runsOpen === s.id) {
      setRunsOpen("");
      return;
    }
    setRunsOpen(s.id);
    const r = await adminApi.dataSourceRuns(s.id);
    setRunsData((d) => ({ ...d, [s.id]: r.runs || [] }));
  };

  const toBody = (d) => {
    let config;
    try {
      config = JSON.parse(d.config || "{}");
    } catch (_) {
      throw new Error("Config must be valid JSON.");
    }
    return {
      name: d.name.trim(), kind: d.kind, baseUrl: d.baseUrl.trim(), authType: d.authType, apiKey: d.apiKey.trim(),
      lookupApiKey: (d.lookupApiKey || "").trim(), clearLookupKey: !!d.clearLookupKey,
      config, providesFields: d.providesFields.split(",").map((f) => f.trim()).filter(Boolean),
      maxConcurrentRequests: Number(d.maxConcurrentRequests) || 1, minDelayMs: Number(d.minDelayMs) || 0, status: d.status,
    };
  };

  const edit = (s) => {
    setOpen(s.id);
    setDraft({
      name: s.name, kind: s.kind, baseUrl: s.baseUrl, authType: s.authType, apiKey: "",
      config: JSON.stringify(s.config || {}, null, 2), providesFields: (s.providesFields || []).join(", "),
      maxConcurrentRequests: s.maxConcurrentRequests, minDelayMs: s.minDelayMs, status: s.status,
    });
  };

  const save = (id) => run(() => {
    if (!draft.name.trim()) throw new Error("A data source needs a name.");
    const body = toBody(draft);
    return (id ? adminApi.updateDataSource(id, body) : adminApi.createDataSource(body)).then((r) => { setOpen(""); return r; });
  }, id ? "Saved." : "Added.");

  const remove = async (s) => {
    if (await askYes(`Remove ${s.name}? Anything already saved from it stays; it just won't be fetched from again.`)) {
      run(() => adminApi.deleteDataSource(s.id), `${s.name} removed.`);
    }
  };

  const control = (s, action) => run(async () => {
    const r = await adminApi.controlDataSource(s.id, action);
    if (action === "test") setTestResult((t) => ({ ...t, [s.id]: r }));
    return r;
  }, action === "test" ? "Tested." : `${action === "pause" ? "Paused" : action === "resume" ? "Resumed" : "Stopped"}.`);

  const runStateTone = (state) => (state === "running" ? "green" : state === "error" || state === "stuck" ? "red" : state === "paused" ? "amber" : undefined);

  const EXAMPLE_CONFIG = {
    api: JSON.stringify({
      trust_tier: "verified_registry", search_endpoint: "/search?q=", search_param: "q",
      search_items_path: "items", id_field_from_search: "id", profile_endpoint: "/items/{id}",
      test_query: "a real example this API should actually find",
      field_map: { name: "title", registration_number: "id", address: "address", industry: "category" },
    }, null, 2),
    scrape: JSON.stringify({ trust_tier: "scraped", url_template: "https://example.com/search?q={query}" }, null, 2),
  };
  const BULK_EXAMPLE = JSON.stringify({
    trust_tier: "verified_registry", bulk_mode: "folder",
    bulk_field_map: { name: ["Name"], address: ["Address"], postcode: ["Postcode"], phone: ["Phone number"], industry: ["Service types"] },
    bulk_defaults: { status: "Active" },
  }, null, 2);

  const field = (label, hint, children) => (
    <div style={{ display: "grid", gap: 2 }}>
      <label style={{ fontSize: 11.5, fontWeight: 600, color: C.textInk }}>{label}</label>
      {children}
      {hint && <div style={{ fontSize: 11, color: C.slate }}>{hint}</div>}
    </div>
  );

  const form = (id) => (
    <div style={{ display: "grid", gap: 10, marginTop: 8 }}>
      {field("Name", "Shown on the card above -- anything descriptive, e.g. \"Companies House\" or \"Yellow Pages\".",
        <input aria-label="Source name" placeholder="e.g. Companies House" value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })} style={input} />)}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {field("Kind", "\"api\" if the site gives you a real API with a key; \"scrape\" if there's no API and we read the page instead.",
          <select aria-label="Kind" value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })} style={{ ...input, minWidth: 120 }}>
            <option value="api">api</option>
            <option value="scrape">scrape</option>
          </select>)}
        {field("Auth type", "How the key is sent. Most REST APIs use \"api_key_header\" or \"bearer\" -- check that API's own docs.",
          <select aria-label="Auth type" value={draft.authType} onChange={(e) => setDraft({ ...draft, authType: e.target.value })} style={{ ...input, minWidth: 170 }}>
            <option value="none">none -- no key needed</option>
            <option value="api_key_basic">api_key_basic -- key as HTTP Basic username</option>
            <option value="api_key_header">api_key_header -- key in a custom header</option>
            <option value="bearer">bearer -- "Authorization: Bearer &lt;key&gt;"</option>
          </select>)}
        {field("Status", "\"active\" to let it be used; \"disabled\" to keep it saved but switched off.",
          <input aria-label="Status" placeholder="active" value={draft.status} onChange={(e) => setDraft({ ...draft, status: e.target.value })} style={{ ...input, minWidth: 100 }} />)}
      </div>
      {field("Base URL", "The API's root address, no trailing slash -- e.g. https://api.example.com (endpoints below are relative to this).",
        <input aria-label="Base URL" placeholder="https://api.example.com" value={draft.baseUrl} onChange={(e) => setDraft({ ...draft, baseUrl: e.target.value })} style={input} />)}
      {field("API key", "Paste it here, not in the config JSON -- this field is the one place it's actually used for auth.",
        <input aria-label="API key" type="password" autoComplete="off" placeholder={id ? "New key (empty = keep saved one)" : "API key"}
          value={draft.apiKey} onChange={(e) => setDraft({ ...draft, apiKey: e.target.value })} style={{ ...input, ...mono }} />)}
      {id && sources.find((s) => s.id === id)?.config?.officers_endpoint && (
        <div style={{ display: "grid", gap: 8, border: `1px solid ${C.border}`, borderRadius: 8, padding: 10 }}>
          {field("Second key, for users' register look-ups (optional)",
            "The key above is used only by the background directors-and-owners job. When this one is saved, users' look-ups on the register use it instead, so the two never share Companies House's 600-calls-per-5-minutes limit. Leave blank to keep what is saved.",
            <input aria-label="Look-up API key" type="password" autoComplete="off"
              placeholder={sources.find((s) => s.id === id)?.hasLookupKey ? "A look-up key is saved (empty = keep it)" : "Second Companies House key"}
              value={draft.lookupApiKey || ""} onChange={(e) => setDraft({ ...draft, lookupApiKey: e.target.value, clearLookupKey: false })} style={{ ...input, ...mono }} />)}
          {sources.find((s) => s.id === id)?.hasLookupKey && (
            <label style={{ fontSize: 11.5, color: C.slate, display: "flex", gap: 6, alignItems: "center" }}>
              <input type="checkbox" checked={!!draft.clearLookupKey} onChange={(e) => setDraft({ ...draft, clearLookupKey: e.target.checked, lookupApiKey: "" })} />
              Remove the saved look-up key (look-ups go back to the main key)
            </label>
          )}
          <details style={{ fontSize: 11.5, color: C.slate }}>
            <summary style={{ cursor: "pointer", fontWeight: 600 }}>How to get a Companies House key</summary>
            <ol style={{ margin: "6px 0 0", paddingLeft: 18, display: "grid", gap: 3 }}>
              <li>Open <a href="https://developer.company-information.service.gov.uk/" target="_blank" rel="noreferrer">developer.company-information.service.gov.uk</a> and sign in or create an account (one account per person).</li>
              <li>Go to <a href="https://developer.company-information.service.gov.uk/manage-applications" target="_blank" rel="noreferrer">Your applications</a> and choose Create an application.</li>
              <li>Give it a name and a short description, then save.</li>
              <li>Open the application and choose Create new key.</li>
              <li>Set the key type to REST (not Stream) and choose Create.</li>
              <li>Copy the key and paste it into one of the fields above.</li>
            </ol>
            <div style={{ marginTop: 6 }}>Each key allows 600 calls per 5 minutes. Use one key for each separate job. Do not split one job across several accounts to get round the limit: Companies House may ban keys that do. To raise the limit, ask them at the address on their rate-limiting guide.</div>
          </details>
        </div>
      )}
      {field("Fields this source can fill", "Comma-separated, just for your own reference when more than one source could answer the same question -- e.g. name, address, industry.",
        <input aria-label="Provides fields" placeholder="name, address, industry" value={draft.providesFields}
          onChange={(e) => setDraft({ ...draft, providesFields: e.target.value })} style={input} />)}
      <div style={{ display: "flex", gap: 6 }}>
        {field("Max concurrent", "How many requests to this source at once -- keep this low (2-5) unless the API's own docs say it allows more.",
          <input aria-label="Max concurrent requests" type="number" min="1" value={draft.maxConcurrentRequests}
            onChange={(e) => setDraft({ ...draft, maxConcurrentRequests: e.target.value })} style={{ ...input, minWidth: 100 }} />)}
        {field("Delay between requests (ms)", "A pause between requests, so a slow/free site isn't hammered.",
          <input aria-label="Delay between requests (ms)" type="number" min="0" value={draft.minDelayMs}
            onChange={(e) => setDraft({ ...draft, minDelayMs: e.target.value })} style={{ ...input, minWidth: 100 }} />)}
      </div>
      {field(
        <>Config (JSON) <button type="button" style={{ ...btn(false), fontSize: 10.5, padding: "1px 6px", marginLeft: 8 }}
          onClick={() => setDraft({ ...draft, config: EXAMPLE_CONFIG[draft.kind] })}>Insert an example for "{draft.kind}"</button>
          <button type="button" style={{ ...btn(false), fontSize: 10.5, padding: "1px 6px", marginLeft: 6 }}
            onClick={() => setDraft({ ...draft, config: BULK_EXAMPLE })}>Insert a file-import example</button></>,
        draft.kind === "api"
          ? "For an api source: search_endpoint + search_param (how to search), search_items_path (where the results list sits in the response), profile_endpoint (optional -- a details page per result), field_map (which field in the response becomes each saved fact), and test_query (a real term the Test button should actually find). If the provider instead publishes its whole dataset as a download (no per-company search needed), set bulk_index_url (the page listing the download links), bulk_link_pattern (a regex matching the file link(s) on that page) and bulk_field_map instead -- Start then imports everything with no search terms at all. Other bulk modes (bulk_mode): \"folder\" imports files uploaded under Files & preview (or put on the server); bulk_file_urls is a list of direct file links; bulk_paged_url (with {page}, and optionally {key} + bulk_keys_url) reads a JSON API page by page. bulk_defaults sets a fixed value on every row (e.g. status Active). A no-key API sets auth type to none; fixed request headers go in config \"headers\"."
          : "For a scrape source: url_template with {query} where the search term goes -- e.g. https://example.com/search?q={query}. The page is read and an AI pulls out the facts, so no field_map is needed here.",
        <textarea aria-label="Config JSON" placeholder={EXAMPLE_CONFIG[draft.kind]} value={draft.config}
          onChange={(e) => setDraft({ ...draft, config: e.target.value })} rows={9} style={{ ...input, ...mono, fontSize: 11.5 }} />
      )}
      <div style={{ display: "flex", gap: 6 }}>
        <button type="button" style={btn(true)} onClick={() => save(id)}>Save</button>
        <button type="button" style={btn(false)} onClick={() => setOpen("")}>Cancel</button>
      </div>
    </div>
  );

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ fontSize: 12.5, color: C.slate }}>
        Public company data the platform can look up or scrape -- shared across every organisation (see BusinessRecord).
        Paste an API key here to turn a source on; adding a new site is a form, not a deploy.
      </div>
      {(msg.error || !sources.some((s) => s.runState === "running")) && <Note error={msg.error}>{msg.text}</Note>}
      {sources.map((s) => {
        const isOpen = open === s.id;
        const test = testResult[s.id];
        return (
          <div key={s.id} style={{ ...card, display: "grid", gap: 6 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <div style={{ fontWeight: 700 }}>{s.name}</div>
              <Pill>{s.kind}</Pill>
              {s.hasKey ? <Pill tone="green">Key saved</Pill> : s.authType === "none" ? <Pill>No key needed</Pill> : <Pill tone="amber">No key</Pill>}
              <Pill tone={runStateTone(s.runState)}>{s.runState}</Pill>
              {s.status !== "active" && <Pill>{s.status}</Pill>}
            </div>
            {s.lastError && <div style={{ fontSize: 12, color: C.red || "#c0392b" }}>Last error: {s.lastError}</div>}
            {s.lastError && s.config?.manual_upload_note && <div style={{ fontSize: 12, color: C.slate }}>{s.config.manual_upload_note}</div>}
            {(s.config?.licence || s.config?.personal_data) && (
              <div style={{ fontSize: 11.5, color: C.slate, display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                {s.config.licence && <span>Licence: {s.config.licence}</span>}
                {s.config.personal_data && <Pill tone="amber">Can contain personal data</Pill>}
              </div>
            )}
            {test && (
              <div style={{ fontSize: 12, color: test.ok ? (test.hits ? "#15803d" : C.slate) : (C.red || "#c0392b") }}>
                {test.ok
                  ? (test.hits ? `Test OK -- found ${test.hits} result(s), e.g. "${test.sample?.title || test.sample?.name || JSON.stringify(test.sample || {}).slice(0, 60)}".` : test.note)
                  : `Test failed: ${test.error}`}
              </div>
            )}
            <div style={mono}>{s.baseUrl}</div>
            {canEdit && (
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <button type="button" style={btn(false)} disabled={s.runState === "running"}
                  title={s.runState === "running" ? "A run is already in progress -- Pause or Stop it first" : ""}
                  onClick={() => control(s, "test")}>Test</button>
                {s.runState === "running" && (
                  <>
                    <button type="button" style={btn(false)} onClick={() => control(s, "pause")}>Pause</button>
                    <button type="button" style={btn(false)} onClick={() => control(s, "stop")}>Stop</button>
                  </>
                )}
                {(s.runState === "paused" || s.runState === "stuck") && (
                  <>
                    <button type="button" style={btn(false)} onClick={() => control(s, "resume")}>Resume</button>
                    <button type="button" style={btn(false)} onClick={() => control(s, "stop")}>Stop</button>
                  </>
                )}
                {s.runState !== "running" && s.runState !== "paused" && s.runState !== "stuck" && (
                  isBulk(s) ? (
                    <button type="button" style={btn(true)} onClick={async () => {
                      if (await askYes(`Import ${s.name}'s whole published dataset? This runs in the background and can take a while -- Pause/Stop work the same as any other run.`)) startRun(s);
                    }}>Start full import</button>
                  ) : (
                    <button type="button" style={btn(true)} onClick={() => { setStartOpen(s.id); setStartQueries(""); }}>Start a run</button>
                  )
                )}
                <button type="button" style={btn(false)} onClick={() => setFilesOpen(filesOpen === s.id ? "" : s.id)}>{filesOpen === s.id ? "Hide files" : "Files & preview"}</button>
                <button type="button" style={btn(false)} onClick={() => toggleRuns(s)}>{runsOpen === s.id ? "Hide runs" : "Runs"}</button>
                <button type="button" style={btn(false)} disabled={s.runState === "running" || s.runState === "paused"}
                  title={s.runState === "running" || s.runState === "paused" ? "Stop the run before editing this source" : ""}
                  onClick={() => edit(s)}>Edit</button>
                <button type="button" style={btn(false)} disabled={s.runState === "running" || s.runState === "paused"}
                  title={s.runState === "running" || s.runState === "paused" ? "Stop the run before removing this source" : ""}
                  onClick={() => remove(s)}>Remove</button>
              </div>
            )}
            {isOpen && form(s.id)}
            {s.config?.officers_endpoint && <PeopleJob source={s} canEdit={canEdit} latest={(runsData[s.id] || [])[0]} onStarted={async () => {
              setRunsOpen(s.id);
              const r = await adminApi.dataSourceRuns(s.id);
              setRunsData((d) => ({ ...d, [s.id]: r.runs || [] }));
              reload();
            }} />}
            {filesOpen === s.id && <DataSourceFiles source={s} canEdit={canEdit} onChanged={reload} />}
            {startOpen === s.id && !isBulk(s) && (
              <div style={{ display: "grid", gap: 6, marginTop: 4 }}>
                <div style={{ fontSize: 11.5, color: C.slate }}>
                  One search term per line -- company names, keywords, whatever this source searches by. Each one is looked up and saved; you can Pause or Stop partway through.
                </div>
                <textarea aria-label="Search terms, one per line" placeholder={"Tesco\nSainsbury's\nAsda"} value={startQueries}
                  onChange={(e) => setStartQueries(e.target.value)} rows={5} style={{ ...input, ...mono, fontSize: 12 }} />
                <div style={{ display: "flex", gap: 6 }}>
                  <button type="button" style={btn(true)} onClick={() => startRun(s)}>Start</button>
                  <button type="button" style={btn(false)} onClick={() => setStartOpen("")}>Cancel</button>
                </div>
              </div>
            )}
            {runsOpen === s.id && (
              <div style={{ display: "grid", gap: 4, marginTop: 4, borderTop: `1px solid ${C.border}`, paddingTop: 6 }}>
                {(runsData[s.id] || []).length === 0 && <div style={{ fontSize: 12, color: C.slate }}>No runs yet.</div>}
                {(runsData[s.id] || []).map((r) => (
                  <div key={r.id} style={{ fontSize: 11.5, color: C.slate, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                    <Pill tone={r.status === "done" ? "green" : r.status === "error" || r.status === "stuck" ? "red" : r.status === "running" ? "green" : undefined}>{r.status}</Pill>
                    <span>{r.job === "people" ? `People: ${r.recordsFound.toLocaleString()} of ${r.total.toLocaleString()} read, ${r.recordsNew.toLocaleString()} had people, ${(r.recordsUpdated || 0).toLocaleString()} had none${r.failed ? `, ${r.failed} failed` : ""}` : r.total ? `${r.recordsFound}/${r.total} processed, ${r.recordsNew} new` : `${r.recordsFound.toLocaleString()} read: ${r.recordsNew.toLocaleString()} new, ${(r.recordsUpdated || 0).toLocaleString()} already had`}</span>
                    {r.status === "running" && r.currentQuery && <span style={{ fontStyle: "italic" }}>now: "{r.currentQuery}"</span>}
                    <span>{r.startedAt ? new Date(r.startedAt).toLocaleString() : ""}</span>
                    {r.errorMessage && <span style={{ color: C.red || "#c0392b" }}>{r.errorMessage}</span>}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
      {canEdit && (open === "+" ? (
        <div style={card}>{form("")}</div>
      ) : (
        <button type="button" style={{ ...btn(false), justifySelf: "start" }} onClick={() => { setOpen("+"); setDraft(emptyDataSource); }}>
          Add a data source
        </button>
      ))}
    </div>
  );
}

const CONFIDENCE_TONE = { verified_registry: "green", scraped: undefined, llm_fallback: "amber" };

// The people job: reads each company's directors (and owners) from the registry in the background and saves them on the company.
// Start, Pause, Resume and Stop are the source's own buttons; this only chooses how much to read and shows where it has got to.
function PeopleJob({ source, canEdit, latest, onStarted }) {
  const [limit, setLimit] = useState(500000);
  const [share, setShare] = useState(75);
  const [owners, setOwners] = useState(false);
  const [extras, setExtras] = useState(false);
  const [priority, setPriority] = useState("");
  const [status, setStatus] = useState(null);
  const [msg, run] = useAction(() => { onStarted(); adminApi.peopleStatus(source.id).then(setStatus).catch(() => {}); });
  useEffect(() => { adminApi.peopleStatus(source.id).then(setStatus).catch(() => setStatus(null)); }, [source.id, source.runState]);
  const busy = source.runState === "running" || source.runState === "paused";
  const calls = Math.round(Number(limit || 0) * (1 + (owners ? 1 : 0) + (extras ? 2.4 : 0)));
  const days = calls / (600 * 12 * 24 * (share / 100));
  const job = latest && latest.job === "people" ? latest : null;
  const hoursRunning = job && job.startedAt ? (Date.now() - new Date(job.startedAt).getTime()) / 3600000 : 0;
  const perHour = job && hoursRunning > 0.05 ? Math.round(job.recordsFound / hoursRunning) : 0;
  const label = { fontSize: 11.5, color: C.slate, display: "grid", gap: 3 };
  return (
    <div style={{ display: "grid", gap: 8, borderTop: `1px solid ${C.border}`, paddingTop: 8, marginTop: 4 }}>
      <div style={{ fontWeight: 700, fontSize: 13 }}>Directors and owners</div>
      <div style={{ fontSize: 12, color: C.slate }}>
        Reads each company's directors from the registry, best-ranked companies first, and saves them on the company. Companies already read are skipped,
        so stopping and starting again carries on where it left off. It runs under the registry's limit of 600 calls per 5 minutes and leaves room for the app.
        When every company's directors are read, the full details (profile, filing history, charges and insolvency) start by themselves.
      </div>
      {status && (
        <div style={{ fontSize: 12 }}>
          Read so far: <b>{status.read.toLocaleString()}</b> ({status.withPeople.toLocaleString()} had people) · Still waiting: <b>{status.waiting.toLocaleString()}</b> active companies{status.fullRead ? <> · Read in full: <b>{status.fullRead.toLocaleString()}</b></> : null}
        </div>
      )}
      {job && busy && (
        <div style={{ fontSize: 12, display: "grid", gap: 3, background: "#f1f5f9", borderRadius: 8, padding: "8px 10px" }}>
          <div>
            <Pill tone={source.runState === "running" ? "green" : "amber"}>{source.runState === "running" ? "Running now" : "Paused"}</Pill>
            {" "}{job.recordsFound === 0 && source.runState === "running" ? "Starting up. The first companies show here within a minute." : `${job.recordsFound.toLocaleString()} companies read in this run`}
            {job.total ? ` (it will stop at ${job.total.toLocaleString()})` : ""}
          </div>
          {perHour > 0 && <div>Pace: about {perHour.toLocaleString()} companies an hour. Started {new Date(job.startedAt).toLocaleString()}.</div>}
          <div>
            {job.recordsNew.toLocaleString()} had directors saved · {(job.recordsUpdated || 0).toLocaleString()} had none on the register
            {job.failed ? ` · ${job.failed} failed` : ""}{job.waiting ? ` · waiting for ${job.waiting}` : ""}{job.currentQuery ? ` · latest: ${job.currentQuery}` : ""}
          </div>
          {job.note && <div style={{ color: "#64748b" }}>Registry: {job.note}</div>}
        </div>
      )}
      {canEdit && !busy && (
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "end" }}>
          <label style={label}>How many companies
            <input type="number" min="1" max="6000000" step="1000" value={limit} onChange={(e) => setLimit(e.target.value)} style={{ ...input, width: 130 }} />
          </label>
          <label style={label}>Share of the limit
            <select value={share} onChange={(e) => setShare(Number(e.target.value))} style={{ ...input, width: 110 }}>
              {[50, 75, 90, 100].map((n) => <option key={n} value={n}>{n}%</option>)}
            </select>
          </label>
          <label style={{ ...label, display: "flex", alignItems: "center", gap: 6, paddingBottom: 6 }}>
            <input type="checkbox" checked={owners} onChange={(e) => setOwners(e.target.checked)} /> Also read owners (doubles the calls)
          </label>
          <label style={{ ...label, display: "flex", alignItems: "center", gap: 6, paddingBottom: 6 }}>
            <input type="checkbox" checked={extras} onChange={(e) => setExtras(e.target.checked)} /> Also read profile, filing history, charges and insolvency (about 3.4 calls a company)
          </label>
          <label style={{ ...label, flex: "1 1 220px" }}>Read these postcode districts first (optional)
            <span style={{ display: "flex", gap: 6 }}>
              <input value={priority} onChange={(e) => setPriority(e.target.value)} placeholder="BN1, BN3, BN5" style={{ ...input, flex: 1, minWidth: 0 }} />
              <button type="button" style={btn(false)} onClick={() => setPriority("BN1, BN2, BN3, BN5, BN6, BN7, BN8, BN9, BN10, BN11, BN12, BN13, BN14, BN15, BN16, BN17, BN18, BN20, BN21, BN22, BN23, BN24, BN25, BN26, BN27, BN41, BN42, BN43, BN44, BN50")}>FSB BN areas</button>
            </span>
          </label>
          <button type="button" style={btn(true)} disabled={!source.hasKey}
            title={source.hasKey ? "" : "Save this source's API key first"}
            onClick={async () => {
              if (await askYes(`Read ${extras ? "everything the registry holds" : "directors"} for up to ${Number(limit).toLocaleString()} companies? About ${days < 1 ? "under a day" : `${days.toFixed(1)} days`} at ${share}% of the limit. You can pause or stop it at any time.`)) {
                run(() => adminApi.startPeopleJob(source.id, { limit: Number(limit), share, owners, extras, priority }), "Started. Watch the progress here, or under Runs.");
              }
            }}>Start reading people</button>
        </div>
      )}
      {canEdit && !busy && <div style={{ fontSize: 11.5, color: C.slate }}>About {days < 1 ? "under a day" : `${days.toFixed(1)} days`} at {share}% of the limit ({calls.toLocaleString()} calls). Directors' names, roles, nationality, occupation and birth year are saved on the company. The registry's full replies are kept apart for staff only. They include the service addresses the registry publishes, which for some directors are their home address.</div>}
      {busy && <div style={{ fontSize: 11.5, color: C.slate }}>Use Pause or Stop above to control it. Another run on this source can't start until it ends.</div>}
      {(!busy || msg.error) && <Note error={msg.error}>{msg.text}</Note>}
    </div>
  );
}

// The shared BusinessRecord store, in a table -- so staff can actually see what scraping has
// produced, and search it the same way a user's question would be matched, to check whether a
// company is in there at all when someone says "I asked and got nothing."
const PAGE_SIZE = 50;

function BusinessRecordsBrowser() {
  const [q, setQ] = useState("");
  const [searched, setSearched] = useState("");
  const [page, setPage] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = async (term, pageNum) => {
    setLoading(true);
    setError("");
    try {
      const r = await adminApi.businessRecords(term, PAGE_SIZE, pageNum * PAGE_SIZE);
      setData(r);
      setSearched(term);
      setPage(pageNum);
    } catch (e) {
      setError(e.message || "Couldn't load.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load("", 0); }, []);

  const records = data?.records || [];
  const total = data?.total || 0;
  const from = total ? page * PAGE_SIZE + 1 : 0;
  const to = Math.min(total, (page + 1) * PAGE_SIZE);

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ fontSize: 12.5, color: C.slate }}>
        Every company fact actually saved so far, shared across every organisation. Search it the same way a
        user's question would match -- name, domain, registration number, industry, region, email or phone.
      </div>
      <form onSubmit={(e) => { e.preventDefault(); load(q, 0); }} style={{ display: "flex", gap: 6 }}>
        <input aria-label="Search scraped data" placeholder="Search by name, domain, industry, region..." value={q}
          onChange={(e) => setQ(e.target.value)} style={{ ...input, flex: 1 }} />
        <button type="submit" style={btn(true)}>Search</button>
        <button type="button" style={btn(false)} onClick={() => load(searched, page)} title="Reload this same search/page -- numbers don't update live while a run is in progress">
          Refresh
        </button>
        {searched && <button type="button" style={btn(false)} onClick={() => { setQ(""); load("", 0); }}>Clear</button>}
      </form>
      <Note error={error}>{error}</Note>
      {data && (
        <div style={{ fontSize: 11.5, color: C.slate, display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <span>
            {total ? `Showing ${from}-${to} of ${total}` : "0"} {searched ? `match(es) for "${searched}"` : "record(s) total"}
            {searched && total === 0 && ' -- nothing found for this. If a user says they asked about this and got nothing, this confirms it was never found by any source yet.'}
          </span>
          {total > PAGE_SIZE && (
            <span style={{ display: "flex", gap: 6, marginLeft: "auto" }}>
              <button type="button" style={btn(false)} disabled={page === 0} onClick={() => load(searched, page - 1)}>Previous</button>
              <button type="button" style={btn(false)} disabled={to >= total} onClick={() => load(searched, page + 1)}>Next</button>
            </span>
          )}
        </div>
      )}
      {loading ? <Loader compact label="Loading" /> : (
        <div style={{ overflowX: "auto", overflowY: "hidden" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
            <thead>
              <tr style={{ textAlign: "left", borderBottom: `1px solid ${C.border}` }}>
                {["Name", "Reg #", "Status", "Domain", "Industry", "Region", "Confidence", "Sources", "Updated"].map((h) => (
                  <th key={h} style={{ padding: "6px 8px", color: C.slate, fontWeight: 600, whiteSpace: "nowrap" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {records.map((r) => (
                <tr key={r.id} style={{ borderBottom: `1px solid ${C.border}` }}>
                  <td style={{ padding: "6px 8px", fontWeight: 600 }}>{r.name}</td>
                  <td style={{ padding: "6px 8px", ...mono }}>{r.registration_number || "—"}</td>
                  <td style={{ padding: "6px 8px" }}>{r.status || "—"}</td>
                  <td style={{ padding: "6px 8px" }}>{r.domain || "—"}</td>
                  <td style={{ padding: "6px 8px" }}>{r.industry || "—"}</td>
                  <td style={{ padding: "6px 8px" }}>{r.region || "—"}</td>
                  <td style={{ padding: "6px 8px" }}><Pill tone={CONFIDENCE_TONE[r.confidence_tier]}>{r.confidence_tier}</Pill></td>
                  <td style={{ padding: "6px 8px" }}>{(r.sources || []).length}</td>
                  <td style={{ padding: "6px 8px", whiteSpace: "nowrap" }}>{r.fetched_at ? new Date(r.fetched_at).toLocaleDateString() : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// Reads the live running config (not a static description) so it updates itself the moment
// anything about the Telnyx/assistant setup changes -- TELNYX_MANAGED_ASSISTANTS, the account
// mode, how many assistants and client Telnyx setups actually exist right now.
function VoiceStackStatus({ stack }) {
  if (!stack) return null;
  const row = (label, value, tone) => (
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "6px 0", borderBottom: `1px solid ${C.border}` }}>
      <span style={{ fontSize: 12.5, color: C.slate }}>{label}</span>
      <Pill tone={tone}>{value}</Pill>
    </div>
  );
  return (
    <div style={{ display: "grid", gap: 2 }}>
      {row("Per-client assistants (TELNYX_MANAGED_ASSISTANTS)", stack.managedAssistants ? "On" : "Off",
        stack.managedAssistants ? "green" : "amber")}
      {row("Telnyx account mode", stack.accountMode === "managed_account" ? "Managed account (own Telnyx sub-account per client)" : "Billing group (shared Telnyx balance)")}
      {row("Platform Telnyx key connected", stack.platformReady ? "Yes" : "No", stack.platformReady ? "green" : "red")}
      {row("Client Telnyx setups provisioned", stack.orgsProvisioned)}
      {row("Assistants actually created", stack.assistantsCreated)}
      {stack.accountMode === "managed_account" && row("Clients on their own Telnyx sub-account", stack.orgsOnManagedAccount)}
      <div style={{ fontSize: 11.5, color: C.slate, marginTop: 6 }}>
        {stack.managedAssistants
          ? "Every client org gets its own Telnyx AI assistant automatically when they finish Telnyx verification -- not the one shared assistant below."
          : "Managed assistants are off: every client currently shares the one assistant ID set below. Turn on TELNYX_MANAGED_ASSISTANTS to give each client its own."}
      </div>
    </div>
  );
}
