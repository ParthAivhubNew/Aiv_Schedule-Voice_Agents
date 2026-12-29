import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { C } from "../../tokens";
import { Spinner } from "../../app/Loader";
import { Check, ExternalLink, X } from "lucide-react";

const WORDS = { website: "website", phone: "phone number", email: "email", linkedin: "LinkedIn page", facebook: "Facebook page", x: "X profile", instagram: "Instagram profile" };
// Every public page a company can be looked up on, one icon each. The lookups are independent of one another.
export const SOCIAL = ["linkedin", "facebook", "x", "instagram"];
const WIDTH = 440;

const shortSource = (u) => String(u || "").replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "").slice(0, 52);
const isLink = (v) => /^https?:/i.test(String(v || ""));

// Motion has one job here: show where the eye should go. The panel settles in, the cards follow one after another so the first (best) match reads
// first, and the chosen card changes its border and fill. Nothing loops. Reduced-motion turns all of it off.
const CSS = `
@keyframes po-in{from{opacity:0;transform:translateY(6px) scale(.985)}to{opacity:1;transform:none}}
@keyframes po-card{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes po-tick{from{transform:scale(.4);opacity:0}to{transform:scale(1);opacity:1}}
@keyframes po-open{from{opacity:0;max-height:0}to{opacity:1;max-height:220px}}
.po-panel{animation:po-in .18s cubic-bezier(.2,.7,.3,1) both}
.po-card{animation:po-card .22s cubic-bezier(.2,.7,.3,1) both;transition:border-color .15s,background-color .15s,box-shadow .15s}
.po-card:hover{border-color:var(--ui-accent)}
.po-card:focus-within{outline:2px solid var(--ui-accent);outline-offset:1px}
.po-dot{transition:background-color .15s,border-color .15s}
.po-tick{animation:po-tick .16s cubic-bezier(.2,.9,.3,1.3) both}
.po-open{overflow:hidden;animation:po-open .2s ease-out both}
@media (prefers-reduced-motion:reduce){.po-panel,.po-card,.po-tick,.po-open{animation:none}.po-card,.po-dot{transition:none}}
`;

function Candidate({ o, index, chosen, only, busy, disabled, onSelect }) {
  const likely = o.label === "Likely";
  const reasons = (o.reasons || []).slice(0, 3);
  return (
    <label className="po-card" style={{ animationDelay: `${index * 45}ms`, display: "grid", gridTemplateColumns: "22px 1fr", gap: 10, padding: 12, borderRadius: 10, cursor: disabled ? "default" : "pointer",
      border: `1.5px solid ${chosen ? C.cobalt : C.border}`, background: chosen ? C.cobaltSoft : C.surface }}>
      <input type="radio" name="po-choice" checked={chosen} disabled={disabled} onChange={() => onSelect(o.value)} aria-label={o.title || shortSource(o.value)} style={{ position: "absolute", opacity: 0, width: 1, height: 1 }} />
      <span className="po-dot" aria-hidden="true" style={{ width: 20, height: 20, borderRadius: 999, marginTop: 1, display: "grid", placeItems: "center", boxSizing: "border-box",
        border: `1.5px solid ${chosen ? C.cobalt : C.border}`, background: chosen ? C.cobalt : "transparent", color: C.onAccent }}>
        {chosen ? <Check className="po-tick" size={12} strokeWidth={3} /> : null}
      </span>
      <span style={{ display: "grid", gap: 4, minWidth: 0 }}>
        <span style={{ display: "flex", gap: 8, alignItems: "baseline", flexWrap: "wrap" }}>
          <strong style={{ fontSize: 14, overflowWrap: "anywhere", flex: "1 1 180px", color: C.textInk }}>{o.title || (isLink(o.value) ? shortSource(o.value) : o.value)}</strong>
          <span style={{ fontSize: 11.5, fontWeight: 600, padding: "2px 8px", borderRadius: 6, background: likely ? C.limeSoft : C.paperSoft, color: likely ? C.limeInk : C.slate }}>{likely ? "Likely match" : "Possible match"}</span>
        </span>
        {isLink(o.value) ? (
          <a href={o.value} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} style={{ fontSize: 12, color: C.cobalt, overflowWrap: "anywhere", display: "inline-flex", gap: 4, alignItems: "center" }}>
            {shortSource(o.value)} <ExternalLink size={11} aria-hidden="true" /><span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Open this page in a new tab to check it</span>
          </a>
        ) : null}
        {o.note ? <span style={{ fontSize: 12.5, color: C.slate, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{o.note}</span> : null}
        {reasons.length ? (
          <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {reasons.map((r) => <span key={r} style={{ fontSize: 11.5, padding: "1px 7px", borderRadius: 6, border: `1px solid ${C.border}`, color: C.slate }}>{r}</span>)}
          </span>
        ) : null}
        {o.picks ? <span style={{ fontSize: 11.5, color: C.green }}>Confirmed as correct by {o.picks} {o.picks === 1 ? "other user" : "other users"}</span> : null}
        {(o.sources || []).length ? (
          <span style={{ fontSize: 12, color: C.slate }}>Seen on {o.sources.map((u) => <a key={u} href={u} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} style={{ color: C.cobalt, marginRight: 8, overflowWrap: "anywhere" }}>{shortSource(u)}</a>)}</span>
        ) : null}
        {only && chosen && busy ? <span style={{ fontSize: 12, color: C.slate }}>Saving…</span> : null}
      </span>
    </label>
  );
}

// Where the popover goes: just under the button it came from, kept on screen. No anchor on the page: centred.
function place(anchorKey) {
  const el = anchorKey ? document.querySelector(`[data-reach="${anchorKey}"]`) : null;
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const width = Math.min(WIDTH, window.innerWidth - 24);
  const left = Math.max(12, Math.min(r.left, window.innerWidth - width - 12));
  const below = window.innerHeight - r.bottom - 16;
  const above = r.top - 16;
  const useAbove = below < 260 && above > below;
  return { left, width, ...(useAbove ? { bottom: window.innerHeight - r.top + 6, maxHeight: Math.max(220, above) } : { top: r.bottom + 6, maxHeight: Math.max(220, below) }) };
}

// A lookup that could not be sure: the closest few, right under the button that was pressed. The best match is already selected, so the usual
// answer is one press on "Use this page". Nothing is saved or charged until then. "None of these" remembers the answer so the same pages are not offered
// again; "Paste the link" lets the person supply the page themselves.
export function PickOptions({ kind, company, options, anchorKey, onPick, onClose, onRetry, onReject, onPaste, enrich = false }) {
  const [items, setItems] = useState(options);
  const [choice, setChoice] = useState(() => (options || [])[0]?.value || "");
  const [panelOpen, setPanelOpen] = useState(""); // "", "details" or "paste"
  const [text, setText] = useState("");
  const [link, setLink] = useState("");
  const [again, setAgain] = useState(false);
  const [miss, setMiss] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [pos, setPos] = useState(() => place(anchorKey));
  const box = useRef(null);
  useLayoutEffect(() => {
    const reposition = () => setPos(place(anchorKey));
    reposition();
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => { window.removeEventListener("resize", reposition); window.removeEventListener("scroll", reposition, true); };
  }, [anchorKey]);
  // The parent hands in a new onClose on every render (the credits chip refreshes on a timer). Reading it through a ref keeps this
  // effect from re-running, which used to pull focus out of the text box in the middle of typing.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    box.current?.focus({ preventScroll: true });
    const onKey = (e) => { if (e.key === "Escape") closeRef.current(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const run = async (tag, fn, then) => {
    setBusy(tag);
    setError("");
    try { await fn(); then(); } catch (e) { setError(e.message || "That didn't save. Try again."); setBusy(""); }
  };
  const list = items.slice(0, 5);
  const page = SOCIAL.includes(kind) || kind === "website";
  const one = list.length === 1;
  const word = WORDS[kind] || kind;
  const chosen = list.find((o) => o.value === choice) || null;
  const canRemember = Boolean(onReject) && list.length > 0;
  const none = () => run("none", () => (canRemember ? onReject(list.map((o) => o.value)) : Promise.resolve()), onClose);
  const paste = () => {
    const v = link.trim();
    if (!v) return;
    if (!isLink(v)) { setError("Paste the full address, starting with https://"); return; }
    run("paste", () => onPaste(v), onClose);
  };
  const retry = async () => {
    if (!text.trim() || again) return;
    setAgain(true);
    setMiss("");
    try {
      const r = await onRetry(text.trim());
      if (r.done) { onClose(); return; }
      if ((r.options || []).length) { setItems(r.options); setChoice(r.options[0].value); setText(""); } else { setItems([]); setChoice(""); }
      setMiss((r.options || []).length ? "Here are the closest matches with your details added." : "Still no match. Add a little more detail and search again.");
    } catch (e) { setMiss(e.message || "We couldn't search just now. Try again later."); }
    setAgain(false);
  };
  const heading = !list.length ? `No confirmed ${word} for ${company} yet` : one ? `Is this the ${word} for ${company}?` : `Which is the ${word} for ${company}?`;
  const sub = !list.length
    ? `${SOCIAL.includes(kind) ? `We searched the web for the ${word}.` : "We searched the web, read the company's own pages and ran the deep web search."} Nothing was confirmed, so nothing is shown as theirs.`
    : one ? `We found one possible match but are not sure.${page ? " Open it to check." : ""}` : page ? "Best match first. Open a page to check it, then choose." : `Best match first. Nothing is saved until you choose.${enrich && list[0]?.account_id ? " Choosing is free." : ""}`;
  const input = { width: "100%", boxSizing: "border-box", padding: 8, borderRadius: 8, border: `1px solid ${C.border}`, font: "inherit", fontSize: 13 };
  const panel = (
    <div className="po-panel" role="dialog" aria-modal="false" aria-label={heading} ref={box} tabIndex={-1}
      style={{ outline: "none", background: C.surface, borderRadius: 14, overflow: "auto", padding: 16, display: "grid", gap: 12, boxShadow: "0 12px 40px rgba(0,0,0,.22)", border: `1px solid ${C.border}`,
        ...(pos ? { position: "fixed", zIndex: 320, ...pos } : { width: "min(480px,100%)", maxHeight: "90vh" }) }}>
      <style>{CSS}</style>
      <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 700 }}>{heading}</div>
          <div style={{ fontSize: 12.5, color: C.slate }}>{sub}</div>
        </div>
        <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onClose} aria-label="Close the matches" title="Close the matches"><X size={16} /></button>
      </div>
      {list.length ? (
        <div role="radiogroup" aria-label={heading} style={{ display: "grid", gap: 8, position: "relative" }}>
          {list.map((o, i) => <Candidate key={o.value} o={o} index={i} chosen={choice === o.value} only={one} busy={busy === "pick"} disabled={Boolean(busy)} onSelect={setChoice} />)}
        </div>
      ) : null}
      {error ? <div role="alert" style={{ fontSize: 12.5, color: C.red }}>{error}</div> : null}
      {list.length ? (
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--primary" disabled={!chosen || Boolean(busy)} onClick={() => run("pick", () => onPick(chosen), onClose)}
            title={`Save this as the company's ${word}`}>
            {busy === "pick" ? <Spinner size={13} /> : null} {page ? "Use this page" : kind === "phone" ? "Use this number" : "Use this email"}
          </button>
          <button type="button" className="ui-btn ui-btn--ghost" disabled={Boolean(busy)} onClick={none} title={canRemember ? "None of these is theirs. They will not be offered again" : "Close without choosing"}>
            {busy === "none" ? <Spinner size={13} /> : null} {one ? "Not this one" : "None of these"}
          </button>
        </div>
      ) : null}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", borderTop: `1px solid ${C.border}`, paddingTop: 10 }}>
        {onRetry ? <button type="button" aria-expanded={panelOpen === "details"} className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setPanelOpen(panelOpen === "details" ? "" : "details")}>{list.length ? "Search again with details" : "Add details"}</button> : null}
        {onPaste ? <button type="button" aria-expanded={panelOpen === "paste"} className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setPanelOpen(panelOpen === "paste" ? "" : "paste")}>Paste the link</button> : null}
        {!list.length ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={onClose}>Close</button> : null}
      </div>
      {onRetry && panelOpen === "details" ? (
        <div className="po-open" style={{ display: "grid", gap: 6 }}>
          <label htmlFor="pick-more" style={{ fontSize: 13, fontWeight: 600 }}>Tell us more</label>
          <textarea id="pick-more" value={text} onChange={(e) => setText(e.target.value.slice(0, 300))} rows={2} maxLength={300} disabled={again}
            placeholder="The town, the name they trade under, what they do, a person who works there" style={{ ...input, resize: "vertical" }} />
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <button type="button" title="Search again with these details" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!text.trim() || again} onClick={retry}>{again ? <Spinner size={12} /> : null} Search again</button>
            {miss ? <span role="status" style={{ fontSize: 12.5, color: C.slate }}>{miss}</span> : null}
          </div>
        </div>
      ) : null}
      {onPaste && panelOpen === "paste" ? (
        <div className="po-open" style={{ display: "grid", gap: 6 }}>
          <label htmlFor="pick-link" style={{ fontSize: 13, fontWeight: 600 }}>Their {word}</label>
          <input id="pick-link" type="url" inputMode="url" value={link} onChange={(e) => setLink(e.target.value.slice(0, 300))} disabled={busy === "paste"}
            onKeyDown={(e) => { if (e.key === "Enter") paste(); }} placeholder="https://" style={input} />
          <div><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={!link.trim() || Boolean(busy)} onClick={paste}>{busy === "paste" ? <Spinner size={12} /> : null} Use this link</button></div>
        </div>
      ) : null}
    </div>
  );
  if (pos) return panel;
  return <div style={{ position: "fixed", inset: 0, zIndex: 320, background: "rgba(15,23,42,.35)", display: "grid", placeItems: "center", padding: 16 }}>{panel}</div>;
}
