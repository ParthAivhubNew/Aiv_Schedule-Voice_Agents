import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { C } from "../tokens";
import { adminApi } from "./adminApi";
import { CallLog, LOG_PAGE_SIZE } from "./CallLog";
import { Note, Pill, Table, btn, card, cell, fmt, input, mono, useAction, when } from "./ui";

const TONE = { connected: "green", idle: "green", done: "green", running: "amber", connecting: "amber", waiting: "amber", reconnecting: "amber", restarting: "amber", paused: "slate", error: "red" };
const ACTIVE_STATUSES = new Set(["running", "connecting", "waiting", "reconnecting", "restarting"]);
const KIND = {
  status_changed: "Status changed", name_changed: "Name changed", address_changed: "Office moved", new_company: "New company",
  officer_appointed: "Director appointed", officer_resigned: "Director resigned", gazette_notice: "Gazette notice",
};

export function feedProgress(f) {
  const parts = Number(f?.parts || 0);
  const done = Math.min(Number(f?.parts_done || 0), parts || 0);
  const pct = parts > 0 ? Math.round((done / parts) * 100) : null;
  return { parts, done, pct };
}

function ProgressBar({ pct, color = C.cobalt }) {
  return (
    <div style={{ width: "100%", height: 6, borderRadius: 99, background: "#e2e8f0", overflow: "hidden" }}>
      <div style={{ width: `${Math.max(0, Math.min(100, pct || 0))}%`, height: "100%", borderRadius: 99, background: color, transition: "width 0.35s ease" }} />
    </div>
  );
}

// The free official registers that keep our companies current: keys, how each feed is doing, and the changes found, ten at a time.
export function RegistryFeeds({ canEdit }) {
  const [data, setData] = useState(null);
  const [offset, setOffset] = useState(0);
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [chKey, setChKey] = useState("");
  const [fcaKey, setFcaKey] = useState("");
  const [fcaEmail, setFcaEmail] = useState("");
  const [onspdUrl, setOnspdUrl] = useState("");
  const [accountsUrl, setAccountsUrl] = useState("");
  const [pcProgress, setPcProgress] = useState(null);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) {
      setBusy(true);
      setError("");
    }
    try {
      setData(await adminApi.registryFeeds({ limit: LOG_PAGE_SIZE, offset, source }));
    } catch (err) {
      if (!silent) setError(err.message);
    }
    if (!silent) setBusy(false);
  }, [offset, source]);
  useEffect(() => { load(); }, [load]);

  const activeFeeds = (data?.feeds || []).filter((f) => ACTIVE_STATUSES.has(f.status));
  const hasRunning = activeFeeds.length > 0;
  useEffect(() => {
    if (!hasRunning) return undefined;
    const id = setInterval(() => { load({ silent: true }); }, 4000);
    return () => clearInterval(id);
  }, [hasRunning, load]);

  const [msg, run] = useAction(load);

  const saveCh = async (e) => {
    e.preventDefault();
    if (await run(() => adminApi.saveRegistryKey({ which: "ch_stream", key: chKey.trim() }), "Stream key saved. The live feeds connect within a few minutes.")) setChKey("");
  };
  const saveFca = async (e) => {
    e.preventDefault();
    if (await run(() => adminApi.saveRegistryKey({ which: "fca", key: fcaKey.trim(), email: fcaEmail.trim() }), "FCA key saved.")) { setFcaKey(""); setFcaEmail(""); }
  };
  const uploadPostcodes = async (file) => {
    if (!file) return;
    setPcProgress(0);
    await run(() => adminApi.uploadPostcodeFile(file, "ALL", (pct) => setPcProgress(pct)), "Postcode file received. Loading every UK postcode now; watch the ONS Postcode Directory row above.");
    setPcProgress(null);
  };
  const start = (body, text) => run(() => adminApi.runRegistryJob(body), text);

  const pscFeed = (data?.feeds || []).find((f) => f.id === "psc") || {};
  const pscProg = feedProgress(pscFeed);
  const pscRunning = ACTIVE_STATUSES.has(pscFeed.status);

  return (
    <div>
      <div style={{ fontSize: 12.5, color: C.slate, marginBottom: 8 }}>
        Free official registers that keep our companies current. The Companies House live feeds follow the BN companies we hold and need a stream key; the Gazette needs none.
        Only companies we already hold are recorded, and directors are kept by name, role and date.
      </div>
      <Note error={error || msg.error}>{error || msg.text}</Note>

      {activeFeeds.length > 0 ? (
        <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
          {activeFeeds.map((f) => {
            const { parts, done, pct } = feedProgress(f);
            const readCount = f.seen ?? f.owners;
            const keptCount = f.kept ?? f.updated;
            return (
              <div key={f.id} style={{ ...card, borderLeft: `3px solid ${C.amber || "#d97706"}`, background: "#fffbeb", display: "grid", gap: 6 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <Pill tone={TONE[f.status] || "amber"}>{f.status}</Pill>
                    <strong style={{ fontSize: 13, color: C.textInk }}>{f.label}</strong>
                    {f.snapshot ? <span style={{ ...mono, color: C.slate }}>({f.snapshot})</span> : null}
                  </div>
                  <div style={{ fontSize: 12.5, fontWeight: 600, color: C.textInk }}>
                    {pct !== null ? `${pct}% · ${done} / ${parts} parts` : "In progress…"}
                  </div>
                </div>
                {pct !== null ? <ProgressBar pct={pct} color={C.amber || "#d97706"} /> : null}
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", fontSize: 12, color: C.slate }}>
                  <span>{f.note || "Working in the background…"}</span>
                  <span>
                    Read: <strong style={{ color: C.textInk }}>{fmt(readCount)}</strong>
                    {" · "}
                    Kept: <strong style={{ color: C.textInk }}>{fmt(keptCount)}</strong>
                    {f.companies ? <>{" · "}Companies: <strong style={{ color: C.textInk }}>{fmt(f.companies)}</strong></> : null}
                    {" · "}Auto-refreshing every 4s
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      ) : null}

      <Table head={["Feed", "State", "Last activity", "Read", "Kept", "Note"]} minWidth={760}>
        {(data?.feeds || []).map((f) => {
          const { parts, done, pct } = feedProgress(f);
          const readCount = f.seen ?? f.owners;
          const keptCount = f.kept ?? f.updated;
          return (
            <tr key={f.id}>
              <td style={cell}>{f.label}</td>
              <td style={cell}>
                <Pill tone={TONE[f.status] || "slate"}>
                  {pct !== null && ACTIVE_STATUSES.has(f.status) ? `${f.status} · ${pct}%` : (f.status || "not started")}
                </Pill>
              </td>
              <td style={cell}>{when(f.last_event_at || f.last_run_at)}</td>
              <td style={cell}>{fmt(readCount)}</td>
              <td style={cell}>{fmt(keptCount)}</td>
              <td style={{ ...cell, color: f.error ? C.red || "#b42318" : C.slate, minWidth: 200 }}>
                {f.error ? f.error : parts > 0 ? (
                  <div style={{ display: "grid", gap: 4 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <div style={{ flex: "1 1 80px" }}><ProgressBar pct={pct} color={ACTIVE_STATUSES.has(f.status) ? (C.amber || "#d97706") : (C.green || "#15803d")} /></div>
                      <span style={{ ...mono, color: C.textInk, whiteSpace: "nowrap" }}>{done}/{parts} ({pct}%)</span>
                    </div>
                    {f.note ? <div style={{ fontSize: 11.5, color: C.slate }}>{f.note}</div> : null}
                  </div>
                ) : (f.note || "")}
              </td>
            </tr>
          );
        })}
      </Table>
      <div style={{ fontSize: 12, color: C.slate, margin: "6px 0 0" }}>Postcodes loaded from the ONS directory: {fmt(data?.postcodes)}</div>
      {(() => {
        const acc = (data?.feeds || []).find((f) => f.id === "accounts") || {};
        return (
          <div style={{ fontSize: 12, color: C.slate, margin: "4px 0 0" }}>
            {acc.coverage_active ? `Employee figure held for ${acc.coverage_pct}% of active companies (${fmt(acc.coverage_held)} of ${fmt(acc.coverage_active)}), worked out ${when(acc.coverage_at)}.` : "Employee figure coverage not worked out yet."}
            {acc.note ? ` ${acc.note}.` : ""}
          </div>
        );
      })()}

      {canEdit ? (
        <div style={{ display: "grid", gap: 10, marginTop: 14 }}>
          <form onSubmit={saveCh} style={{ ...card, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 12.5, minWidth: 170 }}>Companies House stream key {data?.keys?.ch_stream ? <Pill tone="green">saved</Pill> : <Pill tone="slate">not saved</Pill>}</span>
            <input style={{ ...input, flex: "1 1 260px" }} type="password" autoComplete="off" aria-label="Companies House stream key" placeholder="Paste the stream key (developer.company-information.service.gov.uk)" value={chKey} onChange={(e) => setChKey(e.target.value)} />
            <button type="submit" style={btn(true, !chKey.trim())} disabled={!chKey.trim()}>Save</button>
          </form>
          <form onSubmit={saveFca} style={{ ...card, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 12.5, minWidth: 170 }}>FCA register key {data?.keys?.fca ? <Pill tone="green">saved</Pill> : <Pill tone="slate">not saved</Pill>}</span>
            <input style={{ ...input, flex: "1 1 200px" }} autoComplete="off" aria-label="FCA registered email" placeholder="Email registered with the FCA" value={fcaEmail} onChange={(e) => setFcaEmail(e.target.value)} />
            <input style={{ ...input, flex: "1 1 200px" }} type="password" autoComplete="off" aria-label="FCA key" placeholder="FCA key" value={fcaKey} onChange={(e) => setFcaKey(e.target.value)} />
            <button type="submit" style={btn(true, !fcaKey.trim() || !fcaEmail.trim())} disabled={!fcaKey.trim() || !fcaEmail.trim()}>Save</button>
          </form>
          <div style={{ ...card, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <button type="button" style={btn(false)} onClick={() => start({ job: "gazette", days: 14 }, "Gazette pull started: the last 14 days.")}>Pull the Gazette now</button>
            <button type="button" style={btn(false, !data?.keys?.fca)} disabled={!data?.keys?.fca} onClick={() => start({ job: "fca", limit: 200 }, "FCA check started for 200 finance companies.")}>Run the FCA check</button>
            <input style={{ ...input, flex: "1 1 260px" }} aria-label="ONS Postcode Directory download link" placeholder="Link to the ONS Postcode Directory zip" value={onspdUrl} onChange={(e) => setOnspdUrl(e.target.value)} />
            <button type="button" style={btn(false, !onspdUrl.trim())} disabled={!onspdUrl.trim()} onClick={() => start({ job: "onspd", url: onspdUrl.trim(), prefix: "ALL" }, "Postcode load started for every UK postcode.")}>Load all UK postcodes from the link</button>
            <input style={{ ...input, flex: "1 1 260px" }} aria-label="Companies House accounts download link" placeholder="Link to a Companies House accounts zip (employee numbers)" value={accountsUrl} onChange={(e) => setAccountsUrl(e.target.value)} />
            <button type="button" style={btn(false, !accountsUrl.trim())} disabled={!accountsUrl.trim()} onClick={() => start({ job: "accounts", url: accountsUrl.trim() }, "Accounts load started: employee numbers from filed accounts.")}>Load employee numbers from the link</button>
            <button type="button" style={btn(false)} onClick={() => start({ job: "accounts_all" }, "Reading every new Companies House accounts file (daily and monthly).")}>Load all new accounts files</button>
            <button type="button" style={btn(false)} onClick={() => start({ job: "accounts_coverage" }, "Working out employee figure coverage.")}>Work out coverage</button>
            <button type="button" style={btn(false, pscRunning)} disabled={pscRunning} onClick={() => start({ job: "psc" }, "Loading every company's owners from today's Companies House owners file (33 parts, about an hour).")}>
              {pscRunning
                ? (pscProg.pct !== null ? `Loading owners… ${pscProg.pct}% (${pscProg.done}/${pscProg.parts})` : "Loading owners…")
                : (pscFeed.status === "paused" && pscProg.parts > 0 && pscProg.done < pscProg.parts
                  ? `Resume owners load (${pscProg.done}/${pscProg.parts})`
                  : "Load all owners (PSC file)")}
            </button>
            <label style={{ ...btn(false, pcProgress !== null), display: "inline-block", cursor: pcProgress !== null ? "default" : "pointer" }}>
              {pcProgress !== null ? `Uploading ${Math.round(pcProgress * 100)}%` : "Upload the postcode zip"}
              <input type="file" accept=".zip,.csv" aria-label="Upload the ONS Postcode Directory file" disabled={pcProgress !== null} style={{ display: "none" }}
                onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; uploadPostcodes(f); }} />
            </label>
          </div>
        </div>
      ) : null}

      <CallLog title="Changes found" total={data?.total || 0} offset={offset} onPage={setOffset}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", margin: "0 0 8px" }}>
          <select style={input} aria-label="Which feed" value={source} onChange={(e) => { setOffset(0); setSource(e.target.value); }}>
            <option value="">All feeds</option>
            {Object.entries(data?.bySource || {}).map(([k, n]) => <option key={k} value={k}>{k} ({fmt(n)})</option>)}
          </select>
          <button type="button" style={btn(false, busy)} disabled={busy} onClick={() => load()}><RefreshCw size={13} /> Refresh</button>
        </div>
        <Table head={["When", "Company", "Change", "From", "To", "Source"]} minWidth={820}>
          {(data?.events || []).map((e, i) => (
            <tr key={i}>
              <td style={{ ...cell, whiteSpace: "nowrap" }}>{when(e.at)}</td>
              <td style={cell}>{e.link ? <a href={e.link} target="_blank" rel="noreferrer">{e.company || e.number}</a> : (e.company || e.number)} <span style={{ ...mono, color: C.slate }}>{e.number}</span></td>
              <td style={cell}>{KIND[e.kind] || e.kind}{e.field && e.kind.startsWith("officer") ? <span style={{ color: C.slate }}> · {e.field}</span> : null}</td>
              <td style={cell}>{e.old || "—"}</td>
              <td style={cell}>{e.new || "—"}</td>
              <td style={{ ...cell, ...mono }}>{e.source}</td>
            </tr>
          ))}
          {data && !data.events.length ? <tr><td style={cell} colSpan={6}>No changes found yet.</td></tr> : null}
        </Table>
      </CallLog>
    </div>
  );
}
