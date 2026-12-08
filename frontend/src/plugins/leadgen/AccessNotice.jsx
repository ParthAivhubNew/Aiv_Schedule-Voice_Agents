import React, { useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { Banner, Tooltip } from "../../app/ui";
import { noticeLines } from "./accessLogic";
import { C } from "../../tokens";

// A status line for results that were narrowed or refused by the account's data access. The icon and the words carry it, not colour.
export function AccessNotice({ message, style }) {
  const lines = noticeLines(message);
  return (
    <div role="status" aria-live="polite">
      {lines.length ? (
        <div style={style}>
          <Banner tone="warn" icon={ShieldAlert} role="none">{lines.map((l, i) => <span key={i} style={{ display: "block" }}>{l}</span>)}</Banner>
        </div>
      ) : null}
    </div>
  );
}

const SEEN = "aivhub.access_notice_seen";
const seenBefore = () => { try { return window.localStorage.getItem(SEEN) === "1"; } catch { return false; } };

// The full banner the first time a person meets the notice, then only the small shield beside the tabs.
// Returns { first, mark }: `first` is true while the banner should show, `mark` is the shield for the tab row (null when there is no notice).
export function useAccessNotice(message) {
  const [first] = useState(() => !seenBefore());
  const has = Boolean(String(message || "").trim());
  useEffect(() => {
    if (!has) return;
    try { window.localStorage.setItem(SEEN, "1"); } catch { /* private window: the banner just shows again */ }
  }, [has]);
  return { first: has && first, mark: has ? <AccessNoticeMark message={message} /> : null };
}

// A shield beside the People tab. Hover, focus or tap to read what is hidden and why.
export function AccessNoticeMark({ message }) {
  return (
    <Tooltip width={300} label={message} triggerStyle={{ minWidth: 32, minHeight: 32, borderRadius: 8, border: `1px solid ${C.pillWarnLine}`, background: C.warningBg, color: C.warningInk }}
      trigger={<ShieldAlert size={16} aria-hidden="true" />}>
      <div style={{ fontWeight: 600, marginBottom: 3 }}>Some companies are hidden</div>
      <div>{message}</div>
    </Tooltip>
  );
}
