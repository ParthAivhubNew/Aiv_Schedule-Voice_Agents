import React from "react";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { AddressNote } from "./FindLeadsParts";
import { addressRows, addressTip } from "./addressLogic";

const NOTE = "Registered office, may not be where they trade";

describe("where a company trades and where it is registered", () => {
  it("shows the note as text on the row, only when there is one", () => {
    expect(renderToStaticMarkup(<AddressNote c={{ address_note: NOTE, address_why: "The address is care of somebody else" }} />)).toContain(NOTE);
    expect(renderToStaticMarkup(<AddressNote c={{ address_note: "" }} />)).toBe("");
  });
  it("lists both addresses when they differ", () => {
    const c = { address: "Crossfell, Bracknell", address_kind: "Trading address", address_source: "the CQC register", registered_address: "1 High Street, Slough" };
    expect(addressRows(c)).toEqual([["Trading address", "Crossfell, Bracknell"], ["Registered office", "1 High Street, Slough"]]);
    expect(addressTip(c)).toBe("Trading address, from the CQC register · Registered office: 1 High Street, Slough");
  });
  it("keeps a plain address plain", () => {
    expect(addressRows({ address: "1 High Street" })).toEqual([["Address", "1 High Street"]]);
    expect(addressRows({})).toEqual([]);
  });
});
