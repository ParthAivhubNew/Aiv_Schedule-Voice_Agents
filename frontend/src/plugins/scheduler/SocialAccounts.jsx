import React, { useEffect, useRef, useState } from "react";
import { api } from "../../api/apiClient";
import { useBrand } from "../../brand/BrandContext";
import { Pager } from "../../components/Pager";
import { C, FONT_BODY } from "../../tokens";
import { networkCards, needsSignIn, tabsWithChanges } from "./accountRows";
import { usePaged } from "./commentCounts";
import { SaveBar, usePageSaver, useSaveSection } from "./PageSaver";
import { priBtn, secBtn } from "./ScheduleWindow";
import { NETWORKS } from "./SocialConnect";
import { PictureSettings } from "./SocialPictures";
import { plainError } from "./SocialResults";
import { networksLimited, RULE_NOTES } from "./socialRulesUi";
import { askYes } from "../../utils/ask";

const MARKS = { linkedin: "in", x: "X", facebook: "f", instagram: "Ig", threads: "@", reddit: "r/", telegram: "tg" };
const TABS = [["accounts", "Accounts"], ["pictures", "AI pictures"], ["company", "Your company"], ["links", "Links and testing"]];

const css = `
.sa{container-type:inline-size;max-width:1080px;margin:0 auto;font:13px/1.45 ${FONT_BODY};color:${C.ink}}
.sa h2{font-size:15px;font-weight:700;margin:0;color:${C.ink}}.sa-s{color:${C.slate};font-size:12.5px;line-height:1.45}.sa p{margin:0}
.sa-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.sa-between{justify-content:space-between}
.sa-card{background:${C.surface};border:1px solid ${C.border};border-radius:14px}.sa-pad{padding:18px}
.sa-tabs{display:flex;gap:4px;border-bottom:1px solid ${C.border};overflow-x:auto;margin-bottom:16px}
.sa-tab{all:unset;cursor:pointer;padding:10px 14px;font-weight:600;font-size:13.5px;color:${C.slate};white-space:nowrap;border-radius:8px 8px 0 0;display:flex;gap:7px;align-items:center}
.sa-tab[aria-selected=true]{color:${C.teal};background:${C.tealSoft}}.sa-tab i{width:7px;height:7px;border-radius:9px;background:${C.amber}}
.sa-panel{display:grid;gap:16px;margin-bottom:22px}.sa-panel[hidden]{display:none}
:is(.sa-tab,.sa-look,.sa-shape,.sa-switch,.sa-seg button,.sa-q):focus-visible{outline:2px solid ${C.teal};outline-offset:2px}
.sa-badge{width:40px;height:40px;border-radius:11px;display:grid;place-items:center;font-size:15px;font-weight:800;flex:none}
.sa-acc{display:grid;grid-template-columns:40px minmax(0,1.5fr) minmax(0,1fr) auto;gap:14px;align-items:center;padding:13px 16px}.sa-acc+.sa-acc{border-top:1px solid ${C.border}}
.sa-acc b{font-size:14px;overflow-wrap:anywhere}.sa-acts{display:flex;gap:2px;justify-content:flex-end;align-items:center;flex-wrap:wrap;width:210px}
.sa-state{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:12.5px;color:${C.teal}}.sa-state:before{content:"";width:8px;height:8px;border-radius:9px;background:currentColor}.sa-state.bad{color:${C.warningInk}}
.sa-tag{font-size:11px;font-weight:700;border-radius:99px;padding:2px 8px;background:${C.tealSoft};color:${C.teal};margin-left:6px}
.sa-q{all:unset;cursor:pointer;font-weight:600;font-size:12.5px;color:${C.slate};padding:6px 8px;border-radius:6px}.sa-q:hover{color:${C.teal};background:${C.paper}}
.sa-fix{background:${C.amberSoft};border:1px solid ${C.amber};border-radius:12px;padding:12px 14px}.sa-fix>span{flex:1 1 260px}
.sa-nets{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:10px;margin-top:10px}.sa-net{display:flex;gap:12px;align-items:center;padding:12px 14px}.sa-net>div{flex:1;min-width:0}.sa-net b{display:block;font-size:13.5px}
.sa-pics{display:grid;grid-template-columns:minmax(0,1fr) 268px;gap:16px;align-items:start}
.sa-looks{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px;margin-top:10px}
.sa-look{all:unset;cursor:pointer;box-sizing:border-box;border:1.5px solid ${C.border};border-radius:12px;overflow:hidden;background:${C.surface};display:flex;flex-direction:column}
.sa-look img,.sa-look .sa-own{display:grid;place-items:center;width:100%;aspect-ratio:3/2;object-fit:cover;background:${C.paper};color:${C.slate}}
.sa-look>span:last-child{padding:8px 10px}.sa-look b,.sa-shape b{display:block;font-size:12.5px}.sa-look small,.sa-shape small{color:${C.slate};font-size:11.5px}
.sa-look[aria-pressed=true],.sa-shape[aria-pressed=true]{border-color:${C.teal};box-shadow:0 0 0 1.5px ${C.teal}}
.sa-shapes{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:10px}
.sa-shape{all:unset;cursor:pointer;box-sizing:border-box;border:1.5px solid ${C.border};border-radius:12px;padding:12px 8px;display:grid;justify-items:center;text-align:center}
.sa-shape em{height:46px;display:grid;place-items:center;margin-bottom:6px}.sa-shape em i{display:block;border-radius:4px;background:${C.border}}.sa-shape[aria-pressed=true] em i{background:${C.teal}}
.sa-seg{display:inline-flex;gap:3px;padding:3px;border:1px solid ${C.border};border-radius:9px}.sa-seg button{all:unset;cursor:pointer;padding:6px 14px;border-radius:7px;font-weight:600;color:${C.slate}}.sa-seg button[aria-pressed=true]{background:${C.tealSoft};color:${C.teal}}
.sa-prev{position:sticky;top:0}.sa-frame{height:300px;display:grid;place-items:center;background:${C.paper};border-radius:10px;margin:10px 0}.sa-frame>div{overflow:hidden;border-radius:8px;box-shadow:0 6px 20px rgba(15,23,42,.18);background:${C.surface};display:grid;place-items:center;color:${C.slate}}.sa-frame img{width:100%;height:100%;object-fit:cover;display:block}
.sa-set{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px;padding:18px;align-items:start}.sa-set+.sa-set{border-top:1px solid ${C.border}}.sa-set p{margin-top:3px;color:${C.slate};max-width:62ch}
.sa-switch{all:unset;cursor:pointer;width:42px;height:24px;border-radius:99px;background:${C.slateLight};position:relative}.sa-switch:after{content:"";position:absolute;width:18px;height:18px;border-radius:99px;background:${C.surface};top:3px;left:3px;transition:left .15s}.sa-switch[aria-checked=true]{background:${C.teal}}.sa-switch[aria-checked=true]:after{left:21px}
.sa-f{display:grid;gap:4px;font-weight:600;min-width:0}.sa-f small{font-weight:400;color:${C.slate}}.sa-f :is(input,textarea,select){width:100%;box-sizing:border-box;border:1px solid ${C.border};border-radius:8px;padding:9px 11px;background:${C.surface};color:${C.ink};font:400 13px/1.45 ${FONT_BODY}}.sa-f textarea{resize:vertical}
.sa-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px;align-items:start}
.sa-src{display:flex;gap:12px;align-items:center;padding:11px 16px;border-top:1px solid ${C.border}}.sa-src>div{flex:1;min-width:0;overflow-wrap:anywhere}.sa-src b{display:block}
@container (max-width:660px){.sa-pics{grid-template-columns:minmax(0,1fr)}.sa-prev{position:static}.sa-frame{height:240px}}
@container (max-width:620px){.sa-acc{grid-template-columns:40px minmax(0,1fr)}.sa-acc>:nth-child(n+3){grid-column:2}.sa-acts{justify-content:flex-start;width:auto;margin-left:-8px}.sa-shapes{grid-template-columns:repeat(2,minmax(0,1fr))}.sa-looks{grid-template-columns:repeat(2,minmax(0,1fr))}}
`;

function Badge({ id }) {
  const [, color, soft] = NETWORKS[id] || ["", C.slate, C.paper];
  return <span className="sa-badge" style={{ color, background: soft }} aria-hidden="true">{MARKS[id] || "?"}</span>;
}

function Switch({ on, label, onChange }) {
  return <button type="button" role="switch" className="sa-switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)} />;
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

const PROFILE_KEYS = ["name", "pitch", "industry", "website", "social", "tone"];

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
  useSaveSection(saver, "company", {
    label: "Your company", dirty: PROFILE_KEYS.some((k) => (draft[k] || "") !== (base[k] || "")), save: saveProfile, undo: () => setEdit({}),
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
  useSaveSection(saver, "source", { label: "New page or note", dirty: Boolean(newSrc.name.trim() || newSrc.value.trim()), save: saveSource, undo: clearSource });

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
  useSaveSection(saver, "extras", { label: "Links and testing", dirty: Boolean(extras) && changed.length > 0, save, undo: () => setEdit({}) });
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
                <option value="ok">It posts (pretend)</option>
                <option value="login">The network refuses the login</option>
                <option value="busy">The network is busy (tests automatic retries)</option>
                <option value="refused">The network refuses the post</option>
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
  const tabsRef = useRef(null);
  const onKey = (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = TABS[(TABS.findIndex((t) => t[0] === tab) + step + TABS.length) % TABS.length][0];
    setTab(next);
    const el = tabsRef.current && tabsRef.current.querySelector(`#sa-tab-${next}`);
    if (el) el.focus();
  };
  const panel = (id) => ({ role: "tabpanel", id: `sa-panel-${id}`, "aria-labelledby": `sa-tab-${id}`, className: "sa-panel", hidden: tab !== id });
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "18px clamp(14px, 2.5vw, 28px) 48px", background: C.paperSoft }}>
      <style>{css}</style>
      <div className="sa">
        <div className="sa-tabs" role="tablist" aria-label="Social accounts" ref={tabsRef} onKeyDown={onKey}>
          {TABS.map(([id, name]) => {
            const why = changed.has(id) ? "not saved" : id === "accounts" && broken ? "needs you" : "";
            return (
              <button key={id} type="button" role="tab" id={`sa-tab-${id}`} aria-controls={`sa-panel-${id}`} aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} className="sa-tab" onClick={() => setTab(id)}>
                {name}{id === "accounts" && (accounts || []).length ? <span className="sa-s">{accounts.length}</span> : null}{why ? <i role="img" aria-label={why} title={why === "not saved" ? "Not saved yet" : "An account needs you"} /> : null}
              </button>
            );
          })}
        </div>
        <div {...panel("accounts")}>
          <AccountsTab accounts={accounts} connecting={connecting} onConnect={onConnect} onDisconnect={onDisconnect} onMakeDefault={onMakeDefault} onAccountsChanged={onAccountsChanged} showToast={showToast} />
        </div>
        <div {...panel("pictures")}><PictureSettings saver={saver} onOpenTheme={onOpenTheme} /></div>
        <div {...panel("company")}>
          <CompanyTab profile={profile} setProfile={setProfile} knowledgeSources={knowledgeSources} setKnowledgeSources={setKnowledgeSources} showToast={showToast} saver={saver} />
        </div>
        <div {...panel("links")}><LinksTab extras={extras} onChange={onExtrasChange} saver={saver} /></div>
        <SaveBar saver={saver} showToast={showToast} />
      </div>
    </div>
  );
}
