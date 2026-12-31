import React, { useState, useRef, useEffect, useMemo, useLayoutEffect } from "react";
import { ago } from "../utils/notificationTime";
import { Bell, PlusCircle, CheckCircle2, AlertTriangle, Info, X, Trash2, ExternalLink } from "lucide-react";
import {
  C,
  FONT_BODY,
  FONT_DISPLAY,
  dedupeNotifications,
  notificationFingerprint,
  resolveNotificationTarget,
  notificationActionLabel,
  callingPageFromTarget,
} from "../tokens";

import { closeDock, openDock, useDock } from "../hub/jobDockStore";
import { navigateHash } from "../utils/route";

export function NotificationBell({ notifications = [], setNotifications, onNavigate }) {
  const [open, setOpen] = useState(false);
  const [panelPos, setPanelPos] = useState({ top: 56, right: 16 });
  const bellRef = useRef(null);

  const items = useMemo(() => dedupeNotifications(notifications), [notifications]);
  const unreadCount = items.filter((n) => n.unread).length;
  const dock = useDock(); // the bulk check's line and what is waiting on you, shown here instead of a floating pill
  const waiting = dock.count;
  const badgeCount = unreadCount + (waiting > 0 ? 1 : 0); // the choices waiting on you are one item, not one per company
  const hasUnread = badgeCount > 0;

  const closePanel = () => setOpen(false);

  const markAllRead = (e) => {
    if (e) e.stopPropagation();
    if (!setNotifications) return;
    setNotifications((ns) => dedupeNotifications(ns).map((n) => ({ ...n, unread: false })));
  };

  const clearAll = (e) => {
    if (e) e.stopPropagation();
    if (!setNotifications) return;
    setNotifications([]);
  };

  const markOneRead = (n) => {
    if (!setNotifications || !n) return;
    const fp = notificationFingerprint(n.text);
    setNotifications((ns) =>
      dedupeNotifications(ns).map((x) =>
        x.id === n.id || notificationFingerprint(x.text) === fp ? { ...x, unread: false } : x
      )
    );
  };

  const goTo = (e, n) => {
    if (e) {
      e.preventDefault();
      e.stopPropagation();
    }
    if (!n) return;
    markOneRead(n);
    const resolved = resolveNotificationTarget(n);
    const targetView = resolved.targetView;
    const targetExtra = resolved.targetExtra || {};
    if (typeof onNavigate === "function") {
      onNavigate(n, {
        targetView,
        targetExtra,
        page: callingPageFromTarget(targetView),
      });
      return;
    }
    if (typeof window !== "undefined" && typeof window.__voiceNavigate === "function") {
      window.__voiceNavigate(targetView, targetExtra);
    }
  };

  // Panel stays open on item click — only mark read
  const handleItemClick = (e, n) => {
    e.preventDefault();
    e.stopPropagation();
    markOneRead(n);
  };

  useLayoutEffect(() => {
    if (!open || !bellRef.current) return;
    const place = () => {
      const r = bellRef.current.getBoundingClientRect();
      // Lined up with the bell, but never past the left edge: on a phone the bell sits too far
      // left for a 360px panel to fit beside it.
      const width = Math.min(360, window.innerWidth - 16);
      setPanelPos({
        top: Math.round(r.bottom + 8),
        right: Math.max(8, Math.min(Math.round(window.innerWidth - r.right), window.innerWidth - width - 8)),
        width,
      });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open]);

  useEffect(() => {
    if (!setNotifications || !notifications.length) return;
    const cleaned = dedupeNotifications(notifications);
    if (cleaned.length !== notifications.length) setNotifications(cleaned);
  }, [notifications.length]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener("aivhub:open-bell", show);
    return () => window.removeEventListener("aivhub:open-bell", show);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => { if (e.key === "Escape") closePanel(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div ref={bellRef} style={{ position: "relative", flexShrink: 0 }}>
      <style>{`
        .nb-btn{transition:background .12s,border-color .12s,box-shadow .12s}
        .nb-btn:hover,.nb-btn:focus-visible{border-color:var(--ui-accent, ${C.cobalt}) !important;background:var(--ui-accent-soft, ${C.cobaltSoft}) !important;color:var(--ui-accent, ${C.cobalt}) !important;box-shadow:0 0 0 3px var(--ui-ring, rgba(52,87,213,.12))}
        .nb-btn:focus-visible{outline:none}
        .nb-tip{position:absolute;top:calc(100% + 8px);right:0;white-space:nowrap;background:#fff;color:${C.textInk};border:1px solid ${C.border};box-shadow:0 8px 24px rgba(15,23,42,.16);font:600 11.5px ${FONT_BODY};padding:5px 9px;border-radius:7px;opacity:0;pointer-events:none;transform:translateY(-3px);transition:opacity .12s,transform .12s;z-index:60}
        .nb-btn:hover + .nb-tip,.nb-btn:focus-visible + .nb-tip{opacity:1;transform:none}
        @media (hover:none){.nb-tip{display:none}}
      `}</style>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          closeDock(); // the bell and the check panel are never open together
          setOpen((o) => !o);
        }}
        className="nb-btn"
        aria-label={hasUnread ? `Notifications, ${badgeCount} need you` : "Notifications"}
        aria-expanded={open}
        style={{
          position: "relative",
          width: 34,
          height: 34,
          borderRadius: 999,
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          cursor: "pointer",
          padding: 0,
          border: `1px solid ${open ? "var(--ui-accent, " + C.cobalt + ")" : "var(--bar-bell-line, " + C.border + ")"}`,
          background: hasUnread || open ? `var(--bar-bell, var(--ui-accent-soft, ${C.cobaltSoft}))` : "var(--bar-bell, #fff)",
          color: hasUnread || open ? `var(--ui-accent, ${C.cobalt})` : C.slate,
          transition: "background 0.12s, border-color 0.12s",
        }}
      >
        <Bell size={16} strokeWidth={2} />
        {hasUnread && (
          <span
            style={{
              position: "absolute",
              top: -5,
              right: -5,
              minWidth: 14,
              height: 14,
              padding: "0 4px",
              borderRadius: 99,
              background: `var(--ui-accent, ${C.cobalt})`,
              color: "#fff",
              fontSize: 9.5,
              fontWeight: 700,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              border: "2px solid #fff",
              boxSizing: "content-box",
              fontVariantNumeric: "tabular-nums",
            }}
          >
            {badgeCount > 99 ? "99+" : badgeCount}
          </span>
        )}
      </button>

      {!open && <span className="nb-tip" role="tooltip">{hasUnread ? `${badgeCount} need${badgeCount === 1 ? "s" : ""} you` : "Notifications"}</span>}

      {open && (
        <>
          {/* Backdrop — tap outside closes. Panel clicks stopPropagation. */}
          <div
            onMouseDown={(e) => {
              e.preventDefault();
              e.stopPropagation();
              closePanel();
            }}
            style={{ position: "fixed", inset: 0, zIndex: 9998, background: "transparent" }}
          />
          <div
            role="dialog"
            aria-label="Notifications"
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => e.stopPropagation()}
            style={{
              position: "fixed",
              top: panelPos.top,
              right: panelPos.right,
              width: panelPos.width || 360,
              maxWidth: "calc(100vw - 16px)",
              maxHeight: "min(70dvh, 480px)",
              background: "#fff",
              borderRadius: 14,
              border: `1px solid ${C.border}`,
              boxShadow: "0 18px 50px rgba(18,20,28,0.16)",
              zIndex: 9999,
              display: "flex",
              flexDirection: "column",
              overflow: "hidden",
            }}
          >
            {dock.line ? (
              <button type="button" onClick={() => { closePanel(); openDock(); }} title="Open the check: progress, and the items waiting on you"
                style={{ display: "flex", alignItems: "center", gap: 8, padding: "10px 14px", border: "none", borderBottom: `1px solid ${C.borderLight}`, background: `var(--ui-accent-soft, ${C.cobaltSoft})`, color: `var(--ui-accent, ${C.cobalt})`, fontFamily: FONT_BODY, fontSize: 12.5, fontWeight: 700, cursor: "pointer", textAlign: "left", flexShrink: 0 }}>
                <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: "50%", background: waiting ? "#F59E0B" : `var(--ui-accent, ${C.cobalt})`, flexShrink: 0 }} />
                {dock.line}
              </button>
            ) : null}
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "12px 14px",
                borderBottom: `1px solid ${C.borderLight}`,
                gap: 8,
                flexShrink: 0,
              }}
            >
              <span style={{ fontFamily: FONT_BODY, fontWeight: 700, fontSize: 13, color: C.textInk }}>
                Notifications{unreadCount > 0 ? ` · ${unreadCount}` : ""}
              </span>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                {unreadCount > 0 && (
                  <button
                    type="button"
                    onClick={markAllRead}
                    style={{
                      background: "none",
                      border: "none",
                      color: C.cobalt,
                      fontFamily: FONT_BODY,
                      fontSize: 11.5,
                      fontWeight: 600,
                      cursor: "pointer",
                      padding: "4px 2px",
                      whiteSpace: "nowrap",
                    }}
                  >
                    Mark all read
                  </button>
                )}
                {items.length > 0 && (
                  <button
                    type="button"
                    onClick={clearAll}
                    title="Clear all"
                    style={{
                      background: "none",
                      border: "none",
                      color: C.slate,
                      fontFamily: FONT_BODY,
                      fontSize: 11.5,
                      fontWeight: 600,
                      cursor: "pointer",
                      padding: "4px 2px",
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      whiteSpace: "nowrap",
                    }}
                  >
                    <Trash2 size={12} /> Clear all
                  </button>
                )}
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); closePanel(); }}
                  title="Close"
                  style={{
                    width: 28,
                    height: 28,
                    borderRadius: 8,
                    border: "none",
                    background: C.paperSoft,
                    color: C.slate,
                    cursor: "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    flexShrink: 0,
                  }}
                >
                  <X size={14} />
                </button>
              </div>
            </div>

            <div style={{ flex: 1, overflowY: "auto", padding: "10px 10px 12px", display: "flex", flexDirection: "column", gap: 8 }}>
              {waiting > 0 ? (
                <div style={{ borderRadius: 10, background: C.cobaltSoft, border: "1px solid rgba(52,87,213,0.25)", padding: "10px 12px", display: "flex", alignItems: "center", gap: 10, justifyContent: "space-between", flexWrap: "wrap" }}>
                  <span style={{ fontFamily: FONT_BODY, fontSize: 12.5, color: C.textInk, lineHeight: 1.4 }}>
                    {waiting.toLocaleString()} contact {waiting === 1 ? "detail needs" : "details need"} a choice
                  </span>
                  <button type="button" onClick={() => { closePanel(); try { sessionStorage.setItem("aivhub_open_picks", "1"); } catch (_) { /* the page still opens */ } navigateHash("#/leadgen/saved_companies"); window.dispatchEvent(new Event("aivhub:open-picks")); }}
                    style={{ height: 28, padding: "0 10px", borderRadius: 7, border: "none", background: C.cobalt, color: "#fff", fontFamily: FONT_BODY, fontSize: 11.5, fontWeight: 700, cursor: "pointer" }}>
                    Review
                  </button>
                </div>
              ) : null}
              {items.length === 0 && waiting === 0 ? (
                <div style={{ fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, textAlign: "center", padding: "24px 0" }}>
                  No notifications
                </div>
              ) : (
                items.map((n) => (
                  <div
                    key={n.id}
                    onClick={(e) => handleItemClick(e, n)}
                    style={{
                      borderRadius: 10,
                      background: n.unread ? C.cobaltSoft : "#fff",
                      border: `1px solid ${n.unread ? "rgba(52,87,213,0.25)" : C.borderLight}`,
                      padding: "10px 10px 8px",
                      cursor: "pointer",
                    }}
                  >
                    <div style={{ display: "flex", gap: 10 }}>
                      <div style={{ marginTop: 2, flexShrink: 0 }}>
                        {n.type === "success" && <CheckCircle2 size={15} color={C.teal} />}
                        {n.type === "alert" && <AlertTriangle size={15} color={C.amber} />}
                        {(n.type === "info" || !n.type) && <Info size={15} color={C.cobalt} />}
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontFamily: FONT_BODY, fontSize: 12.5, color: C.textInk, lineHeight: 1.4 }}>
                          {n.text}
                        </div>
                        <div style={{ fontFamily: FONT_BODY, fontSize: 10.5, color: C.slate, marginTop: 3 }}>
                          {ago(n)}
                        </div>
                      </div>
                    </div>
                    <div style={{ marginTop: 8, paddingLeft: 25 }}>
                      <button
                        type="button"
                        onClick={(e) => goTo(e, n)}
                        style={{
                          height: 28,
                          padding: "0 10px",
                          borderRadius: 7,
                          border: "none",
                          background: C.cobalt,
                          color: "#fff",
                          fontFamily: FONT_BODY,
                          fontSize: 11.5,
                          fontWeight: 700,
                          cursor: "pointer",
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 5,
                        }}
                      >
                        <ExternalLink size={11} /> {notificationActionLabel(n)}
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export function TopBar({ title, subtitle, onNewMission, notifications, setNotifications, onNavigate }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        padding: "20px 32px",
        borderBottom: `1px solid ${C.border}`,
        background: "rgba(9, 11, 19, 0.85)",
        backdropFilter: "blur(16px)",
      }}
    >
      <div>
        <h1 style={{ fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 22, color: "#FFFFFF", margin: 0, letterSpacing: "-0.03em" }}>
          {title}
        </h1>
        {subtitle && (
          <div style={{ fontFamily: FONT_BODY, fontSize: 13, color: C.slate, marginTop: 3 }}>
            {subtitle}
          </div>
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        {onNewMission && (
          <button
            onClick={onNewMission}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              height: 38,
              padding: "0 18px",
              borderRadius: 10,
              border: "none",
              background: C.gradientPrimary,
              color: "#fff",
              fontFamily: FONT_BODY,
              fontSize: 13,
              fontWeight: 600,
              cursor: "pointer",
              boxShadow: C.glowPrimary,
              transition: "transform 0.15s, box-shadow 0.15s",
            }}
          >
            <PlusCircle size={15} /> New Outreach
          </button>
        )}
        <NotificationBell notifications={notifications} setNotifications={setNotifications} onNavigate={onNavigate} />
      </div>
    </div>
  );
}
