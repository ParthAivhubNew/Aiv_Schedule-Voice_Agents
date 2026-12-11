import React, { useState } from "react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";

const text = { fontFamily: FONT_BODY };

// What each data connector asks for. "secret" fields are never shown again after saving.
export const DATA_PROVIDER_FORMS = {
  experian: {
    title: "Connect your Experian account",
    note: "Use the details from your Experian developer account. The portal password changes every 90 days, so come back here to update it.",
    fields: [
      { key: "environment", label: "Environment", select: [["sandbox", "Sandbox (test data)"], ["live", "Live"]] },
      { key: "username", label: "Portal username" },
      { key: "password", label: "Portal password", secret: true },
      { key: "client_id", label: "Client ID" },
      { key: "client_secret", label: "Client secret", secret: true },
    ],
    consent: "My Experian contract allows its data to be used in other software.",
  },
  dun_bradstreet: {
    title: "Connect your Dun & Bradstreet account",
    note: "Use the API key and secret from your Dun & Bradstreet Direct+ account. We ask them for a token to check the details, then save them sealed.",
    fields: [
      { key: "api_key", label: "API key", secret: true },
      { key: "api_secret", label: "API secret", secret: true },
    ],
    consent: "My Dun & Bradstreet contract allows its data to be used in other software.",
  },
  market_location: {
    title: "Connect your Market Location account",
    note: "Market Location gives API access by agreement. Ask your account manager for the address and key. We save them sealed but cannot test them.",
    fields: [
      { key: "base_url", label: "API address (https://…)" },
      { key: "api_key", label: "API key", secret: true },
    ],
  },
};

const field = { display: "grid", gap: 4, fontSize: 12, fontWeight: 600, color: C.slate };
const btn = (primary, busy) => ({ ...text, minHeight: 36, padding: "0 14px", borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: busy ? "wait" : "pointer", border: `1px solid ${primary ? C.teal : C.border}`, background: primary ? C.teal : C.onAccent, color: primary ? C.onAccent : C.textInk, opacity: busy ? 0.7 : 1 });
const box = { ...text, display: "grid", gap: 10, padding: 14, border: `1px solid ${C.border}`, borderRadius: 10, background: C.surface };

function Note({ note }) {
  return note ? <div role="status" aria-live="polite" style={{ fontSize: 12.5, fontWeight: 600, color: note.ok ? C.successInk : C.red }}>{note.text}</div> : null;
}

// Experian and Market Location: the organisation's own account details.
export function DataProviderForm({ id, status, onChanged }) {
  const spec = DATA_PROVIDER_FORMS[id];
  const [vals, setVals] = useState(() => ({ environment: "sandbox", ...(status?.fields || {}) }));
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState(null);
  if (!spec) return null;
  const connected = !!status?.connected;
  const set = (k, v) => setVals((x) => ({ ...x, [k]: v }));
  const needsConsent = !!spec.consent && !agreed && !connected;

  const save = async () => {
    setBusy("save");
    setNote(null);
    try {
      const res = await api.saveDataProvider(id, { fields: vals });
      setNote({ ok: true, text: res?.details || "Saved." });
      setVals((x) => Object.fromEntries(Object.entries(x).map(([k, v]) => [k, spec.fields.find((f) => f.key === k)?.secret ? "" : v])));
      onChanged?.();
    } catch (e) {
      setNote({ ok: false, text: e?.message || "That did not work. Try again." });
    } finally {
      setBusy("");
    }
  };
  const remove = async () => {
    setBusy("remove");
    setNote(null);
    try {
      await api.removeDataProvider(id);
      setNote({ ok: true, text: "Disconnected." });
      onChanged?.();
    } catch (e) {
      setNote({ ok: false, text: e?.message || "That did not work." });
    } finally {
      setBusy("");
    }
  };

  return (
    <div style={box}>
      <div style={{ fontSize: 13, fontWeight: 700, color: C.ink }}>{connected ? "Your account is connected" : spec.title}</div>
      <div style={{ fontSize: 12.5, color: C.slate }}>
        {connected ? `${status.verified ? "Checked with the vendor." : "Saved, not tested."} Fill in a field only to change it.` : spec.note}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 10 }}>
        {spec.fields.map((f) => (
          <label key={f.key} style={field}>
            {f.label}
            {f.select ? (
              <select className="ui-input" value={vals[f.key] || ""} onChange={(e) => set(f.key, e.target.value)} style={{ height: 38, fontSize: 13 }}>
                {f.select.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            ) : (
              <input type="text" className="ui-input" autoComplete="off" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" spellCheck={false} value={vals[f.key] || ""}
                onChange={(e) => set(f.key, e.target.value)} placeholder={connected && f.secret ? "•••••••• saved" : ""} style={{ height: 38, fontSize: 13, ...(f.secret ? { WebkitTextSecurity: "disc" } : {}) }} />
            )}
          </label>
        ))}
      </div>
      {spec.consent && !connected ? (
        <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 12.5, color: C.textInk }}>
          <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} style={{ marginTop: 2 }} /> {spec.consent}
        </label>
      ) : null}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" style={btn(true, !!busy)} disabled={!!busy || needsConsent} onClick={save}>{busy === "save" ? "Checking…" : connected ? "Save changes" : "Connect"}</button>
        {connected ? <button type="button" style={{ ...btn(false, !!busy), color: C.red }} disabled={!!busy} onClick={remove}>{busy === "remove" ? "Removing…" : "Disconnect"}</button> : null}
      </div>
      <Note note={note} />
    </div>
  );
}

// Your own AI model: any OpenAI-style endpoint. Address and tokens per request are needed; the model name and the key are optional. The server checks
// the address is public, sends one small test request, and only then saves it (the key sealed, never shown again).
const STAR = <span aria-hidden="true" style={{ color: C.red }}> *</span>;
export function OwnAiForm({ status, onChanged }) {
  const connected = !!status?.connected;
  const [vals, setVals] = useState(() => ({ base_url: status?.base_url || "", model: status?.model || "", context_tokens: status?.context_tokens ? String(status.context_tokens) : "", api_key: "" }));
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState(null);
  const set = (k, v) => setVals((x) => ({ ...x, [k]: v }));
  const ready = vals.base_url.trim() && Number(vals.context_tokens) > 0;

  const save = async () => {
    setBusy("save");
    setNote(null);
    try {
      const res = await api.saveOwnAi({ base_url: vals.base_url.trim(), model: vals.model.trim(), context_tokens: Number(vals.context_tokens), api_key: vals.api_key.trim(), keep_key: connected && !!status?.has_key && !vals.api_key.trim() });
      setNote({ ok: true, text: res?.details || "Checked and saved." });
      setVals((x) => ({ ...x, api_key: "" }));
      onChanged?.();
    } catch (e) {
      setNote({ ok: false, text: e?.message || "That did not work. Try again." });
    } finally {
      setBusy("");
    }
  };
  const remove = async () => {
    setBusy("remove");
    setNote(null);
    try {
      await api.removeOwnAi();
      setVals({ base_url: "", model: "", context_tokens: "", api_key: "" });
      setNote({ ok: true, text: "Disconnected. Your AI calls use Outreach's models again." });
      onChanged?.();
    } catch (e) {
      setNote({ ok: false, text: e?.message || "That did not work." });
    } finally {
      setBusy("");
    }
  };

  return (
    <div style={box}>
      <div style={{ fontSize: 13, fontWeight: 700, color: C.ink }}>{connected ? "Your model is connected" : "Connect your own AI model"}</div>
      <div style={{ fontSize: 12.5, color: C.slate }}>It must be an OpenAI-style endpoint: one that answers requests sent to <b>your address</b>/chat/completions. The address must be a public https address; one on a private network is refused.</div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 10 }}>
        <label style={field}><span>Address{STAR}</span>
          <input className="ui-input" value={vals.base_url} onChange={(e) => set("base_url", e.target.value)} placeholder="https://your-host/v1" spellCheck={false} style={{ height: 38, fontSize: 13 }} />
        </label>
        <label style={field}><span>Tokens per request{STAR}</span>
          <input className="ui-input" type="number" min={1024} value={vals.context_tokens} onChange={(e) => set("context_tokens", e.target.value)} placeholder="For example 32000" style={{ height: 38, fontSize: 13 }} />
        </label>
        <label style={field}><span>Model name <span style={{ fontWeight: 400 }}>(optional)</span></span>
          <input className="ui-input" value={vals.model} onChange={(e) => set("model", e.target.value)} placeholder="Exactly as your provider names it" spellCheck={false} style={{ height: 38, fontSize: 13 }} />
        </label>
        <label style={field}><span>API key <span style={{ fontWeight: 400 }}>(optional)</span></span>
          <input type="text" className="ui-input" autoComplete="off" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" spellCheck={false} value={vals.api_key} onChange={(e) => set("api_key", e.target.value)}
            placeholder={connected && status?.has_key ? "•••••••• saved. Leave blank to keep it" : "Leave empty if your model has none"} style={{ height: 38, fontSize: 13, WebkitTextSecurity: "disc" }} />
        </label>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" style={btn(true, !!busy)} disabled={!!busy || !ready} onClick={save}>{busy === "save" ? "Checking…" : "Test and save"}</button>
        {connected ? <button type="button" style={{ ...btn(false, !!busy), color: C.red }} disabled={!!busy} onClick={remove}>{busy === "remove" ? "Removing…" : "Disconnect"}</button> : null}
      </div>
      <Note note={note} />
      <div style={{ fontSize: 12, color: C.slate }}>One small test message is sent first. The key is kept sealed and never shown again.</div>
    </div>
  );
}
