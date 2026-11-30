import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { UserDrawer, passwordOk, passwordRules } from "./UserManagement";

describe("password rules, checked as they type", () => {
  it("a five letter password breaks the length rule", () => {
    expect(passwordRules("abcde")[0].ok).toBe(false);
    expect(passwordOk("abcde")).toBe(false);
  });
  it("a common password breaks the second rule", () => {
    expect(passwordOk("Password1")).toBe(false);
    expect(passwordOk("12345678")).toBe(false);
  });
  it("a long plain password passes", () => {
    expect(passwordOk("blue-kettle-42")).toBe(true);
  });
  it("the Add user form carries the small rules icon and no long hint under Password", () => {
    const html = renderToStaticMarkup(<UserDrawer user={null} roles={[]} me={{ id: "x" }} onClose={() => {}} onSaved={() => {}} />);
    expect(html).toContain("Password rules");
    expect(html).not.toContain("It is emailed to them and they must change it");
  });
});
