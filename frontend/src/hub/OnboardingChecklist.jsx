import React, { useEffect, useState } from "react";
import { CheckCircle2, Circle, X } from "lucide-react";
import { C, FONT_BODY } from "../tokens";
import { api } from "../api/apiClient";
import { sendDraft } from "../utils/draftHandoff";
import { nextFirstStep } from "./homeNext";

const HIDE_KEY = "outreach_onboarding_hidden";

// First steps for a new organisation, shown to admins on the home screen until done or hidden (plan 11, C.6). The steps and whether each
// is done come from the server (GET /auth/onboarding), which picks them for the apps the company has.
// A step's "go" is either an in-app path ("#/voice/hours") or "team:<tab>". A step with a "sample" ({filters, label}) opens Find Leads
// on that search, already run: the company's own ideal customers, or a sample (GET /auth/onboarding).
// It now lives in Settings → Company → Getting started (plan 13, step 5), always shown there, done or not; Home shows them as
// its own page (HomeSteps.jsx), then only the next one (NextStep below).
export function OnboardingChecklist({ operator, onGo }) {
  const [data, setData] = useState(null);

  useEffect(() => {
    if (!operator?.is_admin) return;
    api.getOnboarding().then(setData).catch(() => setData(null));
  }, [operator]);

  if (!operator?.is_admin || !data) return null;

  const pct = Math.round((data.done / data.total) * 100);
  return (
    <div style={{ width: "100%", maxWidth: 720 }}>
      <div style={{ fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, marginBottom: 8 }}>{data.done} of {data.total} done</div>
      <div style={{ height: 6, background: C.paperSoft, borderRadius: 3, overflow: "hidden", marginBottom: 12 }}>
        <div style={{ width: `${pct}%`, height: "100%", background: C.teal }} />
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 6 }}>
        {data.steps.map((s) => (
          <button
            key={s.key}
            type="button"
            onClick={() => {
              if (s.done) return;
              openStep(s, onGo);
            }}
            style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 10px", borderRadius: 10, border: `1px solid ${s.done ? "transparent" : C.border}`, background: s.done ? C.paperSoft : C.surface, cursor: s.done ? "default" : "pointer", fontFamily: FONT_BODY, fontSize: 13, color: s.done ? C.slate : C.textInk, textAlign: "left", textDecoration: s.done ? "line-through" : "none" }}
          >
            {s.done ? <CheckCircle2 size={15} color={C.teal} /> : <Circle size={15} color={C.slateLight} />}
            <span style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
              {s.label}
              {!s.done && s.sample?.label ? <span style={{ fontSize: 11.5, color: C.slate, textDecoration: "none" }}>{s.sample.label}</span> : null}
            </span>
          </button>
        ))}
      </div>
      {data.credits ? (
        <div style={{ fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, marginTop: 10, lineHeight: 1.5 }}>
          {data.credits}{" "}
          {data.creditsHelp ? <a href={data.creditsHelp} target="_blank" rel="noreferrer" style={{ color: C.cobalt }}>How credits work</a> : null}
        </div>
      ) : null}
    </div>
  );
}

// Opens a first step. One with a sample search opens Find Leads on that search, already run.
export function openStep(step, onGo) {
  if (!step.done && step.sample?.filters) sendDraft({ filters: step.sample.filters, meta: { sample: !step.sample.own, own: Boolean(step.sample.own) } });
  onGo(step.go);
}

// What the person chose about the first steps on Home: "" (show them), "skip" (just the one line below) or "1" (hidden).
export function stepsChoice(orgId) {
  try { return localStorage.getItem(`${HIDE_KEY}:${orgId}`) || ""; } catch (_) { return ""; }
}
export function saveStepsChoice(orgId, choice) {
  try { localStorage.setItem(`${HIDE_KEY}:${orgId}`, choice); } catch (_) {}
}

// One quiet line on Home once the first steps are skipped, or while something else needs the person first. The full list stays in
// Settings → Getting started.
export function NextStep({ data, onGo, onHide }) {
  const step = nextFirstStep(data?.steps);
  if (!step) return null;
  return (
    <section className="ui-card" aria-label="Finish setting up" style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", padding: "12px 12px 12px 18px", fontFamily: FONT_BODY }}>
      <div style={{ flex: "1 1 240px", minWidth: 0 }}>
        <div style={{ fontSize: 13.5, fontWeight: 600, color: C.textInk }}>Finish setting up: {step.label}</div>
        <div style={{ fontSize: 13, color: C.slate }}>{data.done} of {data.total} done</div>
      </div>
      <button type="button" className="ui-btn ui-btn--ghost" onClick={() => onGo("#/settings/getting-started")}>See all steps</button>
      <button type="button" className="ui-btn ui-btn--secondary" onClick={() => openStep(step, onGo)}>Start</button>
      <button type="button" className="ui-icon-btn" aria-label="Hide setting up" title="Hide" onClick={onHide}><X size={15} /></button>
    </section>
  );
}
