import React, { useEffect, useState } from "react";
import { C } from "../tokens";
import { adminApi } from "./adminApi";
import { Note, Pill, btn, card, cell, heading, input, th, useAction, useLoad, when } from "./ui";

const n = (v) => Number(v || 0).toLocaleString("en-GB");
const STATE_TEXT = { running: "Running", paused: "Paused", stopped: "Stopped" };

// Logos for every company in the register, fetched ahead of time. Start, pause and stop; it carries on from where it left off and never repeats a website.
export function CompanyLogos({ canEdit }) {
  const [data, err, reload] = useLoad(adminApi.logoJob);
  const [msg, run] = useAction(reload);
  const [rate, setRate] = useState(3);
  useEffect(() => { if (data) setRate(data.rate || 3); }, [data && data.rate]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!data || data.state !== "running") return undefined;
    const t = setInterval(reload, 10000);
    return () => clearInterval(t);
  }, [data && data.state]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (changes, text) => run(() => adminApi.setLogoJob(changes), text);
  const st = data && data.state;
  return (
    <>
      <div style={heading}>Company logo download</div>
      <div style={{ ...card, display: "grid", gap: 12 }}>
        <div style={{ fontSize: 12.5, color: C.slate, maxWidth: 680 }}>
          Reads each registry company's logo from its own website, shrinks it and keeps it on this server, so searches show logos straight away. A company with no website, or no usable logo, shows its initials. It carries on from where it stopped and never repeats a website until its refresh date (60 days for a logo found, 30 for none).
        </div>
        <Note error>{err}</Note>
        <Note error={msg.error}>{msg.text}</Note>
        {data && (
          <>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <Pill tone={st === "running" ? "green" : undefined}>{STATE_TEXT[st] || st}</Pill>
              <span style={{ fontSize: 13 }}>{n(data.found)} logos found · {n(data.none)} with no logo · {n(data.waiting)} waiting · {data.percent}% of the websites listed so far</span>
            </div>
            <div style={{ height: 8, borderRadius: 99, background: C.border, overflow: "hidden", maxWidth: 520 }} aria-hidden="true">
              <div style={{ width: `${Math.min(100, data.percent || 0)}%`, height: "100%", background: C.cobalt }} />
            </div>
            <div style={{ fontSize: 12.5, color: C.slate }}>
              {data.seed_done ? "Every registry company has been listed." : "Still listing the registry's websites; this happens alongside the fetching."}
            </div>
          </>
        )}
        {canEdit && data && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            {st !== "running" && <button type="button" style={btn(true)} onClick={() => set({ state: "running", rate }, st === "paused" ? "Carrying on." : "Started.")}>{st === "paused" ? "Resume" : "Start"}</button>}
            {st === "running" && <button type="button" style={btn(false)} onClick={() => set({ state: "paused" }, "Paused. It carries on from here.")}>Pause</button>}
            {st !== "stopped" && <button type="button" style={btn(false)} onClick={() => set({ state: "stopped" }, "Stopped. Start picks up where it left off.")}>Stop</button>}
            <label style={{ fontSize: 12, fontWeight: 600, color: C.slate, display: "inline-flex", alignItems: "center", gap: 6 }}>
              Websites a second
              <input style={{ ...input, width: 70 }} type="number" min={1} max={20} value={rate} onChange={(e) => setRate(e.target.value)}
                onBlur={() => set({ rate: Number(rate) || 3 }, "Speed saved.")} />
            </label>
            <label style={{ fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6 }}>
              <input type="checkbox" checked={!!data.night_only} onChange={(e) => set({ night_only: e.target.checked }, e.target.checked ? "Only working between midnight and 7am." : "Working at any hour.")} />
              Night only (00:00 to 07:00 server time)
            </label>
          </div>
        )}
      </div>
      <LogoTakedowns canEdit={canEdit} />
    </>
  );
}

// Logos taken down by email (services/logo_takedown.py). Nothing is entered here; Unblock only undoes a mistake.
function LogoTakedowns({ canEdit }) {
  const [data, err, reload] = useLoad(adminApi.blockedLogos);
  const [msg, run] = useAction(reload);
  const rows = (data && data.blocked) || [];
  return (
    <>
      <div style={heading}>Logo takedowns</div>
      <div style={{ ...card, display: "grid", gap: 12 }}>
        <div style={{ fontSize: 12.5, color: C.slate, maxWidth: 680 }}>
          A company that emails the platform mailbox asking for its logo to be removed is handled automatically. When the email comes from an address at the company's own website, the logo stops showing at once (sub-sites included), the copy on this server is deleted, and the sender gets a confirmation. Anyone else is asked to write from the company's own address.
        </div>
        <Note error>{err}</Note>
        <Note error={msg.error}>{msg.text}</Note>
        {rows.length === 0 ? (
          <div style={{ fontSize: 12.5, color: C.slate }}>No logos have been taken down.</div>
        ) : (
          <table style={{ borderCollapse: "collapse", width: "100%" }}>
            <thead><tr><th style={th}>Website</th><th style={th}>Request</th><th style={th}>Taken down</th><th style={th}>Requested by</th>{canEdit && <th style={th} />}</tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.host}>
                  <td style={cell}>{r.host}</td>
                  <td style={cell}>{r.reason || "—"}</td>
                  <td style={cell}>{when(r.blocked_at)}</td>
                  <td style={cell}>{r.blocked_by || "—"}</td>
                  {canEdit && (
                    <td style={{ ...cell, textAlign: "right" }}>
                      <button type="button" style={btn(false)} onClick={() => run(() => adminApi.unblockLogo(r.host), `${r.host} unblocked. Its logo is fetched again.`)}>Unblock</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
