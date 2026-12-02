import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../../api/apiClient", () => ({ api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
vi.mock("../../../brand/brandApi", () => ({ getOrgPolicy: () => new Promise(() => {}) }));

import { DataAccessBody, UserCard } from "../DataAccess";
import { MANAGER_HELP, NO_MANAGER, isRegionalManagerOnly, managerChange, managerName } from "./teamLogic";

const html = (el) => renderToStaticMarkup(el);
const noop = () => {};
const roles = [{ id: "r1", name: "Membership advisor", is_admin: false }, { id: "r3", name: "Regional manager", is_admin: false }];
const managers = [{ id: "m1", name: "Rita Region" }];
const advisor = { id: "u1", name: "Sam Lee", username: "fsbuser", is_admin: false, active: true, roles: [{ id: "r1", name: "Membership advisor" }], districts: ["BN1"], manager_id: "" };

describe("who is only a regional manager", () => {
  it("is someone whose every role is Regional manager, never an admin", () => {
    expect(isRegionalManagerOnly({ roles: [{ name: "Regional manager" }] })).toBe(true);
    expect(isRegionalManagerOnly({ roles: ["regional manager"] })).toBe(true);
    expect(isRegionalManagerOnly({ roles: [{ name: "Regional manager" }, { name: "Membership advisor" }] })).toBe(false);
    expect(isRegionalManagerOnly({ is_admin: true, roles: [{ name: "Regional manager" }] })).toBe(false);
    expect(isRegionalManagerOnly({ roles: [] })).toBe(false);
    expect(isRegionalManagerOnly(null)).toBe(false);
  });
});

describe("the regional manager picker", () => {
  it("names the change in the confirmation", () => {
    expect(managerChange("", "", managers)).toEqual([]);
    expect(managerChange("", "m1", managers)).toEqual(["Set regional manager to Rita Region"]);
    expect(managerChange("m1", "", managers)).toEqual(["Remove Rita Region as regional manager"]);
    expect(managerName("gone", managers)).toBe("someone no longer a regional manager");
  });
  it("shows the regional managers to choose from, with help", () => {
    const h = html(<UserCard user={advisor} roles={roles} managers={managers} allowed={[]} onSaved={noop} />);
    expect(h).toContain(">Regional manager</label>");
    expect(h).toContain(`>${NO_MANAGER}</option>`);
    expect(h).toContain(">Rita Region</option>");
    expect(h).toContain(MANAGER_HELP);
  });
  it("is hidden when the organisation has no regional manager", () => {
    expect(html(<UserCard user={advisor} roles={roles} allowed={[]} onSaved={noop} />)).not.toContain(">Regional manager</label>");
  });
  it("shows the manager on the person's line", () => {
    const h = html(<DataAccessBody data={{ districts_allowed: [], roles, managers, users: [{ ...advisor, manager_id: "m1" }] }} error="" onSaved={noop} />);
    expect(h).toContain("Manager: Rita Region");
  });
});
