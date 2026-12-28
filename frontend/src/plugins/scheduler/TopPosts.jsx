import React, { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Copy, ExternalLink, Mail, Send, X } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { useOrg } from "../../org/orgSettings";
import { REACTIONS, bestPerNetwork, missingNote, postRows, seenBy, sortRows } from "./postNumbers";
import { DOTS, Loading, fmt, plainError, title, when } from "./SocialResults";

const PER_PAGE = 8;
const shortDay = (iso) => (iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "");
const longDay = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const engWord = (n) => (n === 1 ? "engagement" : "engagements");
const Net = ({ id }) => <><i className="tp-dot" style={{ background: DOTS[id] || C.slate }} aria-hidden="true" />{title(id)}</>;

function Tabs({ label, items, value, onChange }) {
  return (
    <div className="tp-tabs" role="group" aria-label={label}>
      {items.map((id) => (
        <button key={id || "all"} type="button" className="tp-tab" aria-pressed={id === value} onClick={() => onChange(id)}>
          {id && id !== "all" ? <Net id={id} /> : id === "all" ? "All together" : "All networks"}
        </button>
      ))}
    </div>
  );
}

export function TopPosts({ posts, onOpen }) {
  const [all, setAll] = useState(false);
  const rows = postRows(posts);
  const best = bestPerNetwork(rows);
  return (
    <section className="tp" aria-labelledby="in-top">
      <style>{CSS}</style>
      <div className="tp-head">
        <h2 id="in-top">{all ? "All posts" : "Top posts"}</h2>
        {rows.length ? <button type="button" className="tp-link" onClick={() => setAll(!all)}>{all ? "Back to top posts" : "Show all posts"}</button> : null}
      </div>
      {!rows.length ? <div className="tp-sub">No posts with numbers in this period.</div> : all ? <AllPosts rows={rows} onOpen={onOpen} /> : (
        <>
          <div className="tp-sub">The best post on each network. Click one for its full numbers.</div>
          <div className={"tp-cards" + (best.length === 4 ? " is-four" : "")}>
            {best.map((p) => {
              const seen = seenBy(p);
              return (
                <button key={p.channel} type="button" className="tp-card" onClick={() => onOpen(p)}>
                  <span className="tp-sub"><Net id={p.channel} />{p.publishedAt ? ` · ${shortDay(p.publishedAt)}` : ""}</span>
                  <span className="tp-title">{p.title || "Post"}</span>
                  <span className="tp-main"><b>{fmt(p.engagements)}</b> {engWord(p.engagements)}</span>
                  <span className="tp-foot" title={missingNote(p, p.channel, title(p.channel)) || undefined}>
                    <span><b>{fmt(seen.value)}</b> {seen.label}</span><span><b>{fmt(p.clicks)}</b> clicks</span>
                  </span>
                </button>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}

function AllPosts({ rows, onOpen }) {
  const [net, setNet] = useState("");
  const [by, setBy] = useState("engagements");
  const [pg, setPg] = useState(0);
  const nets = [...new Set(rows.map((r) => r.channel))];
  const pick = nets.includes(net) ? net : "";
  const list = sortRows(rows.filter((r) => !pick || r.channel === pick), by);
  const pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
  const at = Math.min(pg, pages - 1);
  return (
    <>
      <div className="tp-sub">Best first. Click a column to sort, or a post for its full numbers.</div>
      {nets.length > 1 ? <Tabs label="Networks" items={["", ...nets]} value={pick} onChange={(v) => { setNet(v); setPg(0); }} /> : null}
      <table className="tp-table">
        <thead>
          <tr>
            <th scope="col">Post</th>
            {[["engagements", "Engagements"], ["seen", "Reach or views"], ["clicks", "Clicks"]].map(([k, l], i) => (
              <th key={k} scope="col" className={i ? "tp-wide" : undefined} aria-sort={by === k ? "descending" : undefined}>
                <button type="button" className="tp-sort" data-on={by === k || undefined} onClick={() => { setBy(k); setPg(0); }}>{l}{by === k ? " ▾" : ""}</button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {list.slice(at * PER_PAGE, at * PER_PAGE + PER_PAGE).map((p) => {
            const seen = seenBy(p);
            return (
              <tr key={p.id + p.channel} onClick={() => onOpen(p)}>
                <td>
                  <button type="button" className="tp-title" onClick={(e) => { e.stopPropagation(); onOpen(p); }}>{p.title || "Post"}</button>
                  <div className="tp-sub"><Net id={p.channel} />{p.publishedAt ? ` · ${shortDay(p.publishedAt)}` : ""}<span className="tp-narrow"> · {fmt(seen.value)} {seen.label} · {fmt(p.clicks)} clicks</span></div>
                </td>
                <td><b>{fmt(p.engagements)}</b></td>
                <td className="tp-wide" title={missingNote(p, "", title(p.channel)) || undefined}>{fmt(seen.value)}{seen.label === "views" && seen.value != null ? <span className="tp-sub"> views</span> : null}</td>
                <td className="tp-wide" title={p.clicks == null ? missingNote({ clicks: null, engagements: 0, reach: 0 }, p.channel, title(p.channel)) : undefined}>{fmt(p.clicks)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {pages > 1 ? (
        <div className="tp-pages">
          <button type="button" className="tp-btn" disabled={at === 0} onClick={() => setPg(at - 1)} aria-label="Previous page"><ChevronLeft size={14} /> Previous</button>
          <span className="tp-sub">Page {at + 1} of {pages}</span>
          <button type="button" className="tp-btn" disabled={at >= pages - 1} onClick={() => setPg(at + 1)} aria-label="Next page">Next <ChevronRight size={14} /></button>
        </div>
      ) : null}
    </>
  );
}

// The numbers of one network, or of the whole post when `network` is "".
export function NumbersOf({ m, network, name, asOf }) {
  const seen = seenBy(m);
  const parts = REACTIONS.filter(([k]) => m[k] != null);
  const most = Math.max(...parts.map(([k]) => m[k]), 1);
  const note = [network ? missingNote(m, network, name) : seen.late ? missingNote(m, "", "") : "", m.error ? plainError(m.error) : "", asOf ? `Last read ${asOf}.` : ""].filter(Boolean).join(" ");
  return (
    <>
      <div className="tp-lead">
        <div><b>{fmt(m.engagements)}</b>{engWord(m.engagements)}</div>
        <div><b>{fmt(seen.value)}</b>{seen.label}</div>
        {seen.label === "reach" && m.impressions != null ? <div><b>{fmt(m.impressions)}</b>views</div> : null}
        <div><b>{fmt(m.clicks)}</b>clicks</div>
      </div>
      {parts.length ? (
        <dl className="tp-parts">
          {parts.map(([k, l]) => <div key={k}><dt>{l}</dt><span className="tp-bar" aria-hidden="true"><i style={{ width: `${(100 * m[k]) / most}%` }} /></span><dd>{fmt(m[k])}</dd></div>)}
        </dl>
      ) : null}
      {note ? <div className="tp-note">{note}</div> : null}
    </>
  );
}

// One post's numbers in full, with ways to share them. A shared link is live; an email is a copy made at that moment and says so.
export function PostResultsDialog({ post, onClose, onOpenPost, showToast }) {
  const org = useOrg();
  const [pos, setPos] = useState({ x: 0, y: 0 }); // dragged by its title bar, so it never has to cover the numbers behind it
  const drag = useRef(null);
  const closeRef = useRef(null);
  const startDrag = (e) => {
    if (e.target.closest("button, a, input, textarea")) return;
    drag.current = { sx: e.clientX, sy: e.clientY, ox: pos.x, oy: pos.y };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const moveDrag = (e) => {
    const d = drag.current;
    if (!d) return;
    const maxX = window.innerWidth / 2 - 60;
    const maxY = window.innerHeight / 2 - 40;
    setPos({ x: Math.max(-maxX, Math.min(maxX, d.ox + e.clientX - d.sx)), y: Math.max(-maxY, Math.min(maxY, d.oy + e.clientY - d.sy)) });
  };
  const endDrag = () => { drag.current = null; };
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [net, setNet] = useState(post.channel || "");
  const [mail, setMail] = useState(false);
  const [to, setTo] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  useEffect(() => {
    let live = true;
    api.getPostResults(post.id).then((d) => { if (live) { setData(d); setState("ok"); } }).catch(() => { if (live) setState("error"); });
    return () => { live = false; };
  }, [post.id]);
  useEffect(() => { if (closeRef.current) closeRef.current.focus(); }, []);
  useEffect(() => {
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);

  const channels = (data && data.channels) || [];
  const mine = net === "all" ? null : channels.find((c) => c.platform === net) || channels[0];
  const shown = mine || (data && data.totals);
  const readAt = (mine && mine.fetchedAt) || (data && data.asOf);
  const links = ((data && data.links) || []).filter((l) => l.url && (mine ? l.platform === mine.platform : !channels.length));
  const extra = data ? [["linkClicks", "tracked link click", ""], ["leads", "lead", ""], ["meetings", "meeting", " booked"]].filter(([k]) => data[k]) : [];
  const copy = async () => {
    setBusy("link");
    try {
      const r = await api.postResultsLink(post.id);
      await navigator.clipboard.writeText(r.link);
      showToast(`Link copied. Anyone with it can see this post's numbers until ${longDay(r.expiresAt)}.`);
    } catch (e) {
      showToast(e.message || "Could not make a link right now.");
    } finally {
      setBusy("");
    }
  };
  const send = async (e) => {
    e.preventDefault();
    if (!to.trim()) return;
    setBusy("mail");
    try {
      const r = await api.sendPostResults(post.id, { to, note });
      showToast(`Sent to ${r.sent} ${r.sent === 1 ? "person" : "people"}.`);
      setTo(""); setNote(""); setMail(false);
    } catch (err) {
      showToast(err.message || "The email could not be sent.");
    } finally {
      setBusy("");
    }
  };
  return (
    <div role="dialog" aria-modal="true" aria-label={`Numbers for ${post.title || "post"}`} className="tp-back" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <style>{CSS}</style>
      <div className="tp-win" style={{ transform: `translate(${pos.x}px, ${pos.y}px)` }}>
        <div className="tp-grab" onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag} title="Drag to move this window">
          <div style={{ flex: 1, minWidth: 0 }}>
            <h2>{post.title || "Post"}</h2>
            <div className="tp-sub">{post.publishedAt ? `Published ${longDay(post.publishedAt)}` : title(post.channel)}</div>
          </div>
          <button ref={closeRef} type="button" className="tp-btn" style={{ padding: "0 9px" }} onClick={onClose} aria-label="Close" title="Close"><X size={14} /></button>
        </div>
        <div className="tp-body">
          {state === "loading" ? <Loading what="this post's numbers" /> : null}
          {state === "error" ? <div className="tp-note">The numbers could not be loaded. Try again in a moment.</div> : null}
          {state === "ok" && data.test ? <div className="tp-note">Posted in test mode: it was not sent to any network, so it has no results.</div> : null}
          {state === "ok" && !data.test ? (
            <>
              {channels.length > 1 ? <Tabs label="Network" items={[...channels.map((c) => c.platform), "all"]} value={mine ? mine.platform : "all"} onChange={setNet} />
                : mine ? <div className="tp-sub"><Net id={mine.platform} /></div> : null}
              {shown ? <NumbersOf m={shown} network={mine ? mine.platform : ""} name={mine ? title(mine.platform) : ""} asOf={readAt ? `${when(Date.parse(readAt), org)} (${org.timezone})` : ""} />
                : <div className="tp-note">No numbers yet. They are read from the network every few hours after the post goes live.</div>}
              {extra.length ? <div className="tp-extra">From this post on every network: {extra.map(([k, l, end], i) => <span key={k}>{i ? ", " : ""}<b>{fmt(data[k])}</b> {l}{data[k] === 1 ? "" : "s"}{end}</span>)}</div> : null}
            </>
          ) : null}
        </div>
        <div className="tp-share">
          <div className="tp-row">
            <button type="button" className="tp-btn tp-btn--main" onClick={copy} disabled={busy === "link"}><Copy size={13} /> {busy === "link" ? "Making link…" : "Copy live link"}</button>
            <button type="button" className="tp-btn" aria-expanded={mail} onClick={() => setMail(!mail)}><Mail size={13} /> Email these numbers</button>
            <span style={{ flex: 1 }} />
            {links.map((l) => <a key={l.url} className="tp-btn" href={l.url} target="_blank" rel="noreferrer">View on {title(l.platform)} <ExternalLink size={12} /></a>)}
            {onOpenPost ? <button type="button" className="tp-btn" onClick={() => { onClose(); onOpenPost(post.id); }}>Open the post</button> : null}
          </div>
          <div className="tp-sub">The link always shows the latest numbers, needs no sign-in and works for 120 days.</div>
          {mail ? (
            <form onSubmit={send} className="tp-mail">
              <input autoFocus value={to} onChange={(e) => setTo(e.target.value)} aria-label="Email addresses" placeholder="Email addresses, separated by commas" />
              <textarea value={note} onChange={(e) => setNote(e.target.value)} aria-label="Message (optional)" placeholder="A message to go with it (optional)" rows={2} maxLength={1000} />
              <div className="tp-row"><button type="submit" className="tp-btn tp-btn--main" disabled={!to.trim() || busy === "mail"}><Send size={13} /> {busy === "mail" ? "Sending…" : "Send"}</button>
                <span className="tp-sub">They get a copy of the numbers as they are now, and a link to the live ones.</span></div>
            </form>
          ) : null}
        </div>
      </div>
    </div>
  );
}

const CSS = `
.tp,.tp-win{font:13px/1.45 ${FONT_BODY};color:${C.ink};background:${C.surface};border:1px solid ${C.border};border-radius:14px}
.tp{padding:16px;container-type:inline-size}
.tp h2,.tp-win h2{margin:0;font:700 15px ${FONT_DISPLAY};color:${C.ink};overflow-wrap:anywhere}
.tp-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:2px}
.tp-sub{font-size:12.5px;color:${C.slate};font-weight:400}
.tp-dot{display:inline-block;width:8px;height:8px;border-radius:99px;margin-right:6px}
.tp-link{all:unset;cursor:pointer;font-weight:600;font-size:12.5px;color:${C.teal};white-space:nowrap}.tp-link:hover{text-decoration:underline}
.tp-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:12px}
.tp-cards.is-four{grid-template-columns:1fr 1fr}
.tp-card{all:unset;box-sizing:border-box;cursor:pointer;display:flex;flex-direction:column;gap:8px;padding:14px;border:1px solid ${C.border};border-radius:12px;transition:border-color .15s,box-shadow .15s}
.tp-card:hover{border-color:${C.teal};box-shadow:0 6px 18px rgba(15,23,42,.08)}
.tp-title{font-weight:600;font-size:13.5px;line-height:1.35;color:${C.ink};overflow-wrap:anywhere}
button.tp-title{all:unset;cursor:pointer;font-weight:600;font-size:13px;overflow-wrap:anywhere}
.tp-main{margin-top:auto;color:${C.slate}}.tp-main b{font-size:27px;line-height:1.1;color:${C.ink};font-variant-numeric:tabular-nums}
.tp-foot{display:flex;gap:18px;border-top:1px solid ${C.border};padding-top:9px;font-size:12px;color:${C.slate}}.tp-foot b{color:${C.ink};font-variant-numeric:tabular-nums}
.tp-card:focus-visible,.tp-link:focus-visible,.tp-tab:focus-visible,.tp-sort:focus-visible,button.tp-title:focus-visible,.tp-btn:focus-visible{outline:2px solid ${C.teal};outline-offset:2px;border-radius:8px}
.tp-tabs{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
.tp-tab{all:unset;cursor:pointer;padding:4px 12px;border:1px solid ${C.border};border-radius:99px;font-weight:600;font-size:12.5px;color:${C.slate}}
.tp-tab[aria-pressed="true"]{background:${C.tealSoft};border-color:${C.teal};color:${C.teal}}
.tp-table{width:100%;border-collapse:collapse;margin-top:10px;font-variant-numeric:tabular-nums}
.tp-table th{padding:8px;border-bottom:1px solid ${C.border};font-size:12px;font-weight:600;color:${C.slate};text-align:right;white-space:nowrap}
.tp-table td{padding:10px 8px;border-bottom:1px solid ${C.border};text-align:right}
.tp-table th:first-child,.tp-table td:first-child{text-align:left}
.tp-table tbody tr{cursor:pointer}.tp-table tbody tr:hover{background:var(--ui-sunken)}
.tp-sort{all:unset;cursor:pointer}.tp-sort:hover,.tp-sort[data-on]{color:${C.teal}}
.tp-narrow{display:none}
.tp-pages{display:flex;align-items:center;justify-content:center;gap:10px;padding-top:12px}
.tp-btn{all:unset;box-sizing:border-box;cursor:pointer;display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 12px;border:1px solid ${C.border};border-radius:8px;background:${C.surface};font:600 12px ${FONT_BODY};color:${C.ink};white-space:nowrap}
.tp-btn:hover:not(:disabled){border-color:${C.teal}}.tp-btn:disabled{opacity:.5;cursor:default}
.tp-btn--main{background:${C.teal};border-color:${C.teal};color:${C.onAccent}}
.tp-back{position:fixed;inset:0;z-index:60;background:rgba(18,20,28,.45);display:flex;align-items:center;justify-content:center;padding:16px}
.tp-win{width:min(600px,100%);max-height:calc(100vh - 32px);overflow-y:auto;box-shadow:0 18px 48px rgba(20,24,40,.28)}
.tp-grab{display:flex;align-items:flex-start;gap:10px;padding:18px 20px 4px;cursor:grab;touch-action:none}
.tp-body{padding:4px 20px 18px}
.tp-lead{display:flex;flex-wrap:wrap;align-items:flex-end;gap:12px 30px;margin-top:16px;color:${C.slate}}
.tp-lead b{display:block;font-size:21px;line-height:1.15;color:${C.ink};font-variant-numeric:tabular-nums}.tp-lead div:first-child b{font-size:33px;line-height:1.05}
.tp-parts{display:grid;gap:8px;margin:18px 0 0}.tp-parts>div{display:grid;grid-template-columns:84px 1fr 52px;gap:10px;align-items:center}
.tp-parts dt,.tp-parts dd{margin:0}.tp-parts dd{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}
.tp-bar{height:7px;border-radius:99px;background:var(--ui-sunken);overflow:hidden}.tp-bar i{display:block;height:100%;border-radius:99px;background:${C.teal}}
.tp-note{margin-top:14px;padding:9px 12px;border-radius:9px;background:var(--ui-sunken);font-size:12px;color:${C.slate}}
.tp-extra{margin-top:10px;padding:9px 12px;border-radius:9px;background:${C.tealSoft};font-size:12.5px}
.tp-share{display:grid;gap:8px;padding:14px 20px;border-top:1px solid ${C.border}}
.tp-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.tp-mail{display:grid;gap:8px}
.tp-mail input,.tp-mail textarea{box-sizing:border-box;width:100%;padding:8px 10px;border:1px solid ${C.border};border-radius:8px;background:${C.surface};color:${C.ink};font:13px ${FONT_BODY};resize:vertical}
@container (max-width:520px){.tp-cards.is-four{grid-template-columns:1fr}.tp-wide{display:none}.tp-narrow{display:inline}}
`;
