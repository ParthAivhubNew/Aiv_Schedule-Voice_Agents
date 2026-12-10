import React, { useCallback, useEffect, useRef, useState } from "react";
import { Toast } from "../app/ui";
import { toneOf, toastMs } from "../app/notify";

// A short line in the corner after an action, for screens with no toast of their own. It is local to the screen that
// owns it, so it never doubles up with the Leads toast that listens for notice().
// Returns [toast element to render, flash(text, isError)].
export function useFlash(ms = 3500) {
  const [msg, setMsg] = useState(null);
  const timer = useRef(0);
  const flash = useCallback((text, error = false) => {
    const t = String(text || "").trim();
    if (!t) return;
    clearTimeout(timer.current);
    setMsg({ text: t, error });
    timer.current = setTimeout(() => setMsg(null), Math.max(ms, toastMs(t, toneOf(t, error))));
  }, [ms]);
  useEffect(() => () => clearTimeout(timer.current), []);
  const node = msg ? <Toast message={msg.text} tone={toneOf(msg.text, msg.error)} onClose={() => setMsg(null)} /> : null;
  return [node, flash];
}
