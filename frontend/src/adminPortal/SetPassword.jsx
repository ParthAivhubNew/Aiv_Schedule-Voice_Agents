import React, { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../tokens";
import { BrandMark } from "../hub/BrandMark";
import { adminApi } from "./adminApi";

const field = { width: "100%", height: 44, borderRadius: 10, border: `1px solid ${C.border}`, background: "#F7F7F5", padding: "0 14px", fontFamily: FONT_BODY, fontSize: 14, color: C.textInk, boxSizing: "border-box" };
const label = { display: "block", fontSize: 12.5, fontWeight: 600, color: C.textInk, marginBottom: 6 };

export function SetPassword() {
  const token = new URLSearchParams(window.location.search).get("t") || "";
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    if (password !== again) { setError("The two passwords are not the same."); return; }
    setError("");
    setBusy(true);
    try { setDone(await adminApi.acceptInvite(token, password)); } catch (err) { setError(err.message); }
    setBusy(false);
  };

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", background: C.paper, padding: 20, fontFamily: FONT_BODY }}>
      <div style={{ width: "100%", maxWidth: 400, background: "#fff", borderRadius: 16, border: `1px solid ${C.border}`, padding: "36px 32px", boxShadow: "0 4px 24px rgba(0,0,0,0.05)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 20 }}>
          <BrandMark size={34} />
          <span style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 18, color: C.textInk }}>Outreach · Staff</span>
        </div>
        {done ? (
          <div role="status">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700, color: C.textInk, marginBottom: 8 }}><CheckCircle2 size={18} color={C.green} /> Password saved</div>
            <p style={{ fontSize: 13.5, lineHeight: 1.6, color: C.slate, margin: "0 0 18px" }}>Sign in with <strong>{done.email}</strong> and your new password. The first time, you will set up a code from an authenticator app.</p>
            <a href="/admin" style={{ display: "block", textAlign: "center", height: 44, lineHeight: "44px", borderRadius: 10, background: C.cobalt, color: "#fff", fontWeight: 600, fontSize: 14, textDecoration: "none" }}>Go to sign in</a>
          </div>
        ) : !token ? (
          <p role="alert" style={{ fontSize: 13.5, color: C.slate }}>This link is not complete. Open the link from your invite email, or ask a staff admin to send a new one.</p>
        ) : (
          <form onSubmit={submit}>
            <h1 style={{ fontFamily: FONT_DISPLAY, fontSize: 20, margin: "0 0 6px", color: C.textInk }}>Choose your password</h1>
            <p style={{ fontSize: 13, color: C.slate, margin: "0 0 18px" }}>At least 8 characters.</p>
            <div style={{ marginBottom: 14 }}>
              <label style={label} htmlFor="sp-new">New password</label>
              <input id="sp-new" type="password" autoComplete="new-password" required autoFocus value={password} onChange={(e) => setPassword(e.target.value)} style={field} />
            </div>
            <div style={{ marginBottom: 18 }}>
              <label style={label} htmlFor="sp-again">Type it again</label>
              <input id="sp-again" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} style={field} />
            </div>
            {error && <div role="alert" style={{ fontSize: 13, color: "#B42318", marginBottom: 14 }}>{error}</div>}
            <button type="submit" disabled={busy} style={{ width: "100%", height: 44, borderRadius: 10, border: "none", background: C.cobalt, color: "#fff", fontWeight: 600, fontSize: 14, cursor: "pointer", opacity: busy ? 0.7 : 1 }}>
              {busy ? "Saving…" : "Save password"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
