import { useEffect } from "react";
import { countLabel, cutLabel, pasteCut } from "../utils/textCount";

const TYPED = new Set(["text", "search", "url", "textarea"]);
const limited = (el) => (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) && TYPED.has(el.type) && el.maxLength > 0 && !el.readOnly && !el.disabled;

// One counter for the whole app: a text box with a maxLength shows how much of it is used while it is being typed in, and says when a paste
// was cut. Mounted once; no component has to opt in.
export function TextCounters() {
  useEffect(() => {
    const pill = document.createElement("div");
    pill.setAttribute("role", "status");
    pill.style.cssText = "position:fixed;z-index:2147482999;pointer-events:none;padding:2px 8px;border-radius:8px;background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#E5E7EB);font:500 12px/1.4 system-ui,sans-serif;white-space:nowrap;visibility:hidden";
    document.body.appendChild(pill);
    let box = null;
    let cut = 0;
    let cutAt = -1;
    let timer = 0;

    const hide = () => { pill.style.visibility = "hidden"; };
    const draw = () => {
      if (!box) return;
      if (!document.contains(box) || !limited(box)) { hide(); return; }
      if (cut && box.value.length < cutAt) cut = 0; // they made room, so the note about the paste is over
      const label = cut ? { text: cutLabel(cut, box.maxLength), full: true } : countLabel(box.value.length, box.maxLength);
      const r = box.getBoundingClientRect();
      const inSight = label && document.elementFromPoint(r.left + 10, r.top + 6) === box; // scrolled away or covered: no counter left floating
      if (!inSight) { hide(); return; }
      if (pill.textContent !== label.text) pill.textContent = label.text;
      pill.style.color = label.full ? "var(--ui-bad,#B4390A)" : "var(--ui-ink,#1F2937)";
      const p = pill.getBoundingClientRect();
      pill.style.left = `${Math.max(8, Math.min(r.right, window.innerWidth - 8) - p.width)}px`;
      pill.style.top = `${r.top - p.height - 3 >= 4 ? r.top - p.height - 3 : r.bottom + 3}px`;
      pill.style.visibility = "visible";
    };
    const stop = () => { window.clearInterval(timer); box = null; cut = 0; hide(); };
    const start = (e) => {
      stop();
      if (!limited(e.target)) return;
      box = e.target;
      draw();
      timer = window.setInterval(draw, 300); // text set by the page itself (dictation, a sent message) fires no input event
    };
    const paste = (e) => {
      if (e.target !== box) return;
      const pasted = (e.clipboardData?.getData("text") || "").replace(/\r\n/g, "\n").length;
      cut = pasteCut({ length: box.value.length, selected: box.selectionEnd - box.selectionStart, pasted, max: box.maxLength });
      cutAt = box.maxLength;
      if (cut) cutTimer();
    };
    // The box still holds its old text while the paste event runs, so the note waits until the new text is in.
    const cutTimer = () => { const kept = cut; cut = 0; window.setTimeout(() => { if (box) { cut = kept; draw(); } }, 0); };

    document.addEventListener("focusin", start);
    document.addEventListener("focusout", stop);
    document.addEventListener("input", draw);
    document.addEventListener("paste", paste, true);
    window.addEventListener("scroll", draw, true);
    window.addEventListener("resize", draw);
    return () => {
      stop();
      document.removeEventListener("focusin", start);
      document.removeEventListener("focusout", stop);
      document.removeEventListener("input", draw);
      document.removeEventListener("paste", paste, true);
      window.removeEventListener("scroll", draw, true);
      window.removeEventListener("resize", draw);
      pill.remove();
    };
  }, []);
  return null;
}
