import React from "react";
import { C, FONT_BODY } from "../../tokens";
import { accountChoice, accountName, sentAs, TITLES } from "./savedNotice";

// Which connected account this post goes out from. accounts = null while they load.
export function AccountPick({ post, accounts, canEdit, onSave, testMode = false }) {
  const plat = String(post.channel || "linkedin").toLowerCase();
  const line = { fontSize: 12, color: C.slate, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", minWidth: 0 };
  const sent = sentAs(post, plat);
  if (sent) return sent.handle ? <div style={line}>Posted as <b style={{ color: C.ink }}>{sent.handle}</b></div> : null;
  const { rows, account, problem } = accountChoice(accounts, plat, post);
  if (!accounts) return null;
  if (!rows.length && !problem) {
    if (testMode || ["posted", "publishing"].includes(post.status)) return null;
    const waiting = !post.status || post.status === "draft";
    return <div style={line}>{waiting ? "Saved as a draft. " : ""}No {TITLES[plat] || plat} account is connected, so it will not go out until you connect one under Accounts.</div>;
  }
  const pick = (id) => onSave({ channelOptions: { ...(post.channelOptions || {}), _accounts: { ...((post.channelOptions || {})._accounts || {}), [plat]: { id } } } });
  const choose = canEdit && rows.length > 0 && (rows.length > 1 || !account);
  return (
    <div style={line}>
      <span>Post as</span>
      {choose ? (
        <select aria-label="Post as" value={account ? account.id : ""} onClick={(e) => e.stopPropagation()} onChange={(e) => pick(e.target.value)}
          style={{ fontSize: 12, fontWeight: 700, color: C.ink, border: `1px solid ${account ? C.border : C.red}`, borderRadius: 7, background: C.surface, padding: "3px 6px", fontFamily: FONT_BODY, maxWidth: 260, cursor: "pointer" }}>
          {account ? null : <option value="" disabled>Pick an account</option>}
          {rows.map((a) => <option key={a.id} value={a.id}>{accountName(a)}{a.isDefault ? " · default" : ""}</option>)}
        </select>
      ) : account ? <b style={{ color: C.ink }}>{accountName(account)}</b> : null}
      {problem ? <span role="alert" style={{ color: C.red, fontWeight: 600 }}>{problem}</span> : null}
    </div>
  );
}
