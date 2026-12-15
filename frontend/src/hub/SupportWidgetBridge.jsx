import React, { useCallback, useEffect, useState } from "react";
import { SUPPORT_OPEN_EVENT } from "./openSupport";
import { SupportPanel } from "./SupportPanel";

// Hosts the Support panel; openSupport() anywhere in the app opens it.
export function SupportWidgetBridge() {
  const [state, setState] = useState({ open: false, ticket: "", where: "" });

  useEffect(() => {
    const show = (e) => {
      const d = (e && e.detail) || {};
      setState({ open: true, ticket: d.ticket || "", where: [d.plugin, window.location.hash].filter(Boolean).join(" ") });
    };
    window.addEventListener(SUPPORT_OPEN_EVENT, show);
    return () => window.removeEventListener(SUPPORT_OPEN_EVENT, show);
  }, []);

  const close = useCallback(() => setState((s) => ({ ...s, open: false })), []);
  return <SupportPanel open={state.open} ticket={state.ticket} where={state.where} onClose={close} />;
}
