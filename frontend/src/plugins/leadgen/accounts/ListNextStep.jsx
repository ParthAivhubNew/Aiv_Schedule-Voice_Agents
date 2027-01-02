import React from "react";
import { Mail, MoreHorizontal, PhoneCall, ListPlus } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { Spinner } from "../../../app/Loader";
import { openPhone } from "../../../utils/humanCall";
import { writeEmail } from "../../../utils/writeEmail";
import { ActionMenu } from "../ActionMenu";
import { LOCK_TIP } from "../CheckCompanies";
import { NotesButton } from "../Notes";
import { emailFor, phoneFor } from "./accountsLogic";

const companies = (n) => `${n.toLocaleString()} ${n === 1 ? "company" : "companies"}`;

// What the line at the top of a list says for each answer of nextInList (listLogic): [what to do, why, the button].
export function nextWords(next, inList = true) {
  if (next.step === "check") return [`Next: check ${companies(next.ids.length)}.`, `We confirm each company, email and phone. You see the cost before anything starts.${next.ready ? ` ${next.ready.toLocaleString()} ${next.ready === 1 ? "is" : "are"} ready to email now.` : ""}`, "Check details"];
  if (next.step === "campaign") return [`Next: email the ${next.ready.toLocaleString()} ${next.ready === 1 ? "that is" : "that are"} ready.`, inList ? "Press Start campaign when you are happy with the list." : "Tick them and start an email campaign.", inList ? "" : "Show them"];
  if (next.step === "fix") return [`Next: sort out ${companies(next.ids.length)}.`, `They were checked, but something is still missing.${next.top ? ` Most common: ${next.top[1].charAt(0).toLowerCase()}${next.top[1].slice(1)}.` : ""}`, "Show what is missing"];
  return null;
}

// The one line that says what to do next with this list, with a button that does it.
export function NextStepBar({ next, inList, onGo }) {
  const words = nextWords(next, inList);
  if (!words) return null;
  const [what, why, button] = words;
  return (
    <div role="status" style={{ display: "flex", alignItems: "center", gap: "8px 16px", flexWrap: "wrap", padding: "10px 14px", borderRadius: 10, background: C.cobaltSoft, fontFamily: FONT_BODY, fontSize: 13.5, color: C.slate }}>
      <span style={{ flex: "1 1 260px" }}><strong style={{ fontWeight: 600, color: C.ink }}>{what}</strong> {why}</span>
      {button ? <button type="button" className={`ui-btn ui-btn--sm ${next.step === "check" ? "ui-btn--primary" : "ui-btn--secondary"}`} onClick={onGo}>{button}</button> : null}
    </div>
  );
}

// The same few actions on every company, beside its name: write, call, add to a list, note, and the rest in the "..." menu.
export function RowActions({ big = false, a, working, locked, onOpen, onList, onReveal, onRemove }) {
  const mail = emailFor(a)?.text;
  const phone = phoneFor(a)?.text;
  const cls = `ui-icon-btn${big ? "" : " ui-icon-btn--sm"}`; // full size on a phone, where fingers press them
  if (working) return <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate }}><Spinner size={13} /> Working…</span>;
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 2 }} onClick={(e) => e.stopPropagation()}>
      <button type="button" className={cls} disabled={!mail} title={mail ? "Write an email to this company" : "No email yet"} aria-label={`Write an email to ${a.name}`} onClick={() => writeEmail(mail)}><Mail size={15} /></button>
      <button type="button" className={cls} disabled={!phone} title={phone ? "Call this number from your browser" : "No phone number yet"} aria-label={`Call ${a.name} in the browser`} onClick={() => openPhone({ number: phone, leadId: a.id, name: a.name })}><PhoneCall size={15} /></button>
      {onList ? <button type="button" className={cls} title="Add to a list" aria-label={`Add ${a.name} to a list`} onClick={onList}><ListPlus size={15} /></button> : null}
      <NotesButton companyId={a.id} name={a.name} />
      <ActionMenu bare icon={MoreHorizontal} className={cls} ariaLabel={`More for ${a.name}`} title="More for this company" items={[
        { label: "Open", title: "Open this company's full details", onClick: onOpen },
        a.on_file?.length && a.business_record_id ? { label: "Reveal details", title: "Show the website, phone and email we hold. Free.", onClick: onReveal } : null,
        onRemove ? { label: "Remove from this list", disabled: locked, title: locked ? LOCK_TIP : "It stays in your account and in your other lists", onClick: onRemove } : null,
      ]} />
    </span>
  );
}
