import React, { useEffect, useState } from "react";
import { api } from "../../api/apiClient";
import { useBrand } from "../../brand/BrandContext";
import { Pager } from "../../components/Pager";
import { C } from "../../tokens";
import { networkCards, needsSignIn, tabsWithChanges } from "./accountRows";
import { usePaged } from "./commentCounts";
import { PageTabs, pageCss, Switch, tabPanel } from "./pageParts";
import { SaveBar, sayChange, sayValue, usePageSaver, useSaveSection } from "./PageSaver";
import { priBtn, secBtn } from "./ScheduleWindow";
import { NETWORKS } from "./SocialConnect";
import { PictureSettings } from "./SocialPictures";
import { plainError } from "./SocialResults";
import { networksLimited, RULE_NOTES } from "./socialRulesUi";
import { askYes } from "../../utils/ask";

const MARKS = { linkedin: "in", x: "X", facebook: "f", instagram: "Ig", threads: "@", reddit: "r/", telegram: "tg" };
const TABS = [["accounts", "Accounts"], ["pictures", "AI pictures"], ["company", "Your company"], ["links", "Links and testing"]];

function Badge({ id }) {
  const [, color, soft] = NETWORKS[id] || ["", C.slate, C.paper];
  return <span className="sa-badge" style={{ color, background: soft }} aria-hidden="true">{MARKS[id] || "?"}</span>;
}

function TelegramConnect({ onClose, onConnected }) {
  const [setup, setSetup] = useState(null);
  const [channel, setChannel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getTelegramSetup().then(setSetup).catch((e) => setError(e.message || "Could not load the Telegram setup."));
  }, []);

  const verify = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.connectTelegram(channel.trim());
      if (res && res.ok) onConnected();
      else setError((res && res.error) || "Could not connect this channel.");
    } catch (e) {
      setError(e.message || "Could not connect this channel.");
    } finally {
      setBusy(false);
    }
  };

  const bot = setup && setup.botUsername ? "@" + setup.botUsername : "our bot";
  const step = { fontSize: 12.5, color: C.ink, lineHeight: 1.5, marginBottom: 6 };
  return (
    <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14, padding: 18, marginTop: 12 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Connect a Telegram channel</div>
        <button type="button" onClick={onClose} style={{ ...secBtn, height: 28, padding: "0 10px", fontSize: 11 }}>Close</button>
      </div>
      {setup && !setup.configured ? (
        <div style={{ fontSize: 12.5, color: C.slate }}>Telegram is not set up on this platform yet. Ask your administrator.</div>
      ) : (
        <>
          <div style={step}>1. In Telegram, open your channel, go to Administrators, and add <b>{bot}</b> with permission to post messages.</div>
          <div style={step}>
            2. Put this code anywhere in the channel description and save: <b style={{ fontFamily: "monospace" }}>{setup ? setup.code : "…"}</b>.
            It proves the channel is yours; you can remove it after connecting.
          </div>
          <div style={step}>3. Type the channel's @username or t.me link (private channels: its numeric ID) and click Verify.</div>
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <input
              aria-label="Telegram channel"
              placeholder="@yourchannel"
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && channel.trim() && !busy) verify(); }}
              style={{ flex: 1, height: 36, border: `1px solid ${C.border}`, borderRadius: 8, padding: "0 10px", fontSize: 13 }}
            />
            <button type="button" onClick={verify} disabled={!channel.trim() || busy || !setup}
              style={{ ...priBtn, height: 36, background: NETWORKS.telegram[1] }}>
              {busy ? "Checking…" : "Verify"}
            </button>
          </div>
          {error ? <div style={{ fontSize: 12, color: C.warning, marginTop: 8, lineHeight: 1.45 }}>{error}</div> : null}
        </>
      )}
    </div>
  );
}

function AccountsTab({ accounts, connecting, onConnect, onDisconnect, onMakeDefault, onAccountsChanged, showToast }) {
  const { social } = useBrand();
  const [apps, setApps] = useState(null);
  const [telegram, setTelegram] = useState(false);
  useEffect(() => { api.getSocialOauthApps().then((d) => setApps(d.apps || [])).catch(() => {}); }, []);
  const cards = networkCards(accounts, apps, social);
  const rows = cards.flatMap((c) => c.rows);
  const bad = rows.filter(needsSignIn);
  const list = usePaged(rows, 8);
  const connect = (id) => (id === "telegram" ? setTelegram(true) : onConnect(id));
  const signIn = (r) => connect(r.page ? "linkedin_page" : r.network);
  const disconnect = async (r) => {
    if (await askYes(`Disconnect ${r.name}? Posts waiting to go out from it will need another account. You can connect it again later.`)) onDisconnect(r.id);
  };
  const signInBtn = (r) => (
    <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={connecting === r.network} onClick={() => signIn(r)}>{connecting === r.network ? "Opening…" : "Sign in again"}</button>
  );
  return (
    <>
      {networksLimited(social) ? <div className="sa-s">{RULE_NOTES.networks}</div> : null}
      {bad.length ? (
        <div className="sa-fix sa-row" role="status">
          <span><b>{bad.length === 1 ? `${bad[0].name} on ${bad[0].label} needs you to sign in again.` : `${bad.length} accounts need you to sign in again.`}</b><br />Posts to {bad.length === 1 ? "it" : "them"} wait until you do.</span>
          {bad.length === 1 ? signInBtn(bad[0]) : null}
        </div>
      ) : null}
      {rows.length ? (
        <section aria-labelledby="sa-yours">
          <h2 id="sa-yours">Your accounts</h2>
          <div className="sa-s" style={{ marginBottom: 10 }}>{rows.length - bad.length} of {rows.length} {rows.length === 1 ? "is" : "are"} ready to post.</div>
          <div className="sa-card">
            {list.rows.map((r) => (
              <div key={r.id} className="sa-acc">
                <Badge id={r.network} />
                <div><b>{r.name}</b>{r.many && r.isDefault ? <span className="sa-tag" title="Posts with no account picked go out from this one">Default</span> : null}<div className="sa-s">{r.label} · {r.kind}</div></div>
                <div>
                  <span className={needsSignIn(r) ? "sa-state bad" : "sa-state"}>{needsSignIn(r) ? "Not working" : "Ready to post"}</span>
                  <div className="sa-s">{needsSignIn(r) && r.error ? <span title={r.error}>{plainError(r.error)}</span> : r.followers}</div>
                </div>
                <div className="sa-acts">
                  {needsSignIn(r) && bad.length > 1 ? signInBtn(r) : null}
                  {r.many && !r.isDefault ? <button type="button" className="sa-q" title="Posts with no account picked go out from the default account" onClick={() => onMakeDefault(r.id)}>Make default</button> : null}
                  <button type="button" className="sa-q" aria-label={`Disconnect ${r.name}, ${r.label}`} onClick={() => disconnect(r)}>Disconnect</button>
                </div>
              </div>
            ))}
            {list.pager ? <Pager {...list.pager} unit="Accounts" /> : null}
          </div>
        </section>
      ) : (
        <div className="sa-card sa-pad" style={{ textAlign: "center" }}><h2>Connect your first account</h2>
          <div className="sa-s" style={{ marginTop: 4 }}>Pick a network below. Nothing is posted until you approve it.</div></div>
      )}
      <section aria-labelledby="sa-add">
        <h2 id="sa-add">{rows.length ? "Add another account" : "Networks"}</h2>
        <div className="sa-s">You sign in on the network's own page. We never see your password.</div>
        <div className="sa-nets">
          {cards.map((c) => (
            <div key={c.id} className="sa-card sa-net">
              <Badge id={c.id} />
              <div><b>{c.label}</b><span className="sa-s">{c.note}</span></div>
              {c.soon ? <b className="sa-s" style={{ flex: "none" }}>Coming soon</b> : (
                <span style={{ display: "grid", gap: 6, flex: "none" }}>
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-label={`${c.rows.length ? "Add" : "Connect"} ${c.label}${c.pages ? " profile" : ""}`} disabled={connecting === c.id} onClick={() => connect(c.id)}>
                    {connecting === c.id ? "Opening…" : c.pages ? "Profile" : c.rows.length ? "Add" : "Connect"}
                  </button>
                  {c.pages ? (
                    <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={connecting === "linkedin_page"} onClick={() => connect("linkedin_page")}>
                      {connecting === "linkedin_page" ? "Opening…" : "Company page"}
                    </button>
                  ) : null}
                </span>
              )}
            </div>
          ))}
        </div>
        {telegram ? (
          <TelegramConnect onClose={() => setTelegram(false)}
            onConnected={() => { setTelegram(false); showToast("Telegram channel connected."); if (onAccountsChanged) onAccountsChanged(); }} />
        ) : null}
      </section>
    </>
  );
}

const PROFILE = { name: "Company name", pitch: "What you sell", tone: "How you sound", industry: "Industry", website: "Website", social: "LinkedIn page" };
const OUTCOMES = { ok: "It posts (pretend)", login: "The network refuses the login", busy: "The network is busy (tests automatic retries)", refused: "The network refuses the post" };
const EXTRAS = { trackLinks: "Count clicks on links", on: "Test mode", outcome: "What happens to a practice post" };

function CompanyTab({ profile, setProfile, knowledgeSources, setKnowledgeSources, showToast, saver }) {
  const [edit, setEdit] = useState({});
  const [kept, setKept] = useState({}); // saved here when the page around us holds no profile of its own
  const base = { ...(profile || {}), ...kept };
  const draft = { ...base, ...edit };
  const [adding, setAdding] = useState(false);
  const [addingBusy, setAddingBusy] = useState(false);
  const [newSrc, setNewSrc] = useState({ name: "", value: "" });
  const sources = Array.isArray(knowledgeSources) ? knowledgeSources : [];

  useEffect(() => {
    api.getSources()
      .then((s) => { if (Array.isArray(s) && setKnowledgeSources) setKnowledgeSources(s); })
      .catch(() => {});
  }, [setKnowledgeSources]);

  const setField = (k, v) => setEdit((d) => ({ ...d, [k]: v }));

  const saveProfile = async () => {
    const next = { ...base, ...edit };
    await api.updateProfile(next);
    if (setProfile) setProfile((now) => ({ ...(now || {}), ...edit }));
    else setKept((now) => ({ ...now, ...edit }));
    try { localStorage.setItem("aivhub_company_profile", JSON.stringify(next)); } catch (_) {}
    setEdit((now) => Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== edit[k])));
  };
  const profileChanges = Object.keys(PROFILE).filter((k) => (draft[k] || "") !== (base[k] || ""))
    .map((k) => ({ name: PROFILE[k], ...sayChange(base[k] || "", draft[k] || ""), undo: () => setEdit(({ [k]: _, ...rest }) => rest) }));
  useSaveSection(saver, "company", {
    label: "Your company", dirty: profileChanges.length > 0, save: saveProfile, undo: () => setEdit({}), changes: profileChanges,
  });

  const saveSource = async () => {
    if (!newSrc.name.trim() || !newSrc.value.trim()) throw new Error("add a title and a link or notes first.");
    const item = { id: "k_" + Date.now(), name: newSrc.name.trim(), type: "Website URL", value: newSrc.value.trim(), status: "crawling", synced: "just now", chunkCount: 0 };
    await api.addSource(item);
    if (setKnowledgeSources) {
      setKnowledgeSources((xs) => {
        const next = [item, ...(xs || [])];
        try { localStorage.setItem("aivhub_sources", JSON.stringify(next)); } catch (_) {}
        return next;
      });
    }
    clearSource();
    window.setTimeout(async () => {
      try {
        const fresh = await api.getSources();
        if (Array.isArray(fresh) && setKnowledgeSources) setKnowledgeSources(fresh);
      } catch (_) {}
    }, 3500);
    return item;
  };
  const clearSource = () => { setNewSrc({ name: "", value: "" }); setAdding(false); };
  const addSource = async () => {
    setAddingBusy(true);
    try {
      const item = await saveSource();
      showToast("Reading “" + item.name + "”.");
    } catch (e) {
      showToast("Not added: " + (e.message || "it could not be read."));
    } finally {
      setAddingBusy(false);
    }
  };
  useSaveSection(saver, "source", { label: "New page or note", dirty: Boolean(newSrc.name.trim() || newSrc.value.trim()), save: saveSource, undo: clearSource,
    changes: [{ name: "New page or note", from: "", to: sayValue(newSrc.name.trim() || newSrc.value.trim()), undo: clearSource }] });

  const removeSource = async (id) => {
    if (setKnowledgeSources) {
      setKnowledgeSources((xs) => {
        const next = (xs || []).filter((s) => s.id !== id);
        try { localStorage.setItem("aivhub_sources", JSON.stringify(next)); } catch (_) {}
        return next;
      });
    }
    try {
      await api.deleteSource(id);
      showToast("Removed.");
    } catch (_) {
      showToast("Removed here, but the server copy could not be deleted.");
    }
  };

  const list = usePaged(sources, 5);
  const field = (label, key, hint, placeholder, area) => (
    <label className="sa-f">{label}
      {area ? <textarea rows={3} value={draft[key] || ""} placeholder={placeholder} onChange={(e) => setField(key, e.target.value)} />
        : <input value={draft[key] || ""} placeholder={placeholder} onChange={(e) => setField(key, e.target.value)} />}
      {hint ? <small>{hint}</small> : null}
    </label>
  );
  return (
    <>
      <div className="sa-card sa-pad" style={{ display: "grid", gap: 14 }}>
        <div><h2>About your company</h2><div className="sa-s">Your posts are written from this. Leads and Voice use the same details.</div></div>
        {field("Company name", "name", "Used in posts and replies.", "Your company name")}
        {field("What you sell", "pitch", "One or two plain sentences.", "What you actually sell", true)}
        <div className="sa-two">
          {field("How you sound", "tone", "", "e.g. Warm, no jargon")}
          {field("Industry", "industry", "", "e.g. Accounting")}
          {field("Website", "website", "", "https://yourcompany.com")}
          {field("LinkedIn page", "social", "", "linkedin.com/company/…")}
        </div>
      </div>
      <div className="sa-card">
        <div className="sa-row sa-between" style={{ padding: 16 }}>
          <div><h2>Pages and notes the AI reads</h2><div className="sa-s">So posts use real facts about you, not guesses.</div></div>
          {adding ? null : <button type="button" className="ui-btn ui-btn--secondary" onClick={() => setAdding(true)}>Add a page or note</button>}
        </div>
        {adding ? (
          <div style={{ padding: "0 16px 14px", display: "grid", gap: 12 }}>
            <div className="sa-two">
              <label className="sa-f">Title<input autoFocus value={newSrc.name} placeholder="e.g. Opening hours" onChange={(e) => setNewSrc((s) => ({ ...s, name: e.target.value }))} /></label>
              <label className="sa-f">Link or note<input value={newSrc.value} placeholder="https://… or type it here" onChange={(e) => setNewSrc((s) => ({ ...s, value: e.target.value }))} /></label>
            </div>
            <div className="sa-row">
              <button type="button" className="ui-btn ui-btn--primary" disabled={addingBusy} onClick={addSource}>{addingBusy ? "Adding…" : "Add"}</button>
              <button type="button" className="ui-btn ui-btn--ghost" disabled={addingBusy} onClick={clearSource}>Cancel</button>
            </div>
          </div>
        ) : null}
        {list.rows.map((s) => (
          <div key={s.id} className="sa-src">
            <div><b>{s.name}</b><span className="sa-s">{s.value || s.type}</span></div>
            <button type="button" className="sa-q" aria-label={`Remove ${s.name}`} onClick={() => removeSource(s.id)}>Remove</button>
          </div>
        ))}
        {sources.length ? null : <div className="sa-src sa-s">Nothing yet. Your website is a good first one.</div>}
        {list.pager ? <Pager {...list.pager} /> : null}
      </div>
    </>
  );
}

// Test mode (the whole flow, nothing posted) and the account-wide default for tracked links.
function LinksTab({ extras, onChange, saver }) {
  const [edit, setEdit] = useState({}); // what was changed here and is not saved yet
  const now = { on: false, outcome: "ok", ...((extras && extras.testMode) || {}), trackLinks: Boolean(extras && extras.trackLinks) };
  const tm = { ...now, ...edit };
  const changed = Object.keys(edit).filter((k) => edit[k] !== now[k]);
  const set = (k, v) => setEdit((o) => ({ ...o, [k]: v }));
  const save = async () => {
    const body = {};
    if (changed.includes("trackLinks")) body.trackLinks = edit.trackLinks;
    const mode = Object.fromEntries(changed.filter((k) => k !== "trackLinks").map((k) => [k, edit[k]]));
    if (Object.keys(mode).length) body.testMode = mode;
    onChange(await api.saveSocialExtras(body));
    setEdit((o) => (o === edit ? {} : o));
  };
  useSaveSection(saver, "extras", { label: "Links and testing", dirty: Boolean(extras) && changed.length > 0, save, undo: () => setEdit({}),
    changes: changed.map((k) => ({ name: EXTRAS[k], from: OUTCOMES[now[k]] || sayValue(now[k]), to: OUTCOMES[edit[k]] || sayValue(edit[k]), undo: () => setEdit(({ [k]: _, ...rest }) => rest) })) });
  if (!extras) return null;
  return (
    <div className="sa-card">
      <div className="sa-set">
        <div><h2>Count clicks on links</h2>
          <p>Links in your posts are shortened{extras.shortLinkBase ? ` (${String(extras.shortLinkBase).replace(/^https?:\/\//, "")}/…)` : ""} so we can count clicks and show them in Post results. You can turn it off for any single post.</p></div>
        <Switch on={tm.trackLinks} label="Count clicks on links" onChange={(v) => set("trackLinks", v)} />
      </div>
      <div className="sa-set">
        <div><h2>Test mode</h2>
          <p>Practise the whole flow, from writing to publishing. Nothing is sent to any network, and practice posts are left out of your results.</p>
          {tm.on !== now.on ? <p style={{ color: C.warningInk, fontWeight: 600 }}>{tm.on ? "Not on yet. Approved posts still go live until you save." : "Still on until you save."}</p> : null}
          {tm.on ? (
            <label className="sa-f" style={{ marginTop: 12, maxWidth: 340 }}>What should happen when a post goes out?
              <select value={tm.outcome} onChange={(e) => set("outcome", e.target.value)}>
                {Object.entries(OUTCOMES).map(([v, t]) => <option key={v} value={v}>{t}</option>)}
              </select>
            </label>
          ) : null}
        </div>
        <Switch on={tm.on} label="Test mode" onChange={(v) => set("on", v)} />
      </div>
    </div>
  );
}

export function AccountsPage({ startTab, accounts, connecting, onConnect, onDisconnect, onMakeDefault, onAccountsChanged, showToast, profile, setProfile,
  knowledgeSources, setKnowledgeSources, extras, onExtrasChange, onOpenTheme }) {
  const saver = usePageSaver();
  const [tab, setTab] = useState((startTab && startTab.id) || "accounts");
  useEffect(() => { if (startTab) setTab(startTab.id); }, [startTab]);
  const changed = tabsWithChanges(saver.labels);
  const broken = (accounts || []).some(needsSignIn);
  const marks = { ...(broken ? { accounts: "An account needs you" } : {}), ...Object.fromEntries([...changed].map((id) => [id, "Not saved yet"])) };
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "18px clamp(14px, 2.5vw, 28px) 48px", background: C.paperSoft }}>
      <style>{pageCss}</style>
      <div className="sa">
        <PageTabs id="sa" label="Social accounts" tabs={TABS} tab={tab} setTab={setTab} marks={marks} counts={{ accounts: (accounts || []).length }} />
        <div {...tabPanel("sa", "accounts", tab)}>
          <AccountsTab accounts={accounts} connecting={connecting} onConnect={onConnect} onDisconnect={onDisconnect} onMakeDefault={onMakeDefault} onAccountsChanged={onAccountsChanged} showToast={showToast} />
        </div>
        <div {...tabPanel("sa", "pictures", tab)}><PictureSettings saver={saver} onOpenTheme={onOpenTheme} /></div>
        <div {...tabPanel("sa", "company", tab)}>
          <CompanyTab profile={profile} setProfile={setProfile} knowledgeSources={knowledgeSources} setKnowledgeSources={setKnowledgeSources} showToast={showToast} saver={saver} />
        </div>
        <div {...tabPanel("sa", "links", tab)}><LinksTab extras={extras} onChange={onExtrasChange} saver={saver} /></div>
        <SaveBar saver={saver} showToast={showToast} />
      </div>
    </div>
  );
}
