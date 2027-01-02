import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Loader, Spinner } from "../../app/Loader";
import {
  Archive, ArrowLeft, Ban, Bold, MessageSquare, Forward, FileText, Inbox, Italic, Link2, List, Mail, MailOpen, Paperclip, PenSquare,
  ChevronDown, ChevronRight, MoreHorizontal, Plus, RefreshCw, Reply, ReplyAll, Search, Send, ShieldAlert, Star, Trash2, Underline, X,
} from "lucide-react";
import { api } from "../../api/apiClient";
import { useBulkSelect } from "../../components/bulkSelect";
import { SelectAllNotice } from "../../components/SelectAllNotice";
import { notice } from "../../utils/notice";
import { ConnectMailboxForm, DoNotEmailView, RepliesList, ReplyWithTimes, SentList } from "./OutreachViews";
import { bulkDoneText, conversations, deliverability, deliverabilityChecks, DMARC_NOTE, MAIL_SELECT_CAP, MORE_FOLDERS, REPLY_CHIP, replyNextSay, replyNextStep } from "./mailBulk";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { askYes, askText } from "../../utils/ask";
import { ActionMenu } from "./ActionMenu";
import { fitFiles } from "./mailFiles";
import { NextLine } from "./StatStrip";

const FOLDERS = [
  ["inbox", "Inbox", Inbox], ["sent", "Sent", Send], ["drafts", "Drafts", FileText],
  ["archive", "Archive", Archive], ["spam", "Spam", ShieldAlert], ["trash", "Trash", Trash2],
];

const CAMPAIGN_VIEWS = [["c_replies", "Campaign replies", MessageSquare], ["c_sent", "Sent by campaigns", Send], ["c_dnc", "Do not email", Ban]];
// The rail, in the order people use it; Drafts, Spam and Trash wait under More folders.
const RAIL = ["c_replies", "inbox", "sent", "c_sent", "archive", "c_dnc"].map((id) => [...FOLDERS, ...CAMPAIGN_VIEWS].find(([k]) => k === id));

const CSS = `
.ml{display:grid;grid-template-columns:200px 350px minmax(0,1fr);height:calc(100vh - 170px);min-height:460px;background:${C.surface};border:1px solid ${C.border};border-radius:12px;overflow:hidden}
.ml-rail{border-right:1px solid ${C.border};padding:12px;display:flex;flex-direction:column;gap:4px;overflow-y:auto}
.ml-rail>*{flex:none}
.ml-list{border-right:1px solid ${C.border};display:flex;flex-direction:column;min-width:0;min-height:0}
.ml-read{display:flex;flex-direction:column;min-width:0;min-height:0}
.ml-folder{all:unset;cursor:pointer;display:flex;align-items:center;gap:9px;padding:8px 10px;border-radius:8px;font:500 13.5px ${FONT_BODY};color:${C.slate};box-sizing:border-box}
.ml-folder:hover{background:var(--ui-hover)}
.ml-folder.on{background:var(--ui-accent-soft);color:var(--ui-accent-ink);font-weight:600}
.ml-row{all:unset;cursor:pointer;display:flex;gap:10px;padding:10px 12px;border-bottom:1px solid ${C.borderLight};box-sizing:border-box;flex:1;min-width:0}
.ml-row:hover{background:${C.paperSoft}}
.ml-row.on{background:var(--ui-accent-soft)}
.ml-chip{all:unset;cursor:pointer;padding:3px 10px;border-radius:999px;border:1px solid ${C.border};font:500 12px ${FONT_BODY};color:${C.slate}}
.ml-chip.on{background:var(--ui-accent-soft);border-color:var(--ui-accent);color:var(--ui-accent-ink)}
.ml-wide{grid-column:2 / -1;min-width:0;min-height:0;overflow-y:auto;padding:16px 20px}
.ml-group{font:500 12.5px ${FONT_BODY};color:${C.slate};margin:14px 10px 4px}
.ml-ibtn{all:unset;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:32px;height:32px;padding:0 8px;box-sizing:border-box;border-radius:8px;color:${C.slate};font:500 12.5px ${FONT_BODY}}
.ml-ibtn:hover{background:${C.paperSoft};color:${C.ink}}
.ml-ibtn[disabled]{opacity:.4;cursor:default}
.ml-back{display:none}
.ml-tag{display:inline-block;padding:1px 8px;border-radius:999px;font:600 11px ${FONT_BODY};white-space:nowrap}
.ml-tag.green{background:${C.successBg};color:${C.successInk}}.ml-tag.blue{background:${C.infoBg};color:${C.infoInk}}.ml-tag.slate{background:${C.neutralSoft};color:${C.neutralInk}}.ml-tag.red{background:${C.dangerBg};color:${C.dangerInk}}
.ml-step{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 14px;border-bottom:1px solid ${C.border};background:var(--ui-accent-soft)}
.ml-step .ui-btn{min-height:40px}
.ml-top{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;margin-bottom:12px}
.ml-foot{display:flex;gap:8px;flex-wrap:wrap;padding:10px 14px;border-top:1px solid ${C.border}}
.ml-kv{display:flex;justify-content:space-between;gap:8px;align-items:center;margin:3px 0}
.ml-modal{position:fixed;inset:0;z-index:1000;background:rgba(15,18,28,.45);display:flex;align-items:flex-start;justify-content:center;padding:5vh 16px;overflow-y:auto}
.ml-modal-box{width:min(100%,640px);background:${C.surface};border-radius:14px;padding:20px;display:grid;gap:12px;box-shadow:0 12px 40px rgba(15,18,28,.25)}
.ml-card{margin:10px 0 0;padding:10px;border:1px solid ${C.border};border-radius:10px;background:${C.surface};font:12px/1.5 ${FONT_BODY};color:${C.slate}}
@keyframes ml-spin{to{transform:rotate(360deg)}}
@media (max-width:900px){
  .ml{grid-template-columns:1fr;height:calc(100dvh - 260px)}
  .ml>*{display:none}
  .ml[data-pane="list"]>.ml-wide{display:block}
  .ml[data-pane="folders"]>.ml-rail,.ml[data-pane="list"]>.ml-list,.ml[data-pane="read"]>.ml-read{display:flex}
  .ml-back{display:inline-flex}
}
`;

const small = { fontFamily: FONT_BODY, fontSize: 12, color: C.slate };
const inputStyle = { width: "100%", boxSizing: "border-box", padding: "8px 10px", borderRadius: 8, border: `1px solid ${C.border}`, fontFamily: FONT_BODY, fontSize: 13, background: C.surface, color: C.ink };

const asDate = (iso) => (iso ? new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`) : null);
function shortWhen(iso) {
  const d = asDate(iso);
  if (!d) return "";
  const now = new Date();
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString([], now.getFullYear() === d.getFullYear() ? { day: "numeric", month: "short" } : { day: "numeric", month: "short", year: "numeric" });
}
const fullWhen = (iso) => { const d = asDate(iso); return d ? d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : ""; };
const who = (p) => (p && (p.name || p.email)) || "";
const esc = (s) => String(s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const size = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

// An email's own HTML, shown in a locked frame: no scripts, and pictures from the web only when asked for.
function Body({ msg, images }) {
  if (!msg.body_html) return <div style={{ whiteSpace: "pre-wrap", fontFamily: FONT_BODY, fontSize: 13.5, color: C.ink, overflowWrap: "anywhere" }}>{msg.body_text}</div>;
  const policy = `default-src 'none'; style-src 'unsafe-inline'; img-src data: ${images ? "https: http:" : ""}`;
  const doc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="${policy}"><base target="_blank"><style>body{margin:0;font:14px/1.5 system-ui,sans-serif;color:#12141c;overflow-wrap:anywhere}img{max-width:100%;height:auto}blockquote{margin:8px 0 8px 4px;padding-left:10px;border-left:3px solid #ddd;color:#555}</style>${msg.body_html}`;
  return <Frame doc={doc} />;
}

function Frame({ doc }) {
  const ref = useRef(null);
  const fit = () => {
    try { const d = ref.current.contentDocument; ref.current.style.height = `${Math.min(d.documentElement.scrollHeight + 4, 4000)}px`; } catch (_) { /* a locked frame can refuse */ }
  };
  return <iframe ref={ref} title="Email" sandbox="allow-same-origin allow-popups" srcDoc={doc} onLoad={fit} style={{ width: "100%", border: "none", minHeight: 40, display: "block" }} />;
}

async function save(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

// ── Writing ─────────────────────────────────────────────────────────────────
export function Compose({ boxes, start, onClose, onSent, onDraftSaved }) {
  const [form, setForm] = useState(() => ({
    mailbox_id: start.mailbox_id || boxes[0]?.id || "", from_address: "", to: start.to || "", cc: start.cc || "", bcc: start.bcc || "",
    subject: start.subject || "", in_reply_to_id: start.in_reply_to_id || "",
  }));
  const [showCc, setShowCc] = useState(Boolean(start.cc || start.bcc));
  const [files, setFiles] = useState([]); // chosen, not yet kept with the draft
  const [kept, setKept] = useState(start.files || []); // kept with the draft on the server
  const [keeping, setKeeping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const editor = useRef(null);
  const dirty = useRef(false);
  const draftId = useRef(start.draft_id || "");
  const latest = useRef(form);
  latest.current = form;
  const line = useRef(Promise.resolve());
  const over = useRef(false); // sent or discarded: a late auto-save must not bring the draft back
  const box = boxes.find((b) => b.id === form.mailbox_id);

  useEffect(() => {
    const sig = start.draft_id || start.in_reply_to_id ? "" : (box?.signature ? `<br><br>${esc(box.signature).replace(/\n/g, "<br>")}` : "");
    if (editor.current) editor.current.innerHTML = (start.html || "") + sig;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const body = () => editor.current?.innerHTML || "";
  const payload = () => ({ ...latest.current, draft_id: draftId.current, body_html: body() });
  // One at a time: two saves at once would make two drafts.
  const inLine = (fn) => { const p = line.current.then(fn); line.current = p.catch(() => {}); return p; };
  const set = (k) => (e) => { dirty.current = true; setForm((f) => ({ ...f, [k]: e.target.value })); };

  const putDraft = async () => {
    if (over.current || !latest.current.mailbox_id) return;
    dirty.current = false;
    try {
      const r = await api.mailSaveDraft({ ...payload(), id: draftId.current });
      draftId.current = r.message.id;
      setSaved("Saved as draft");
      onDraftSaved && onDraftSaved();
    } catch (e) { dirty.current = true; setSaved(""); throw e; }
  };
  const keepFiles = (chosen) => inLine(async () => {
    if (over.current || !chosen.length) return;
    setKeeping(true);
    try {
      if (!draftId.current) await putDraft();
      const r = await api.mailDraftFiles(draftId.current, chosen);
      setKept(r.message.attachments);
      setFiles((f) => f.filter((x) => !chosen.includes(x)));
      setSaved("Saved as draft");
      onDraftSaved && onDraftSaved();
    } finally { setKeeping(false); }
  });

  useEffect(() => {
    if (!dirty.current) return undefined;
    const t = setTimeout(() => inLine(putDraft).catch(() => {}), 2500);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form]);

  // Closing keeps what was typed and attached. When it can't be saved the window stays open, so nothing is lost.
  const closeKeep = async () => {
    setError("");
    try {
      await inLine(async () => { if (dirty.current) await putDraft(); });
      await keepFiles(files);
      onClose(Boolean(draftId.current));
    } catch (e) { setError(`The draft could not be saved, so it is still open. ${e.message || ""} Try again, or press Discard.`); }
  };
  const send = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await inLine(() => api.mailSend(payload(), files));
      over.current = true;
      onSent(r.message);
    } catch (e) { setError(e.message || "Could not send."); setBusy(false); }
  };
  const discard = async () => {
    over.current = true;
    await inLine(async () => { if (draftId.current) { try { await api.mailActions([draftId.current], "delete_forever"); } catch (_) { /* nothing to remove */ } } });
    notice(draftId.current ? "Draft discarded." : "Discarded.");
    onClose(false);
  };
  const cmd = (name, arg) => { editor.current?.focus(); document.execCommand(name, false, arg); dirty.current = true; setSaved(""); };
  const link = async () => {
    const sel = window.getSelection();
    const spot = sel && sel.rangeCount && editor.current?.contains(sel.anchorNode) ? sel.getRangeAt(0).cloneRange() : null;
    const u = await askText({ title: "Add a link", label: "Link address", placeholder: "https://…", confirm: "Add link", maxLength: 2000 });
    if (!u || !/^https?:\/\//i.test(u)) return;
    window.setTimeout(() => { // once the dialog has closed and given the focus back
      editor.current?.focus();
      if (spot) { sel.removeAllRanges(); sel.addRange(spot); }
      cmd("createLink", u);
    }, 0);
  };
  const addFiles = async (e) => {
    const { take, problem } = fitFiles([...kept, ...files], Array.from(e.target.files || []));
    e.target.value = "";
    setError(problem);
    if (!take.length) return;
    setFiles((f) => [...f, ...take]);
    try { await keepFiles(take); } catch (err) { setError(`${take.length === 1 ? take[0].name : "Your files"} could not be kept with the draft yet. ${err.message || ""} We try again when you close this.`); }
  };
  const removeKept = async (a) => {
    setError("");
    setKeeping(true);
    try { setKept((await inLine(() => api.mailDraftFileRemove(draftId.current, a.index, a.name))).message.attachments); }
    catch (e) { setError(e.message || "Couldn't remove that file."); }
    finally { setKeeping(false); }
  };
  const row = { display: "flex", alignItems: "center", gap: 8, borderBottom: `1px solid ${C.borderLight}`, padding: "4px 0" };

  return (
    <div role="presentation" style={{ position: "fixed", inset: 0, zIndex: 130, background: "rgba(18,20,28,.5)", display: "flex", alignItems: "center", justifyContent: "center", padding: 12 }}>
      <style>{CSS}</style>
      <div role="dialog" aria-label="Write an email" style={{ background: C.surface, borderRadius: 14, width: "100%", maxWidth: 720, maxHeight: "calc(100dvh - 24px)", display: "flex", flexDirection: "column", boxShadow: "0 24px 70px rgba(0,0,0,.25)" }}>
        <div style={{ display: "flex", alignItems: "center", padding: "12px 16px", borderBottom: `1px solid ${C.border}` }}>
          <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 15, flex: 1, color: C.ink }}>{start.in_reply_to_id || start.reply ? "Reply" : "New email"}</div>
          <button type="button" className="ml-ibtn" aria-label="Close" onClick={closeKeep}><X size={18} /></button>
        </div>
        <div style={{ padding: "8px 16px", overflowY: "auto", flex: 1, minHeight: 0 }}>
          <div style={row}>
            <span style={{ ...small, width: 44 }}>From</span>
            <select value={form.from_address || form.mailbox_id} aria-label="From" style={{ ...inputStyle, border: "none", padding: "6px 0" }}
              onChange={(e) => { dirty.current = true; const v = e.target.value; const b = boxes.find((x) => x.id === v); setForm((f) => (b ? { ...f, mailbox_id: b.id, from_address: "" } : { ...f, from_address: v })); }}>
              {boxes.map((b) => (
                <optgroup key={b.id} label={b.email}>
                  <option value={b.id}>{b.name ? `${b.name} <${b.email}>` : b.email}</option>
                  {(b.aliases || []).map((a) => <option key={a.address} value={a.address}>{a.name ? `${a.name} <${a.address}>` : a.address}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
          <div style={row}>
            <span style={{ ...small, width: 44 }}>To</span>
            <input aria-label="To" value={form.to} onChange={set("to")} placeholder="name@company.com, another@company.com" style={{ ...inputStyle, border: "none", padding: "6px 0" }} />
            {!showCc ? <button type="button" className="ml-chip" style={{ whiteSpace: "nowrap" }} onClick={() => setShowCc(true)}>Cc / Bcc</button> : null}
          </div>
          {showCc ? (
            <>
              <div style={row}><span style={{ ...small, width: 44 }}>Cc</span><input aria-label="Cc" value={form.cc} onChange={set("cc")} style={{ ...inputStyle, border: "none", padding: "6px 0" }} /></div>
              <div style={row}><span style={{ ...small, width: 44 }}>Bcc</span><input aria-label="Bcc" value={form.bcc} onChange={set("bcc")} style={{ ...inputStyle, border: "none", padding: "6px 0" }} /></div>
            </>
          ) : null}
          <div style={row}>
            <span style={{ ...small, width: 44 }}>Subject</span>
            <input aria-label="Subject" value={form.subject} onChange={set("subject")} style={{ ...inputStyle, border: "none", padding: "6px 0" }} />
          </div>
          <div style={{ display: "flex", gap: 2, padding: "8px 0 4px" }}>
            <button type="button" className="ml-ibtn" aria-label="Bold" onClick={() => cmd("bold")}><Bold size={15} /></button>
            <button type="button" className="ml-ibtn" aria-label="Italic" onClick={() => cmd("italic")}><Italic size={15} /></button>
            <button type="button" className="ml-ibtn" aria-label="Underline" onClick={() => cmd("underline")}><Underline size={15} /></button>
            <button type="button" className="ml-ibtn" aria-label="Bulleted list" onClick={() => cmd("insertUnorderedList")}><List size={15} /></button>
            <button type="button" className="ml-ibtn" aria-label="Link" onClick={link}><Link2 size={15} /></button>
          </div>
          <div ref={editor} contentEditable suppressContentEditableWarning role="textbox" aria-label="Message" aria-multiline="true"
            onInput={() => { dirty.current = true; setSaved(""); setForm((f) => ({ ...f })); }}
            style={{ minHeight: 200, outline: "none", fontFamily: FONT_BODY, fontSize: 14, lineHeight: 1.5, color: C.ink, overflowWrap: "anywhere", padding: "6px 0" }} />
          {kept.length || files.length ? (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", paddingTop: 8 }}>
              {kept.map((a) => (
                <span key={`k${a.index}${a.name}`} className="ml-chip on" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "default" }}>
                  <Paperclip size={12} /> {a.name} · {size(a.size)}
                  <button type="button" aria-label={`Remove ${a.name}`} disabled={keeping || busy} onClick={() => removeKept(a)} style={{ all: "unset", cursor: "pointer", display: "flex" }}><X size={12} /></button>
                </span>
              ))}
              {files.map((f, i) => (
                <span key={`${f.name}${i}`} className="ml-chip on" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "default" }}>
                  <Paperclip size={12} /> {f.name} · {size(f.size)}
                  <button type="button" aria-label={`Remove ${f.name}`} disabled={keeping || busy} onClick={() => setFiles((x) => x.filter((_, j) => j !== i))} style={{ all: "unset", cursor: "pointer", display: "flex" }}><X size={12} /></button>
                </span>
              ))}
            </div>
          ) : null}
        </div>
        {error ? <div role="alert" style={{ padding: "8px 16px", background: C.dangerBg, color: C.dangerInk, fontFamily: FONT_BODY, fontSize: 12.5 }}>{error}</div> : null}
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "10px 16px", borderTop: `1px solid ${C.border}`, flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--primary" disabled={busy || keeping || !form.to.trim()} onClick={send}>{busy ? "Sending…" : "Send"}</button>
          <label className="ml-ibtn" style={{ cursor: "pointer" }} title="Attach files"><Paperclip size={16} /> Attach<input type="file" multiple hidden disabled={keeping || busy} onChange={addFiles} /></label>
          <span role="status" style={{ ...small, flex: 1 }}>{keeping ? "Saving files…" : saved}</span>
          <button type="button" className="ml-ibtn" onClick={discard}><Trash2 size={15} /> Discard</button>
        </div>
      </div>
    </div>
  );
}

// The three steps for connecting an account, shown above the form.
function MailHowTo() {
  const step = { display: "flex", gap: 10, alignItems: "flex-start" };
  const num = { flex: "none", width: 22, height: 22, borderRadius: 999, background: "var(--ui-accent-soft)", color: "var(--ui-accent-ink)", font: `700 12px ${FONT_BODY}`, display: "grid", placeItems: "center" };
  return (
    <ol style={{ listStyle: "none", margin: 0, padding: 12, display: "grid", gap: 8, background: C.paperSoft, borderRadius: 10, fontFamily: FONT_BODY, fontSize: 13, color: C.ink }}>
      <li style={step}><span style={num}>1</span><span><b>Enter the address and password</b> of the account you send from, and pick your provider so the server settings fill in for you.</span></li>
      <li style={step}><span style={num}>2</span><span><b>Gmail or Outlook:</b> turn on IMAP and use an app password (2-step verification on), not your normal password.</span></li>
      <li style={step}><span style={num}>3</span><span><b>Press Test and connect.</b> We check the login first. Your mail then appears here, and you can add more accounts any time with Add mailbox.</span></li>
    </ol>
  );
}

// ── The screen ──────────────────────────────────────────────────────────────
export function MailView({ operator, outreach, start, composeTo = "", onComposeUsed, onOpenMailboxes }) {
  const [boxes, setBoxes] = useState(null);
  const [counts, setCounts] = useState({});
  const [folder, setFolder] = useState(start?.sub === "sent" ? "c_sent" : start?.sub === "suppression" ? "c_dnc" : start?.sub === "replies" ? "c_replies" : "inbox");
  const [boxId, setBoxId] = useState(start?.mailboxId || "");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState({ unread: false, starred: false, attachments: false });
  const [data, setData] = useState({ threads: [], total: 0, total_capped: false });
  const [loading, setLoading] = useState(true);
  const [more, setMore] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const sel = useBulkSelect(`${folder}|${boxId}|${query}|${filter.unread}|${filter.starred}|${filter.attachments}`);
  const [open, setOpen] = useState("");
  const [thread, setThread] = useState(null);
  const [images, setImages] = useState(false);
  const [compose, setCompose] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [pane, setPane] = useState("list");
  const [openMeta, setOpenMeta] = useState({ category: "", lead_id: "" }); // reply category and saved company of the open conversation
  const [moreFolders, setMoreFolders] = useState(false);
  const [health, setHealth] = useState([]); // /email/mailboxes: the last 7 days per mailbox
  const [adding, setAdding] = useState(false); // the "add an email account" popup
  const alive = useRef(true);
  // A new message asked for from another screen: opened once the mailboxes are known, with the address filled in.
  useEffect(() => {
    if (!composeTo || boxes === null) return;
    onComposeUsed?.();
    if (!boxes.length) { window.location.href = `mailto:${composeTo}`; return; }
    setCompose({ mailbox_id: boxId || boxes[0].id, to: composeTo });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [composeTo, boxes]);

  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => { const t = setTimeout(() => setQuery(q.trim()), 300); return () => clearTimeout(t); }, [q]);

  const flash = notice;
  const loadCounts = useCallback(() => api.mailCounts(boxId).then((r) => alive.current && setCounts(r.folders)).catch(() => {}), [boxId]);
  const loadList = useCallback(() => {
    if (folder.startsWith("c_")) { setLoading(false); return Promise.resolve(); }
    return api.mailMessages({ folder, mailbox_id: boxId, q: query, ...filter })
      .then((r) => { if (alive.current) { setData(r); setLoading(false); } })
      .catch(() => alive.current && setLoading(false));
  }, [folder, boxId, query, filter]);
  const loadMore = async () => {
    setMore(true);
    try {
      const r = await api.mailMessages({ folder, mailbox_id: boxId, q: query, ...filter, offset: data.threads.length });
      if (!alive.current) return;
      setData((d) => {
        const have = new Set(d.threads.map((t) => t.id));
        return { ...r, threads: [...d.threads, ...(r.threads || []).filter((t) => !have.has(t.id))] };
      });
    } catch (e) { notice(e.message || "Couldn't load more. Try again."); } finally { alive.current && setMore(false); }
  };
  const selectAll = async () => {
    const shown = data.threads.map((t) => t.id);
    if (data.total <= shown.length && !data.total_capped) { sel.selectAll(shown); return; }
    setSelecting(true);
    try {
      const r = await api.mailSelectAll({ folder, mailbox_id: boxId, q: query, ...filter });
      if (alive.current) sel.selectAll(r.ids || []);
    } catch (e) { notice(e.message || "Couldn't select them all. Try again."); } finally { alive.current && setSelecting(false); }
  };
  const loadBoxes = useCallback(() => api.mailMailboxes().then((r) => alive.current && setBoxes(r.mailboxes)).catch(() => alive.current && setBoxes([])), []);

  const sync = useCallback(async (force) => {
    setSyncing(true);
    try {
      const r = await api.mailSync(boxId, force);
      if (r.errors?.length) flash(`Could not read ${r.errors[0].mailbox}: ${r.errors[0].error}`);
      else if (force) flash(r.added ? `${r.added} new email${r.added === 1 ? "" : "s"}` : "You are up to date");
      await Promise.all([loadList(), loadCounts(), loadBoxes()]);
    } catch (e) { force && flash(e.message || "Could not check for mail."); } finally { alive.current && setSyncing(false); }
  }, [boxId, loadList, loadCounts, loadBoxes]);

  useEffect(() => { loadBoxes(); }, [loadBoxes]);
  useEffect(() => { api.emailMailboxes().then((r) => alive.current && setHealth(r.mailboxes || [])).catch(() => {}); }, []);
  useEffect(() => { setLoading(true); loadList(); loadCounts(); }, [loadList, loadCounts]);
  useEffect(() => {
    sync(false);
    const t = setInterval(() => sync(false), 60000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boxId]);

  const openThread = async (t) => {
    if ("reply_category" in t) setOpenMeta({ category: t.reply_category || "", lead_id: t.lead_id || "" });
    setOpen(t.thread_key);
    setPane("read");
    setImages(false);
    try {
      const r = await api.mailThread(t.thread_key, folder);
      if (!alive.current) return;
      setThread(r.messages);
      const unread = r.messages.filter((m) => !m.is_read).map((m) => m.id);
      if (unread.length) {
        await api.mailActions(unread, "read");
        loadList(); loadCounts(); loadBoxes();
      }
    } catch (e) { flash(e.message || "Could not open it."); setThread([]); }
  };

  // bulk: the ids are conversations ticked in the list, so the whole of each one in this folder is acted on.
  const act = async (ids, action, done, bulk = false) => {
    if (!ids.length) return;
    try {
      await api.mailActions(ids, action, bulk ? { threads: true } : {});
      if (bulk) sel.clear(); else sel.drop(ids);
      flash(done || bulkDoneText(action, bulk ? ids.length : 0));
      const touched = thread && (thread.some((m) => ids.includes(m.id)) || (bulk && data.threads.some((t) => t.thread_key === open && ids.includes(t.id))));
      if (["archive", "trash", "spam", "inbox", "delete_forever"].includes(action) && touched) { setOpen(""); setThread(null); setPane("list"); }
      else if (touched) openThread({ thread_key: open });
      await Promise.all([loadList(), loadCounts()]);
    } catch (e) { flash(e.message || "That did not work."); }
  };

  const last = thread?.[thread.length - 1];
  const reply = (all) => {
    if (!last) return;
    const mine = new Set((boxes || []).map((b) => b.email.toLowerCase()));
    const sender = last.folder === "sent" ? (last.to[0]?.email || "") : last.from.email;
    const others = all ? [...last.to, ...(last.cc || [])].map((p) => p.email).filter((e) => !mine.has(e) && e !== sender) : [];
    const quoted = `<br><br><blockquote style="margin:0 0 0 4px;padding-left:10px;border-left:3px solid #ccc;color:#555">On ${esc(fullWhen(last.sent_at))}, ${esc(who(last.from))} wrote:<br>${esc(last.body_text).replace(/\n/g, "<br>")}</blockquote>`;
    setCompose({ mailbox_id: last.mailbox_id, to: sender, cc: others.join(", "), subject: /^re:/i.test(last.subject) ? last.subject : `Re: ${last.subject}`, in_reply_to_id: last.id, html: quoted });
  };
  const forward = () => {
    if (!last) return;
    const quoted = `<br><br>---------- Forwarded message ----------<br>From: ${esc(who(last.from))} &lt;${esc(last.from.email)}&gt;<br>Date: ${esc(fullWhen(last.sent_at))}<br>Subject: ${esc(last.subject)}<br><br>${esc(last.body_text).replace(/\n/g, "<br>")}`;
    setCompose({ mailbox_id: last.mailbox_id, subject: /^fwd?:/i.test(last.subject) ? last.subject : `Fwd: ${last.subject}`, html: quoted });
  };
  const editDraft = (m) => setCompose({ mailbox_id: m.mailbox_id, to: m.to.map((p) => p.email).join(", "), cc: (m.cc || []).map((p) => p.email).join(", "), bcc: (m.bcc || []).map((p) => p.email).join(", "), files: m.attachments || [], subject: m.subject, html: m.body_html || esc(m.body_text).replace(/\n/g, "<br>"), draft_id: m.id, in_reply_to_id: "", reply: Boolean(m.in_reply_to) });

  const markLost = async () => {
    if (!openMeta.lead_id) { flash("Save this company in Leads first, then you can mark it lost."); return; }
    try { await api.setLeadStage(openMeta.lead_id, "lost", "Not interested, from Mail"); flash("Marked as lost."); }
    catch (e) { flash(e.message || "Couldn't mark it lost."); }
  };
  const nextStep = replyNextStep(openMeta.category);
  const runStep = () => {
    if (!nextStep) return;
    if (nextStep.key === "reply") reply(false);
    else if (nextStep.key === "lost") markLost();
  };

  const pageIds = useMemo(() => data.threads.map((t) => t.id), [data.threads]);
  const allPicked = pageIds.length > 0 && pageIds.every((id) => sel.has(id));
  const chosen = useMemo(() => Array.from(sel.ids), [sel.ids]);
  const chosenWord = conversations(chosen.length);
  const inTrash = folder === "trash";
  const wide = folder.startsWith("c_");
  const current = boxes?.find((b) => b.id === boxId);
  const folderButton = ([id, label, Icon]) => {
    const c = counts[id] || {};
    const n = id === "drafts" ? c.total : c.unread;
    return (
      <button key={id} type="button" className={`ml-folder${folder === id ? " on" : ""}`} aria-current={folder === id} onClick={() => goFolder(id)}>
        <Icon size={16} /> <span style={{ flex: 1 }}>{label}</span>{n ? <span style={{ ...small, fontWeight: 700, color: id === "inbox" ? "var(--ui-accent)" : C.slate }} title={id === "drafts" ? `${n} draft${n === 1 ? "" : "s"}` : `${n} unread`}>{n}</span> : null}
      </button>
    );
  };
  const goFolder = (id) => { setFolder(id); setOpen(""); setThread(null); setPane("list"); };
  const unread = counts.inbox?.unread || 0;
  const onUnread = (folder === "inbox" && filter.unread) || Boolean(open); // already reading them: the next step is in the conversation
  const folderName = [...FOLDERS, ...CAMPAIGN_VIEWS].find(([id]) => id === folder)[1];
  const synced = (boxes || []).filter((b) => !boxId || b.id === boxId).map((b) => b.synced_at).filter(Boolean).sort().pop();
  const stopEmailing = async (email) => {
    if (!(await askYes(`Stop emailing ${email}? They go on your Do not email list, so no campaign writes to them again.`))) return;
    try { await api.emailAddSuppression(email); flash(`${email} is on your Do not email list.`); } catch (e) { flash(e.message || "Couldn't add them. Try again."); }
  };
  const shownHealth = health.filter((m) => !boxId || m.id === boxId);
  const toFix = shownHealth.reduce((n, m) => n + deliverabilityChecks(m).filter((c) => c.state !== "ok").length + (deliverability(m).warn ? 1 : 0), 0);

  // A new account was saved: show it here straight away, with its mail, instead of sending the person to another screen.
  const mailboxAdded = async () => { setAdding(false); await Promise.all([loadBoxes(), loadCounts(), loadList()]); outreach?.reloadMailboxes?.(); sync(true); };

  // Until the mailboxes are known the whole page waits, with the ring in the middle of it.
  if (boxes === null) return <Loader fill label="Loading your mail" />;
  if (boxes && !boxes.length) {
    return (
      <div className="ui-card" style={{ padding: "28px", maxWidth: 720, margin: "24px auto", display: "grid", gap: 12 }}>
        <div style={{ display: "grid", justifyItems: "center", gap: 8, textAlign: "center" }}>
          <Mail size={28} color={C.slate} aria-hidden="true" />
          <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 17, color: C.ink }}>Add your email account</div>
          <div style={{ ...small, fontSize: 13.5, maxWidth: 440 }}>Fill in the details below. Once it connects, your inbox, replies and sent emails show here.{operator?.is_admin ? "" : " You only see the accounts you connected."}</div>
        </div>
        <MailHowTo />
        <ConnectMailboxForm onConnected={mailboxAdded} />
      </div>
    );
  }

  return (
    <div>
      <style>{CSS}</style>
      {adding ? (
        <div className="ml-modal" onClick={() => setAdding(false)}>
          <div className="ml-modal-box" role="dialog" aria-modal="true" aria-label="Add an email account" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => { if (e.key === "Escape") setAdding(false); }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <strong style={{ fontFamily: FONT_DISPLAY, fontSize: 17, color: C.ink, flex: 1 }}>Add an email account</strong>
              <button type="button" className="ml-ibtn" aria-label="Close" onClick={() => setAdding(false)}><X size={16} /></button>
            </div>
            <MailHowTo />
            <ConnectMailboxForm onConnected={mailboxAdded} onCancel={() => setAdding(false)} />
          </div>
        </div>
      ) : null}
      {health.filter((m) => m.bounce_health?.state === "warning").map((m) => (
        <div key={m.id} role="status" style={{ marginBottom: 10, padding: "9px 12px", borderRadius: 10, background: C.warningBg, border: `1px solid ${C.pillWarnLine}`, color: C.warningInk, fontFamily: FONT_BODY, fontSize: 13 }}>
          <strong>{m.email}.</strong> {m.bounce_health.text}
        </div>
      ))}
      <div className="ml-top">
        <div style={{ flex: "1 1 280px", minWidth: 0 }}>
          {unread && !onUnread ? <NextLine what={`Next: read ${unread.toLocaleString()} unread ${unread === 1 ? "email" : "emails"}.`} why="They are in your inbox." button={unread === 1 ? "Show it" : "Show them"} onGo={() => { setQ(""); setFilter({ unread: true, starred: false, attachments: false }); goFolder("inbox"); }} />
            : <div role="status" style={{ ...small, fontSize: 13.5 }}>{unread ? `${unread.toLocaleString()} unread in your inbox.` : "You have read everything in your inbox."}{synced ? ` Last checked ${fullWhen(synced)}.` : ""}</div>}
        </div>
        <button type="button" className="ui-btn ui-btn--ghost" title="Check for new mail" onClick={() => sync(true)} disabled={syncing}>{syncing ? <Spinner size={15} /> : <RefreshCw size={15} />} Refresh</button>
        <button type="button" className={`ui-btn ui-btn--${open || (unread && !onUnread) ? "secondary" : "primary"}`} onClick={() => setCompose({ mailbox_id: boxId || boxes?.[0]?.id })} disabled={!boxes?.length}><PenSquare size={15} /> Write an email</button>
      </div>
      <div className="ml" data-pane={pane}>
        <nav className="ml-rail" aria-label="Folders">
          {RAIL.map(folderButton)}
          <button type="button" className="ml-folder" aria-expanded={moreFolders || MORE_FOLDERS.includes(folder)} onClick={() => setMoreFolders((v) => !v)}>
            {moreFolders || MORE_FOLDERS.includes(folder) ? <ChevronDown size={16} /> : <ChevronRight size={16} />} <span style={{ flex: 1 }}>More folders</span>
          </button>
          {moreFolders || MORE_FOLDERS.includes(folder) ? FOLDERS.filter(([id]) => MORE_FOLDERS.includes(id)).map(folderButton) : null}
          <label className="ml-group" htmlFor="ml-box">Mailbox</label>
          <select id="ml-box" value={boxId} title="Show the mail of one mailbox, or of all of them" style={{ ...inputStyle, textOverflow: "ellipsis" }} onChange={(e) => setBoxId(e.target.value)}>
            <option value="">All mailboxes</option>
            {(boxes || []).map((b) => <option key={b.id} value={b.id}>{b.email}{b.unread ? ` (${b.unread} unread)` : ""}</option>)}
          </select>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ alignSelf: "flex-start" }} onClick={() => setAdding(true)} title="Connect another email account to read and send from"><Plus size={15} /> Add mailbox</button>
          {shownHealth.length ? (
            <details className="ml-card" aria-label="Deliverability">
              <summary style={{ cursor: "pointer", fontWeight: 600, color: C.ink }} title="Whether your emails reach the inbox: bounces, complaints and your domain's settings">Deliverability{toFix ? <span className="ml-tag" style={{ marginLeft: 6, background: C.warningSoft, color: C.warningInk }}>{toFix} to fix</span> : null}</summary>
              <div style={{ margin: "6px 0" }}>The last 7 days</div>
              {shownHealth.map((m) => {
                const d = deliverability(m);
                return (
                  <div key={m.id} style={{ marginBottom: 8, color: d.warn ? C.warningInk : C.slate }}>
                    <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: C.ink, fontWeight: 600 }} title={m.email}>{m.email}</div>
                    <div title="Counted from campaign emails only. Bounce messages in the inbox from other mail are not included.">Campaign bounces: {d.bounce}</div>
                    <div>Complaints: {d.complaints}</div>
                    {deliverabilityChecks(m).map((c) => {
                      const tone = c.state === "ok" ? [C.successInk, C.successSoft] : c.state === "warn" ? [C.warningInk, C.warningSoft] : [C.pillBadInk, C.pillBadBg];
                      return (
                        <div key={c.key} style={{ margin: "3px 0" }}>
                          <div className="ml-kv"><span>{c.label}</span><span style={{ background: tone[1], color: tone[0], borderRadius: 999, padding: "1px 8px", fontWeight: 600, fontSize: 11.5 }}>{c.word}</span></div>
                          {c.how ? <details style={{ marginTop: 2 }}><summary style={{ cursor: "pointer", color: C.cobalt, fontSize: 12 }}>How to fix</summary><div style={{ fontSize: 12, lineHeight: 1.45, marginTop: 2 }}>{c.how}</div></details> : null}
                        </div>
                      );
                    })}
                  </div>
                );
              })}
              <div>{DMARC_NOTE}</div>
            </details>
          ) : null}
        </nav>

        {wide ? (
          <section className="ml-wide" aria-label={CAMPAIGN_VIEWS.find(([id]) => id === folder)[1]}>
            <button type="button" className="ml-ibtn ml-back" style={{ marginBottom: 8 }} onClick={() => setPane("folders")}><ArrowLeft size={16} /> {folderName}</button>
            {folder === "c_replies" ? <RepliesList /> : folder === "c_sent" ? <SentList outreach={outreach} initialMailbox={boxId} key={boxId || "all"} /> : <DoNotEmailView />}
          </section>
        ) : (<>
        <section className="ml-list" aria-label="Messages">
          <div style={{ padding: 10, borderBottom: `1px solid ${C.border}`, display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <button type="button" className="ml-ibtn ml-back" aria-label={`Folders. You are in ${folderName}`} onClick={() => setPane("folders")}><ArrowLeft size={16} /> {folderName}</button>
              <div style={{ position: "relative", flex: 1 }}>
                <Search size={14} color={C.slate} style={{ position: "absolute", left: 10, top: 10 }} />
                <input aria-label="Search mail" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search mail" style={{ ...inputStyle, paddingLeft: 30 }} />
              </div>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button type="button" className={`ml-chip${filter.unread || filter.starred || filter.attachments ? "" : " on"}`} aria-pressed={!(filter.unread || filter.starred || filter.attachments)} onClick={() => setFilter({ unread: false, starred: false, attachments: false })}>All</button>
              {[["unread", "Unread"], ["starred", "Starred"], ["attachments", "Attachment"]].map(([k, label]) => (
                <button key={k} type="button" className={`ml-chip${filter[k] ? " on" : ""}`} aria-pressed={filter[k]} onClick={() => setFilter((f) => ({ ...f, [k]: !f[k] }))}>{label}</button>
              ))}
            </div>
            <label style={{ ...small, display: "flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={allPicked} disabled={!pageIds.length} onChange={() => sel.togglePage(pageIds)} /> Select shown
              <span style={{ marginLeft: "auto" }} title="Emails on the same subject are grouped into one conversation">{conversations(data.total)}{data.total_capped ? "+" : ""}</span>
            </label>
            {chosen.length ? (
              <div style={{ display: "flex", gap: 2, alignItems: "center", flexWrap: "wrap" }} aria-label={`Actions for ${chosenWord}`}>
                {inTrash ? (
                  <>
                    <button type="button" className="ml-ibtn" title={`Move ${chosenWord} back to Inbox`} onClick={() => act(chosen, "inbox", "", true)}><Inbox size={15} /> Restore</button>
                    <button type="button" className="ml-ibtn" style={{ color: C.red }} onClick={async () => { if (await askYes(`Delete ${chosenWord} for good? This cannot be undone.`)) act(chosen, "delete_forever", "", true); }}><Trash2 size={15} /> Delete forever</button>
                  </>
                ) : (
                  <>
                    <button type="button" className="ml-ibtn" title={`Archive ${chosenWord}`} onClick={() => act(chosen, "archive", "", true)}><Archive size={15} /> Archive</button>
                    <button type="button" className="ml-ibtn" title={`Move ${chosenWord} to Trash`} onClick={() => act(chosen, "trash", "", true)}><Trash2 size={15} /> Delete</button>
                    <button type="button" className="ml-ibtn" title={`Mark ${chosenWord} as read`} onClick={() => act(chosen, "read", "", true)}><MailOpen size={15} /> Read</button>
                    <button type="button" className="ml-ibtn" title={`Mark ${chosenWord} as unread`} onClick={() => act(chosen, "unread", "", true)}><Mail size={15} /> Unread</button>
                    {folder !== "spam" ? <button type="button" className="ml-ibtn" title={`Move ${chosenWord} to Spam`} onClick={() => act(chosen, "spam", "", true)}><ShieldAlert size={15} /> Spam</button> : null}
                  </>
                )}
              </div>
            ) : null}
          </div>
          <SelectAllNotice sel={sel} pageIds={pageIds} total={data.total} capped={data.total_capped} reach={Math.min(data.total, MAIL_SELECT_CAP)}
            unit={["conversation", "conversations"]} busy={selecting} onSelectAll={selectAll} />
          <div style={{ overflowY: "auto", flex: 1, minHeight: 0 }}>
            {loading || !boxes ? <Loader fill label="Loading your mail" /> : !data.threads.length ? (
              <div style={{ ...small, padding: 20, fontSize: 13.5 }}>{query || filter.unread || filter.starred || filter.attachments ? "Nothing matches." : inTrash ? "Trash is empty." : folder === "inbox" ? "Your inbox is empty." : "Nothing here yet."}</div>
            ) : data.threads.map((t) => (
              <div key={t.id} style={{ display: "flex", alignItems: "stretch" }}>
                <input type="checkbox" aria-label={`Select ${t.subject || "email"}`} checked={sel.has(t.id)} onChange={() => sel.toggle(t.id)} style={{ margin: "14px 0 0 10px" }} />
                <button type="button" className={`ml-row${open === t.thread_key ? " on" : ""}`} onClick={() => (folder === "drafts" ? api.mailMessage(t.id).then((r) => editDraft(r.message)).catch((e) => notice(e.message || "Couldn't open that draft.")) : openThread(t))}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: "flex", gap: 6, alignItems: "baseline" }}>
                      <span style={{ fontFamily: FONT_BODY, fontSize: 13.5, fontWeight: t.unread_count ? 700 : 500, color: C.ink, flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {folder === "sent" || folder === "drafts" ? `To: ${who(t.to[0]) || "(no one)"}` : who(t.from)}{t.count > 1 ? <span style={{ ...small, marginLeft: 6 }}>{t.count}</span> : null}
                      </span>
                      <span style={small}>{shortWhen(t.sent_at)}</span>
                    </div>
                    <div style={{ fontFamily: FONT_BODY, fontSize: 13, fontWeight: t.unread_count ? 600 : 400, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{t.subject || "(no subject)"}</div>
                    {t.reply_category && REPLY_CHIP[t.reply_category] ? <div><span className={`ml-tag ${REPLY_CHIP[t.reply_category][1]}`}>{REPLY_CHIP[t.reply_category][0]}</span></div> : null}
                    <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <span style={{ ...small, flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{t.snippet}</span>
                      {t.has_attachments ? <Paperclip size={13} color={C.slate} aria-label="Has attachment" /> : null}
                      {t.is_starred ? <Star size={13} color={C.warningBright} fill={C.warningBright} aria-label="Starred" /> : null}
                      {t.unread_count ? <span aria-label="Unread" style={{ width: 8, height: 8, borderRadius: 999, background: "var(--ui-accent)" }} /> : null}
                    </div>
                  </div>
                </button>
              </div>
            ))}
            {!loading && data.threads.length && data.threads.length < data.total ? (
              <div style={{ padding: 10, textAlign: "center" }}>
                <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={more} onClick={loadMore}>{more ? "Loading…" : `Show more (${data.threads.length.toLocaleString()} of ${data.total.toLocaleString()}${data.total_capped ? "+" : ""})`}</button>
              </div>
            ) : null}
          </div>
        </section>

        <section className="ml-read" aria-label="Conversation">
          {!thread ? (
            <div style={{ ...small, margin: "auto", textAlign: "center", padding: 24, fontSize: 13.5 }}>
              <Mail size={26} color={C.slate} style={{ opacity: 0.6 }} /><div style={{ marginTop: 8 }}>Pick a conversation to read it.</div>
            </div>
          ) : (
            <>
              <div style={{ padding: "10px 14px", borderBottom: `1px solid ${C.border}`, display: "flex", alignItems: "center", gap: 6 }}>
                <button type="button" className="ml-ibtn ml-back" aria-label="Back to list" onClick={() => setPane("list")}><ArrowLeft size={16} /></button>
                <h2 style={{ fontFamily: FONT_DISPLAY, fontSize: 16, fontWeight: 600, color: C.ink, margin: 0, flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{last?.subject || "(no subject)"}</h2>
                {inTrash ? (
                  <>
                    <button type="button" className="ml-ibtn" onClick={() => act(thread.map((m) => m.id), "inbox", "Moved to Inbox")}><Inbox size={15} /> Restore</button>
                    <button type="button" className="ml-ibtn" style={{ color: C.red }} onClick={async () => { if (await askYes("Delete this conversation for good? This cannot be undone.")) act(thread.map((m) => m.id), "delete_forever", "Deleted for good"); }}><Trash2 size={15} /> Delete forever</button>
                  </>
                ) : <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => act(thread.map((m) => m.id), "archive", "Archived")}><Archive size={14} /> Archive</button>}
                {last ? <ActionMenu bare icon={MoreHorizontal} ariaLabel="More for this conversation" items={[
                  { label: last.is_starred ? "Remove star" : "Star", icon: Star, onClick: () => act([last.id], last.is_starred ? "unstar" : "star") },
                  !inTrash && { label: "Mark as unread", icon: Mail, onClick: () => act(thread.map((m) => m.id), "unread") },
                  !inTrash && "line",
                  !inTrash && { label: "Move to Spam", icon: ShieldAlert, onClick: () => act(thread.map((m) => m.id), "spam", "Moved to Spam") },
                  !inTrash && { label: "Delete", icon: Trash2, title: "Move this conversation to Trash", onClick: () => act(thread.map((m) => m.id), "trash", "Moved to Trash") },
                  last.folder !== "sent" && last.from?.email && { label: "Do not email this person", icon: Ban, danger: true, title: "Put them on your Do not email list. You will be asked first", onClick: () => stopEmailing(last.from.email) },
                ]} /> : null}
              </div>
              {nextStep && last && last.folder !== "sent" ? (
                <div className="ml-step">
                  <span className={`ml-tag ${REPLY_CHIP[openMeta.category][1]}`}>{REPLY_CHIP[openMeta.category][0]}</span>
                  <span style={{ fontFamily: FONT_BODY, fontSize: 13.5, color: C.ink, flex: "1 1 160px" }}>{replyNextSay(openMeta.category)}</span>
                  {nextStep.key === "times" ? <ReplyWithTimes r={{ email: last.from.email, name: last.from.name, subject: last.subject }} />
                    : nextStep.passive || nextStep.key === "wait" ? null
                    : <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={runStep}>{nextStep.label}</button>}
                </div>
              ) : null}
              <div style={{ overflowY: "auto", flex: 1, minHeight: 0, padding: "14px 18px" }}>
                {thread.some((m) => m.body_html) ? (
                  <label style={{ ...small, display: "flex", gap: 6, alignItems: "center", marginBottom: 10 }}>
                    <input type="checkbox" checked={images} onChange={(e) => setImages(e.target.checked)} /> Show pictures from the web
                  </label>
                ) : null}
                {thread.map((m, i) => <Message key={m.id} m={m} images={images} startOpen={i === thread.length - 1} />)}
              </div>
              {last ? (
                <div className="ml-foot">
                  <button type="button" className="ui-btn ui-btn--primary" onClick={() => reply(false)}><Reply size={15} /> Reply</button>
                  <button type="button" className="ui-btn ui-btn--ghost" onClick={() => reply(true)}><ReplyAll size={15} /> Reply all</button>
                  <button type="button" className="ui-btn ui-btn--ghost" onClick={forward}><Forward size={15} /> Forward</button>
                </div>
              ) : null}
            </>
          )}
        </section>
        </>)}
      </div>
      {compose ? (
        <Compose boxes={boxes || []} start={compose}
          onClose={(drafted) => { setCompose(null); if (drafted) flash("Kept in Drafts."); loadList(); loadCounts(); }}
          onDraftSaved={() => { loadCounts(); if (folder === "drafts") loadList(); }}
          onSent={() => { setCompose(null); flash("Sent"); loadList(); loadCounts(); if (open) openThread({ thread_key: open }); }} />
      ) : null}
    </div>
  );
}

function Message({ m, images, startOpen }) {
  const [openIt, setOpenIt] = useState(startOpen);
  const [busy, setBusy] = useState("");
  const download = async (a) => {
    setBusy(a.name);
    try { save(await api.mailAttachment(m.id, a.index), a.name); } catch (e) { notice(e.message || "Couldn't download that file."); } finally { setBusy(""); }
  };
  return (
    <div style={{ border: `1px solid ${C.border}`, borderRadius: 10, marginBottom: 10, overflow: "hidden" }}>
      <button type="button" onClick={() => setOpenIt((o) => !o)} style={{ all: "unset", cursor: "pointer", display: "flex", gap: 10, alignItems: "baseline", padding: "10px 14px", width: "100%", boxSizing: "border-box", background: openIt ? C.paperSoft : C.surface }}>
        <span style={{ fontFamily: FONT_BODY, fontWeight: 600, fontSize: 13.5, color: C.ink }}>{who(m.from)}</span>
        {openIt ? <span style={{ ...small, flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>to {m.to.map(who).join(", ")}</span> : <span style={{ ...small, flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{m.snippet}</span>}
        <span style={small}>{fullWhen(m.sent_at)}</span>
      </button>
      {openIt ? (
        <div style={{ padding: "6px 14px 14px" }}>
          {m.cc?.length ? <div style={{ ...small, marginBottom: 6 }}>Cc: {m.cc.map(who).join(", ")}</div> : null}
          <Body msg={m} images={images} />
          {m.attachments?.length ? (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12 }}>
              {m.attachments.map((a) => (
                <button key={a.index} type="button" className="ml-chip" disabled={!a.available || busy === a.name} onClick={() => download(a)} title={a.available ? "Download" : "Too large to keep here"} style={{ display: "inline-flex", gap: 6, alignItems: "center", opacity: a.available ? 1 : 0.5 }}>
                  <Paperclip size={12} /> {a.name} · {size(a.size)}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
