import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/apiClient", () => ({ api: {} }));

import { CampaignsPage } from "./CampaignsPage";
import { campaignNext, nextOf } from "./campaignListLogic";
import { replyNextSay, replyNextStep } from "./mailBulk";
import { NextLine, StatStrip } from "./StatStrip";

const camp = (id, status, results = {}, extra = {}) => ({ id, name: `Campaign ${id}`, status, results: { people: 10, sent: 5, by_status: {}, ...results }, ...extra });
const running = camp("r", "running");
const paused = camp("p", "paused");
const draft = camp("d", "draft", { people: 0, sent: 0 });
const done = camp("f", "completed");

describe("a campaign's next step", () => {
  it("is one action for every state", () => {
    expect([running, paused, draft, done].map(nextOf)).toEqual(["See progress", "Check and resume", "Add people", "See results"]);
    expect(nextOf(camp("d", "draft"))).toBe("Finish and start");
    expect(nextOf(camp("r", "running", { waiting_for_approval: 2 }, { tasks_open: 1 }))).toBe("Approve emails");
    expect(nextOf(camp("r", "running", {}, { tasks_open: 1 }))).toBe("Do your tasks");
    expect(nextOf(camp("f", "completed", { sent: 0 }))).toBe("Open");
  });
  it("across the page is approval, then tasks, then a paused one, then a draft", () => {
    const wait = camp("w", "running", { waiting_for_approval: 1 });
    const task = camp("t", "running", {}, { tasks_open: 2 });
    expect(campaignNext([draft, paused, task, wait])).toMatchObject({ go: "open", id: "w", what: "Next: read 1 email waiting for your approval." });
    expect(campaignNext([draft, paused, task])).toMatchObject({ go: "tasks", what: "Next: do 2 tasks." });
    expect(campaignNext([draft, paused])).toMatchObject({ go: "open", id: "p" });
    expect(campaignNext([draft, running])).toMatchObject({ go: "open", id: "d" });
    expect(campaignNext([running, done, { ...paused, archived: true }])).toBeNull();
    expect(campaignNext(undefined)).toBeNull();
  });
});

describe("the Email campaigns page", () => {
  const page = (props) => renderToStaticMarkup(<CampaignsPage journeys={[running, paused, draft, done]} filter="all" setFilter={() => {}} onOpen={() => {}} onNew={() => {}} tasksPanel={<p>every task</p>} {...props} />);
  it("has the next step, the numbers, the tabs and an action on each row", () => {
    const html = page();
    ["Next: check Campaign p.", "Waiting for approval", "Tasks for you", "New campaign", "Check and resume", "See results", "Tick every campaign shown"].forEach((w) => expect(html).toContain(w));
    expect(html).not.toContain("every task");
    expect(html).not.toContain(">Archived"); // only once something is archived
  });
  it("shows every task on its own tab, with no campaign table", () => {
    const html = page({ filter: "tasks" });
    expect(html).toContain("every task");
    expect(html).not.toContain("Tick every campaign shown");
  });
});

describe("the shared strip and line", () => {
  it("makes a number a button only when it leads somewhere", () => {
    const html = renderToStaticMarkup(<StatStrip label="Numbers" items={[{ key: "a", label: "Sent", value: 1 }, { key: "b", label: "Tasks", value: 2, onClick: () => {} }]} />);
    expect(html.match(/<button/g)).toHaveLength(1);
  });
  it("leaves out the button when there is nothing to press", () => {
    expect(renderToStaticMarkup(<NextLine what="It is paused." />)).not.toContain("<button");
  });
});

describe("the next step of a reply", () => {
  it("is said in words for every label that has one", () => {
    ["interested", "question", "not_interested", "ooo", "unsubscribe"].forEach((c) => { expect(replyNextStep(c)).toBeTruthy(); expect(replyNextSay(c)).not.toBe(""); });
    expect(replyNextSay("")).toBe("");
  });
});
