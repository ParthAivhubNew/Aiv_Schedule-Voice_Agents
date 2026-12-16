import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Headset, Paperclip, Plus, Send, X } from "lucide-react";
import { api } from "../api/apiClient";
import { C, FONT_BODY } from "../tokens";
import { btn, input, Note, Pill, when } from "../app/ui";

export const PRIORITIES = [
  ["LOW", "Low: a question or small niggle"],
  ["MEDIUM", "Medium: something isn't working right"],
  ["HIGH", "High: I can't do my work"],
  ["CRITICAL", "Critical: everything is down"],
];
const FILE_TYPES = ".log,.txt,.zip,.pdf,.png,.jpg,.jpeg,.gif,.webp,.csv,.json";
const MAX_FILES = 5;
const MAX_MB = 10;

export function statusInfo(status) {
  const s = String(status || "").toUpperCase();
  if (s === "RESOLVED") return ["green", "Resolved"];
  if (s === "CLOSED") return ["slate", "Closed"];
  if (s === "IN_PROGRESS") return ["blue", "Being worked on"];
  if (s === "WAITING" || s === "PENDING") return ["amber", "Waiting for you"];
  return ["amber", "Open"];
}

export function checkFiles(files) {
  if (files.length > MAX_FILES) return `Attach at most ${MAX_FILES} files.`;
  const big = files.find((f) => f.size > MAX_MB * 1024 * 1024);
  return big ? `${big.name} is over ${MAX_MB} MB.` : "";
}

function FilePicker({ files, setFiles, disabled }) {
  const ref = useRef(null);
  return (
    <div>
      <input ref={ref} type="file" multiple accept={FILE_TYPES} style={{ display: "none" }}
        onChange={(e) => { setFiles([...files, ...Array.from(e.target.files || [])]); e.target.value = ""; }} />
      <button type="button" disabled={disabled} onClick={() => ref.current?.click()} style={btn(false, disabled)}>
        <Paperclip size={13} /> Attach files
      </button>
      {files.length ? (
        <ul style={{ listStyle: "none", padding: 0, margin: "8px 0 0", display: "grid", gap: 4 }}>
          {files.map((f, i) => (
            <li key={`${f.name}-${i}`} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, color: C.textInk }}>
              <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{f.name}</span>
              <span style={{ color: C.slate }}>{Math.max(1, Math.round(f.size / 1024))} KB</span>
              <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}
                style={{ border: "none", background: "transparent", cursor: "pointer", color: C.slate, padding: 2 }}><X size={13} /></button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

const label = { display: "grid", gap: 5, fontSize: 12.5, fontWeight: 600, color: C.textInk };

function NewTicket({ where, onCreated, onCancel }) {
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("MEDIUM");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const send = async (e) => {
    e.preventDefault();
    const problem = !subject.trim() || !description.trim() ? "Give the issue a subject and say what happened." : checkFiles(files);
    if (problem) { setError(problem); return; }
    setBusy(true);
    setError("");
    try {
      const t = await api.createSupportTicket({ subject: subject.trim(), description: description.trim(), priority, where, files });
      onCreated(t);
    } catch (err) {
      setError(err.message || "Could not send that.");
      setBusy(false);
    }
  };

  return (
    <form onSubmit={send} style={{ display: "grid", gap: 14 }}>
      <label style={label}>Subject
        <input value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={200} placeholder="Calls drop after 10 seconds" style={input} autoFocus />
      </label>
      <label style={label}>What happened?
        <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={6} maxLength={10000}
          placeholder="What you did, what you expected, and what happened instead." style={{ ...input, resize: "vertical", lineHeight: 1.45 }} />
      </label>
      <label style={label}>How urgent is it?
        <select value={priority} onChange={(e) => setPriority(e.target.value)} style={input}>
          {PRIORITIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </label>
      <FilePicker files={files} setFiles={setFiles} disabled={busy} />
      <div style={{ fontSize: 11.5, color: C.slate }}>Logs, text, zip, PDF or pictures, up to {MAX_FILES} files of {MAX_MB} MB each.</div>
      {error ? <Note error>{error}</Note> : null}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
        <button type="button" onClick={onCancel} style={btn(false, busy)} disabled={busy}>Cancel</button>
        <button type="submit" style={btn(true, busy)} disabled={busy}><Send size={13} /> {busy ? "Sending…" : "Send to support"}</button>
      </div>
    </form>
  );
}

function Ticket({ number, notice, onBack }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.supportTicket(number));
      setError("");
    } catch (err) {
      setError(err.message || "Could not load the ticket.");
    }
  }, [number]);

  useEffect(() => { load(); }, [load]);

  const send = async (e) => {
    e.preventDefault();
    const problem = !message.trim() && !files.length ? "Write a message or attach a file." : checkFiles(files);
    if (problem) { setError(problem); return; }
    setBusy(true);
    try {
      await api.replySupportTicket(number, { message: message.trim(), files });
      setMessage("");
      setFiles([]);
      await load();
    } catch (err) {
      setError(err.message || "Could not send that.");
    }
    setBusy(false);
  };

  const [tone, word] = statusInfo(data?.status);
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <button type="button" onClick={onBack} style={{ ...btn(false), justifySelf: "start" }}><ArrowLeft size={13} /> All tickets</button>
      {notice ? <Note>{notice}</Note> : null}
      <div>
        <div style={{ fontSize: 15, fontWeight: 700, color: C.textInk }}>{data?.subject || number}</div>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 6, fontSize: 12, color: C.slate }}>
          <span>{number}</span>
          {data ? <Pill tone={tone}>{word}</Pill> : null}
          {data?.agent_name ? <span>Looked after by {data.agent_name}</span> : null}
        </div>
      </div>
      {error ? <Note error>{error}</Note> : null}
      {!data && !error ? <div style={{ fontSize: 12.5, color: C.slate }}>Loading…</div> : null}
      {data ? (
        <ol style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
          {(data.messages || []).length ? data.messages.map((m, i) => (
            <li key={i} style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: "9px 11px", background: "#fff" }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 11.5, color: C.slate, marginBottom: 4 }}>
                <span style={{ fontWeight: 600, color: C.textInk }}>{m.author_name || (m.from_support ? "Support" : "You")}</span>
                <span>{m.created_at ? when(m.created_at) : ""}</span>
              </div>
              <div style={{ fontSize: 13, color: C.textInk, whiteSpace: "pre-wrap", overflowWrap: "anywhere", lineHeight: 1.45 }}>{m.body}</div>
            </li>
          )) : <li style={{ fontSize: 12.5, color: C.slate }}>No replies yet. You'll get a notice here and an email when support answers.</li>}
        </ol>
      ) : null}
      {data ? (
        <form onSubmit={send} style={{ display: "grid", gap: 8 }}>
          <textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={3} maxLength={10000} aria-label="Your reply"
            placeholder="Reply to support" style={{ ...input, resize: "vertical", lineHeight: 1.45 }} />
          <div style={{ display: "flex", gap: 8, alignItems: "flex-start", justifyContent: "space-between" }}>
            <FilePicker files={files} setFiles={setFiles} disabled={busy} />
            <button type="submit" style={btn(true, busy)} disabled={busy}><Send size={13} /> {busy ? "Sending…" : "Send"}</button>
          </div>
        </form>
      ) : null}
    </div>
  );
}

function TicketList({ onOpen, onNew }) {
  const [tickets, setTickets] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.supportTickets().then((r) => setTickets(r.tickets || [])).catch((err) => setError(err.message || "Could not load your tickets."));
  }, []);
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <button type="button" onClick={onNew} style={{ ...btn(true), justifyContent: "center", padding: "10px 13px" }}><Plus size={14} /> Report an issue</button>
      {error ? <Note error>{error}</Note> : null}
      {tickets === null && !error ? <div style={{ fontSize: 12.5, color: C.slate }}>Loading…</div> : null}
      {tickets && !tickets.length ? <div style={{ fontSize: 12.5, color: C.slate }}>No tickets yet. Report an issue or ask a question and the support team will answer here.</div> : null}
      {tickets && tickets.length ? (
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 6 }}>
          {tickets.map((t) => {
            const [tone, word] = statusInfo(t.status);
            return (
              <li key={t.ticket_number}>
                <button type="button" onClick={() => onOpen(t.ticket_number)} className="support-row"
                  style={{ width: "100%", textAlign: "left", border: `1px solid ${C.border}`, borderRadius: 10, padding: "9px 11px", background: "#fff", cursor: "pointer", fontFamily: FONT_BODY, display: "grid", gap: 4 }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, fontWeight: 600, color: C.textInk }}>
                    {t.unread ? <span aria-label="New reply" style={{ width: 7, height: 7, borderRadius: 99, background: C.cobalt, flexShrink: 0 }} /> : null}
                    <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{t.subject}</span>
                  </span>
                  <span style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 11.5, color: C.slate }}>
                    <span>{t.ticket_number}</span><Pill tone={tone}>{word}</Pill><span>{when(t.updated_at)}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

const LINK_REUSE_MS = 25 * 60 * 1000;
const READY_WAIT_MS = 12000;
let cachedLink = null;

// The signed link is fetched once and reused until shortly before it expires, so reopening is instant.
export function deskLink() {
  if (cachedLink && cachedLink.until > Date.now()) return cachedLink.promise;
  const promise = api.supportEmbed().then((r) => {
    if (!r || !r.url) throw new Error("no link");
    return r.url;
  });
  cachedLink = { promise, until: Date.now() + LINK_REUSE_MS };
  promise.catch(() => { cachedLink = null; });
  return promise;
}

export function warmSupport() {
  deskLink().then((url) => {
    try {
      const origin = new URL(url).origin;
      if (document.querySelector(`link[rel=preconnect][href="${origin}"]`)) return;
      const link = document.createElement("link");
      link.rel = "preconnect";
      link.href = origin;
      document.head.appendChild(link);
    } catch (_) { /* a hint only */ }
  }).catch(() => {});
}

function useDesk(open, ticket) {
  const [desk, setDesk] = useState({ mode: ticket ? "own" : "loading", url: "" });
  useEffect(() => {
    if (!open) return undefined;
    if (ticket) { setDesk((d) => ({ ...d, mode: "own" })); return undefined; }
    let live = true;
    setDesk((d) => (d.mode === "embed" && d.url ? d : { mode: "loading", url: d.url }));
    deskLink()
      .then((url) => { if (live) setDesk({ mode: "embed", url }); })
      .catch(() => { if (live) setDesk({ mode: "own", url: "" }); });
    return () => { live = false; };
  }, [open, ticket]);
  return [desk, setDesk];
}

const popup = {
  position: "fixed", right: 24, bottom: 24, zIndex: 1200, width: "min(420px, calc(100vw - 32px))", height: "min(680px, calc(100vh - 48px))",
  background: "#FAFBFC", borderRadius: 16, overflow: "hidden", boxShadow: "0 18px 48px rgba(15,23,42,0.24), 0 2px 8px rgba(15,23,42,0.08)",
  border: `1px solid ${C.border}`, display: "flex", flexDirection: "column", fontFamily: FONT_BODY,
};

// Their screen has its own header and close button; it tells us when it is ready and when that button is pressed.
function DeskFrame({ url, visible, onClose, onSimple }) {
  const frame = useRef(null);
  const [ready, setReady] = useState(false);
  const [slow, setSlow] = useState(false);
  useEffect(() => { setReady(false); setSlow(false); }, [url]);
  useEffect(() => {
    let origin = "";
    try { origin = new URL(url).origin; } catch (_) { return undefined; }
    const hear = (e) => {
      if (e.origin !== origin || e.source !== frame.current?.contentWindow) return;
      const type = e.data && e.data.type;
      if (type === "AIV_EMBED_READY") setReady(true);
      if (type === "AIV_SUPPORT_WIDGET_CLOSE") onClose();
    };
    window.addEventListener("message", hear);
    return () => window.removeEventListener("message", hear);
  }, [url, onClose]);
  useEffect(() => {
    if (!visible || ready) return undefined;
    const t = setTimeout(() => setSlow(true), READY_WAIT_MS);
    return () => clearTimeout(t);
  }, [visible, ready, url]);
  return (
    <div role="dialog" aria-label="Support" aria-hidden={visible ? undefined : true}
      style={{ ...popup, visibility: visible ? "visible" : "hidden", pointerEvents: visible ? "auto" : "none" }}>
      {!ready ? (
        <header style={{ display: "flex", alignItems: "center", gap: 10, padding: "12px 14px", borderBottom: `1px solid ${C.border}`, background: "#fff" }}>
          <Headset size={18} color={C.textInk} />
          <div style={{ flex: 1, fontSize: 14, fontWeight: 700, color: C.textInk }}>Support</div>
          <button type="button" aria-label="Close support" onClick={onClose} style={{ border: "none", background: "transparent", cursor: "pointer", color: C.slate, padding: 4 }}><X size={18} /></button>
        </header>
      ) : null}
      <div style={{ position: "relative", flex: 1, minHeight: 0 }}>
        <iframe ref={frame} aria-label="Support desk" src={url} allow="clipboard-write" referrerPolicy="no-referrer"
          style={{ position: "absolute", inset: 0, width: "100%", height: "100%", border: "none", background: "#fff", opacity: ready ? 1 : 0, transition: "opacity .15s" }} />
        {!ready ? (
          <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", alignContent: "center", gap: 12, padding: 24, textAlign: "center", fontSize: 12.5, color: C.slate }}>
            <span className="support-spin" aria-hidden="true" />
            <span>{slow ? "Support is taking longer than usual to open." : "Opening support…"}</span>
            {slow ? <button type="button" onClick={onSimple} style={btn(false)}>Use the simple view</button> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function SupportPanel({ open, ticket, where, onClose }) {
  const [view, setView] = useState(() => (ticket ? { name: "ticket", number: ticket } : { name: "list" }));
  const [desk, setDesk] = useDesk(open, ticket);
  useEffect(() => { if (open) setView(ticket ? { name: "ticket", number: ticket } : { name: "list" }); }, [open, ticket]);
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open, onClose]);
  const simple = useCallback(() => setDesk((d) => ({ ...d, mode: "own" })), [setDesk]);
  const style = <style>{`.support-row:hover{border-color:var(--ui-accent) !important;background:var(--ui-hover,#F5F7FB) !important}
.support-spin{width:22px;height:22px;border-radius:99px;border:2.5px solid ${C.border};border-top-color:${C.cobalt};animation:support-spin .8s linear infinite}
@keyframes support-spin{to{transform:rotate(360deg)}}`}</style>;
  // Once opened, their screen stays loaded while hidden so the next open is instant.
  const frame = desk.url ? <DeskFrame url={desk.url} visible={open && desk.mode === "embed"} onClose={onClose} onSimple={simple} /> : null;
  if (!open) return frame ? <>{style}{frame}</> : null;
  if (desk.mode === "embed") return <>{style}{frame}</>;
  const title = desk.mode === "loading" ? "Support" : view.name === "new" ? "Report an issue" : view.name === "ticket" ? "Support ticket" : "Support";
  return (
    <>
      {style}
      {frame}
      <div role="dialog" aria-label={title} style={popup}>
        <header style={{ display: "flex", alignItems: "center", gap: 10, padding: "12px 14px", borderBottom: `1px solid ${C.border}`, background: "#fff" }}>
          <Headset size={18} color={C.textInk} />
          <div style={{ flex: 1, fontSize: 14, fontWeight: 700, color: C.textInk }}>{title}</div>
          <button type="button" aria-label="Close support" onClick={onClose} style={{ border: "none", background: "transparent", cursor: "pointer", color: C.slate, padding: 4 }}><X size={18} /></button>
        </header>
        {desk.mode === "loading" ? (
          <div style={{ flex: 1, display: "grid", placeItems: "center", alignContent: "center", gap: 12, fontSize: 12.5, color: C.slate }}>
            <span className="support-spin" aria-hidden="true" />
            <span>Opening support…</span>
          </div>
        ) : (
          <div style={{ flex: 1, overflowY: "auto", padding: 16 }}>
            {view.name === "new" ? (
              <NewTicket where={where} onCancel={() => setView({ name: "list" })}
                onCreated={(t) => setView({ name: "ticket", number: t.ticket_number, notice: `Sent as ${t.ticket_number}. We've emailed you a copy, and replies will show here.` })} />
            ) : view.name === "ticket" ? (
              <Ticket number={view.number} notice={view.notice} onBack={() => setView({ name: "list" })} />
            ) : (
              <TicketList onOpen={(n) => setView({ name: "ticket", number: n })} onNew={() => setView({ name: "new" })} />
            )}
          </div>
        )}
      </div>
    </>
  );
}
