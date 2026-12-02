import { C, FONT_BODY } from "../../tokens";
import { footerLines, introLines } from "./companyProfileLogic";

// The side cards on the Company profile page. They show only what was typed, so a person sees what the AI will say before saving.
const text = { fontFamily: FONT_BODY };
const small = { ...text, fontSize: 12, color: C.slate, lineHeight: 1.5 };
const heading = { ...text, fontSize: 11.5, fontWeight: 700, letterSpacing: ".04em", textTransform: "uppercase", color: C.slate };
const sheet = { ...text, fontSize: 13.5, lineHeight: 1.6, color: C.textInk, background: C.paperSoft, borderRadius: 8, padding: 14, display: "grid", gap: 10, overflowWrap: "anywhere" };

export function IntroPreview({ form }) {
  const { lines, tone } = introLines(form);
  return (
    <aside className="ui-card" style={{ padding: 14, display: "grid", gap: 10, position: "sticky", top: 8 }} aria-label="How the AI will introduce you">
      <div style={heading}>How the AI will introduce you</div>
      <div style={sheet}>
        {lines.map((l, i) => <div key={i}>{l}</div>)}
        {tone ? <div style={{ color: C.slate }}>Tone: {tone}.</div> : null}
      </div>
      <div style={small}>Example only. Each email is written for the person it goes to.</div>
    </aside>
  );
}

export function FooterPreview({ form }) {
  const { sender, unsubscribe } = footerLines(form);
  return (
    <aside className="ui-card" style={{ padding: 14, display: "grid", gap: 10, position: "sticky", top: 8 }} aria-label="Bottom of every email">
      <div style={heading}>Bottom of every email</div>
      <div style={sheet}>
        <div>{sender}</div>
        <div style={{ textDecoration: "underline" }}>{unsubscribe}</div>
      </div>
      <div style={small}>UK law requires who sent the email and a way to stop. We add both to every email for you.</div>
    </aside>
  );
}
