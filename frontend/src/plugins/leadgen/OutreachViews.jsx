import React, { useEffect, useState } from "react";
import { Loader, Dotted } from "../../app/Loader";
import { C } from "../../tokens";
import { api } from "../../api/apiClient";
import { EmptyState, Pill, Note, btn as baseBtn, card, cell, input, th, useAction, useLoad, when } from "../../app/ui";
import { ActionMenu } from "./ActionMenu";
import { askConfirm, askText } from "./Dialogs";
import { useConnection } from "../../hooks/useConnections";
import { notice } from "../../utils/notice";
import { ArrowLeft, ChevronRight, Mail, MoreHorizontal, Phone, Plus, Trash2 } from "lucide-react";

// "Reply with times": the free times in their own time zone and a booking link, as the body of a reply.
export function ReplyWithTimes({ r }) {
  const { available } = useConnection("booking_in_email");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  if (!available) return null;
  return (
    <>
    <button type="button" style={btn(false)} disabled={busy} title="Opens a reply with free times in their time zone and a link to pick their own"
      onClick={async () => {
        setBusy(true);
        try {
          const t = await api.getSlotsByEmail(r.email);
          const subject = r.subject.startsWith("Re:") ? r.subject : `Re: ${r.subject}`;
          window.location.href = `mailto:${r.email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(`Hi ${(r.name || "").split(" ")[0] || "there"},\n\n${t.text}\n`)}`;
        } catch (e) { setProblem(e.message || "Couldn't get your free times."); } finally { setBusy(false); }
      }}>Reply with times</button>
    {problem ? <span style={{ fontSize: 12, color: C.red }}>{problem}</span> : null}
    </>
  );
}

const DAYS = [[1, "Mon"], [2, "Tue"], [3, "Wed"], [4, "Thu"], [5, "Fri"], [6, "Sat"], [7, "Sun"]];
const PRESETS = [["one.com", "one.com"], ["gmail", "Google Workspace / Gmail"], ["outlook", "Microsoft 365 / Outlook"], ["zoho", "Zoho Mail"], ["", "Other (enter servers)"]];
const STATUS_TONE = { active: "green", graduated: "green", warming: "blue", paused: "amber", error: "red", connected: "slate", running: "green", draft: "slate", completed: "blue" };
const STATUS_TEXT = { active: "Sending", graduated: "Sending", warming: "Warming up", paused: "Paused", error: "Needs attention", connected: "Warm-up not started", running: "Running", draft: "Draft", completed: "Finished" };
const CATEGORY = { interested: ["Interested", "green"], question: ["Question", "blue"], not_interested: ["Not interested", "slate"], ooo: ["Out of office", "slate"], unsubscribe: ["Unsubscribe", "red"] };
const row = { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" };
const label = { fontSize: 12, fontWeight: 600, color: C.slate, display: "grid", gap: 4 };
const small = { fontSize: 12, color: C.slate };

// The one thing a person needs to know about a mailbox right now, with its colour and any action.
const TONES = { red: { bg: C.dangerBg, ink: C.dangerInk }, amber: { bg: C.warningBg, ink: C.warningInk }, blue: { bg: C.infoBg, ink: C.info }, green: { bg: C.successBg, ink: C.successInk } };
export function readiness(m) {
  if (m.status === "error") return { tone: "red", title: "Connection problem.", body: "The mailbox login is failing, so nothing can send. Check the password in Settings, then use Test connection." };
  if (!m.spf_verified) return { tone: "red", title: "Permission to send is not set up (SPF).", body: "Add the setting below. Without it most inboxes reject your emails, so this mailbox cannot send yet." };
  if (!m.dkim_verified && !m.dkim_override) return { tone: "amber", title: "Email signature is not set up (DKIM).", body: "Add the setting below to start sending, or send without it and accept that more of your emails may go to spam.", action: "skip" };
  if (!m.dkim_verified && m.dkim_override) {
    const next = m.status === "connected" ? " Next step: start warm-up." : "";
    return { tone: "amber", title: "Sending without DKIM.", body: `More of your emails may land in spam and your domain's reputation can suffer. Bounces over 2% still pause this mailbox.${next}`, action: "require" };
  }
  if (m.status === "connected") return { tone: "blue", title: "Ready to warm up.", body: "Your domain settings are in place. Next, start warm-up: this mailbox sends a few emails a day and slowly sends more, so inboxes learn to trust it and your emails do not land in spam." };
  if (m.status === "paused") return { tone: "amber", title: "Sending is paused.", body: m.pause_reason || "Start it again when you are ready." };
  if (m.bounce_health && m.bounce_health.state === "warning") return { tone: "amber", title: "Bounces are getting high.", body: m.bounce_health.text };
  if (m.status === "warming") return { tone: "blue", title: "Warming up.", body: `Day ${m.consecutive_healthy_days} of about 21. This mailbox sends a few emails a day and sends more each day, until it reaches your daily target. Do not rush it: it protects your emails from going to spam.` };
  return null;
}

function CopyBox({ text }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch { /* clipboard blocked: the text is still selectable */ }
  };
  return (
    <span style={{ display: "inline-flex", gap: 6, alignItems: "center", background: C.bg || C.paper, borderRadius: 6, padding: "3px 8px", maxWidth: "100%" }}>
      <code style={{ fontSize: 12, wordBreak: "break-all", userSelect: "all" }}>{text}</code>
      <button title="Copy to the clipboard" type="button" style={{ ...btn(false), padding: "1px 8px", fontSize: 11 }} onClick={copy}>{done ? "Copied" : "Copy"}</button>
    </span>
  );
}

// What is still missing for a mailbox's domain, with the exact record to add. Re-checks by itself
// every 90 seconds while the page is open so the ticks turn green without pressing anything.
function SetupGuide({ mailbox: m, onCheck, onAuto, showDkim = false }) {
  // A DKIM step the person chose to skip is not shown as outstanding.
  const steps = (m.setup || []).filter((x) => showDkim || !(x.key === "dkim" && m.dkim_override));
  const [selector, setSelector] = useState(m.dkim_selector || "");
  const missing = steps.length > 0;
  useEffect(() => {
    if (!missing) return undefined;
    const id = setInterval(() => { onAuto(selector.trim() || undefined); }, 90000);
    return () => clearInterval(id);
  }, [missing, selector]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!missing) return null;
  const required = steps.some((x) => x.key === "spf" || x.key === "dkim");
  return (
    <div style={{ display: "grid", gap: 10, border: `1px solid ${C.border}`, borderRadius: 10, padding: 12 }}>
      <div style={{ fontSize: 13, fontWeight: 700 }}>Settings to add for {m.email.split("@")[1]}</div>
      <div style={small}>These {steps.length === 1 ? "is a short setting" : "are short settings"} that prove your emails really come from you, so they reach inboxes instead of spam. Add {steps.length === 1 ? "it" : "each one"} where you manage your domain, usually the company where you bought it, such as GoDaddy or Namecheap, under "DNS settings". For each one, copy the Name and Value below into a new record of the Type shown. It can take a few minutes to an hour to work, and this page checks again by itself.</div>
      {steps.map((s) => (
        <div key={s.key} style={{ display: "grid", gap: 4, fontSize: 12 }}>
          <div style={{ fontWeight: 700 }}>{s.title} <span style={{ fontWeight: 400, color: C.slate }}>· {s.why}</span></div>
          <div style={row}><span style={small}>Type</span><b>{s.type}</b><span style={small}>Name (or Host)</span><CopyBox text={s.host} /></div>
          {s.value ? <div style={row}><span style={small}>Value</span><CopyBox text={s.value} /></div> : null}
          {s.howto ? <div style={small}>{s.howto}</div> : null}
          {s.key === "dkim" && (
            <label style={{ ...row, fontSize: 12 }}>
              <span style={small}>{s.note}</span>
              <input style={{ ...input, width: 200 }} placeholder="DKIM selector, for example google" aria-label="DKIM selector" title="The name your mail provider gave the DKIM record" value={selector} onChange={(e) => setSelector(e.target.value)} />
            </label>
          )}
        </div>
      ))}
      <div style={row}>
        <button title="Check now whether these settings are in place" type="button" className="ui-btn ui-btn--primary" onClick={() => onCheck(selector.trim() || undefined)}>Check my settings</button>
        {!required ? <span style={small}>Optional, but it helps more of your emails reach the inbox.</span> : null}
      </div>
    </div>
  );
}

// ── Shared outreach store ─────────────────────────────────────────────────
// Mailboxes and campaigns are each fetched once here instead of separately in every view that
// needs them (MailboxesView, CampaignsView and FindView all used to run their own duplicate
// api.emailMailboxes/api.emailCampaigns calls). Instantiate once in the shell and pass down.
// The selected button wears the app's own colour (purple in Leads), not the owner portal's black.
const btn = (primary, disabled) => ({ ...baseBtn(primary, disabled), ...(primary ? { background: "var(--ui-accent)" } : {}) });

export function useOutreachData() {
  const [mailboxData, mailboxErr, reloadMailboxes] = useLoad(api.emailMailboxes);
  const [campaignData, campaignErr, reloadCampaigns] = useLoad(api.emailCampaigns);
  return {
    mailboxes: mailboxData?.mailboxes || [],
    campaigns: campaignData?.campaigns || [],
    loading: mailboxData === null || campaignData === null,
    error: mailboxErr || campaignErr,
    reloadMailboxes,
    reloadCampaigns,
  };
}

// ── Mailboxes ───────────────────────────────────────────────────────────────
const blankBox = { email: "", display_name: "", preset: "one.com", password: "", smtp_host: "", smtp_port: "", imap_host: "", imap_port: "", username: "", max_daily_target: 40, signature: "" };

// Extra "send as" addresses for one mailbox (set up at the email provider first), usable per journey.
function AliasBox({ mailbox: m, run, open }) {
  const [address, setAddress] = useState("");
  const [name, setName] = useState("");
  const domain = m.email.split("@")[1];
  const aliases = m.aliases || [];
  if (!open && !aliases.length) return null; // opened from the mailbox's menu
  return (
    <div style={{ display: "grid", gap: 6, borderTop: `1px solid ${C.border}`, paddingTop: 8 }}>
      <div style={small}>Aliases: other addresses on @{domain} this mailbox can send as. Create the alias at your email provider first, then add it here and pick it in a journey.</div>
      {aliases.map((a) => (
        <div key={a.address} style={row}>
          <span style={{ fontSize: 13 }}>{a.name ? `${a.name} <${a.address}>` : a.address}</span>
          <button title="Remove this alias. Email campaigns using it go back to the mailbox address" type="button" style={btn(false)} onClick={() => run(() => api.emailRemoveAlias(m.id, a.address), "Alias removed.")}>Remove</button>
        </div>
      ))}
      <div style={row}>
        <input style={{ ...input, width: 220 }} value={address} onChange={(e) => setAddress(e.target.value)} placeholder={`sales@${domain}`} aria-label="Alias address" />
        <input style={{ ...input, width: 160 }} value={name} onChange={(e) => setName(e.target.value)} placeholder="Name shown (optional)" aria-label="Alias name" />
        <button title="Save this alias on the mailbox" type="button" style={btn(true, !address.trim())} disabled={!address.trim()} onClick={() => run(async () => {
          await api.emailAddAlias(m.id, address.trim(), name.trim());
          setAddress(""); setName("");
        }, "Alias added.")}>Add alias</button>
        <button type="button" style={btn(false)} title="Clear the fields" onClick={() => { setAddress(""); setName(""); }}>Reset</button>
      </div>
    </div>
  );
}

// The form that connects an email account. Used on the Mailboxes screen and inside Mail, where the
// account can be added without leaving the inbox. onConnected runs after a successful save.
export function ConnectMailboxForm({ onConnected, onCancel }) {
  const [msg, run] = useAction(onConnected);
  const [form, setForm] = useState(blankBox);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const connect = () => run(async () => {
    const body = { ...form, smtp_port: form.smtp_port ? Number(form.smtp_port) : null, imap_port: form.imap_port ? Number(form.imap_port) : null, max_daily_target: Number(form.max_daily_target) || 40 };
    await api.emailConnectMailbox(body);
    setForm(blankBox);
  }, "Mailbox connected. Start warm-up once its DNS records are verified.");
  return (
    <div style={{ ...card, display: "grid", gap: 10, textAlign: "left" }}>
      <Note error={msg.error}>{msg.text}</Note>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10 }}>
        <label style={label}>Email address<input style={input} value={form.email} onChange={set("email")} placeholder="sam@yourcompany.com" /></label>
        <label style={label}>Name people see<input style={input} value={form.display_name} onChange={set("display_name")} placeholder="Sam Smith" /></label>
        <label style={label}>Email provider
          <select title="Pick your email provider so the server settings are filled in for you" style={input} value={form.preset} onChange={set("preset")}>{PRESETS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </label>
        <label style={label}>Password{form.preset === "gmail" || form.preset === "outlook" ? " (an app password)" : ""}
          <input style={input} type="password" autoComplete="new-password" value={form.password} onChange={set("password")} />
        </label>
        <label style={label} title="The most emails this mailbox will send a day once warmed up. Start low: 40 is safe"><span>Daily target (emails)</span><input style={input} type="number" min={5} max={100} value={form.max_daily_target} onChange={set("max_daily_target")} /></label>
      </div>
      {form.preset === "" && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10 }}>
          <label style={label}>SMTP server<input style={input} value={form.smtp_host} onChange={set("smtp_host")} placeholder="smtp.example.com" /></label>
          <label style={label}>SMTP port<input style={input} value={form.smtp_port} onChange={set("smtp_port")} placeholder="465 or 587" /></label>
          <label style={label}>IMAP server<input style={input} value={form.imap_host} onChange={set("imap_host")} placeholder="imap.example.com" /></label>
          <label style={label}>IMAP port<input style={input} value={form.imap_port} onChange={set("imap_port")} placeholder="993" /></label>
          <label style={label}>Username (if not the email)<input style={input} value={form.username} onChange={set("username")} /></label>
        </div>
      )}
      <label style={label}>Signature<textarea style={{ ...input, minHeight: 60 }} value={form.signature} maxLength={2000} onChange={set("signature")} placeholder={"Sam Smith\nYour Company Ltd"} /></label>
      {(form.preset === "gmail" || form.preset === "outlook") && (
        <div style={small}>Google and Microsoft need IMAP turned on and an app password (2-step verification on), not your normal password.</div>
      )}
      <div style={row}>
        <button title="Check the login works, then save the mailbox" type="button" style={btn(true)} onClick={connect}>Test and connect</button>
        <button type="button" style={btn(false)} title="Clear every field" onClick={() => setForm(blankBox)}>Reset</button>
        {onCancel ? <button type="button" style={btn(false)} title="Close without saving" onClick={onCancel}>Cancel</button> : null}
      </div>
    </div>
  );
}

const SENDING = ["warming", "active", "graduated"];
const factLine = { display: "flex", justifyContent: "space-between", gap: 12, padding: "7px 0", borderBottom: `1px solid ${C.borderLight}`, fontSize: 13.5 };
const FACT_TONES = { good: C.green, warn: C.amber, bad: C.red };
function FactLine({ name, value, tone, tip }) {
  return <div style={factLine} title={tip}><span style={{ color: C.slate }}>{name}</span><span style={{ textAlign: "right", color: FACT_TONES[tone] || C.ink }}>{value}</span></div>;
}

// One mailbox: its state, the one thing to do about it, today's numbers beside its domain settings, and everything else in the menu.
export function MailboxCard({ mailbox: m, run, onViewSent, reload }) {
  const [editing, setEditing] = useState("");
  const [patch, setPatch] = useState({});
  const [aliasOpen, setAliasOpen] = useState(false);
  const [showDkim, setShowDkim] = useState(false);
  const dns = m.dns || {};
  const sending = SENDING.includes(m.status);
  const note = readiness(m);
  const skipped = Boolean(m.dkim_override && !m.dkim_verified);
  const ready = m.spf_verified && (m.dkim_verified || m.dkim_override);
  const start = { display_name: m.display_name, max_daily_target: m.max_daily_target, signature: m.signature, password: "" };
  const skipDkim = async () => {
    if (await askConfirm({ title: "Send without DKIM?", body: "Without DKIM, Gmail, Outlook and others are much more likely to put your emails in spam, and your domain's reputation can suffer, including for your normal email. You can turn this off at any time. Bounces over 2% still pause the mailbox, and warm-up limits still apply.", confirm: "Send without DKIM", danger: true })) run(() => api.emailDkimOverride(m.id, true), "This mailbox can now send without DKIM.");
  };
  const skipWarmup = async () => {
    if (await askConfirm({ title: "Skip warm-up?", body: "Only do this for a mailbox that already sends email every day. It will send up to its daily target straight away.", confirm: "Skip warm-up" })) run(() => api.emailWarmup(m.id, "skip"), "Sending at full volume.");
  };
  const disconnect = async () => {
    if (await askConfirm({ title: `Disconnect ${m.email}?`, body: "Campaigns stop using it. Nothing is deleted from your email account.", confirm: "Disconnect", danger: true })) run(() => api.emailDeleteMailbox(m.id), "Mailbox disconnected.");
  };
  return (
    <section aria-label={m.email} style={{ ...card, background: C.surface, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 14 }}>
      <div style={row}>
        <h2 style={{ fontSize: 15, fontWeight: 600, margin: 0, color: C.ink, overflowWrap: "anywhere" }}>{m.email}</h2>
        <Pill tone={STATUS_TONE[m.status]}>{STATUS_TEXT[m.status] || m.status}</Pill>
        <span style={{ flex: 1 }} />
        {sending
          ? <button type="button" className="ui-btn ui-btn--secondary" title="Stops everything this mailbox sends, warm-up and email campaigns, until you start it again" onClick={() => run(() => api.emailWarmup(m.id, "pause"), "Sending paused.")}>Pause sending</button>
          : <button type="button" className="ui-btn ui-btn--primary" disabled={!ready} title={ready ? "Begin the gradual ramp-up that builds your sending reputation" : "Add the DNS records below first"} onClick={() => run(() => api.emailWarmup(m.id, "start"), "Warm-up started.")}>Start warm-up</button>}
        <ActionMenu label="More" ariaLabel={`More for ${m.email}`} items={[
          { label: "Re-check DNS", title: "Look up this domain's SPF, DKIM, DMARC and MX records now", onClick: () => run(() => api.emailCheckDns(m.id), "DNS records re-checked.") },
          { label: "Test connection", title: "Check the mailbox login and servers work", onClick: () => run(() => api.emailTestMailbox(m.id), "Connection works.") },
          onViewSent && { label: "View sent", title: "See every email this mailbox has sent, and what became of it", onClick: () => onViewSent(m.id) },
          { label: "Settings", title: "Change the name, daily target, password or signature", onClick: () => { setEditing(editing === m.id ? "" : m.id); setPatch(start); } },
          { label: "Add sender alias", title: "Let this mailbox send as another address on your domain, like sales@", onClick: () => setAliasOpen(true) },
          (!sending || m.status === "warming") && { label: "Skip warm-up…", title: "For a mailbox that already sends normal email every day. Email campaigns can then send straight away instead of after the first week of warm-up", onClick: skipWarmup },
          skipped && { label: "Require DKIM", title: "Go back to requiring DKIM before this mailbox sends", onClick: () => run(() => api.emailDkimOverride(m.id, false), "DKIM is required again.") },
          "line",
          { label: "Disconnect", danger: true, title: "Disconnect this mailbox. Email campaigns stop using it", onClick: disconnect },
        ]} />
      </div>
      {m.last_error ? <div style={{ fontSize: 12.5, color: C.red }}>{m.last_error}</div> : null}
      {note ? (
        <div role="status" style={{ fontSize: 13, color: TONES[note.tone].ink, background: TONES[note.tone].bg, borderRadius: 8, padding: "10px 12px", display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ flex: "1 1 260px", lineHeight: 1.5 }}><strong style={{ fontWeight: 600 }}>{note.title}</strong> {note.body}</span>
          {note.action === "skip" ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title="Send without a DKIM record. Mail is more likely to be junked" onClick={skipDkim}>Send without DKIM…</button> : null}
          {note.action === "require" && (m.setup || []).some((x) => x.key === "dkim") ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" aria-expanded={showDkim} title="Shows the record to add. Sending carries on meanwhile" onClick={() => setShowDkim(!showDkim)}>{showDkim ? "Hide DKIM steps" : "Set up DKIM"}</button> : null}
        </div>
      ) : null}
      {m.campaign_quota && m.today_campaign_sent >= m.campaign_quota ? <div role="status" style={{ fontSize: 12.5, color: C.warningInk }}>This mailbox has sent everything it is allowed today. Connect another mailbox to send more today; the rest waits for tomorrow.</div> : null}

      <SetupGuide mailbox={m} showDkim={showDkim} onCheck={(sel) => run(() => api.emailCheckDns(m.id, sel), "DNS records checked.")}
        onAuto={(sel) => api.emailCheckDns(m.id, sel).then(reload).catch(() => {})} />
      {(dns.recommendations || []).filter((r) => /unavailable|No DKIM record found/.test(r)).map((r) => <div key={r} style={small}>{r}</div>)}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(260px, 100%), 1fr))", gap: "0 32px" }}>
        <div>
          <FactLine name="Campaign emails today" value={`${m.today_campaign_sent} of ${m.campaign_quota}`} tip="When campaign emails reach today's allowance, the rest wait until tomorrow" />
          <FactLine name="Warm-up emails today" value={`${m.today_warmup_sent} of ${m.warmup_quota}`} />
          <FactLine name="Replies today" value={m.today_replies} />
          <FactLine name="Bounces today" value={m.today_bounced} />
          <FactLine name="Bounce rate, 7 days" value={`${(m.bounce_rate_7d * 100).toFixed(1)}%, sending pauses above 2%`} />
        </div>
        <div>
          <FactLine name="SPF" value={m.spf_verified ? "Set up" : "Not set up"} tone={m.spf_verified ? "good" : "bad"} tip="SPF: a DNS record listing which servers may send mail for your domain" />
          <FactLine name="DKIM" value={m.dkim_verified ? "Set up" : skipped ? "Skipped" : "Not set up"} tone={m.dkim_verified ? "good" : skipped ? "warn" : "bad"} tip={skipped ? "DKIM is skipped: you chose to send without it" : "DKIM: a signature that proves your email wasn't changed on the way"} />
          <FactLine name="DMARC" value={m.dmarc_verified ? "Set up" : "Not set (optional)"} tone={m.dmarc_verified ? "good" : ""} tip="DMARC: tells receiving servers what to do with mail that fails SPF or DKIM. Recommended, not required" />
          <FactLine name="MX" value={m.mx_verified ? "Set up" : "Not set up"} tone={m.mx_verified ? "good" : "bad"} tip="MX: the domain can receive mail, so replies reach you" />
        </div>
      </div>

      {!sending ? (
        <details style={small}>
          <summary style={{ cursor: "pointer" }}>What is warm-up?</summary>
          <p style={{ margin: "6px 0 0", lineHeight: 1.5 }}>A brand-new mailbox that suddenly sends lots of email looks like spam to Gmail and Outlook. Warm-up fixes that: for about 3 weeks the mailbox sends a few emails a day, which grow slowly, and our system replies to some of them, so inboxes learn your emails are wanted. Skip it only if this mailbox already sends email every day.</p>
        </details>
      ) : null}
      <AliasBox mailbox={m} run={run} open={aliasOpen} />
      {editing === m.id && (
        <div style={{ display: "grid", gap: 8, borderTop: `1px solid ${C.border}`, paddingTop: 10 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
            <label style={label}>Name people see<input style={input} value={patch.display_name} onChange={(e) => setPatch({ ...patch, display_name: e.target.value })} /></label>
            <label style={label}>Daily target<input style={input} type="number" min={5} max={100} value={patch.max_daily_target} onChange={(e) => setPatch({ ...patch, max_daily_target: e.target.value })} /></label>
            <label style={label}>New password (optional)<input style={input} type="password" autoComplete="new-password" value={patch.password} onChange={(e) => setPatch({ ...patch, password: e.target.value })} /></label>
          </div>
          <label style={label}>Signature<textarea style={{ ...input, minHeight: 60 }} value={patch.signature} onChange={(e) => setPatch({ ...patch, signature: e.target.value })} /></label>
          <div style={row}>
            <button title="Save the changes to this mailbox" type="button" className="ui-btn ui-btn--primary" onClick={() => run(async () => {
              await api.emailUpdateMailbox(m.id, { ...patch, max_daily_target: Number(patch.max_daily_target) || 40, password: patch.password || null });
              setEditing("");
            }, "Saved.")}>Save</button>
            <button type="button" className="ui-btn ui-btn--ghost" title="Put the fields back to what is saved"
              onClick={() => setPatch({ display_name: m.display_name, max_daily_target: m.max_daily_target, signature: m.signature, password: "" })}>Reset</button>
          </div>
        </div>
      )}
    </section>
  );
}

export function MailboxesView({ outreach, onViewSent }) {
  const [overview] = useLoad(api.emailOverview);
  const [msg, run] = useAction(outreach.reloadMailboxes);
  const [adding, setAdding] = useState(false);
  const boxes = outreach.mailboxes;
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 14, maxWidth: 1040 }}>
      <Note error>{outreach.error}</Note>
      <Note error={msg.error}>{msg.text}</Note>
      {boxes.length > 0 || adding ? (
        <div style={row}>
          <div style={{ ...small, fontSize: 13, flex: "1 1 260px" }}>
            A new mailbox warms up over 3 to 4 weeks. You can send small numbers from day one.
            {overview && !overview.warmupPartnerReady ? " Connect two or more mailboxes so they warm each other up." : ""}
          </div>
          <button type="button" title={adding ? "Close without saving" : "Connect another mailbox"} className={adding ? "ui-btn ui-btn--ghost" : "ui-btn ui-btn--secondary"} onClick={() => setAdding(!adding)}>{adding ? "Cancel" : "Connect mailbox"}</button>
        </div>
      ) : null}
      {adding ? <ConnectMailboxForm onConnected={async () => { setAdding(false); await outreach.reloadMailboxes(); }} /> : null}
      {boxes.length === 0 && !adding && !outreach.loading ? (
        <EmptyState icon={Mail} title="Connect the email account you send from" body="Your campaigns send from it. We warm it up first, so your emails reach inboxes and not spam.">
          <button type="button" className="ui-btn ui-btn--primary" onClick={() => setAdding(true)}>Connect mailbox</button>
        </EmptyState>
      ) : null}
      {boxes.length === 0 && !adding && outreach.loading ? <Loader compact label="Loading your email accounts" /> : null}
      {boxes.map((m) => <MailboxCard key={m.id} mailbox={m} run={run} onViewSent={onViewSent} reload={outreach.reloadMailboxes} />)}
    </div>
  );
}

export function parseLeads(text) {
  const lines = String(text || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return [];
  const split = (l) => l.split(/[,\t;]/).map((x) => x.trim().replace(/^"|"$/g, ""));
  let cols = ["email", "first_name", "last_name", "company"];
  const first = split(lines[0]).map((h) => h.toLowerCase().replace(/[^a-z]/g, ""));
  if (first.some((h) => h === "email" || h === "emailaddress")) {
    const map = { email: "email", emailaddress: "email", firstname: "first_name", first: "first_name", lastname: "last_name", last: "last_name", surname: "last_name", company: "company", companyname: "company", organisation: "company", organization: "company" };
    cols = first.map((h) => map[h] || "");
    lines.shift();
  }
  return lines.map((l) => {
    const v = split(l);
    const lead = {};
    cols.forEach((c, i) => { if (c && v[i]) lead[c] = v[i]; });
    return lead;
  }).filter((l) => l.email);
}

// ── Find emails (a drawer reachable from the campaign list and an open campaign, not its own
// top-level tab -- finding a missing email is a step in running a sequence, not a destination) ──
export function FindEmailDrawer({ outreach, onClose, defaultTarget }) {
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", justifyContent: "flex-end" }}>
      <div role="dialog" aria-label="Find a work email" onClick={(e) => e.stopPropagation()}
        style={{ width: "min(100%, 480px)", height: "100%", background: C.surface, overflowY: "auto", display: "flex", flexDirection: "column" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "16px 16px 12px 20px", borderBottom: `1px solid ${C.border}` }}>
          <strong style={{ fontSize: 15, flex: 1 }}>Find a work email</strong>
          <button title="Close this panel" type="button" style={btn(false)} onClick={onClose}>Close</button>
        </div>
        <div style={{ padding: 16 }}>
          <FindView outreach={outreach} defaultTarget={defaultTarget} />
        </div>
      </div>
    </div>
  );
}

// ── Find emails ─────────────────────────────────────────────────────────────
export function FindView({ outreach, defaultTarget = "" }) {
  const [q, setQ] = useState({ first_name: "", last_name: "", company_name: "", domain: "" });
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState(defaultTarget);
  const [msg, run] = useAction();
  const set = (k) => (e) => setQ({ ...q, [k]: e.target.value });
  const find = async () => {
    setBusy(true);
    setResult(null);
    await run(async () => setResult(await api.emailFind(q)));
    setBusy(false);
  };
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <div style={{ ...card, display: "grid", gap: 10 }}>
        <div style={small}>Finds a person's verified work email. Costs 1 lead-generation credit only when an email is found.</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
          <label style={label}>First name<input style={input} value={q.first_name} onChange={set("first_name")} /></label>
          <label style={label}>Last name<input style={input} value={q.last_name} onChange={set("last_name")} /></label>
          <label style={label}>Company website<input style={input} value={q.domain} onChange={set("domain")} placeholder="client.com" /></label>
          <label style={label}>or company name<input style={input} value={q.company_name} onChange={set("company_name")} /></label>
        </div>
        <div style={row}>
          <button title="Look for the work email" type="button" style={btn(true, busy)} disabled={busy} onClick={find}>{busy ? "Searching…" : "Find email"}</button>
          <button type="button" style={btn(false)} title="Clear the fields and the result" onClick={() => { setQ({ first_name: "", last_name: "", company_name: "", domain: "" }); setResult(null); }}>Reset</button>
        </div>
      </div>
      <Note error={msg.error}>{msg.text}</Note>
      {result && !result.found && <div style={{ ...card, ...small }}>{result.detail || "No verified email found."} No credit used.</div>}
      {result && result.found && (
        <div style={{ ...card, display: "grid", gap: 8 }}>
          <div style={row}>
            <strong>{result.email}</strong>
            {result.verification_status === "verified" ? <Pill tone="green">Verified</Pill> : <Pill tone="amber">Catch-all domain: may bounce</Pill>}
            {result.entity_type === "individual" && <Pill tone="red">Personal mailbox: UK rules need consent</Pill>}
          </div>
          {outreach.campaigns.length === 0 ? (
            <div style={small}>No email campaigns yet, so there's nowhere to add this email to. Create an email campaign first, then come back and find emails for it.</div>
          ) : (
            <div style={row}>
              <select title="Pick the email campaign to add this person to" style={input} value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="">Add to email campaign…</option>
                {outreach.campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              <button title="Add this person to the chosen email campaign" type="button" style={btn(false, !target)} disabled={!target} onClick={() => run(() => api.emailAddLeads(target, [{
                email: result.email, first_name: result.first_name, last_name: result.last_name, company: result.company_name || "",
              }]), "Added to the email campaign.")}>Add</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── Inbox (Replies + Do Not Email, as inner tabs of one view) ───────────────
export function RepliesView({ outreach, initial, onStarted }) {
  const [sub, setSub] = useState(initial?.sub || "replies");
  const [start, setStart] = useState(initial || null); // where a jump from another page asked to open, kept after the page forgets it
  useEffect(() => { if (initial) { setStart(initial); setSub(initial.sub || "replies"); onStarted?.(); } }, [initial]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div style={row}>
        <button title="People who replied to your emails" type="button" style={btn(sub === "replies")} onClick={() => setSub("replies")}>Replies</button>
        <button title="Every email that went out, and what became of it" type="button" style={btn(sub === "sent")} onClick={() => setSub("sent")}>Sent</button>
        <button title="People who must never be emailed again" type="button" style={btn(sub === "suppression")} onClick={() => setSub("suppression")}>Do Not Email</button>
      </div>
      {sub === "replies" ? <RepliesList /> : sub === "sent" ? <SentList outreach={outreach} initialMailbox={start?.mailboxId || ""} key={start?.mailboxId || "all"} /> : <DoNotEmailView />}
    </div>
  );
}

const SENT_STATUS = { sent: ["Sent", "slate"], replied: ["Replied", "green"], bounced: ["Bounced", "red"], failed: ["Failed", "red"] };

// Every email that went out (warm-up traffic left out), newest first. Click one to read it as it was sent.
export function SentList({ outreach, initialMailbox = "" }) {
  const PAGE = 50;
  const [filters, setFilters] = useState({ mailbox_id: initialMailbox, campaign_id: "", status: "", kind: "", q: "" });
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(""); // id of the email being read
  const [detail, setDetail] = useState(null);
  const run = React.useRef(0);

  const load = async (offset) => {
    const mine = ++run.current;
    setBusy(true);
    setError("");
    try {
      const r = await api.emailSent({ ...filters, limit: PAGE, offset });
      if (mine !== run.current) return;
      setRows((prev) => (offset ? [...prev, ...r.messages] : r.messages));
      setTotal(r.total);
    } catch (e) {
      if (mine === run.current) setError(e.message || "Couldn't load the sent emails.");
    } finally {
      if (mine === run.current) setBusy(false);
    }
  };
  useEffect(() => { load(0); }, [filters]); // eslint-disable-line react-hooks/exhaustive-deps

  const show = async (id) => {
    if (open === id) { setOpen(""); setDetail(null); return; }
    setOpen(id);
    setDetail(null);
    try { setDetail((await api.emailSentOne(id)).message); } catch (e) { setError(e.message || "Couldn't open that email."); }
  };
  const set = (k) => (e) => setFilters({ ...filters, [k]: e.target.value });
  const reset = () => setFilters({ mailbox_id: "", campaign_id: "", status: "", kind: "", q: "" });
  const mailboxes = outreach?.mailboxes || [];
  const campaigns = outreach?.campaigns || [];
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <Note error>{error}</Note>
      <div style={{ ...card, ...row }}>
        <input style={{ ...input, flex: "1 1 220px" }} value={filters.q} onChange={set("q")} placeholder="Search by address or subject" aria-label="Search sent emails" title="Find an email by who it went to or its subject" />
        <select style={input} value={filters.mailbox_id} onChange={set("mailbox_id")} aria-label="Mailbox" title="Only emails sent from this mailbox">
          <option value="">All mailboxes</option>{mailboxes.map((m) => <option key={m.id} value={m.id}>{m.email}</option>)}
        </select>
        <select style={input} value={filters.campaign_id} onChange={set("campaign_id")} aria-label="Email campaign" title="Only emails from this email campaign">
          <option value="">All email campaigns</option>{campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <select style={input} value={filters.status} onChange={set("status")} aria-label="What happened" title="Only emails with this outcome">
          <option value="">Any outcome</option>{Object.entries(SENT_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select style={input} value={filters.kind} onChange={set("kind")} aria-label="Type" title="Email campaign emails, or one-to-one emails sent through the API">
          <option value="">Email campaign and one-to-one</option><option value="campaign">Email campaign emails</option><option value="one_to_one">One-to-one emails</option>
        </select>
        <button type="button" style={btn(false)} title="Clear every filter" onClick={reset}>Reset</button>
      </div>
      <div style={small}>{busy && !rows.length ? <Dotted text="Loading" /> : `${total.toLocaleString()} email${total === 1 ? "" : "s"}. Warm-up emails are not listed.`}</div>
      {!busy && rows.length === 0 && <div style={{ ...card, ...small }}>No emails match. Emails appear here as soon as they are sent.</div>}
      {rows.map((m) => (
        <div key={m.id} style={{ ...card, display: "grid", gap: 8 }}>
          <button type="button" title="Read this email" onClick={() => show(m.id)} style={{ all: "unset", cursor: "pointer", display: "grid", gap: 4 }}>
            <div style={row}>
              <strong>{m.name || m.to}</strong>{m.name && <span style={small}>{m.to}</span>}{m.company && <span style={small}>· {m.company}</span>}
              <span style={{ marginLeft: "auto" }}><Pill tone={(SENT_STATUS[m.status] || [])[1]}>{(SENT_STATUS[m.status] || [m.status])[0]}</Pill></span>
            </div>
            <div style={{ fontSize: 13 }}>{m.subject || "(no subject)"}</div>
            <div style={small}>{when(m.sent_at)} · from {m.mailbox || "a mailbox"} · {m.kind === "one_to_one" ? "One-to-one email" : `Email campaign: ${m.campaign || "—"}`}</div>
          </button>
          {open === m.id && (
            <div style={{ borderTop: `1px solid ${C.border}`, paddingTop: 8, display: "grid", gap: 8 }}>
              {!detail ? <Loader compact label="Loading" /> : (
                <>
                  <div style={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{detail.body || "(no text saved)"}</div>
                  <div style={small}>Shown as it was written. Your signature and the unsubscribe link are added when it is sent.</div>
                  {detail.bounce_reason ? <div style={{ fontSize: 12.5, color: C.red }}>Bounced: {detail.bounce_reason}</div> : null}
                  {detail.reply ? <div style={{ ...card, background: C.successBg }}><div style={small}>Their reply{detail.replied_at ? ` · ${when(detail.replied_at)}` : ""}</div><div style={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{detail.reply}</div></div> : null}
                </>
              )}
            </div>
          )}
        </div>
      ))}
      {rows.length < total ? <div><button type="button" style={btn(false)} disabled={busy} title="Load the next emails" onClick={() => load(rows.length)}>{busy ? <Dotted text="Loading" /> : "Show more"}</button></div> : null}
    </div>
  );
}

export function RepliesList() {
  const [category, setCategory] = useState("");
  const [data, err, reload] = useLoad(() => api.emailReplies(category), [category]);
  const [msg, run] = useAction(reload);
  const replies = data?.replies || [];
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <Note error>{err}</Note>
      <Note error={msg.error}>{msg.text}</Note>
      <div style={row}>
        {[["", "All"], ...Object.entries(CATEGORY).map(([k, [l]]) => [k, l])].map(([k, l]) => (
          <button type="button" title="Show these replies" key={k || "all"} style={btn(category === k)} onClick={() => setCategory(k)}>{l}</button>
        ))}
        <span style={{ ...small, marginLeft: "auto" }}>Inboxes are checked every 5 minutes.</span>
      </div>
      {replies.length === 0 && <div style={{ ...card, ...small }}>No replies yet.</div>}
      {replies.map((r) => (
        <div key={r.id} style={{ ...card, display: "grid", gap: 6 }}>
          <div style={row}>
            <strong>{r.name || r.email}</strong>{r.name && <span style={small}>{r.email}</span>}
            {r.company && <span style={small}>· {r.company}</span>}
            <span style={{ ...small, marginLeft: "auto" }}>{r.campaign} · {when(r.replied_at)}</span>
          </div>
          <div style={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{r.text}</div>
          <div style={row}>
            <Pill tone={(CATEGORY[r.category] || [])[1]}>{(CATEGORY[r.category] || [r.category])[0]}</Pill>
            <select title="Label this reply so you can find it later" style={{ ...input, padding: "4px 8px" }} value={r.category} onChange={(e) => run(() => api.emailReplyCategory(r.id, e.target.value), "Label saved.")}>
              {Object.entries(CATEGORY).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <a href={`mailto:${r.email}?subject=${encodeURIComponent(r.subject.startsWith("Re:") ? r.subject : `Re: ${r.subject}`)}`} style={{ ...btn(false), textDecoration: "none" }}>{r.category === "question" ? "Draft a reply" : "Reply"}</a>
            {["interested", "question"].includes(r.category) && <ReplyWithTimes r={r} />}
            {r.category === "not_interested" ? <button type="button" style={btn(false)} title="Stop emailing this person and add them to your do-not-email list" onClick={() => run(() => api.emailAddSuppression(r.email), "Stopped, and added to your do-not-email list.")}>Stop and add to do-not-email</button> : null}
            {r.category === "unsubscribe" ? <span style={small}>Already added to your do-not-email list</span> : null}
          </div>
        </div>
      ))}
    </div>
  );
}

// ── Do-not-email list ───────────────────────────────────────────────────────
export function DoNotEmailView() {
  const [data, err, reload] = useLoad(api.emailSuppressions);
  const [msg, run] = useAction(reload);
  const [entry, setEntry] = useState("");
  const rows = data?.suppressions || [];
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <Note error>{err}</Note>
      <Note error={msg.error}>{msg.text}</Note>
      <div style={{ ...card, ...row }}>
        <input style={{ ...input, flex: "1 1 260px" }} value={entry} onChange={(e) => setEntry(e.target.value)} placeholder="name@company.com or a whole domain like company.com" />
        <button title="Never email this address or domain again" type="button" style={btn(true, !entry.trim())} disabled={!entry.trim()} onClick={() => run(async () => { await api.emailAddSuppression(entry.trim()); setEntry(""); }, "Added.")}>Add</button>
      </div>
      <div style={small}>Unsubscribes and hard bounces are added automatically. Nobody on this list is emailed by any email campaign.</div>
      <div style={{ ...card, padding: 0, overflowX: "auto" }}>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead><tr>{["Address", "Why", "Added"].map((h) => <th key={h} style={th}>{h}</th>)}<th style={th} /></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                <td style={cell}>{s.email}</td>
                <td style={cell}>{{ unsubscribe: "Unsubscribed", hard_bounce: "Bounced", manual: "Added by you" }[s.reason] || s.reason}</td>
                <td style={cell}>{when(s.created_at)}</td>
                <td style={cell}><button title="Allow emails to this address again" type="button" style={btn(false)} onClick={async () => { if (await askConfirm({ title: `Allow emails to ${s.email} again?`, confirm: "Allow again" })) run(() => api.emailRemoveSuppression(s.id), "Removed."); }}>Remove</button></td>
              </tr>
            ))}
            {!rows.length && <tr><td style={cell} colSpan={4}>Nobody yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
