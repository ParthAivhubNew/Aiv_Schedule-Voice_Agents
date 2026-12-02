// The Regional manager (plan 17, workstream D): who has the role, who manages whom, and the words the Data access screen uses for it.

export const REGIONAL_MANAGER = "Regional manager";
export const NO_MANAGER = "No regional manager";
export const MANAGER_HELP = "Their regional manager sees their activity and list. View only.";

const roleName = (r) => String((typeof r === "string" ? r : r?.name) || "").trim().toLowerCase();

export const isRegionalManagerRole = (r) => roleName(r) === REGIONAL_MANAGER.toLowerCase();

// Someone whose every role is Regional manager: they land on Team activity and get no Find Leads, Lists or My territory actions.
export function isRegionalManagerOnly(operator) {
  if (!operator || operator.is_admin || operator.role === "Admin") return false;
  const roles = (operator.roles || []).filter((r) => roleName(r));
  return roles.length > 0 && roles.every(isRegionalManagerRole);
}

export const managerName = (id, managers) => {
  if (!id) return "";
  const m = (managers || []).find((x) => x.id === id);
  return m ? m.name : "someone no longer a regional manager";
};

// The confirmation line for a change of regional manager, or none.
export function managerChange(fromId, toId, managers) {
  const from = fromId || "";
  const to = toId || "";
  if (from === to) return [];
  if (!to) return [`Remove ${managerName(from, managers)} as regional manager`];
  return [`Set regional manager to ${managerName(to, managers)}`];
}
