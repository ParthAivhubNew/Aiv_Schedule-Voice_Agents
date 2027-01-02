import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Empty } from "./accountParts";
import { waitingFor } from "../contactPicks";

const a = { id: "acc1", name: "Allied Facilities", verification: { fixes: [{ kind: "pick", field: "email", options: [{ value: "info@allied.test", sources: ["https://allied.test/contact"] }, { value: "hello@allied.test" }] }] } };

describe("'2 found · choose' in the saved companies grid", () => {
  it("is a button that opens the choices, not plain text", () => {
    const html = renderToStaticMarkup(<Empty a={a} field="email" />);
    expect(html).toMatch(/<button[^>]*aria-haspopup="dialog"[^>]*>2 found · choose<\/button>/);
    expect(html).toContain("Click to see them and choose. Free.");
  });
  it("lists what Enrich found, saved against the saved company", () => {
    expect(waitingFor("email", { account: a }).map((o) => [o.value, o.account_id])).toEqual([["info@allied.test", "acc1"], ["hello@allied.test", "acc1"]]);
  });
  it("shows nothing to choose for a detail with no open pick", () => {
    expect(renderToStaticMarkup(<Empty a={a} field="phone" />)).not.toContain("choose");
  });
});
