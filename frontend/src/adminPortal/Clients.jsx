import React, { useCallback, useMemo, useState } from "react";
import { Dotted } from "../app/Loader";
import { ArrowLeft, Ban, Check, Search } from "lucide-react";
import { C } from "../tokens";
import { adminApi } from "./adminApi";
import { AwardsTable, GiveCredits } from "./GiveCredits";
import { AivhubToggle, Note, PageTitle, Pill, Table, btn, card, cell, fmt, heading, input, mono, useAction, useLoad, when } from "./ui";
import { askYes } from "../utils/ask";


const WALLETS = ["voice", "leadgen", "scheduler"];
const statusTone = (s) => (s === "suspended" ? "red" : s === "active" ? "green" : "slate");

export function Clients({ canEdit, openId, open }) {
  const [includeAivhub, setIncludeAivhub] = React.useState(() => {
    try {
      const saved = localStorage.getItem("admin_include_aivhub");
      return saved !== null ? saved === "true" : true;
    } catch (_) {
      return true;
    }
  });
  const [includeArchived, setIncludeArchived] = React.useState(() => {
    try {
      const saved = localStorage.getItem("admin_include_archived");
      return saved !== null ? saved === "true" : false;
    } catch (_) {
      return false;
    }
  });

  const onToggle = (val) => {
    setIncludeAivhub(val);
    try {
      localStorage.setItem("admin_include_aivhub", String(val));
    } catch (_) {}
  };

  const onArchivedToggle = (val) => {
    setIncludeArchived(val);
    try {
      localStorage.setItem("admin_include_archived", String(val));
    } catch (_) {}
  };

  const loadClients = useCallback(() => adminApi.clients(includeAivhub, includeArchived), [includeAivhub, includeArchived]);
  const [list, err, reload] = useLoad(loadClients, [loadClients]);
  const [find, setFind] = useState("");
  const [gone, setGone] = useState("");
  const shown = useMemo(() => {
    const t = find.trim().toLowerCase();
    return (list || []).filter((o) => !t || `${o.name} ${o.id}`.toLowerCase().includes(t));
  }, [list, find]);

  if (openId) return <ClientDetail id={openId} canEdit={canEdit} back={() => { setGone(""); open(""); reload(); }} onDeleted={(name) => { open(""); reload(); setGone(`${name} deleted.`); }} />;
  return (
    <>
      <PageTitle
        title="Clients"
        sub={list ? `${list.length} organisation${list.length === 1 ? "" : "s"} (${includeAivhub ? "including Aivhub" : "clients only"}${includeArchived ? ", including archived" : ""})` : <Dotted text="Loading" />}
        right={
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <AivhubToggle value={includeAivhub} onChange={onToggle} />
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13, color: C.slate, cursor: "pointer" }}>
              <input type="checkbox" checked={includeArchived} onChange={(e) => onArchivedToggle(e.target.checked)} />
              Include archived
            </label>
            <label style={{ position: "relative" }}>
              <Search size={14} style={{ position: "absolute", left: 10, top: 10, color: C.slate }} />
              <input aria-label="Find a client" placeholder="Find a client" value={find} onChange={(e) => setFind(e.target.value)} style={{ ...input, paddingLeft: 30, width: 220 }} />
            </label>
          </div>
        }
      />
      <Note error>{err}</Note>
      <Note>{gone}</Note>
      <Table head={["Organisation", "Partner", "Status", "Users", "Numbers", ...WALLETS, "Stop at zero", "Verification", "Subscription", "Joined"]} minWidth={1100}>
        {shown.map((o) => {
          const hasCredit = WALLETS.some((w) => (o.wallets?.[w] || 0) > 0);
          const allEmpty = !hasCredit;
          const tone = hasCredit ? C.green : C.red;
          return (
          <tr key={o.id} onClick={() => open(o.id)} style={{ cursor: "pointer" }}>
            <td style={{ ...cell, ...(tone ? { borderLeft: `4px solid ${tone}` } : {}) }}>
              <b style={{ color: tone }}>{o.name}</b>
              <div style={{ ...mono, color: C.slateLight }}>{o.id}</div>
              {o.emptyWallets?.length > 0 && <div style={{ fontSize: 11, fontWeight: 700, color: allEmpty ? C.red : C.amber }}>Out of credits: {o.emptyWallets.join(", ")}</div>}
              {o.lowWallets?.length > 0 && <div style={{ fontSize: 11, fontWeight: 700, color: C.amber }}>Low credits: {o.lowWallets.join(", ")}</div>}
            </td>
            <td style={cell}>{o.partners?.length ? o.partners.map((p) => <div key={p.id}>{p.name}<div style={{ fontSize: 11, color: C.slate }}>{p.createdAccount ? "Created through them" : "Existing account"}{p.status === "revoked" ? " · disconnected" : ""}</div></div>) : "—"}</td>
            <td style={cell}><Pill tone={statusTone(o.status)}>{o.status}</Pill></td>
            <td style={cell}>{o.users}</td>
            <td style={cell}>{o.numbers}</td>
            {WALLETS.map((w) => <td key={w} style={{ ...cell, ...mono, color: (o.wallets?.[w] || 0) > 0 ? C.green : allEmpty ? C.red : C.slate, fontWeight: (o.wallets?.[w] || 0) > 0 ? 600 : undefined }}>{fmt(o.wallets?.[w])}</td>)}
            <td style={cell}>{o.enforce ? "Yes" : "No"}</td>
            <td style={cell}>{o.verification || "—"}</td>
            <td style={cell}>{o.subscription}</td>
            <td style={cell}>{when(o.createdAt)}</td>
          </tr>
          );
        })}
      </Table>
    </>
  );
}

const KIND_WORD = { started: "Plan started", renewed: "Renewed", cancel_requested: "Cancelled", cancel_undone: "Kept after cancelling", ended: "Plan ended", repaired: "Credits added by the daily check" };
const APP_WORD = { leadgen: "Leads", voice: "Voice", scheduler: "Social" };

// What happened to this company's plans, and why people cancelled.
function PlanHistory({ id }) {
  const load = useCallback(() => adminApi.billingEvents(id), [id]);
  const [rows, err] = useLoad(load, [load]);
  return (
    <>
      <div style={heading}>Plan history</div>
      <Note error>{err}</Note>
      {rows && !rows.length ? <div style={{ fontSize: 13, color: C.slate }}>Nothing yet.</div> : null}
      {rows && rows.length > 0 && (
        <Table head={["When", "App", "Plan", "What happened", "Why"]} minWidth={560}>
          {rows.map((r) => (
            <tr key={r.id}>
              <td style={cell}>{when(r.at)}</td>
              <td style={cell}>{APP_WORD[r.wallet] || r.wallet}</td>
              <td style={cell}>{r.plan || "—"}</td>
              <td style={cell}>{KIND_WORD[r.kind] || r.kind}</td>
              <td style={cell}>{[r.reasonLabel, r.note].filter(Boolean).join(": ") || "—"}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}

function ClientDetail({ id, canEdit, back, onDeleted }) {
  const load = useCallback(() => adminApi.client(id), [id]);
  const [c, err, reload] = useLoad(load, [load]);
  const [msg, run] = useAction(reload);
  const [numMsg, setNumMsg] = useState({ text: "", error: false });
  const [numBusy, setNumBusy] = useState(false);
  const [deleteModal, setDeleteModal] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteErr, setDeleteErr] = useState("");
  const loadAwardList = useCallback(() => adminApi.awards({ orgId: id }), [id]);
  const [awards, awardsErr, loadAwards] = useLoad(loadAwardList, [loadAwardList]);
  const loadTelnyx = useCallback(() => adminApi.telnyxAccountNumbers(), []);
  const [telnyxNums, , reloadTelnyx] = useLoad(loadTelnyx, [loadTelnyx]);
  const [temp, setTemp] = useState(null);
  const [existing, setExisting] = useState("");

  const attachNum = async (numToAttach) => {
    const val = (numToAttach || existing).trim();
    if (!val) return;
    setNumBusy(true);
    setNumMsg({ text: "", error: false });
    try {
      await adminApi.attachNumber(c.id, val);
      setExisting("");
      setNumMsg({ text: `Number ${val} attached! It is active and ready for calls.`, error: false });
      await reload();
      await reloadTelnyx();
    } catch (e) {
      setNumMsg({ text: e.message || "Failed to attach number.", error: true });
    } finally {
      setNumBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!c || deleteConfirm.trim() !== c.name.trim()) return;
    setDeleting(true);
    setDeleteErr("");
    try {
      await adminApi.deleteClient(c.id, deleteConfirm.trim());
      setDeleteModal(false);
      onDeleted(c.name);
    } catch (err) {
      setDeleteErr(err.message || "Failed to delete client organisation.");
    } finally {
      setDeleting(false);
    }
  };

  if (!c) return <><button type="button" style={btn(false)} onClick={back}><ArrowLeft size={13} /> Clients</button><Note error>{err}</Note></>;
  const suspended = c.status === "suspended";
  return (
    <>
      <button type="button" style={{ ...btn(false), marginBottom: 12 }} onClick={back}><ArrowLeft size={13} /> Clients</button>
      <PageTitle title={c.name} sub={<span style={mono}>{c.id} · joined {when(c.createdAt)}</span>}
        right={canEdit && (
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button type="button" style={{ ...btn(!suspended), background: suspended ? C.teal : C.red, color: "#fff", border: "none" }}
              onClick={async () => {
                const next = suspended ? "active" : "suspended";
                if (!suspended && !(await askYes(`Suspend ${c.name}? Everyone in it is signed out and cannot sign in until you reactivate it.`))) return;
                run(() => adminApi.setClientStatus(c.id, next), next === "suspended" ? "Suspended. Everyone in it was signed out." : "Active again.");
              }}>
              {suspended ? <Check size={13} /> : <Ban size={13} />} {suspended ? "Reactivate" : "Suspend"}
            </button>
            <button type="button" style={{ ...btn(false), borderColor: C.red, color: C.red }}
              onClick={() => { setDeleteModal(true); setDeleteConfirm(""); setDeleteErr(""); }}>
              Delete permanently
            </button>
          </div>
        )} />
      {deleteModal && (
        <div style={{ ...card, borderColor: C.red, background: C.redSoft, margin: "12px 0", padding: "16px 20px" }}>
          <div style={{ fontWeight: 700, color: C.red, marginBottom: 6 }}>Permanently delete {c.name}?</div>
          <div style={{ fontSize: 13, color: C.textInk, marginBottom: 12 }}>
            This action is irreversible. It permanently deletes all records, users, numbers, and data for this organisation.
            To confirm, type the exact organisation name: <b>{c.name}</b>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input aria-label="Confirm organisation name" placeholder={c.name} value={deleteConfirm}
              onChange={(e) => setDeleteConfirm(e.target.value)} style={{ ...input, width: 280 }} />
            <button type="button" disabled={deleteConfirm.trim() !== c.name.trim() || deleting}
              style={{ ...btn(true), background: C.red, opacity: deleteConfirm.trim() !== c.name.trim() || deleting ? 0.5 : 1 }}
              onClick={handleDelete}>
              {deleting ? "Deleting…" : "Permanently Delete"}
            </button>
            <button type="button" style={btn(false)} onClick={() => setDeleteModal(false)}>Cancel</button>
          </div>
          {deleteErr && <div style={{ color: C.red, fontSize: 13, marginTop: 8 }}>{deleteErr}</div>}
        </div>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Pill tone={statusTone(c.status)}>{c.status}</Pill>
        {c.subscription && <Pill tone="blue">Subscription: {c.subscription.status}{c.subscription.renewsAt ? ` · renews ${when(c.subscription.renewsAt)}` : ""}</Pill>}
        {c.telnyx && <Pill tone={c.telnyx.status === "ready" ? "green" : "amber"}>Telnyx {c.telnyx.mode}: {c.telnyx.status}</Pill>}
        {(c.partners || []).map((p) => <Pill key={p.id} tone="blue">Partner: {p.name} · {p.createdAccount ? "created through them" : "existing account"}{p.status === "revoked" ? " · disconnected" : ""}</Pill>)}
      </div>
      {c.telnyx?.error && <Note error>Telnyx: {c.telnyx.error}</Note>}
      <Note error={msg.error}>{msg.text}</Note>

      <div style={heading}>Credits</div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
        {c.wallets.map((w) => (
          <div key={w.key} style={card}>
            <div style={{ fontSize: 12, color: C.slate, fontWeight: 600 }}>{w.label}</div>
            <div style={{ fontWeight: 700, fontSize: 20, color: w.empty ? C.red : C.textInk }}>{fmt(w.balance)}</div>
            {w.nextExpiry && <div style={{ fontSize: 11.5, color: C.slate }}>{fmt(w.nextExpiry.amount)} expire {when(w.nextExpiry.at)}</div>}
          </div>
        ))}
      </div>
      <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, margin: "10px 0" }}>
        <input type="checkbox" checked={c.enforce} disabled={!canEdit} onChange={() => run(() => adminApi.setEnforce(c.id, !c.enforce), "Saved.")} />
        Stop each app when its credits reach zero
      </label>
      {canEdit && <GiveCredits client={c} onDone={() => { reload(); loadAwards(); }} />}

      <div style={heading}>Credits given by staff</div>
      <AwardsTable rows={awards || []} />
      <Note error>{awardsErr}</Note>
      <PlanHistory id={id} />

      <div style={heading}>Phone numbers</div>
      <Table head={["Number", "Status", "Provider", "Capabilities", "WhatsApp"]}>
        {c.numbers.length === 0 && <tr><td colSpan={5} style={{ ...cell, color: C.slate }}>None yet.</td></tr>}
        {c.numbers.map((n) => {
          const wa = n.capabilities.includes("whatsapp");
          const asked = n.capabilities.includes("whatsapp_requested");
          return (
            <tr key={n.id}>
              <td style={{ ...cell, ...mono }}><b>{n.e164}</b></td>
              <td style={cell}><Pill tone={n.status === "active" ? "green" : "amber"}>{n.status}</Pill></td>
              <td style={cell}>{n.provider}</td>
              <td style={cell}>{n.capabilities.join(", ") || "—"}</td>
              <td style={cell}>
                {asked && <Pill tone="amber">Requested</Pill>}{" "}
                {canEdit && (
                  <button type="button" style={btn(false)} onClick={() => run(() => adminApi.setWhatsapp(c.id, n.id, !wa), wa ? "WhatsApp switched off." : "WhatsApp is live. The client was told.")}>
                    {wa ? "Switch off" : "Switch on"}
                  </button>
                )}
                {!canEdit && (wa ? "On" : "Off")}
              </td>
            </tr>
          );
        })}
      </Table>

      <div style={{ marginTop: 10 }}>
        <Note error={numMsg.error}>{numMsg.text}</Note>
      </div>

      {canEdit && (
        <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 8 }}>
          {telnyxNums?.numbers?.length > 0 && (
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", fontSize: 12.5, color: C.slate }}>
              <span>Telnyx account numbers:</span>
              {telnyxNums.numbers.map((tn) => {
                const alreadyAttached = c.numbers.some((n) => n.e164 === tn.e164);
                return (
                  <button
                    key={tn.id}
                    type="button"
                    disabled={alreadyAttached || numBusy}
                    onClick={() => attachNum(tn.e164)}
                    style={{
                      ...btn(false, alreadyAttached || numBusy),
                      padding: "4px 10px",
                      fontSize: 12,
                      background: alreadyAttached ? C.paperSoft : "#fff",
                      borderColor: alreadyAttached ? C.border : C.cobalt,
                      color: alreadyAttached ? C.slate : C.cobalt,
                    }}
                  >
                    {tn.e164} {alreadyAttached ? "(Attached)" : "+ Attach"}
                  </button>
                );
              })}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              attachNum();
            }}
            style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}
          >
            <input
              aria-label="Number already on our Telnyx account"
              placeholder="+14302446060 or +447700900123"
              value={existing}
              onChange={(e) => setExisting(e.target.value)}
              style={{ ...input, width: 220 }}
            />
            <button
              type="submit"
              style={btn(false, !existing.trim() || numBusy)}
              disabled={!existing.trim() || numBusy}
            >
              {numBusy ? "Adding..." : "Add a number we already own"}
            </button>
          </form>
        </div>
      )}

      <div style={heading}>Business verification</div>
      <Table head={["Submitted", "Status", "Type", "Documents", "Reason"]}>
        {c.verifications.length === 0 && <tr><td colSpan={5} style={{ ...cell, color: C.slate }}>Not submitted.</td></tr>}
        {c.verifications.map((v) => (
          <tr key={v.id}>
            <td style={cell}>{when(v.at)}</td>
            <td style={cell}><Pill tone={v.status === "approved" ? "green" : /reject|unapproved|fail/.test(v.status) ? "red" : "amber"}>{v.status}</Pill></td>
            <td style={cell}>{v.entityType}</td>
            <td style={cell}>{v.documents.join(", ")}</td>
            <td style={cell}>{v.reason || "—"}</td>
          </tr>
        ))}
      </Table>

      <div style={heading}>Users</div>
      {temp && (
        <div style={{ ...card, marginBottom: 10 }}>
          Temporary password for <b>@{temp.username}</b>: <span style={{ ...mono, fontSize: 14 }}>{temp.temporaryPassword}</span>
          <div style={{ fontSize: 12, color: C.slate }}>Shown once. Give it to them privately; they choose their own at the next sign-in.</div>
        </div>
      )}
      <Table head={["Name", "Email", "Role", "Active", "Last sign-in", ""]}>
        {c.users.map((u) => (
          <tr key={u.id}>
            <td style={cell}>{u.name}<div style={{ ...mono, color: C.slateLight }}>@{u.username}</div></td>
            <td style={cell}>{u.email || "—"}</td>
            <td style={cell}>{u.role}</td>
            <td style={cell}>{u.active ? "Yes" : "No"}</td>
            <td style={cell}>{when(u.lastLoginAt)}</td>
            <td style={cell}>
              {canEdit && (
                <button type="button" style={btn(false)} onClick={async () => {
                  if (!(await askYes(`Reset @${u.username}'s password? They are signed out everywhere.`))) return;
                  run(async () => setTemp(await adminApi.resetUserPassword(c.id, u.id)), "Password reset.");
                }}>Reset password</button>
              )}
            </td>
          </tr>
        ))}
      </Table>

      <div style={heading}>Number orders</div>
      <Table head={["Number", "Status", "Monthly cost", "When", "Error"]}>
        {c.orders.length === 0 && <tr><td colSpan={5} style={{ ...cell, color: C.slate }}>None.</td></tr>}
        {c.orders.map((o, i) => (
          <tr key={i}>
            <td style={{ ...cell, ...mono }}>{o.phoneNumber}</td>
            <td style={cell}>{o.status}</td>
            <td style={cell}>{o.monthlyCost || "—"}</td>
            <td style={cell}>{when(o.at)}</td>
            <td style={{ ...cell, color: C.red }}>{o.error || ""}</td>
          </tr>
        ))}
      </Table>

      <div style={heading}>Credit history</div>
      <Table head={["When", "App", "What", "Amount"]}>
        {c.history.length === 0 && <tr><td colSpan={4} style={{ ...cell, color: C.slate }}>Nothing yet.</td></tr>}
        {c.history.map((h) => (
          <tr key={h.id}>
            <td style={cell}>{when(h.at)}</td>
            <td style={cell}>{h.wallet}</td>
            <td style={cell}>{h.note || h.kind}{h.by ? ` · ${h.by}` : ""}</td>
            <td style={{ ...cell, ...mono, color: h.amount < 0 ? C.red : C.teal }}>{h.amount > 0 ? "+" : ""}{fmt(h.amount)}</td>
          </tr>
        ))}
      </Table>
    </>
  );
}
