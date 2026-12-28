import React, { useEffect, useState } from "react";
import { Building2, CalendarDays, MapPin, MessageCircle, RefreshCw, Sparkles, TrendingUp, Users } from "lucide-react";
import { Loader } from "../../app/Loader";
import { api } from "../../api/apiClient";
import { Pager } from "../../components/Pager";
import { useConnection } from "../../hooks/useConnections";
import { C } from "../../tokens";
import { usePaged } from "./commentCounts";
import { SOURCES, ideaCards } from "./ideaCards";
import { Intro, Locked, Pill, TEAL, TEAL_INK, TEAL_SOFT, card, h3, muted, text, when } from "./SocialConnect";

const ICONS = { sector: Building2, best: TrendingUp, calls: MessageCircle, town: MapPin };

function aiNote(ai) {
  if (ai && ai.started) return "The AI is writing it. It is usually ready in a minute or two.";
  return ai && ai.why ? `The AI did not start: ${ai.why} The draft has a starting text you can edit.` : "It has a starting text you can edit.";
}

function Made({ ai, onOpen }) {
  return (
    <div role="status" style={{ ...text, fontSize: 12.5, color: C.ink, background: TEAL_SOFT, borderRadius: 9, padding: "8px 10px", marginTop: "auto" }}>
      <b style={{ color: TEAL_INK }}>Draft made.</b> {aiNote(ai)}{" "}
      <button type="button" onClick={onOpen} style={{ ...text, border: "none", background: "none", padding: 0, cursor: "pointer", fontSize: 12.5, fontWeight: 700, color: TEAL_INK, textDecoration: "underline" }}>Open Posts to approve</button>
    </div>
  );
}

function Card({ idea, busy, made, onDraft, onOpen }) {
  const [at, setAt] = useState(0);
  const Icon = ICONS[idea.source];
  const title = (made && made.title) || idea.titles[at % idea.titles.length];
  return (
    <article style={{ ...card, padding: 16, display: "flex", flexDirection: "column", gap: 7 }}>
      <span style={{ ...text, display: "inline-flex", alignItems: "center", gap: 7, fontSize: 12, fontWeight: 600, color: TEAL_INK }}><Icon size={15} color={TEAL} aria-hidden="true" /> {idea.tag}</span>
      <h3 style={{ ...h3, lineHeight: 1.35, overflowWrap: "anywhere" }}>{title}</h3>
      <div style={{ ...muted, fontSize: 12.5 }}>{idea.why}</div>
      {made ? <Made ai={made} onOpen={onOpen} /> : (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginTop: "auto", paddingTop: 6 }}>
          <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy} onClick={() => onDraft(idea, title)}><Sparkles size={13} /> {busy ? "Making…" : "Write a draft"}</button>
          {idea.titles.length > 1 ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} title="Show another headline for this idea" onClick={() => setAt(at + 1)}><RefreshCw size={13} /> Another idea</button> : null}
        </div>
      )}
    </article>
  );
}

function EventForm({ events, busy, onMake }) {
  const [ev, setEv] = useState({ slug: "", when: "" });
  const label = { ...muted, fontWeight: 600, color: C.ink, display: "flex", flexDirection: "column", flex: "1 1 200px" };
  return (
    <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
      <label style={label}>Event
        <select className="ui-input" style={{ marginTop: 4, width: "100%" }} value={ev.slug} onChange={(e) => setEv({ ...ev, slug: e.target.value })}>
          <option value="">Your longest event</option>
          {(events || []).map((t) => <option key={t.slug || t.id} value={t.slug}>{t.title}</option>)}
        </select>
      </label>
      <label style={label}>When (optional)
        <input className="ui-input" style={{ marginTop: 4, width: "100%" }} placeholder="e.g. every Tuesday in January" maxLength={80} value={ev.when} onChange={(e) => setEv({ ...ev, when: e.target.value })} />
      </label>
      <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy} onClick={() => onMake(ev)}><Sparkles size={13} /> {busy ? "Making…" : "Write the event post"}</button>
    </div>
  );
}

function Meetings({ meetings, busy, onMake }) {
  const { rows, pager } = usePaged(meetings || [], 5);
  if (!meetings) return <Loader compact label="Loading" />;
  if (!meetings.length) return <div style={muted}>No recent meetings yet.</div>;
  return (
    <div>
      {rows.map((m) => (
        <div key={m.id} style={{ display: "flex", gap: 10, alignItems: "center", padding: "8px 0", borderTop: `1px solid ${C.border}` }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{m.prospect || "A meeting"}</div>
            {m.date ? <div style={{ ...muted, fontSize: 12 }}>Met {when(m.date + "T12:00:00")}</div> : null}
          </div>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy === m.id} onClick={() => onMake(m.id)}><Sparkles size={13} /> {busy === m.id ? "Making…" : "Write a thank-you"}</button>
        </div>
      ))}
      {pager ? <Pager {...pager} /> : null}
    </div>
  );
}

function noCallIdeas(o) {
  const start = o.calls ? `Looked at ${o.calls} call${o.calls === 1 ? "" : "s"} from the last ${o.days} days. ` : "No calls yet. ";
  const found = !o.calls ? "" : !o.talked ? "In none of them did the other person say anything, so there is nothing to learn from yet. "
    : `${o.talked} had a real conversation, but none raised a common doubt such as price, timing or trust. `;
  return `${start}${found}Ideas appear here as soon as one is heard on a call.`;
}

export function PostIdeas({ toast, onDrafted, onOpenApprovals }) {
  const topics = useConnection("social_audience");
  const voice = useConnection("objections_to_posts");
  const eventPost = useConnection("event_post");
  const [ideas, setIdeas] = useState(null);
  const [objections, setObjections] = useState(null);
  const [times, setTimes] = useState([]);
  const [events, setEvents] = useState(null);
  const [meetings, setMeetings] = useState(null);
  const [busy, setBusy] = useState("");
  const [made, setMade] = useState({});
  const [source, setSource] = useState("all");
  const [extra, setExtra] = useState("");
  useEffect(() => { if (topics.available) api.getTopicIdeas().then((r) => setIdeas(r.ideas)).catch(() => setIdeas([])); }, [topics.available]);
  useEffect(() => {
    if (!voice.available) return;
    api.getObjections().then(setObjections).catch(() => setObjections({ objections: [], calls: 0 }));
    api.getBestTimes().then((r) => setTimes(r.suggestions || [])).catch(() => setTimes([]));
    api.getCalcomEventTypes().then((r) => setEvents(Array.isArray(r) ? r : r.eventTypes || [])).catch(() => setEvents([]));
    api.getMeetings().then((r) => setMeetings((r || []).filter((m) => !/health check|test/i.test(m.prospect || "")))).catch(() => setMeetings([]));
  }, [voice.available]);

  // Every idea becomes a real draft in Posts to approve; the AI then writes it, which takes a minute or two.
  const make = async (key, fn, title = "") => {
    setBusy(key);
    try {
      const r = await fn();
      setMade((m) => ({ ...m, [key]: { started: false, ...(r && r.ai), title } }));
      if (onDrafted) onDrafted();
    } catch (e) { toast(e.message || "Couldn't make the draft."); } finally { setBusy(""); }
  };
  const draft = (idea, title) => make(idea.key, () => (idea.objection ? api.makeObjectionPost(idea.objection) : api.makeTopicPost(title, idea.why, idea.postId)), title);

  const cards = ideaCards(ideas, objections && objections.objections);
  const loading = topics.loading || voice.loading || (topics.available && !ideas) || (voice.available && !objections);
  const sources = SOURCES.map(([k, l]) => [k, l, cards.filter((c) => c.source === k).length]).filter(([k, , n]) => n || (k === "calls" && voice.available));
  const listed = usePaged(source === "all" ? cards : cards.filter((c) => c.source === source), 6);
  const open = (k) => { setExtra(extra === k ? "" : k); setMade((m) => ({ ...m, extra: undefined })); };
  const makeExtra = (key, fn) => make(key, async () => { const r = await fn(); setMade((m) => ({ ...m, extra: (r && r.ai) || { started: false } })); return r; });
  return (
    <>
      <Intro title="Not sure what to post next?" about="Pick an idea and the AI writes a draft. It waits under “Posts to approve”, and nothing goes out until you approve it. Ideas change every day.">
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {eventPost.available ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-expanded={extra === "event"} onClick={() => open("event")}><CalendarDays size={13} /> Announce an event</button> : null}
          {voice.available ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-expanded={extra === "thanks"} onClick={() => open("thanks")}><Users size={13} /> Thank someone after a meeting</button> : null}
        </div>
      </Intro>
      {extra ? (
        <section aria-label={extra === "event" ? "Announce an event" : "Thank someone after a meeting"} style={{ ...card, borderColor: TEAL, padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
          <div>
            <h2 style={h3}>{extra === "event" ? "Announce an event" : "Thank someone after a meeting"}</h2>
            <div style={muted}>{extra === "event" ? "A post with a sign-up link to one of your booking events, so people can book straight from it." : "A short thank-you post. It never names anyone; add a name only if they have said you may."}</div>
          </div>
          {extra === "event" ? <EventForm events={events} busy={busy === "event"} onMake={(ev) => makeExtra("event", () => api.makeEventPost(ev))} />
            : <Meetings meetings={meetings} busy={busy} onMake={(id) => makeExtra(id, () => api.makeRecapPost(id, false))} />}
          {made.extra ? <Made ai={made.extra} onOpen={onOpenApprovals} /> : null}
        </section>
      ) : null}
      <Locked link="social_audience" what="Ideas from your saved companies" />
      <Locked link="objections_to_posts" what="Ideas from your calls, event posts and thank-you posts" />
      {loading ? <Loader compact label="Loading" /> : (
        <>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            {cards.length ? (
              <div role="group" aria-label="Where ideas come from" style={{ display: "flex", gap: 6, flexWrap: "wrap", flex: "1 1 300px" }}>
                {[["all", "All ideas", cards.length], ...sources].map(([k, label, n]) => <Pill key={k} on={source === k} onClick={() => { setSource(k); listed.setPage(1); }}>{label} {n}</Pill>)}
              </div>
            ) : null}
            {times.length ? <span style={muted} title="These do not clash with your meetings">Good times to post: <b style={{ color: C.ink }}>{times.slice(0, 3).map((s) => `${s.day.slice(0, 3)} ${s.time}`).join(", ")}</b></span> : null}
          </div>
          {listed.rows.length ? (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 310px), 1fr))", gap: 12 }}>
              {listed.rows.map((c) => <Card key={c.key} idea={c} busy={busy === c.key} made={made[c.key]} onDraft={draft} onOpen={onOpenApprovals} />)}
            </div>
          ) : (
            <div style={{ ...card, ...muted, padding: 22, textAlign: "center", borderStyle: "dashed" }}>
              {source === "calls" ? noCallIdeas(objections) : "No ideas yet. Save companies in Leads with an industry and a town, and ideas appear here."}
            </div>
          )}
          {listed.pager ? <Pager {...listed.pager} unit="Ideas" /> : null}
        </>
      )}
    </>
  );
}
