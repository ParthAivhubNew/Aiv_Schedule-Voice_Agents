import React, { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, HelpCircle, Plus, Search, Users, ShieldCheck } from "lucide-react";
import { CardsSkeleton } from "../../../app/Loader";
import { C } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { AdminCrown } from "../../../components/AdminCrown";
import { addPeopleChanges, confirmTwice, deleteRoleChanges, movePersonChanges, newRoleChanges, roleLevelChanges, roleMetaChanges, switchRoleChanges } from "./confirmChange";
import {
  LEVELS, LEVEL_NAMES, grantedCount, grantedLine, groupSections, groupState, isActiveItem, levelOf, peopleIn, peopleLine, peopleNotIn,
  plural, roleIdsAfterAdd, roleIdsAfterMove, roleListLine, sameLevels, searchGroups, setGroupLevel, setLevel, userRoles,
} from "./adminLogic";
import { ADMIN_CSS, DrawerShell, InactiveChip, ItemActions, Live, PageHead, Section, card, field, muted, text } from "./adminUi";

export const ROLES_TITLE = "Role management";
export const ROLES_SUB = "Who each role is, what it can do, and who is in it.";
export const ADMIN_ROLE_LINE = "Admin roles have full access to everything, so their permissions cannot be changed.";
export const SYSTEM_ROLE_LINE = "This is a starter role. You can change its name, access and description.";
export const ADMIN_NAME_LINE = "The Admin role keeps its name: every account needs one.";
export const ADMIN_NO_DELETE_LINE = "The Admin role cannot be deleted: every account keeps one.";
export const NO_ROLES = "There are no roles yet. Add the first one.";

export function LevelControl({ label, value, onChange, disabled }) {
  return (
    <div className="adm-seg" role="radiogroup" aria-label={label}>
      {LEVELS.map((lv) => (
        <button key={lv} type="button" role="radio" aria-checked={value === lv} disabled={disabled} onClick={() => onChange(lv)}>{LEVEL_NAMES[lv]}</button>
      ))}
    </div>
  );
}

function Help({ text: tip }) {
  return <span title={tip} role="img" aria-label={tip} style={{ display: "inline-flex", color: C.slateLight }}><HelpCircle size={14} aria-hidden="true" /></span>;
}

const rowBox = { display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", padding: "6px 12px", minHeight: 52, border: `1px solid ${C.borderLight}`, borderRadius: 10, background: C.paper };

export function PermissionsPanel({ role, sections, levels, onChange, initialQuery = "", initialOpen = [] }) {
  const [query, setQuery] = useState(initialQuery);
  const [open, setOpen] = useState(initialOpen);
  const locked = !!role.is_admin;
  const effective = locked ? Object.fromEntries(sections.map((s) => [s.key, "full"])) : levels;
  const groups = searchGroups(groupSections(sections), query);
  const allOpen = groups.length > 0 && groups.every((g) => g.items.length < 2 || open.includes(g.name) || query);
  const toggleOpen = (name) => setOpen((l) => (l.includes(name) ? l.filter((x) => x !== name) : [...l, name]));
  return (
    <div style={{ display: "grid", gap: 10 }}>
      {locked ? <div style={muted}>{ADMIN_ROLE_LINE}</div> : null}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <div style={{ position: "relative", flex: "1 1 220px", minWidth: 0 }}>
          <label htmlFor="adm-perm-search" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Find a permission by name</label>
          <Search size={15} aria-hidden="true" style={{ position: "absolute", left: 10, top: 14, color: C.slateLight }} />
          <input id="adm-perm-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a permission by name…" style={{ ...field, width: "100%", paddingLeft: 32 }} />
        </div>
        <button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: 44 }} onClick={() => setOpen(allOpen ? [] : groups.map((g) => g.name))}>{allOpen ? "Collapse all" : "Expand all"}</button>
      </div>
      {groups.length === 0 ? <div style={muted}>No permission matches that name.</div> : null}
      {groups.map((g) => {
        const gs = groupState(effective, g.items);
        if (g.items.length === 1) {
          const s = g.items[0];
          return (
            <div key={g.name} style={rowBox}>
              <span style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.textInk }}>{s.label}</span>
              <Help text={s.description || s.label} />
              <span style={{ flex: 1 }} />
              <LevelControl label={`${s.label} access`} value={levelOf(effective, s.key)} disabled={locked} onChange={(lv) => onChange(setLevel(levels, s.key, lv))} />
            </div>
          );
        }
        const expanded = !!query || open.includes(g.name);
        return (
          <div key={g.name} style={{ display: "grid", gap: 6 }}>
            <div style={rowBox}>
              <button type="button" className="adm-icon" style={{ width: 44, height: 44 }} aria-expanded={expanded} aria-label={`${expanded ? "Collapse" : "Expand"} ${g.name}`} onClick={() => toggleOpen(g.name)}>
                {expanded ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
              </button>
              <span style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.textInk }}>{g.name}</span>
              <span style={muted}>{gs.on} of {gs.total} on</span>
              <span style={{ ...text, fontSize: 12, fontWeight: 600, color: gs.state === "partial" ? C.amber : gs.state === "on" ? C.green : C.slate }}>{gs.label}</span>
              <span style={{ flex: 1 }} />
              <LevelControl label={`${g.name}, set all`} value={gs.state === "off" ? "none" : g.items.every((s) => levelOf(effective, s.key) === "full") ? "full" : g.items.every((s) => levelOf(effective, s.key) === "view") ? "view" : ""} disabled={locked} onChange={(lv) => onChange(setGroupLevel(levels, g.items, lv))} />
            </div>
            {expanded ? g.items.map((s) => (
              <div key={s.key} style={{ ...rowBox, marginLeft: 20, background: C.surface }}>
                <span style={{ ...text, fontSize: 13, color: C.textInk }}>{s.label}</span>
                <Help text={s.description || s.label} />
                <span style={{ flex: 1 }} />
                <LevelControl label={`${s.label} access`} value={levelOf(effective, s.key)} disabled={locked} onChange={(lv) => onChange(setLevel(levels, s.key, lv))} />
              </div>
            )) : null}
          </div>
        );
      })}
    </div>
  );
}

export function PeoplePanel({ role, roles, users, busy, onAdd, onMove, initialAdding = false }) {
  const members = peopleIn(users, role.id);
  const others = peopleNotIn(users, role.id);
  const [adding, setAdding] = useState(initialAdding);
  const [picked, setPicked] = useState([]);
  const targets = roles.filter((r) => r.id !== role.id);
  const togglePick = (id) => setPicked((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
        <span style={{ ...text, fontSize: 13.5, color: C.textInk }}>{peopleLine(members.length, role.name)}</span>
        <button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: 44 }} aria-expanded={adding} onClick={() => setAdding(!adding)} disabled={others.length === 0}><Plus size={14} aria-hidden="true" /> Add people</button>
      </div>
      {adding ? (
        <fieldset style={{ ...card, padding: 12, margin: 0, display: "grid", gap: 4 }}>
          <legend style={{ ...text, fontSize: 13, fontWeight: 600, color: C.textInk, padding: "0 4px" }}>Pick people to add to {role.name}</legend>
          {others.map((u) => (
            <label key={u.id} htmlFor={`adm-add-${u.id}`} style={{ ...text, display: "flex", gap: 10, alignItems: "center", minHeight: 44, fontSize: 14, cursor: "pointer" }}>
              <input id={`adm-add-${u.id}`} type="checkbox" checked={picked.includes(u.id)} onChange={() => togglePick(u.id)} style={{ width: 20, height: 20 }} />
              <span>{u.name} <span style={muted}>{u.email || `@${u.username}`}</span></span>
            </label>
          ))}
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: 44 }} onClick={() => { setAdding(false); setPicked([]); }}>Cancel</button>
            <button type="button" className="ui-btn ui-btn--primary" style={{ minHeight: 44 }} disabled={!picked.length || busy} onClick={async () => { const done = await onAdd(others.filter((u) => picked.includes(u.id))); if (done === false) return; setPicked([]); setAdding(false); }}>Add {picked.length ? plural(picked.length, "person", "people") : ""}</button>
          </div>
        </fieldset>
      ) : null}
      {members.length === 0 ? <div style={muted}>Nobody has this role yet.</div> : null}
      {members.map((u) => (
        <div key={u.id} style={{ ...rowBox, background: C.surface }}>
          <div style={{ minWidth: 0, flex: "1 1 180px" }}>
            <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.textInk, overflowWrap: "anywhere" }}>{u.name}<AdminCrown operator={{ is_admin: u.is_admin || userRoles(u).some((r) => r.is_admin) }} /></div>
            <div style={{ ...muted, fontSize: 12, overflowWrap: "anywhere" }}>{u.email || `@${u.username}`}</div>
          </div>
          <label htmlFor={`adm-move-${u.id}`} style={{ ...muted, fontSize: 12.5 }}>Move to</label>
          <select id={`adm-move-${u.id}`} value="" disabled={busy || targets.length === 0} style={{ ...field, minWidth: 140 }} onChange={(e) => e.target.value && onMove(u, e.target.value)}>
            <option value="">role…</option>
            {targets.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
      ))}
    </div>
  );
}

// Add a role, or change one's name, description and admin switch. The same side drawer a new user opens in, so the two screens feel alike.
// A new role can start from the permissions of one that exists; they are set properly on the role's own page afterwards.
export function RoleDrawer({ role, roles = [], onSave, onCancel, busy }) {
  const adding = !role;
  const [name, setName] = useState(role ? role.name : "");
  const [description, setDescription] = useState(role ? role.description || "" : "");
  const [isAdmin, setIsAdmin] = useState(role ? !!role.is_admin : false);
  const [from, setFrom] = useState("");
  const locked = !!role && !!role.is_system && !!role.is_admin; // only the Admin role keeps its name
  const copyable = roles.filter((r) => !r.is_admin);
  return (
    <DrawerShell title={adding ? "Add role" : `Edit ${role.name}`} labelId="adm-role-drawer-title" onClose={onCancel}
      subtitle={adding ? "A role says what a person can open and change. You set its permissions on the next screen." : "Its name, what it is for, and whether it is an admin role."}
      footer={(
        <>
          <button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: 44 }} onClick={onCancel}>Cancel</button>
          <button type="submit" form="adm-role-form" className="ui-btn ui-btn--primary" style={{ minHeight: 44, minWidth: 120 }} disabled={busy || !name.trim()}>{adding ? "Create role" : "Save"}</button>
        </>
      )}>
      <form id="adm-role-form" style={{ display: "grid", gap: 24 }}
        onSubmit={(e) => { e.preventDefault(); onSave({ name, description, is_admin: isAdmin, ...(adding && from && !isAdmin ? { from, fromName: (roles.find((r) => r.id === from) || {}).name } : {}) }); }}>
        <Section title="Details">
          <div className="adm-field">
            <label htmlFor="adm-role-name">Role name<span aria-hidden="true" style={{ color: C.red }}> *</span></label>
            <input id="adm-role-name" required autoFocus={adding} style={field} value={name} disabled={locked} placeholder="For example Sales team" onChange={(e) => setName(e.target.value)} />
            {locked ? <span style={{ ...muted, fontSize: 12.5 }}>{ADMIN_NAME_LINE}</span> : null}
          </div>
          <div className="adm-field">
            <label htmlFor="adm-role-desc">What this role is for</label>
            <input id="adm-role-desc" style={field} value={description} placeholder="Shown to you when you give someone this role" onChange={(e) => setDescription(e.target.value)} />
          </div>
        </Section>
        {adding || (role && !role.is_system) ? (
          <Section title="Access level">
            <label htmlFor="adm-role-admin" className="adm-opt" data-on={isAdmin ? "true" : "false"} style={{ ...text, display: "flex", gap: 12, alignItems: "flex-start", padding: "10px 12px", fontSize: 14, cursor: "pointer" }}>
              <input id="adm-role-admin" type="checkbox" checked={isAdmin} onChange={(e) => setIsAdmin(e.target.checked)} style={{ width: 20, height: 20, marginTop: 1, flexShrink: 0 }} />
              <span style={{ display: "grid", gap: 2 }}>
                <span style={{ fontWeight: 600, color: C.textInk }}>Admin role</span>
                <span style={{ ...muted, fontSize: 12.5 }}>Full access to everything, including users, roles and keys.</span>
              </span>
            </label>
          </Section>
        ) : null}
        {adding && !isAdmin && copyable.length ? (
          <Section title="Permissions" hint="Start with none, or copy what another role can do and change it afterwards.">
            <div className="adm-field">
              <label htmlFor="adm-role-from">Start from</label>
              <select id="adm-role-from" style={field} value={from} onChange={(e) => setFrom(e.target.value)}>
                <option value="">No permissions yet</option>
                {copyable.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
            </div>
          </Section>
        ) : null}
      </form>
    </DrawerShell>
  );
}

// The right-hand side for one role: its name and count, the Save Changes button, and the two sub-tabs.
export function RolePanel({ role, roles, sections, users, busy, onSaveLevels, onSaveMeta, onAddPeople, onMove, editing = false, onEditing = () => {}, initialTab = "people" }) {
  const [tab, setTab] = useState(initialTab);
  const [draft, setDraft] = useState(role.levels || {});
  const dirty = !role.is_admin && !sameLevels(draft, role.levels || {}, sections);
  const granted = role.is_admin ? sections.length : grantedCount(draft, sections);
  return (
    <section style={{ ...card, padding: 14, display: "grid", gap: 12 }} aria-label={`Role ${role.name}`}>
      <div style={{ display: "flex", gap: 10, alignItems: "flex-start", flexWrap: "wrap", justifyContent: "space-between" }}>
        <div style={{ minWidth: 0 }}>
          <h3 style={{ ...text, margin: 0, fontSize: 16, color: C.textInk, overflowWrap: "anywhere" }}>{role.name}{isActiveItem(role) ? null : <> <InactiveChip /></>}</h3>
          <div style={muted}>{grantedLine(granted)}{role.description ? ` · ${role.description}` : ""}</div>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--primary" style={{ minHeight: 44 }} disabled={!dirty || busy} onClick={() => onSaveLevels(role, draft)}>Save Changes</button>
        </div>
      </div>
      {role.is_system ? <div style={muted}>{SYSTEM_ROLE_LINE}</div> : null}
      {editing ? <RoleDrawer role={role} roles={roles} busy={busy} onCancel={() => onEditing(false)} onSave={async (m) => { const done = await onSaveMeta(role, m); if (done !== false) onEditing(false); }} /> : null}
      <div className="adm-tabs" role="tablist" aria-label="Role sections">
        <button type="button" role="tab" id="adm-rt-people" aria-selected={tab === "people"} aria-controls="adm-rp-people" className="adm-tab" onClick={() => setTab("people")}><Users size={14} aria-hidden="true" /> People</button>
        <button type="button" role="tab" id="adm-rt-perm" aria-selected={tab === "permissions"} aria-controls="adm-rp-perm" className="adm-tab" onClick={() => setTab("permissions")}><ShieldCheck size={14} aria-hidden="true" /> Permissions</button>
      </div>
      {tab === "people" ? (
        <div role="tabpanel" id="adm-rp-people" aria-labelledby="adm-rt-people"><PeoplePanel role={role} roles={roles} users={users} busy={busy} onAdd={(list) => onAddPeople(role, list)} onMove={(u, to) => onMove(role, u, to)} /></div>
      ) : (
        <div role="tabpanel" id="adm-rp-perm" aria-labelledby="adm-rt-perm"><PermissionsPanel role={role} sections={sections} levels={draft} onChange={setDraft} /></div>
      )}
    </section>
  );
}

// The page, apart from the loading and saving, so each state can be shown on its own.
export function RoleManagementBody({ roles, sections = [], users = [], error = "", notice = "", busy = false, selectedId, onSelect, onNew, onRetry, onSaveLevels, onSaveMeta, onDelete, onToggle, onAddPeople, onMove, creating = false, onCreate, onCancelCreate, initialTab }) {
  const loading = roles === null || roles === undefined;
  const list = roles || [];
  const selected = list.find((r) => r.id === selectedId) || list[0];
  const [editId, setEditId] = useState("");
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <style>{ADMIN_CSS}</style>
      <PageHead title={ROLES_TITLE} sub={ROLES_SUB} action={<button type="button" className="ui-btn ui-btn--primary" style={{ minHeight: 44 }} onClick={onNew}><Plus size={15} aria-hidden="true" /> New role</button>} />
      <Live message={notice} error={error} />
      {error && loading && onRetry ? <div><button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: 44 }} onClick={onRetry}>Try again</button></div> : null}
      {loading && !error ? <CardsSkeleton count={3} label="Loading roles" /> : null}
      {creating ? <RoleDrawer role={null} roles={list} busy={busy} onCancel={onCancelCreate} onSave={onCreate} /> : null}
      {!loading ? (
        list.length === 0 ? <div style={muted}>{NO_ROLES}</div> : (
          <div className="adm-split">
            <nav style={{ ...card, overflow: "hidden" }} aria-label="Roles">
              <div style={{ ...text, padding: "12px 14px", fontSize: 14, fontWeight: 700, color: C.textInk, borderBottom: `1px solid ${C.border}` }}>Roles</div>
              {list.map((r) => {
                const on = isActiveItem(r);
                return (
                  <div key={r.id} className={`adm-rolecard${on ? "" : " adm-roleitem-off"}`} data-selected={selected && selected.id === r.id ? "true" : undefined}>
                    <button type="button" className="adm-roleitem" aria-current={selected && selected.id === r.id ? "true" : undefined} onClick={() => onSelect(r.id)}>
                      <span className="adm-roleitem-main" style={{ display: "block" }}>
                        <span style={{ ...text, display: "block", fontSize: 13.5, fontWeight: 600, color: C.textInk }}>{r.name}{r.is_admin ? <AdminCrown operator={{ is_admin: true }} /> : null}</span>
                        <span style={{ ...muted, fontSize: 12 }}>{roleListLine(r, sections)}</span>
                      </span>
                      {on ? null : <span style={{ display: "inline-block", marginTop: 4 }}><InactiveChip /></span>}
                    </button>
                    <ItemActions name={r.name} active={on}
                      onView={() => onSelect(r.id)}
                      onToggle={() => onToggle(r)}
                      onEdit={() => { onSelect(r.id); setEditId(r.id); }}
                      onDelete={() => onDelete(r)}
                      deleteOff={r.is_system && r.is_admin ? ADMIN_NO_DELETE_LINE : ""} />
                  </div>
                );
              })}
            </nav>
            {selected ? <RolePanel key={selected.id} role={selected} roles={list} sections={sections} users={users} busy={busy} onSaveLevels={onSaveLevels} onSaveMeta={onSaveMeta} editing={editId === selected.id} onEditing={(v) => setEditId(v ? selected.id : "")} onAddPeople={onAddPeople} onMove={onMove} initialTab={initialTab} /> : null}
          </div>
        )
      ) : null}
    </div>
  );
}

export function RoleManagement() {
  const [roles, setRoles] = useState(null);
  const [sections, setSections] = useState([]);
  const [users, setUsers] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const [r, s, u] = await Promise.all([api.getRoles(), api.getSections(), api.getUsers()]);
      setRoles(r); setSections(s); setUsers(u); setError("");
    } catch (e) {
      setError(e.message || "Couldn't load roles. Try again.");
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const run = async (fn, done) => {
    setBusy(true); setError(""); setNotice("");
    try { await fn(); await load(); if (done) setNotice(done); return true; } catch (e) { setError(e.message || "Something went wrong."); return false; } finally { setBusy(false); }
  };
  const body = (role, patch) => ({ name: role.name, description: role.description || "", is_admin: !!role.is_admin, levels: role.levels || {}, ...patch });

  return (
    <RoleManagementBody
      roles={roles} sections={sections} users={users} error={error} notice={notice} busy={busy}
      selectedId={selectedId} onSelect={setSelectedId} onRetry={load}
      onNew={() => setCreating(true)} creating={creating} onCancelCreate={() => setCreating(false)}
      onCreate={async (m) => {
        const sure = await confirmTwice({ title: `Create the role ${m.name.trim()}?`, changes: newRoleChanges(m), subject: m.name.trim(), summary: `Create the role ${m.name.trim()}` });
        if (!sure) return false;
        return run(async () => {
        const source = m.from ? (roles || []).find((r) => r.id === m.from) : null;
        const levels = Object.fromEntries(sections.map((x) => [x.key, source ? levelOf(source.levels, x.key) : "none"]));
        const { from, fromName, ...fields } = m;
        const res = await api.createRole({ ...fields, levels });
        setCreating(false); if (res && res.id) setSelectedId(res.id);
      }, `Role ${m.name.trim()} created.`);
      }}
      onSaveLevels={async (role, levels) => {
        const sure = await confirmTwice({ title: `Save permissions for ${role.name}?`, changes: roleLevelChanges(role.levels, levels, sections), subject: role.name });
        if (!sure) return false;
        return run(() => api.updateRole(role.id, body(role, { levels })), `${role.name} saved.`);
      }}
      onSaveMeta={async (role, m) => {
        const sure = await confirmTwice({ title: `Save changes to ${role.name}?`, changes: roleMetaChanges(role, m), subject: role.name });
        if (!sure) return false;
        return run(() => api.updateRole(role.id, body(role, m)), `${role.name} saved.`);
      }}
      onToggle={async (role) => {
        const on = isActiveItem(role);
        const ok = await confirmTwice({ title: `${on ? "Switch off" : "Switch on"} ${role.name}?`, changes: switchRoleChanges(role, !on), danger: on, summary: `${on ? "Switch off" : "Switch on"} the role ${role.name}` });
        if (!ok) return;
        await run(() => api.updateRole(role.id, { is_active: !on }), `${role.name} switched ${on ? "off" : "on"}.`);
      }}
      onDelete={async (role) => {
        const ok = await confirmTwice({ title: `Delete the role ${role.name}?`, changes: deleteRoleChanges(role), danger: true, confirmLabel: "Yes, delete", summary: `Delete the role ${role.name}` });
        if (ok) { setSelectedId(""); await run(() => api.deleteRole(role.id), `Role ${role.name} deleted.`); }
      }}
      onAddPeople={async (role, list) => {
        const sure = await confirmTwice({ title: `Add people to ${role.name}?`, changes: addPeopleChanges(role, list), subject: role.name });
        if (!sure) return false;
        return run(async () => { for (const u of list) await api.updateUser(u.id, { role_ids: roleIdsAfterAdd(u, role.id) }); }, `${plural(list.length, "person", "people")} added to ${role.name}.`);
      }}
      onMove={async (role, u, toId) => {
        const to = (roles || []).find((x) => x.id === toId);
        const sure = await confirmTwice({ title: `Move ${u.name}?`, changes: movePersonChanges(role, u, to ? to.name : "another role"), subject: u.name });
        if (!sure) return false;
        return run(() => api.updateUser(u.id, { role_ids: roleIdsAfterMove(u, role.id, toId) }), `${u.name} moved.`);
      }}
    />
  );
}
