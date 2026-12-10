let last = null;

const PANEL = "[role=dialog], [aria-modal=true], aside, .app-main";

if (typeof document !== "undefined") {
  const remember = (el) => {
    const control = el && el.closest ? el.closest("button, a, [role=button], input, select, textarea") || el : el;
    const r = control && control.getBoundingClientRect ? control.getBoundingClientRect() : null;
    const panel = control && control.closest ? control.closest(PANEL) : null;
    const pr = panel ? panel.getBoundingClientRect() : null;
    last = { el: control, t: Date.now(), panel: pr ? { top: pr.top, left: pr.left, width: pr.width } : null, rect: r && (r.width || r.height) ? { top: r.top, bottom: r.bottom, left: r.left, right: r.right } : null };
  };
  document.addEventListener("pointerdown", (e) => remember(e.target), true);
  document.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") remember(document.activeElement); }, true);
}

export function anchorRect() {
  if (typeof document === "undefined") return null;
  if (last && Date.now() - last.t < 15000) {
    if (last.el && last.el.isConnected) {
      const r = last.el.getBoundingClientRect();
      if (r.width || r.height) return r;
    }
    if (last.rect) return last.rect; // the control was replaced by the result (a "Save" button becoming "Saved")
  }
  const el = document.activeElement;
  if (el && el !== document.body) {
    const r = el.getBoundingClientRect();
    if (r.width || r.height) return r;
  }
  return null;
}

// The top of the panel the control is in: used when the control sits low on the screen, so a notice never lands at the bottom.
export function panelBox() {
  if (!last || Date.now() - last.t > 15000) return null;
  const el = last.el && last.el.isConnected && last.el.closest ? last.el.closest(PANEL) : null;
  if (el) { const r = el.getBoundingClientRect(); return { top: r.top, left: r.left, width: r.width }; }
  return last.panel;
}

const ERROR = /couldn'?t|could not|can'?t|cannot|failed|error|denied|not allowed|permission|invalid|unable|try again|isn'?t|not enough/i;
const SUCCESS = /saved|added|sent|copied|created|updated|deleted|removed|is now|started|connected|done|opened|moved|reordered|renamed|restored/i;

export function toneOf(text, opt) {
  if (opt === true || (opt && opt.tone === "error")) return "error";
  if (opt && opt.tone) return opt.tone;
  const t = String(text || "");
  if (ERROR.test(t)) return "error";
  if (SUCCESS.test(t)) return "success";
  return "info";
}

export function toastMs(text, tone) {
  return (tone === "error" ? 8000 : 5000) + String(text || "").length * 25;
}
