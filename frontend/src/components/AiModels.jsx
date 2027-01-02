import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { api } from "../api/apiClient";
import { currentAiModels, loadAiModels, shownModel } from "../api/aiModelList";
import { getAiModelPick, onAiModelPick, setAiModelPick } from "../api/aiModelPick";
import { C, FONT_BODY } from "../tokens";

const text = { fontFamily: FONT_BODY };
const field = { display: "grid", gap: 4, fontSize: 12, fontWeight: 600, color: C.slate };
const btn = (primary, busy) => ({ ...text, minHeight: 36, padding: "0 14px", borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: busy ? "wait" : "pointer", border: `1px solid ${primary ? C.teal : C.border}`, background: primary ? C.teal : C.onAccent, color: primary ? C.onAccent : C.textInk, opacity: busy ? 0.7 : 1 });
const box = { ...text, display: "grid", gap: 10, padding: 14, border: `1px solid ${C.border}`, borderRadius: 10, background: C.surface };

function Note({ note }) {
  return note ? <div role="status" aria-live="polite" style={{ fontSize: 12.5, fontWeight: 600, color: note.ok ? C.successInk : C.red }}>{note.text}</div> : null;
}

// AI models, on two screens that share this form. Company models (Connectors, administrators only): everyone in the company can pick them, and
// one of them, or the built-in model, is the default. Personal models (My AI models, every person): added with the person's own key, and only
// that person sees and uses them. A model is a known provider's (its key and the model's name) or any OpenAI-style endpoint (its address and
// context size). The server sends one small test request before it saves a model, and a key is sealed and never shown again.
const STAR = <span aria-hidden="true" style={{ color: C.red }}> *</span>;
const EMPTY_MODEL = { label: "", provider: "", model: "", api_key: "", base_url: "", context_tokens: "", make_default: false };
const CUSTOM = "custom";
const row = { display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", padding: "10px 12px", border: `1px solid ${C.border}`, borderRadius: 8 };
const pill = { fontSize: 11.5, fontWeight: 700, padding: "2px 8px", borderRadius: 999, background: C.tealSoft, color: C.successInk };
const small = (busy) => ({ ...btn(false, busy), minHeight: 30, padding: "0 10px", fontSize: 12.5 });

export function modelAddProblem(v) {
  if (!v.provider) return "Choose a provider.";
  if (v.provider === CUSTOM) return v.base_url.trim() && Number(v.context_tokens) > 0 ? "" : "Fill in the address and the tokens per request.";
  return v.model.trim() && v.api_key.trim() ? "" : "Fill in the model name and the API key.";
}

export function OwnAiModels({ personal = false, onChanged }) {
  const [list, setList] = useState(currentAiModels);
  const [pick, setPick] = useState(getAiModelPick);
  useEffect(() => onAiModelPick(setPick), []);
  const [failed, setFailed] = useState(false);
  const [vals, setVals] = useState(EMPTY_MODEL);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState(null);
  const set = (k, v) => setVals((x) => ({ ...x, [k]: v }));
  const load = useCallback(() => loadAiModels(true).then((r) => { setList(r); setFailed(!r); }), []);
  useEffect(() => { load(); }, [load]);

  const run = async (kind, fn, okText) => {
    setBusy(kind);
    setNote(null);
    try {
      const res = await fn();
      setNote({ ok: true, text: res?.details || okText });
      await load();
      onChanged?.();
      return true;
    } catch (e) {
      setNote({ ok: false, text: e?.message || "That did not work. Try again." });
      return false;
    } finally {
      setBusy("");
    }
  };
  const add = async () => {
    const custom = vals.provider === CUSTOM;
    const useIt = personal && vals.make_default;
    const ok = await run("add", async () => {
      const res = await api.addAiModel({
        label: vals.label.trim(), provider: vals.provider, model: vals.model.trim(), api_key: vals.api_key.trim(), personal, make_default: !personal && vals.make_default,
        base_url: custom ? vals.base_url.trim() : "", context_tokens: custom ? Number(vals.context_tokens) : 0,
      });
      if (useIt && res?.id) setAiModelPick(res.id); // "use it for my requests": the person's pick, sent with their AI requests
      return res;
    }, "Checked and saved.");
    if (ok) {
      setVals(EMPTY_MODEL);
      setAdding(false);
    }
  };
  const makeDefault = (id, name) => run("default:" + id, () => api.setDefaultAiModel(id), `${name} is the default now.`);
  const remove = (m) => run("remove:" + m.id, () => api.removeAiModel(m.id), `${m.label} is removed.`);

  if (failed) return <div style={box}><Note note={{ ok: false, text: "Your models could not be loaded. Close this and open it again." }} /></div>;
  if (!list) return <div style={{ ...box, fontSize: 12.5, color: C.slate }}>Loading your models…</div>;
  const canEdit = personal || !!list.can_edit;
  const rows = list.models.filter((m) => !!m.personal === personal);
  const inUse = shownModel(list, pick);
  const custom = vals.provider === CUSTOM;
  const problem = modelAddProblem(vals);
  const full = rows.length >= ((personal ? list.max_personal : list.max) || 10);
  const input = { height: 38, fontSize: 13 };
  const defaultMark = <span style={pill}>Default</span>;

  return (
    <div style={box}>
      <div style={{ fontSize: 13, fontWeight: 700, color: C.ink }}>{personal ? "My own models" : "Your company's AI models"}</div>
      <div style={{ fontSize: 12.5, color: C.slate }}>{personal
        ? "Add a model with your own key. Only you can see and use it. The built-in model and the models your administrator added stay in your list as well."
        : "Everyone in your company can pick these on an AI screen, next to the message box. The default model answers unless someone picks another one. Each person can also add models of their own there, which only they can use."}</div>
      <div style={{ display: "grid", gap: 6 }}>
        {personal ? (rows.length ? null : <div style={{ ...row, fontSize: 12.5, color: C.slate }}>You have not added a model of your own yet.</div>) : <div style={row}>
          <div style={{ flex: "1 1 200px", minWidth: 0 }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: C.ink }}>Built-in model</div>
            <div style={{ fontSize: 12, color: C.slate }}>Provided by Outreach. No key needed.</div>
          </div>
          {list.default === list.built_in ? defaultMark
            : canEdit ? <button type="button" style={small(!!busy)} disabled={!!busy} onClick={() => makeDefault(list.built_in, "The built-in model")}>{busy === "default:" + list.built_in ? "Saving…" : "Make default"}</button> : null}
        </div>}
        {rows.map((m) => (
          <div key={m.id} style={row}>
            <div style={{ flex: "1 1 200px", minWidth: 0 }}>
              <div style={{ fontSize: 13, fontWeight: 700, color: C.ink, overflowWrap: "anywhere" }}>{m.label}</div>
              <div style={{ fontSize: 12, color: C.slate, overflowWrap: "anywhere" }}>{[m.provider_label, m.model || m.base_url].filter(Boolean).join(" · ")}</div>
              {m.usable ? null : <div style={{ fontSize: 12, fontWeight: 600, color: C.red }}>This model cannot be used right now. Remove it and add it again.</div>}
            </div>
            {personal ? (!m.usable ? null : inUse === m.id ? <span style={pill}>In use</span>
              : <button type="button" style={small(!!busy)} disabled={!!busy} title="Use this model for your AI requests" onClick={() => { setAiModelPick(m.id); setNote({ ok: true, text: `${m.label} answers your requests now.` }); }}>Use this model</button>)
              : m.is_default ? defaultMark
              : canEdit && m.usable ? <button type="button" style={small(!!busy)} disabled={!!busy} onClick={() => makeDefault(m.id, m.label)}>{busy === "default:" + m.id ? "Saving…" : "Make default"}</button> : null}
            {canEdit ? <button type="button" style={{ ...small(!!busy), color: C.red }} disabled={!!busy} onClick={() => remove(m)}>{busy === "remove:" + m.id ? "Removing…" : "Remove"}</button> : null}
          </div>
        ))}
      </div>
      {!canEdit ? <div style={{ fontSize: 12.5, color: C.slate }}>Only an administrator can add or change your company's models. You can add your own from the Model list on any AI screen.</div>
        : !adding ? <div><button type="button" style={btn(true, !!busy)} disabled={!!busy || full} title={full ? "Remove a model first" : undefined} onClick={() => { setAdding(true); setNote(null); }}>{personal ? "Add my own model" : "Add a model"}</button></div>
        : (
          <div style={{ display: "grid", gap: 10, paddingTop: 10, borderTop: `1px solid ${C.border}` }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: C.ink }}>Add a model</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 10 }}>
              <label style={field}><span>Provider{STAR}</span>
                <select className="ui-input" value={vals.provider} onChange={(e) => set("provider", e.target.value)} style={input}>
                  <option value="">Choose a provider</option>
                  {(list.providers || []).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                </select>
              </label>
              <label style={field}><span>Name people see <span style={{ fontWeight: 400 }}>(optional)</span></span>
                <input className="ui-input" value={vals.label} maxLength={60} onChange={(e) => set("label", e.target.value)} placeholder="For example Fast model" style={input} />
              </label>
              {custom ? (
                <>
                  <label style={field}><span>Address{STAR}</span>
                    <input className="ui-input" value={vals.base_url} onChange={(e) => set("base_url", e.target.value)} placeholder="https://your-host/v1" spellCheck={false} style={input} />
                  </label>
                  <label style={field}><span>Tokens per request{STAR}</span>
                    <input className="ui-input" type="number" min={1024} value={vals.context_tokens} onChange={(e) => set("context_tokens", e.target.value)} placeholder="For example 32000" style={input} />
                  </label>
                </>
              ) : null}
              <label style={field}><span>Model name{custom ? <span style={{ fontWeight: 400 }}> (optional)</span> : STAR}</span>
                <input className="ui-input" value={vals.model} maxLength={200} onChange={(e) => set("model", e.target.value)} placeholder="Exactly as your provider names it" spellCheck={false} style={input} />
              </label>
              <label style={field}><span>API key{custom ? <span style={{ fontWeight: 400 }}> (optional)</span> : STAR}</span>
                <input type="text" className="ui-input" name="provider-api-key" autoComplete="off" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" spellCheck={false} value={vals.api_key} onChange={(e) => set("api_key", e.target.value)}
                  placeholder={custom ? "Leave empty if your model has none" : "Paste your key"} style={{ ...input, WebkitTextSecurity: "disc" }} />
              </label>
            </div>
            {custom ? <div style={{ fontSize: 12.5, color: C.slate }}>It must be an OpenAI-style endpoint: one that answers requests sent to <b>your address</b>/chat/completions. The address must be a public https address; one on a private network is refused.</div> : null}
            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5, color: C.textInk }}>
              <input type="checkbox" checked={vals.make_default} onChange={(e) => set("make_default", e.target.checked)} /> {personal ? "Use this model for my requests" : "Make this the default model for your company"}
            </label>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button type="button" style={btn(true, !!busy)} disabled={!!busy || !!problem} title={problem || undefined} onClick={add}>{busy === "add" ? "Checking…" : "Test and save"}</button>
              <button type="button" style={btn(false, !!busy)} disabled={!!busy} onClick={() => { setAdding(false); setVals(EMPTY_MODEL); setNote(null); }}>Cancel</button>
            </div>
            <div style={{ fontSize: 12, color: C.slate }}>One small test message is sent first. The key is kept sealed and never shown again.</div>
          </div>
        )}
      <Note note={note} />
    </div>
  );
}

// Every person's own screen for their models, opened from the Model list on any AI screen.
export function MyAiModelsDialog({ onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return createPortal(
    <div role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
      style={{ position: "fixed", inset: 0, zIndex: 5000, display: "grid", placeItems: "center", padding: 16, background: "rgba(0,0,0,0.4)" }}>
      <div role="dialog" aria-modal="true" aria-label="My AI models"
        style={{ ...text, width: "min(720px, 100%)", maxHeight: "calc(100vh - 32px)", overflow: "auto", display: "grid", gap: 12, padding: 18, borderRadius: 14, background: C.surface, color: C.textInk, boxShadow: "0 20px 60px rgba(0,0,0,0.25)" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
          <div style={{ fontSize: 16, fontWeight: 700, color: C.ink }}>My AI models</div>
          <button type="button" aria-label="Close" title="Close" onClick={onClose} style={{ all: "unset", cursor: "pointer", display: "grid", placeItems: "center", width: 32, height: 32, borderRadius: 8, color: C.slate }}><X size={18} /></button>
        </div>
        <OwnAiModels personal />
      </div>
    </div>,
    document.body,
  );
}
