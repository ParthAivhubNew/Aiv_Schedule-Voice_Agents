import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { AccountPick } from "./AccountPick";
import { statusLine } from "./SocialCarousel";

vi.mock("./SocialWorkspace", () => ({ dayLabel: (d) => d, isPastSlot: () => false, todayIso: () => "2030-01-01" }));

const post = (status) => ({ id: "a", channel: "linkedin", status, date: "2030-01-01", time: "09:00" });
const pick = (status, props) => renderToStaticMarkup(<AccountPick post={post(status)} accounts={[]} {...props} />);

it("calls a waiting post a draft, and never an approved one", () => {
  expect(pick("draft")).toContain("Saved as a draft. No LinkedIn account is connected");
  expect(pick("scheduled")).toContain("No LinkedIn account is connected");
  expect(pick("scheduled")).not.toContain("draft");
  expect([pick("posted"), pick("draft", { testMode: true })]).toEqual(["", ""]);
});

it("does not blame the approvers for a post that had no account", () => {
  expect(statusLine(post("missed"), []).text).toContain("no LinkedIn account connected");
  expect(statusLine(post("missed"), ["linkedin"]).text).toContain("Nobody approved it");
  expect(statusLine(post("draft"), []).text).toContain("Saved as a draft");
  expect(statusLine(post("draft"), ["linkedin"]).text).toContain("Once approved it goes out");
});
