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

// Their own help desk screen, signed for this person; our panel is used when it can't be opened or for a ticket from a notice.
function useDesk(open, ticket) {
  const [desk, setDesk] = useState({ mode: ticket ? "own" : "loading", url: "" });
  useEffect(() => {
    if (!open) return undefined;
    if (ticket) { setDesk({ mode: "own", url: "" }); return undefined; }
    let live = true;
    setDesk({ mode: "loading", url: "" });
    api.supportEmbed()
      .then((r) => { if (live) setDesk(r && r.url ? { mode: "embed", url: r.url } : { mode: "own", url: "" }); })
      .catch(() => { if (live) setDesk({ mode: "own", url: "" }); });
    return () => { live = false; };
  }, [open, ticket]);
  return [desk, setDesk];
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
  if (!open) return null;
  const own = desk.mode === "own";
  const title = !own ? "Support" : view.name === "new" ? "Report an issue" : view.name === "ticket" ? "Support ticket" : "Support";
  return (
    <div role="dialog" aria-modal="true" aria-label={title} style={{ position: "fixed", inset: 0, zIndex: 1200, display: "flex", justifyContent: "flex-end" }}>
      <style>{`.support-row:hover{border-color:var(--ui-accent) !important;background:var(--ui-hover,#F5F7FB) !important}`}</style>
      <div onClick={onClose} style={{ position: "absolute", inset: 0, background: "rgba(15,23,42,0.28)" }} />
      <aside style={{ position: "relative", width: own ? "min(440px, 100vw)" : "min(560px, 100vw)", height: "100%", background: "#FAFBFC", boxShadow: "-8px 0 24px rgba(15,23,42,0.12)", display: "flex", flexDirection: "column", fontFamily: FONT_BODY }}>
        <header style={{ display: "flex", alignItems: "center", gap: 10, padding: "14px 16px", borderBottom: `1px solid ${C.border}`, background: "#fff" }}>
          <Headset size={18} color={C.textInk} />
          <div style={{ flex: 1, fontSize: 15, fontWeight: 700, color: C.textInk }}>{title}</div>
          <button type="button" aria-label="Close support" onClick={onClose} style={{ border: "none", background: "transparent", cursor: "pointer", color: C.slate, padding: 4 }}><X size={18} /></button>
        </header>
        {desk.mode === "loading" ? (
          <div style={{ flex: 1, padding: 16, fontSize: 12.5, color: C.slate }}>Opening support…</div>
        ) : desk.mode === "embed" ? (
          <>
            <iframe title="Support desk" src={desk.url} allow="clipboard-write" referrerPolicy="no-referrer"
              style={{ flex: 1, width: "100%", border: "none", background: "#fff" }} />
            <button type="button" onClick={() => setDesk({ mode: "own", url: "" })}
              style={{ border: "none", borderTop: `1px solid ${C.border}`, background: "#fff", padding: "8px 16px", fontSize: 11.5, color: C.slate, cursor: "pointer", textAlign: "left", fontFamily: FONT_BODY }}>
              Screen not loading? Use the simple view
            </button>
          </>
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
      </aside>
    </div>
  );
}
