import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Loader, Dotted } from "../../app/Loader";
import { CalendarDays, ChevronDown, Lightbulb, Lock, Mail, Phone, RefreshCw, UserPlus, Users } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY, FONT_DISPLAY, HUB_PAPER } from "../../tokens";
import { missingNames, openPlans, useConnection } from "../../hooks/useConnections";
import { CallDialog } from "../leadgen/CallFlow";
import { pagePicked, togglePage } from "../../components/bulkSelect";
import { Pager } from "../../components/Pager";
import { PostIdeas } from "./PostIdeas";
import { filterPosts, newComments, peopleIn, peopleWord, readSeen, saveSeen, sharesComments, usePaged } from "./commentCounts";

// Social working with Leads and Voice: who engaged with a post (and turning them into leads), a booking link that credits
// meetings to a post, sharing a post with a list, and post ideas from your leads and your calls.

// Social's own colours (the same teal the sidebar and buttons use).
export const TEAL = "#0C8C7D";
export const TEAL_SOFT = "#E4F5F2";
export const TEAL_INK = "#065F54";
const ENGAGER_CAP = 500; // the most the server lists per post, and the most one "add to leads" takes
export const NETWORKS = {
  linkedin: ["LinkedIn", "#0A66C2", "#E8F1FA"], x: ["X", "#111827", "#EFEFEF"], facebook: ["Facebook", "#1877F2", "#E7F0FE"],
  instagram: ["Instagram", "#C13584", "#FDECF5"], threads: ["Threads", "#000000", "#F4F4F5"], reddit: ["Reddit", "#D93A00", "#FFF0E8"],
  telegram: ["Telegram", "#229ED9", "#E8F5FC"],
};

export const text = { fontFamily: FONT_BODY };
export const muted = { ...text, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
export const card = { background: C.surface, border: `1px solid ${C.border}`, borderRadius: 14 };
export const h3 = { fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 15, color: C.ink, margin: 0 };

export function when(iso) {
  if (!iso) return "";
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z");
  return isNaN(d) ? "" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function NetworkChip({ id }) {
  const [name, color, soft] = NETWORKS[String(id || "").toLowerCase()] || [id, C.slate, HUB_PAPER];
  return <span style={{ fontSize: 11, fontWeight: 700, color, background: soft, borderRadius: 99, padding: "2px 8px", whiteSpace: "nowrap" }}>{name}</span>;
}

export function Pill({ on, onClick, children }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick}
      style={{ ...text, fontSize: 12.5, fontWeight: 600, cursor: "pointer", borderRadius: 99, padding: "4px 12px", border: `1px solid ${on ? TEAL : C.border}`, background: on ? TEAL_SOFT : C.surface, color: on ? TEAL_INK : C.slate }}>
      {children}
    </button>
  );
}

export function Locked({ link, what }) {
  const { available, missing, loading } = useConnection(link);
  if (loading || available) return null;
  return (
    <div style={{ ...muted, display: "flex", gap: 8, alignItems: "center", background: HUB_PAPER, border: `1px dashed ${C.border}`, borderRadius: 10, padding: "10px 12px", flexWrap: "wrap" }}>
      <Lock size={14} aria-hidden="true" /> <span style={{ flex: 1, minWidth: 180 }}>{what} needs {missingNames(missing)}.</span>
      <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => openPlans(missing[0])}>See plans</button>
    </div>
  );
}

function CommentLine({ info, fresh, shares, channels }) {
  if (!info) return <div style={{ ...muted, marginTop: 3 }}>{shares ? "No comments yet" : `${channels.map((c) => (NETWORKS[String(c).toLowerCase()] || [c])[0]).join(" and ")} does not share who commented. You can add people by hand.`}</div>;
  return (
    <div style={{ ...muted, marginTop: 4, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
      {info.names.length ? (
        <span aria-hidden="true" style={{ display: "inline-flex", paddingLeft: 6 }}>
          {info.names.map((n) => <span key={n} style={{ ...text, width: 24, height: 24, marginLeft: -6, borderRadius: 99, border: `2px solid ${C.surface}`, background: TEAL_SOFT, color: TEAL_INK, fontSize: 9, fontWeight: 700, display: "inline-flex", alignItems: "center", justifyContent: "center" }}>{n.split(/[\s._]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("")}</span>)}
        </span>
      ) : null}
      <b style={{ color: TEAL_INK }}>{peopleWord(info.people)}</b>
      {fresh ? <span title="Comments since you last opened this post on this device" style={{ fontSize: 11, fontWeight: 700, color: C.onAccent, background: TEAL, borderRadius: 99, padding: "1px 8px" }}>{fresh} new</span> : null}
      {info.latest ? <span style={{ flex: "1 1 160px", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>Latest: “{info.latest}”</span> : null}
    </div>
  );
}

function PostRow({ post, toast, lists, meetings, counts, seen, onLooked }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [busy, setBusy] = useState("");
  const [share, setShare] = useState(null); // { listId, note }
  const [call, setCall] = useState(null);
  const [manual, setManual] = useState({ name: "", company: "", text: "" });
  const leads = useConnection("social_audience");
  const calls = useConnection("comment_to_call");
  const booking = useConnection("post_booking_link");

  const load = useCallback(async () => {
    try { setData(await api.getPostEngagers(post.id)); onLooked(post.id); } catch (e) { toast(e.message || "Couldn't load who commented."); }
  }, [post.id, toast, onLooked]);
  useEffect(() => { if (open) load(); }, [open, load]);
  const [preview, setPreview] = useState(null);
  const shareList = share && share.listId;
  const sendable = preview ? preview.people.filter((p) => !p.skip) : [];
  useEffect(() => {
    setPreview(null);
    if (!shareList) return undefined;
    let live = true;
    api.getSharePreview(shareList).then((d) => { if (live) setPreview(d); }).catch((e) => { if (live) { setPreview({ people: [] }); toast(e.message || "Couldn't load that list."); } });
    return () => { live = false; };
  }, [shareList]);

  const run = async (key, fn) => {
    setBusy(key);
    try { await fn(); } catch (e) { toast(e.message || "That didn't work."); } finally { setBusy(""); }
  };
  const refresh = () => run("refresh", async () => {
    const r = await api.refreshPostEngagers(post.id);
    toast(r.errors?.length ? r.errors[0] : `${r.new} new ${r.new === 1 ? "person" : "people"} found.`);
    await load();
  });
  const addHand = () => run("hand", async () => {
    const r = await api.addPostEngagers(post.id, [{ name: manual.name, company: manual.company, text: manual.text, network: "manual" }]);
    toast(r && r.added === 0 ? `${manual.name.trim()} is already listed.` : `${manual.name.trim()} added.`);
    setManual({ name: "", company: "", text: "" });
    await load();
  });
  const toList = (thenCall) => run("list", async () => {
    const ids = [...picked];
    const r = await api.engagersToList(ids);
    toast(`${r.added} added to ${r.list.name}${r.linked ? `, ${r.linked} already leads` : ""}.`);
    setPicked(new Set());
    await load();
    if (thenCall && r.list?.id) setCall({ kind: "list", id: r.list.id, name: r.list.name });
  });
  const link = () => run("link", async () => {
    const r = await api.getPostBookingLink(post.id);
    try { await navigator.clipboard.writeText(r.url); toast("Booking link copied. Paste it into this post or its comments."); } catch (_) { toast(r.url); }
  });
  const doShare = () => run("share", async () => {
    const r = await api.sharePostToList(post.id, share.listId, share.note, share.chosen ? [...share.chosen] : []);
    toast(`Draft campaign made for ${r.people} ${r.people === 1 ? "person" : "people"}${r.skipped ? ` (${r.skipped} skipped)` : ""}. Check it under Campaigns in Leads, then start it.`);
    setShare(null);
  });

  const live = (post.publishResults || []).filter((r) => r.ok);
  const channels = post.channels || [];
  const people = data ? peopleIn(data.engagers) : null;
  const info = counts && counts[post.id];
  const shares = sharesComments(channels);
  const listed = usePaged(data ? data.engagers : [], 10);
  const found = preview ? preview.people.filter((p) => !p.skip && `${p.name} ${p.company} ${p.email}`.toLowerCase().includes(((share && share.q) || "").trim().toLowerCase())) : [];
  const foundPage = usePaged(found, 30);
  const act = !counts || info ? "See who commented" : shares ? "Check for comments" : "Add someone by hand";
  const toggle = () => { setOpen(!open); if (!open && counts && !info && shares) refresh(); };
  const addable = data ? data.engagers.filter((e) => !e.lead_id && e.can_lead !== false).map((e) => e.id) : [];
  const someLeads = Boolean(data) && data.engagers.some((e) => e.can_lead !== false);
  const viewOnly = Boolean(data) && data.engagers.some((e) => e.can_lead === false);
  return (
    <article style={{ ...card, borderColor: open ? TEAL : C.border, overflow: "hidden" }}>
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap", padding: "12px 14px" }}>
        <div style={{ flex: "1 1 280px", minWidth: 0 }}>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginBottom: 4 }}>
            {channels.map((c) => <NetworkChip key={c} id={c} />)}
            <span style={{ ...muted, fontSize: 12 }}>{post.publishedAt ? `Published ${when(post.publishedAt)}` : "Published"}</span>
            {meetings ? (
              <span style={{ fontSize: 11, fontWeight: 700, color: TEAL_INK, background: TEAL_SOFT, borderRadius: 99, padding: "2px 8px" }}>
                {meetings} meeting{meetings === 1 ? "" : "s"} booked from this post
              </span>
            ) : null}
          </div>
          <div style={{ ...text, fontSize: 14, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{post.title || "Untitled post"}</div>
          {counts ? <CommentLine info={info} fresh={newComments(info, seen)} shares={shares} channels={channels} /> : null}
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button type="button" className={`ui-btn ui-btn--sm ${!counts || info ? "ui-btn--primary" : "ui-btn--secondary"}`} aria-expanded={open} onClick={toggle}>
            <Users size={13} /> {act} <ChevronDown size={13} style={{ transform: open ? "rotate(180deg)" : "none", transition: "transform .15s" }} />
          </button>
          {booking.available ? (
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy === "link"} title="A link where people pick a time to meet you. Meetings booked with it are counted for this post" onClick={link}>
              <CalendarDays size={13} /> Copy booking link
            </button>
          ) : null}
          {leads.available && live.length ? (
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Email this post's link and a short note to one of your lead lists" onClick={() => setShare({ listId: lists[0]?.id || "", note: "" })}>
              <Mail size={13} /> Email this post
            </button>
          ) : null}
        </div>
      </div>

      {share ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 8, padding: "10px 14px", borderTop: `1px solid ${C.border}`, background: HUB_PAPER }}>
          {!lists.length ? <span style={muted}>No lists yet. Make one in Leads first.</span> : (
            <>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <span style={{ ...muted, color: C.ink, fontWeight: 600 }}>Email this post to</span>
                <select className="ui-input" aria-label="List" style={{ width: "auto", maxWidth: 220 }} value={share.listId} onChange={(e) => setShare({ ...share, listId: e.target.value, chosen: null, pick: false })}>
                  {lists.map((l) => <option key={l.id} value={l.id}>{l.name} ({l.ids.length})</option>)}
                </select>
                <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-expanded={Boolean(share.pick)} disabled={!preview || !sendable.length}
                  onClick={() => setShare({ ...share, pick: !share.pick, chosen: share.chosen || new Set(sendable.map((p) => p.id)) })}>
                  <Users size={13} /> {!preview ? <Dotted text="Loading" /> : share.chosen ? `${share.chosen.size} of ${sendable.length} chosen` : `Everyone (${sendable.length})`}
                </button>
                <input className="ui-input" aria-label="A line to go with it" style={{ flex: 1, minWidth: 160 }} placeholder="A line to go with it (optional)" maxLength={300} value={share.note} onChange={(e) => setShare({ ...share, note: e.target.value })} />
                <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!share.listId || busy === "share" || !preview || (share.chosen && !share.chosen.size)} onClick={doShare}>Make a draft campaign</button>
                <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setShare(null)}>Cancel</button>
              </div>
              {share.pick && preview ? (
                <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 10, padding: 8 }}>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginBottom: 6 }}>
                    <input className="ui-input" aria-label="Search the list" placeholder="Search name, company or email" style={{ flex: 1, minWidth: 160, height: 30 }} value={share.q || ""} onChange={(e) => setShare({ ...share, q: e.target.value })} />
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setShare({ ...share, chosen: new Set(sendable.map((p) => p.id)) })}>All</button>
                    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setShare({ ...share, chosen: new Set() })}>None</button>
                  </div>
                  <ul style={{ listStyle: "none", margin: 0, padding: 0, maxHeight: 170, overflowY: "auto", display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: "2px 10px" }}>
                    {foundPage.rows.map((p) => (
                      <li key={p.id}>
                        <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12.5, padding: "3px 2px", cursor: "pointer", minWidth: 0 }}>
                          <input type="checkbox" style={{ accentColor: TEAL }} checked={share.chosen.has(p.id)}
                            onChange={(ev) => { const n = new Set(share.chosen); if (ev.target.checked) n.add(p.id); else n.delete(p.id); setShare({ ...share, chosen: n }); }} />
                          <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={p.email}>{p.name || p.company}{p.name && p.company ? <span style={muted}> · {p.company}</span> : null}</span>
                        </label>
                      </li>
                    ))}
                  </ul>
                  {foundPage.pager ? <Pager {...foundPage.pager} /> : null}
                  {preview.people.some((p) => p.skip) ? <div style={{ ...muted, fontSize: 11.5, marginTop: 6 }}>{preview.people.filter((p) => p.skip).length} left out: no email, duplicate, or do-not-contact.</div> : null}
                </div>
              ) : null}
            </>
          )}
        </div>
      ) : null}

      {open ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: "12px 14px 14px", borderTop: `1px solid ${C.border}`, background: "#FBFDFC" }}>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            {shares ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy === "refresh"} onClick={refresh}>
              <RefreshCw size={13} /> {busy === "refresh" ? "Checking…" : "Check the networks for comments"}
            </button> : null}
            <span style={{ ...muted, fontSize: 12 }}>Only people who commented or replied in public are listed.{someLeads ? " Tick them, then add them to your leads." : ""}{someLeads && viewOnly ? " People from Facebook and Instagram are shown only." : ""}</span>
          </div>
          {!data ? <Loader compact label="Loading" /> : !data.engagers.length ? (
            <div style={{ ...muted, background: C.surface, border: `1px dashed ${C.border}`, borderRadius: 10, padding: 12 }}>
              {shares ? <>Nobody yet. Press <b>Check the networks for comments</b> to look again. Some networks do not share who commented, so you can also add someone by hand below.</> : "Nobody yet. This network does not share who commented, so add people by hand below."}
            </div>
          ) : (
            <>
              <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                {addable.length && data.can_add_to_leads ? (
                  <label style={{ ...muted, fontSize: 12, fontWeight: 600, color: C.ink, display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                    <input type="checkbox" style={{ accentColor: TEAL }} checked={pagePicked(picked, addable)} onChange={() => setPicked((p) => togglePage(p, addable))} />
                    {pagePicked(picked, addable) ? `All ${addable.length} ticked` : `Tick all ${addable.length} not yet leads`}
                  </label>
                ) : null}
                <span style={{ ...muted, fontSize: 12, fontWeight: 600 }}>
                  {people} {people === 1 ? "person" : "people"}{data.engagers.length > people ? `, ${data.engagers.length} comments` : ""}{data.engagers.length >= ENGAGER_CAP ? ` (the latest ${ENGAGER_CAP})` : ""}
                </span>
              </div>
              <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 6 }}>
                {listed.rows.map((e) => (
                  <li key={e.id}>
                    <label style={{ display: "flex", gap: 10, alignItems: "flex-start", ...text, fontSize: 13, background: C.surface, border: `1px solid ${picked.has(e.id) ? TEAL : C.border}`, borderRadius: 10, padding: "8px 10px", cursor: e.lead_id || e.can_lead === false ? "default" : "pointer" }}>
                      {e.can_lead === false ? null : <input type="checkbox" style={{ marginTop: 3, accentColor: TEAL }} disabled={Boolean(e.lead_id)} checked={picked.has(e.id)}
                        onChange={(ev) => setPicked((p) => { const n = new Set(p); if (ev.target.checked) n.add(e.id); else n.delete(e.id); return n; })} />}
                      <span style={{ flex: 1, minWidth: 0 }}>
                        <span style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                          <b>{e.name || e.handle}</b>
                          {e.network && e.network !== "manual" ? <NetworkChip id={e.network} /> : <span style={{ ...muted, fontSize: 11.5 }}>Added by hand</span>}
                          {e.lead_id ? <span style={{ fontSize: 11, fontWeight: 700, color: TEAL_INK }}>Already a lead</span> : null}
                        </span>
                        {e.text ? <span style={{ ...muted, display: "block", overflowWrap: "anywhere", marginTop: 2 }}>“{e.text}”</span> : null}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
              {listed.pager ? <Pager {...listed.pager} /> : null}
              {someLeads ? <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {data.can_add_to_leads ? (
                  <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={!picked.size || busy === "list"} onClick={() => toList(false)}>
                    <UserPlus size={13} /> Add {picked.size || ""} to my leads
                  </button>
                ) : <Locked link="social_audience" what="Turning people into leads" />}
                {data.can_add_to_leads && calls.available ? (
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!picked.size || busy === "list"} title="Adds them as leads, then shows who has a number to call" onClick={() => toList(true)}>
                    <Phone size={13} /> Add and call
                  </button>
                ) : null}
              </div> : null}
            </>
          )}
          <details open={!shares || undefined}>
            <summary style={{ ...muted, cursor: "pointer", fontWeight: 600, color: C.ink }}>Add someone by hand</summary>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
              <input className="ui-input" aria-label="Name" style={{ flex: "1 1 140px" }} placeholder="Name" value={manual.name} onChange={(e) => setManual({ ...manual, name: e.target.value })} />
              <input className="ui-input" aria-label="Company" style={{ flex: "1 1 140px" }} placeholder="Company" value={manual.company} onChange={(e) => setManual({ ...manual, company: e.target.value })} />
              <input className="ui-input" aria-label="What they said" style={{ flex: "2 1 200px" }} placeholder="What they said" value={manual.text} onChange={(e) => setManual({ ...manual, text: e.target.value })} />
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!manual.name.trim() || busy === "hand"} onClick={addHand}>Add</button>
            </div>
          </details>
        </div>
      ) : null}
      {call ? <CallDialog target={call} onToast={toast} onClose={() => setCall(null)} /> : null}
    </article>
  );
}

export function Intro({ title, about, points = [], stats = [], children }) {
  return (
    <div style={{ ...card, background: TEAL_SOFT, padding: "14px 16px", display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center" }}>
      <div style={{ flex: "1 1 280px", minWidth: 0 }}>
        <h2 style={{ ...h3, color: TEAL_INK }}>{title}</h2>
        <div style={{ ...muted, color: C.ink, marginTop: 2 }}>{about}</div>
        {points.some(Boolean) ? (
          <ul style={{ ...muted, color: C.ink, margin: "6px 0 0", paddingLeft: 18 }}>
            {points.filter(Boolean).map(([name, what]) => <li key={name}><b>{name}:</b> {what}</li>)}
          </ul>
        ) : null}
      </div>
      {stats.filter(Boolean).map(([n, what]) => (
        <div key={what}>
          <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 24, color: TEAL_INK, fontVariantNumeric: "tabular-nums" }}>{n.toLocaleString("en-GB")}</div>
          <div style={{ ...muted, fontSize: 12 }}>{what}</div>
        </div>
      ))}
      {children}
    </div>
  );
}

const PER_PAGE = [5, 10, 25];

export function SocialConnect({ showToast, onDrafted, onOpenApprovals }) {
  const [posts, setPosts] = useState(null);
  const [lists, setLists] = useState([]);
  const [credit, setCredit] = useState(null);
  const [tab, setTab] = useState("audience");
  const leads = useConnection("social_audience");
  const booking = useConnection("post_booking_link");
  useEffect(() => {
    api.getPosts().then((r) => setPosts((r || []).filter((p) => p.status === "published" || p.status === "posted")
      .sort((a, b) => String(b.publishedAt || "").localeCompare(String(a.publishedAt || ""))))).catch(() => setPosts([]));
  }, []);
  useEffect(() => { if (leads.available) api.listLeadLists().then((r) => setLists(r.lists || [])).catch(() => setLists([])); }, [leads.available]);
  useEffect(() => { if (booking.available) api.getBookingCredit().then(setCredit).catch(() => setCredit(null)); }, [booking.available]);
  const meetingsBy = useMemo(() => Object.fromEntries(((credit && credit.posts) || []).map((p) => [p.post_id, p.meetings])), [credit]);
  const totalMeetings = Object.values(meetingsBy).reduce((a, b) => a + (b || 0), 0);

  const [summary, setSummary] = useState(null);
  const [seen, setSeen] = useState(readSeen);
  const [which, setWhich] = useState("all");
  const loadCounts = useCallback(() => api.getCommentCounts().then((r) => { setSummary(r); return r; }).catch(() => null), []);
  useEffect(() => { loadCounts(); }, [loadCounts]);
  const onLooked = useCallback(async (id) => {
    const r = await loadCounts();
    if (!r) return;
    const next = { ...readSeen(), [id]: r.posts[id] ? r.posts[id].comments : 0 };
    saveSeen(next);
    setSeen(next);
  }, [loadCounts]);
  const counts = summary && summary.posts;
  const kinds = !counts || !posts ? [] : [["all", "All"], ["with", "With comments"], ["none", "No comments"]].map(([k, l]) => [k, l, filterPosts(posts, counts, k).length]);
  const [perPage, setPerPage] = useState(PER_PAGE[0]);
  const chosen = counts ? filterPosts(posts || [], counts, which) : posts || [];
  const listed = usePaged(chosen, perPage);
  const listTop = useRef(null);
  const goTo = (n) => { listed.setPage(n); if (listTop.current) listTop.current.scrollIntoView({ block: "start" }); };

  const tabs = [
    { id: "audience", label: "People who commented", icon: Users },
    { id: "ideas", label: "Ideas for new posts", icon: Lightbulb },
  ];
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "22px 28px 48px", background: HUB_PAPER }}>
      <div style={{ maxWidth: 1320, margin: "0 auto", display: "flex", flexDirection: "column", gap: 16 }}>
        <div role="tablist" aria-label="Comments and ideas" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {tabs.map((t) => {
            const on = tab === t.id;
            const Icon = t.icon;
            return (
              <button key={t.id} type="button" role="tab" aria-selected={on} onClick={() => setTab(t.id)}
                style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "8px 14px", borderRadius: 10, cursor: "pointer", fontFamily: FONT_BODY, fontWeight: 700, fontSize: 13,
                  border: `1px solid ${on ? "#12141C" : C.border}`, background: on ? C.ink : C.surface, color: on ? C.onAccent : C.ink }}>
                <Icon size={14} /> {t.label}
              </button>
            );
          })}
        </div>

        {tab === "audience" ? (
          <section role="tabpanel" aria-label="People who commented" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <Intro title="Find new customers in your post comments" about="Someone who comments on a post may want what you sell. For each post below you can:"
              points={[
                ["See who commented", "the people who commented or replied, ready to add to your leads."],
                booking.available && ["Copy booking link", "a link to put in the post or its comments, so people can book a meeting with you. You see which post each meeting came from."],
                leads.available && ["Email this post", "send the post to one of your lead lists. You check the email before it goes."],
              ]}
              stats={[summary && [summary.people, summary.people === 1 ? "person commented" : "people commented"],
                booking.available && [totalMeetings, `${totalMeetings === 1 ? "meeting" : "meetings"} booked from your posts`]]} />
            <Locked link="social_audience" what="Turning people into leads" />
            <Locked link="post_booking_link" what="Booking links on posts" />
            {!posts ? <Loader compact label="Loading" /> : !posts.length ? (
              <div style={{ ...card, padding: 28, textAlign: "center", borderStyle: "dashed" }}>
                <Users size={22} color={C.slate} aria-hidden="true" />
                <div style={{ fontWeight: 700, marginTop: 8, ...text }}>No published posts yet</div>
                <div style={{ ...muted, marginTop: 4 }}>Once a post goes live, it shows here and you can see who commented on it.</div>
              </div>
            ) : (
              <>
                <div ref={listTop} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 6, scrollMarginTop: 12 }}>
                  <h2 style={{ ...h3, flex: "1 1 220px" }}>Your published posts <span style={{ ...muted, fontWeight: 400 }}>· {posts.length}, newest first</span></h2>
                  <div role="group" aria-label="Which posts" style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {kinds.map(([k, label, n]) => (
                      <Pill key={k} on={which === k} onClick={() => { setWhich(k); listed.setPage(1); }}>{label} {n}</Pill>
                    ))}
                  </div>
                </div>
                {listed.rows.map((p) => <PostRow key={p.id} post={p} toast={showToast} lists={lists} meetings={meetingsBy[p.id] || 0} counts={counts} seen={seen[p.id]} onLooked={onLooked} />)}
                {!listed.rows.length ? <div style={{ ...card, ...muted, padding: 22, textAlign: "center", borderStyle: "dashed" }}>{which === "with" ? "Nobody has commented on your posts yet. When someone does, the post shows here." : "Every post has a comment."}</div> : null}
                {chosen.length > PER_PAGE[0] ? (
                  <Pager page={listed.page} size={perPage} total={chosen.length} pageable={Infinity} shown={listed.rows.length} onPage={goTo} unit="Posts"
                    sizes={PER_PAGE} onSize={(n) => { setPerPage(n); goTo(1); }} />
                ) : null}
              </>
            )}
          </section>
        ) : (
          <section role="tabpanel" aria-label="Ideas for new posts" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <PostIdeas toast={showToast} onDrafted={onDrafted} onOpenApprovals={onOpenApprovals} />
          </section>
        )}
      </div>
    </div>
  );
}
