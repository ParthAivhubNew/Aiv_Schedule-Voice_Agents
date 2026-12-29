import { UpdatedAt } from "../../components/Figures";
import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Check, Copy, ExternalLink, MessageCircle, Plus, RefreshCw, Sparkles, Trash2, UserPlus } from "lucide-react";
import { Loader } from "../../app/Loader";
import { api } from "../../api/apiClient";
import { Pager } from "../../components/Pager";
import { C, HUB_PAPER } from "../../tokens";
import { KINDS, countByKind, lastChecked, problems, rememberReady, sourcesFor, splitMatches, wordList } from "./mentionWords";
import { Intro, NETWORKS, Pill, TEAL, TEAL_INK, TEAL_SOFT, card, h3, muted, text } from "./SocialConnect";
import { askYes } from "../../utils/ask";

const SIZE = 10;
const PLACES = [
  ["reddit", "r/", "Every public community", "Checked every hour"],
  ["threads", "@", "Recent public posts", "Checked every 2 hours"],
  ["x", "X", "Recent public posts", "Checked once a day"],
  ["instagram", "#", "Posts with your hashtags", "Checked every 6 hours"],
];
const STARTS = [
  ["buy", "People looking for what you sell", "What someone might write when they need you.", "Phrases, separated by commas", "e.g. recommend an accountant, need a bookkeeper"],
  ["you", "Your business name", "Reply fast to praise and complaints.", "Your name and products, separated by commas", "e.g. your business, your main product"],
  ["rival", "Your competitors", "See when their customers are unhappy.", "Competitor names, separated by commas", "e.g. two or three names"],
];
const field = { marginTop: 4, width: "100%", boxSizing: "border-box" };
const label = { ...muted, fontWeight: 600, color: C.ink, display: "block" };
const nameOf = (id) => (NETWORKS[id] || [id])[0];

function ago(ms) {
  const mins = Math.round((Date.now() - ms) / 60000);
  if (mins < 60) return `${Math.max(1, mins)} min ago`;
  if (mins < 1440) return `${Math.round(mins / 60)} h ago`;
  return new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function KindTag({ kind }) {
  if (!KINDS[kind]) return null;
  const look = { buy: [C.onAccent, TEAL], you: [TEAL_INK, TEAL_SOFT], rival: [C.ink, HUB_PAPER] }[kind];
  return <span title="From the words you chose to look for" style={{ ...text, fontSize: 11.5, fontWeight: 700, color: look[0], background: look[1], borderRadius: 99, padding: "2px 9px", width: "max-content" }}>{KINDS[kind]}</span>;
}

function StartCard({ start, words, full, onAdded, toast }) {
  const [kind, title, about, name, placeholder] = start;
  const [value, setValue] = useState(() => (words || []).join(", "));
  const [busy, setBusy] = useState("");
  const list = wordList(value);
  const add = async (e) => {
    e.preventDefault();
    setBusy("add");
    try {
      onAdded(await api.createListenTopic({ kind, name: KINDS[kind], keywords: list, sources: sourcesFor(list) }));
      setValue("");
    } catch (err) { toast(err.message || "Could not save that."); } finally { setBusy(""); }
  };
  const suggest = async () => {
    setBusy("ai");
    try { setValue((await api.suggestListenPhrases()).phrases.join(", ")); } catch (err) { toast(err.message || "Could not suggest phrases."); } finally { setBusy(""); }
  };
  return (
    <form onSubmit={add} aria-label={title} style={{ ...card, padding: 16, display: "flex", flexDirection: "column", gap: 8 }}>
      <KindTag kind={kind} />
      <div><h3 style={h3}>{title}</h3><div style={muted}>{about}</div></div>
      <label style={label}>{name}
        {kind === "buy" ? <textarea className="ui-input" rows={3} style={{ ...field, height: "auto", resize: "vertical", padding: "8px 10px" }} value={value} placeholder={placeholder} onChange={(e) => setValue(e.target.value)} />
          : <input className="ui-input" style={field} value={value} placeholder={placeholder} onChange={(e) => setValue(e.target.value)} />}
      </label>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: "auto" }}>
        <button type="submit" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!list.length || Boolean(busy) || full}>{busy === "add" ? "Looking…" : "Start looking"}</button>
        {kind === "buy" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={Boolean(busy)} title="The AI suggests phrases from what your business does" onClick={suggest}><Sparkles size={13} /> {busy === "ai" ? "Thinking…" : "Suggest phrases"}</button> : null}
      </div>
    </form>
  );
}

function Places({ states }) {
  const on = PLACES.filter(([id]) => states[id] === "on").length;
  const goAccounts = () => window.dispatchEvent(new CustomEvent("aivhub:social-goto", { detail: { page: "accounts" } }));
  return (
    <section aria-labelledby="mn-where">
      <h2 id="mn-where" style={h3}>Where we look</h2>
      <div style={{ ...muted, marginBottom: 10 }}>{on ? `${on} of ${PLACES.length} networks ${on === 1 ? "is" : "are"} on.` : "No network is on yet. You can choose what to look for now, and we start as soon as one is ready."}</div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 235px), 1fr))", gap: 12 }}>
        {PLACES.map(([id, mark, what, often]) => {
          const [name, color, soft] = NETWORKS[id];
          const state = states[id] || "soon";
          const [dot, head, note] = state === "on" ? [TEAL, "On", often] : state === "connect" ? [C.border, "Not connected", "Uses your own account."]
            : [C.warningInk, "Coming soon", id === "threads" || id === "instagram" ? "Needs approval from Meta first." : "We are setting this up for you."];
          return (
            <article key={id} style={{ ...card, borderColor: state === "on" ? TEAL : C.border, padding: 16, display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
                <span aria-hidden="true" style={{ ...text, width: 40, height: 40, borderRadius: 11, display: "grid", placeItems: "center", fontSize: 17, fontWeight: 800, flexShrink: 0, color, background: soft }}>{mark}</span>
                <div><div style={{ ...text, fontSize: 14.5, fontWeight: 700, color: C.ink }}>{name}</div><div style={muted}>{what}</div></div>
              </div>
              <div style={{ display: "flex", gap: 9, alignItems: "flex-start", borderTop: `1px solid ${C.border}`, paddingTop: 11 }}>
                <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 99, marginTop: 5, flexShrink: 0, background: dot }} />
                <div style={{ ...muted, flex: 1 }}><b style={{ color: C.ink }}>{head}</b><br />{note}</div>
                {state === "connect" ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-label={`Connect ${name}`} onClick={goAccounts}>Connect</button> : null}
              </div>
            </article>
          );
        })}
      </div>
      <div style={{ ...muted, fontSize: 12, marginTop: 10 }}>LinkedIn and Facebook are not here because they do not let any app search public posts.</div>
    </section>
  );
}

function Topic({ t, busy, onCheck, onRemove, onSaved, toast }) {
  const [edit, setEdit] = useState(null);
  const [saving, setSaving] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try { await api.saveListenTopic(t.id, edit); setEdit(null); onSaved(); } catch (err) { toast(err.message || "Could not save that."); } finally { setSaving(false); }
  };
  return (
    <section aria-label={t.name} style={{ ...card, padding: "12px 14px", display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <div style={{ flex: "1 1 260px", minWidth: 0, display: "flex", flexDirection: "column", gap: 4 }}>
          <KindTag kind={t.kind} />
          <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{t.keywords.join(", ")}</div>
          <div style={{ ...muted, fontSize: 12 }}>{t.sources.map(nameOf).join(", ")}{t.exclude.length ? ` · leaves out: ${t.exclude.join(", ")}` : ""}</div>
        </div>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={() => onCheck(t)}><RefreshCw size={13} /> {busy ? "Looking…" : "Look now"}</button>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-expanded={Boolean(edit)} onClick={() => setEdit(edit ? null : { keywords: t.keywords.join(", "), exclude: t.exclude.join(", "), sources: t.sources })}>Edit</button>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={`Stop looking for ${t.name}`} title="Stop looking for this" onClick={() => onRemove(t)}><Trash2 size={13} /></button>
      </div>
      {edit ? (
        <form onSubmit={save} aria-label={`Edit ${t.name}`} style={{ display: "flex", flexDirection: "column", gap: 10, borderTop: `1px solid ${C.border}`, paddingTop: 10 }}>
          <label style={label}>Words or phrases, separated by commas<input className="ui-input" style={field} required value={edit.keywords} onChange={(e) => setEdit({ ...edit, keywords: e.target.value })} /></label>
          <label style={label}>Leave out posts that mention (optional)<input className="ui-input" style={field} value={edit.exclude} placeholder="e.g. jobs, hiring" onChange={(e) => setEdit({ ...edit, exclude: e.target.value })} /></label>
          <fieldset style={{ border: "none", margin: 0, padding: 0, display: "flex", gap: 14, flexWrap: "wrap" }}>
            <legend style={{ ...label, marginBottom: 4 }}>Where</legend>
            {PLACES.map(([id]) => (
              <label key={id} style={{ ...text, fontSize: 13, display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                <input type="checkbox" style={{ accentColor: TEAL }} checked={edit.sources.includes(id)} onChange={(e) => setEdit({ ...edit, sources: e.target.checked ? [...edit.sources, id] : edit.sources.filter((s) => s !== id) })} /> {nameOf(id)}
              </label>
            ))}
          </fieldset>
          <div><button type="submit" className="ui-btn ui-btn--primary ui-btn--sm" disabled={saving || !edit.sources.length}>{saving ? "Saving…" : "Save"}</button></div>
        </form>
      ) : null}
    </section>
  );
}

function Reply({ m, onUsed, toast }) {
  const [value, setValue] = useState(null);
  const write = useCallback(async () => {
    setValue(null);
    try { setValue((await api.suggestMentionReply(m.id)).reply); } catch (err) { setValue(""); toast(err.message || "The AI could not write a reply."); }
  }, [m.id, toast]);
  useEffect(() => { write(); }, []); // once, when the reply opens
  const copy = () => {
    navigator.clipboard.writeText(value).then(() => toast(m.url ? `Reply copied. Paste it on ${nameOf(m.source)}.` : "Reply copied."), () => toast("Could not copy it. Select the text and copy it yourself."));
    onUsed();
  };
  if (value === null) return <Loader compact label="Writing a reply" />;
  return (
    <div style={{ background: HUB_PAPER, borderRadius: 10, padding: 10, display: "flex", flexDirection: "column", gap: 8 }}>
      <label style={label}>Suggested reply<textarea className="ui-input" rows={4} style={{ ...field, height: "auto", resize: "vertical", padding: "8px 10px", fontWeight: 400 }} value={value} placeholder="Write your reply here" onChange={(e) => setValue(e.target.value)} /></label>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        {value.trim() ? (m.url ? <a className="ui-btn ui-btn--primary ui-btn--sm" style={{ textDecoration: "none" }} href={m.url} target="_blank" rel="noreferrer" onClick={copy}><Copy size={13} /> Copy and open on {nameOf(m.source)}</a>
          : <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={copy}><Copy size={13} /> Copy</button>) : null}
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={write}><RefreshCw size={13} /> Write another</button>
        <span style={{ ...muted, fontSize: 12 }}>Check it first. Nothing is sent for you.</span>
      </div>
    </div>
  );
}

function Mention({ m, topic, busy, onMark, onLead, toast }) {
  const [replying, setReplying] = useState(false);
  const words = (topic && topic.keywords) || [];
  const marked = (s) => splitMatches(s, words).map(([part, hit], i) => (hit ? <mark key={i} style={{ background: TEAL_SOFT, color: "inherit", borderRadius: 3, padding: "0 2px" }}>{part}</mark> : part));
  const network = nameOf(m.source);
  return (
    <article style={{ ...card, padding: 14, display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 8px", alignItems: "center" }}>
        <KindTag kind={topic && topic.kind} />
        {m.author ? (m.authorUrl ? <a href={m.authorUrl} target="_blank" rel="noreferrer" className="ui-link" style={{ ...text, fontSize: 13, fontWeight: 700 }}>{m.author}</a> : <b style={{ ...text, fontSize: 13 }}>{m.author}</b>) : null}
        <span style={muted}>{[network, m.where, ago(Date.parse(m.postedAt || m.foundAt)), m.score != null ? `${m.score.toLocaleString("en-GB")} ${m.source === "reddit" ? "points" : "likes"}` : ""].filter(Boolean).join(" · ")}</span>
      </div>
      {m.title ? <div style={{ ...text, fontSize: 14, fontWeight: 700, color: C.ink, overflowWrap: "anywhere" }}>{marked(m.title)}</div> : null}
      {m.text ? <div style={{ ...text, fontSize: 13.5, lineHeight: 1.5, color: C.ink, whiteSpace: "pre-wrap", overflowWrap: "anywhere", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 4, WebkitBoxOrient: "vertical" }}>{marked(m.text)}</div> : null}
      {replying ? <Reply m={m} toast={toast} onUsed={() => { if (m.status === "new") onMark([m.id], "seen", true); }} /> : null}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <button type="button" className={`ui-btn ui-btn--sm ${replying ? "ui-btn--secondary" : "ui-btn--primary"}`} aria-expanded={replying} onClick={() => setReplying(!replying)}><MessageCircle size={13} /> {replying ? "Close reply" : "Write a reply"}</button>
        {m.author ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={Boolean(m.leadId) || busy} onClick={() => onLead(m)}><UserPlus size={13} /> {m.leadId ? "In your leads" : busy ? "Adding…" : "Add to leads"}</button> : null}
        {m.url ? <a className="ui-btn ui-btn--secondary ui-btn--sm" style={{ textDecoration: "none" }} href={m.url} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Open on {network}</a> : null}
        {m.status === "new" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onMark([m.id], "seen")}><Check size={13} /> Mark as read</button> : null}
        {m.status === "ignored" ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onMark([m.id], "new")}>Put back</button>
          : <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onMark([m.id], "ignored")}>Not useful</button>}
      </div>
    </article>
  );
}

const DONE = { seen: "Marked as read.", ignored: "Moved to Not useful.", new: "Put back." };
const EMPTY = { new: "Nothing new right now. We keep checking, and new posts appear here.", "": "Nothing found yet. We keep checking, and new posts appear here.", ignored: "Nothing here. Posts you mark as not useful are kept here." };

export function ListeningPage({ showToast }) {
  const [over, setOver] = useState(null);
  const [failed, setFailed] = useState(false);
  const [found, setFound] = useState(null);
  const [kind, setKind] = useState("all");
  const [status, setStatus] = useState("new");
  const [page, setPage] = useState(1);
  const [setup, setSetup] = useState(false);
  const [busy, setBusy] = useState("");

  const loadTopics = useCallback(() => api.getListening().then((d) => { setOver(d); rememberReady(d.ready); setFailed(false); }).catch(() => setFailed(true)), []);
  const loadMentions = useCallback(() => api.getMentions({ kind: kind === "all" ? "" : kind, status, limit: SIZE, offset: (page - 1) * SIZE })
    .then((d) => { if (!d.mentions.length && page > 1) setPage(Math.max(1, Math.ceil(d.total / SIZE))); else setFound(d); setFailed(false); }).catch(() => setFailed(true)), [kind, status, page]);
  useEffect(() => { loadTopics(); }, [loadTopics]);
  useEffect(() => { loadMentions(); }, [loadMentions]);
  const reload = () => Promise.all([loadTopics(), loadMentions()]);

  const run = async (key, fn, fallback) => {
    setBusy(key);
    try { await fn(); } catch (e) { showToast(e.message || fallback); } finally { setBusy(""); }
  };
  const mark = (ids, s, quiet) => run("", async () => {
    await api.markMentions(ids, s);
    if (quiet) { setFound((f) => ({ ...f, mentions: f.mentions.map((m) => (ids.includes(m.id) ? { ...m, status: s } : m)) })); return; }
    showToast(DONE[s]);
    await loadMentions();
  }, "Could not update that.");
  const markAll = () => run("all", async () => {
    const r = await api.markAllMentions({ kind: kind === "all" ? "" : kind, fromStatus: "new" }, "seen");
    showToast(`${(r.updated || 0).toLocaleString("en-GB")} marked as read.`);
    setPage(1);
    await loadMentions();
  }, "Could not update them.");
  const toLeads = (m) => run(m.id, async () => {
    const r = await api.mentionsToLeads([m.id]);
    showToast(r.added ? `Added to the “${r.list.name}” list in Leads.` : "Already in your leads.");
    setFound((f) => ({ ...f, mentions: f.mentions.map((x) => (x.id === m.id ? { ...x, leadId: "yes", status: "seen" } : x)) }));
  }, "Could not add them to your leads.");
  const check = (t) => run(t.id, async () => {
    const r = await api.checkListenTopic(t.id);
    showToast(r.found ? `Found ${r.found} new post${r.found === 1 ? "" : "s"}.` : "Nothing new yet.");
    await reload();
  }, "The search did not run.");
  const remove = async (t) => {
    if (!(await askYes(`Stop looking for “${t.keywords.join(", ")}” and delete what it found?`))) return;
    run(t.id, async () => { await api.deleteListenTopic(t.id); showToast("Stopped looking for that."); await reload(); }, "Could not remove it.");
  };

  const topics = (over && over.topics) || [];
  const states = (over && over.states) || {};
  const anyOn = Object.values(states).includes("on");
  const added = (r) => {
    showToast(r.found ? `Found ${r.found} post${r.found === 1 ? "" : "s"}.` : anyOn ? "Saved. New posts appear here as they are found." : "Saved. We start as soon as a network is ready.");
    if (r.found) setSetup(false); else setSetup(true);
    setPage(1);
    reload();
  };
  const shell = (children) => <div style={{ padding: "22px 28px 48px", background: HUB_PAPER }}><div style={{ maxWidth: 1320, margin: "0 auto", display: "flex", flexDirection: "column", gap: 16 }}>{children}</div></div>;
  if (failed && (!over || !found)) return shell(<div style={{ ...card, ...muted, padding: 16 }}>Could not load your mentions. <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={reload}>Try again</button></div>);
  if (!over || !found) return shell(<Loader compact label="Loading" />);

  if (setup || !topics.length) {
    const full = topics.length >= (over.maxTopics || 20);
    const starters = over.starters || {};
    return shell(
      <>
        <Intro title="Find people who are talking about you, or looking for what you sell" about="Tell us what to look for. New public posts appear here, and you can reply to them or add the person to your leads.">
          {topics.length ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setSetup(false)}>Back to mentions</button> : null}
        </Intro>
        {topics.length ? (
          <section style={{ display: "flex", flexDirection: "column", gap: 10 }} aria-labelledby="mn-what">
            <h2 id="mn-what" style={h3}>What we look for <span style={{ ...muted, fontWeight: 400 }}>· {topics.length} of {over.maxTopics}</span></h2>
            {topics.map((t) => <Topic key={t.id} t={t} busy={busy === t.id} onCheck={check} onRemove={remove} onSaved={() => { showToast("Saved."); reload(); }} toast={showToast} />)}
          </section>
        ) : null}
        <section aria-label="Add something to look for">
          {topics.length ? <h2 style={{ ...h3, marginBottom: 10 }}>{full ? "You have reached the limit. Remove one to add another." : "Look for something else"}</h2> : null}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 270px), 1fr))", gap: 12 }}>
            {STARTS.map((s) => <StartCard key={s[0]} start={s} words={topics.some((t) => t.kind === s[0]) ? [] : starters[s[0]]} full={full} onAdded={added} toast={showToast} />)}
          </div>
        </section>
        <Places states={states} />
      </>,
    );
  }

  const counts = countByKind(found.byTopic, topics);
  const byId = Object.fromEntries(topics.map((t) => [t.id, t]));
  const checked = lastChecked(topics, states);
  const issues = problems(topics, states);
  return shell(
    <>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <div role="group" aria-label="Kind" style={{ display: "flex", gap: 6, flexWrap: "wrap", flex: "1 1 320px" }}>
          {[["all", "All"], ...Object.entries(KINDS)].map(([k, l]) => <Pill key={k} on={kind === k} onClick={() => { setKind(k); setPage(1); }}>{l} {counts[k].toLocaleString("en-GB")}</Pill>)}
        </div>
        {status === "new" && found.total ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy === "all"} onClick={markAll}><Check size={13} /> {busy === "all" ? "Marking…" : "Mark all as read"}</button> : null}
        <select className="ui-input" aria-label="Show" style={{ width: "auto", height: 32 }} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="new">New</option><option value="">All</option><option value="ignored">Not useful</option>
        </select>
        <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setSetup(true)}><Plus size={13} /> What we look for ({topics.length})</button>
      </div>
      {anyOn ? <UpdatedAt at={checked} /> : <div style={muted}>No network is on yet, so nothing can be found. We start as soon as one is ready.</div>}
      {issues.map((e) => <div key={e} style={{ ...muted, color: C.warningInk, display: "flex", gap: 6 }}><AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" /> {e}</div>)}
      {found.mentions.map((m) => <Mention key={m.id} m={m} topic={byId[m.topicId]} busy={busy === m.id} onMark={mark} onLead={toLeads} toast={showToast} />)}
      {!found.mentions.length ? <div style={{ ...card, ...muted, padding: 26, textAlign: "center", borderStyle: "dashed" }}>{EMPTY[status]}</div> : null}
      {found.total > SIZE ? <Pager page={page} size={SIZE} total={found.total} pageable={Infinity} shown={found.mentions.length} onPage={setPage} unit="Posts" /> : null}
    </>,
  );
}
