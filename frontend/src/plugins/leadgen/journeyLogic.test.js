import { describe, expect, it } from "vitest";
import { addedText, blankStep, blockers, dayLabels, routeIssues, headline, moveStep, opensNote, planWords, rateText, resultsBar, stepLine, stepTable, stepsForSave, waitText, withTag, placeAfterGreeting, sourceState, sourceTagEnd, SOURCE_EXAMPLES, waitConnector, stepStats, sendDays, weekStrip, safetyLines, personRow, filterPeople, builderChecks } from "./journeyLogic";

describe("what an email campaign's steps say", () => {
  it("describes the wait before each step", () => {
    expect(waitText({}, 0)).toBe("First step");
    expect(waitText({ delay_days: 3 }, 1)).toBe("After 3 days");
    expect(waitText({ delay_days: 1, delay_hours: 2 }, 2)).toBe("After 1 day 2 hours");
    expect(waitText({}, 1)).toBe("Straight after");
  });

  it("gives each kind of step one plain line", () => {
    expect(stepLine({ channel: "email", subject: "Hello" })).toBe("Hello");
    expect(stepLine({ channel: "email", subject: "" })).toBe("Follow-up in the same thread");
    expect(stepLine({ channel: "call", goal: "Ask one question" })).toBe("Call: Ask one question");
    expect(stepLine({ channel: "task", title: "Look at their site" })).toBe("Look at their site");
    expect(stepLine({ channel: "linkedin_task", title: "" })).toBe("LinkedIn task");
  });
});

describe("the numbers under an email campaign's name", () => {
  it("says only what is not zero", () => {
    expect(headline({ people: 40, in_progress: 34, by_status: { replied: 5, booked: 0 } }, 2)).toBe("34 in progress · 5 replied · 2 tasks for you");
    expect(headline({ people: 0, in_progress: 0, by_status: {} }, 0)).toBe("Nobody in it yet");
    expect(headline({ people: 8, in_progress: 0, by_status: {} }, 1)).toBe("1 task for you");
  });
});

describe("editing steps", () => {
  it("moving a step down keeps the first one without a wait and gives the one pushed back a wait", () => {
    const steps = [{ channel: "email", delay_days: 0 }, { channel: "email", delay_days: 3 }];
    const moved = moveStep(steps, 1, -1);
    expect(moved[0].delay_days).toBe(0);
    expect(moved[1].delay_days).toBe(2);
    expect(moveStep(steps, 0, -1)).toBe(steps);
  });

  it("a new step gets a sensible wait and the fields its kind needs", () => {
    expect(blankStep("email", 0).delay_days).toBe(0);
    expect(blankStep("email", 2).delay_days).toBe(2);
    expect(blankStep("task", 2).delay_days).toBe(1);
    expect(blankStep("call", 1).condition).toBe("no_reply");
  });

  it("sends the server only what it reads and keeps each step's key", () => {
    const [s] = stepsForSave([{ key: "sk_1", channel: "call", delay_days: "2", extra: "ignored", retries: "1" }]);
    expect(s.key).toBe("sk_1");
    expect(s.delay_days).toBe(2);
    expect(s.retries).toBe(1);
    expect("extra" in s).toBe(false);
  });
});

describe("before starting", () => {
  it("lists only what must be fixed", () => {
    expect(blockers([{ level: "red", text: "a" }, { level: "amber", text: "b" }, { level: "green", text: "c" }]).map((b) => b.text)).toEqual(["a"]);
    expect(blockers(undefined)).toEqual([]);
  });

  it("says what adding people did and why some were left out", () => {
    expect(addedText({ added: 12, skipped: { duplicate: 2, invalid: 1, do_not_email: 0 } })).toBe("Added 12. Skipped: 2 already in, 1 without a valid email.");
    expect(addedText({ added: 3, dry_run: true, skipped: {} })).toBe("Would add 3.");
  });
});

describe("people kept out and queued", () => {
  it("says who was left out and that a draft waits for Start", () => {
    const text = addedText({ added: 4, queued: true, excluded_total: 1, skipped: { problem: 1 }, plan: { email: 2, quick_choice: 1, reach_other_way: 1 } });
    expect(text).toContain("1 left out: 1 closed or wrong company number.");
    expect(text).toContain("2 get email, 1 needs a quick choice, 1 is reached another way.");
    expect(text).not.toMatch(/own risk|breach/);
    expect(text).toContain("They start when you press Start.");
  });
  it("puts what happens to everyone in plain words, singular and plural", () => {
    expect(planWords({ email: 186, quick_choice: 9, reach_other_way: 5 })).toBe("186 get email, 9 need a quick choice, 5 are reached another way");
    expect(planWords({ email: 1 })).toBe("1 gets email");
    expect(addedText({ added: 3, plan: { email: 3 }, skipped: {} })).toBe("Added 3.");
  });
  it("counts a draft's people as queued and uses the singular", () => {
    expect(headline({ in_progress: 4, by_status: {} }, 0, "draft")).toBe("4 queued");
    expect(headline({ people: 1, in_progress: 0, by_status: {} })).toBe("1 person");
  });
});

describe("results bar", () => {
  it("shows seven numbers in order and treats missing ones as zero", () => {
    const bar = resultsBar({ sent: 10, delivered: 9, opened: 4, replied: 2, bounced: 1, opted_out: 1 });
    expect(bar.map((b) => b.label)).toEqual(["Sent", "Delivered", "Opened", "Replied", "Booked", "Bounced", "Opted out"]);
    expect(bar.find((b) => b.key === "booked").value).toBe(0);
    expect(bar.find((b) => b.key === "delivered").value).toBe(9);
  });
  it("explains opens by whether tracking is on", () => {
    expect(opensNote({ opens_tracked: false })).toContain("open tracking is off in Settings");
    expect(opensNote({ opens_tracked: true })).toBe("Opens are a minimum; some mail apps hide them.");
  });
  it("formats rates and inserts a tag once", () => {
    expect(rateText(33.3)).toBe("33.3%");
    expect(rateText(null)).toBe("-");
    expect(withTag("Hi", "{{source_line}}")).toBe("Hi\n\n{{source_line}}");
    expect(withTag("Hi {{source_line}}", "{{source_line}}")).toBe("Hi {{source_line}}");
  });
  it("keeps email steps in the table", () => {
    expect(stepTable({ by_step: [{ channel: "email", sent: 0 }, { channel: "call", sent: 0 }] })).toHaveLength(1);
  });
});

describe("taskGroups", () => {
  it("splits tasks into Overdue, Today and Later and leaves empty groups out", async () => {
    const { taskGroups } = await import("./journeyLogic");
    const now = new Date("2026-11-13T12:00:00");
    const t = (id, due) => ({ id, due_at: due });
    const g = taskGroups([t("late", "2026-11-12T10:00:00"), t("later", "2026-11-20T09:00:00"), t("today", "2026-11-13T17:00:00")], now);
    expect(g.map(([k, , rows]) => [k, rows.map((r) => r.id)])).toEqual([["overdue", ["late"]], ["today", ["today"]], ["later", ["later"]]]);
    expect(taskGroups([t("a", "2026-11-13T13:00:00")], now).map(([k]) => k)).toEqual(["today"]);
  });
});

describe("placeAfterGreeting", () => {
  it("puts the text after the greeting paragraph and leaves the cursor after it", () => {
    const r = placeAfterGreeting("Hi Sam,\n\nI help firms like yours.", "{{source_line}}");
    expect(r.body).toBe("Hi Sam,\n\n{{source_line}} I help firms like yours.");
    expect(r.body.slice(r.from)).toBe(" I help firms like yours.");
  });
  it("adds a paragraph break after a greeting on its own, and works on an empty body", () => {
    expect(placeAfterGreeting("Hi Sam,", "X").body).toBe("Hi Sam,\n\nX");
    expect(placeAfterGreeting("", "X").body).toBe("X");
  });
  it("goes on top when there is no greeting", () => {
    expect(placeAfterGreeting("Quick idea for you.", "X").body).toBe("X Quick idea for you.");
  });
  it("selects the bracket part of an example so typing replaces it", () => {
    const e = SOURCE_EXAMPLES[0];
    const r = placeAfterGreeting("Hi Sam,\n\nBody", e.text, e.pick);
    expect(r.body.slice(r.from, r.to)).toBe(e.pick);
  });
  it("every example has a pick that is in its text", () => {
    SOURCE_EXAMPLES.forEach((e) => expect(!e.pick || e.text.includes(e.pick)).toBe(true));
  });
  it("finds where an existing source line ends", () => {
    expect(sourceTagEnd("Hi {{source_line}} there")).toBe(18);
    expect(sourceTagEnd("Hi there")).toBe(-1);
  });
});

describe("sourceState", () => {
  it("tells the tag, a written example and nothing apart", () => {
    expect(sourceState("Hi,\n\n{{source_line}} Hello")).toBe("auto");
    expect(sourceState("Hi,\n\nWe found your company on the public Companies House register.")).toBe("written");
    expect(sourceState("Hi,\n\nWe got your business contact details from Acme Data, a business data provider.")).toBe("written");
    expect(sourceState("Hi,\n\nI help firms.")).toBe("none");
    expect(sourceState("")).toBe("none");
  });
});

describe("where each setup check shows", () => {
  const list = [
    { level: "red", text: "Nobody added", fix: "people" },
    { level: "red", text: "No source line", fix: "step1" },
    { level: "amber", text: "DKIM missing", fix: "", skip: { mailbox_id: 1, kind: "dkim" } },
    { level: "red", text: "Connect a mailbox", fix: "mailboxes" },
    { level: "green", text: "22 people will be emailed.", fix: "" },
  ];
  it("puts each check in its own part and counts what blocks Start", () => {
    const r = routeIssues(list);
    expect(r.people.map((x) => x.text)).toEqual(["Nobody added"]);
    expect(r.step1.map((x) => x.text)).toEqual(["No source line"]);
    expect(r.sending.map((x) => x.text)).toEqual(["DKIM missing", "Connect a mailbox", "22 people will be emailed."]);
    expect(r.must).toHaveLength(2 + 0 + 1);
    expect(r.should).toHaveLength(1);
  });
  it("leaves out the line another card already shows", () => {
    expect(routeIssues(list, "22 people will be emailed.").sending).toHaveLength(2);
  });
  it("labels the days from the first step", () => {
    expect(dayLabels([{}, { delay_days: 2 }, { delay_days: 2 }, { delay_hours: 5 }])).toEqual(["Day 0", "Day 2", "Day 4", "Day 4 + 5h"]);
  });
});

describe("the running campaign's tabs", () => {
  it("says how long each step waits, if there is no reply", () => {
    expect(waitConnector({}, 0)).toBe("");
    expect(waitConnector({ delay_days: 3 }, 1)).toBe("Wait 3 days if no reply");
    expect(waitConnector({ delay_days: 1, delay_hours: 4 }, 2)).toBe("Wait 1 day 4 hours if no reply");
    expect(waitConnector({}, 1)).toBe("Straight after, if no reply");
  });
  it("matches a step's numbers by key, then by number, and hides opens when they are not counted", () => {
    const results = { people: 10, by_step: [{ step: 1, step_key: "a", sent: 8, opened: 4, replied: 1, open_rate: 50 }, { step: 2, step_key: "x", sent: 2, open_rate: 0 }] };
    expect(stepStats(results, { key: "a" }, 0)).toEqual({ sent: 8, opened: 4, replied: 1, openRate: 50, share: 80 });
    expect(stepStats(results, { key: "" }, 1).sent).toBe(2);
    expect(stepStats({ ...results, opens_tracked: false }, { key: "a" }, 0).openRate).toBe(null);
    expect(stepStats({}, { key: "z" }, 4)).toEqual({ sent: 0, opened: 0, replied: 0, openRate: null, share: 0 });
  });
  it("writes the sending days and falls back to Monday to Friday", () => {
    expect(sendDays([])).toBe("Mon to Fri");
    expect(sendDays([1, 2, 3, 4, 5, 6, 7])).toBe("Every day");
    expect(sendDays([5, 1, 3])).toBe("Mon, Wed, Fri");
  });
  it("draws the week with hours on the sending days", () => {
    const w = weekStrip({ days_of_week: [1, 2], sending_window_start: "08:00", sending_window_end: "12:00" });
    expect(w).toHaveLength(7);
    expect(w[0]).toEqual({ n: 1, label: "Mon", on: true, hours: "08:00–12:00" });
    expect(w[6].on).toBe(false);
    expect(weekStrip({}).filter((d) => d.on)).toHaveLength(5);
  });
  it("lists the safety rules that are on", () => {
    expect(safetyLines({ rules: { on_not_interested: false, on_form: false } })).toEqual(["Stops for anyone who replies, books a meeting or opts out."]);
    const all = safetyLines({ approval_required: true, one_at_a_time: true, rules: { unresponsive_days: 14, skip_stages: ["won"] } });
    expect(all[0]).toContain("says they are not interested or sends back a form");
    expect(all).toHaveLength(5);
  });
  it("gives each person a status, a step and what happens next", () => {
    const j = { status: "running", steps: [{}, {}, {}] };
    const now = new Date("2026-12-08T10:00:00Z");
    expect(personRow({ status: "active", step: 2, next_at: "2026-12-09T09:00:00Z" }, j, () => "tomorrow", now)).toEqual({ word: "In progress", tone: "blue", step: "Step 2 of 3", next: "tomorrow" });
    expect(personRow({ status: "active", step: 1, next_at: "2026-12-01T09:00:00Z" }, j, String, now).next).toBe("Next sending window");
    expect(personRow({ status: "active", step: 1 }, { ...j, status: "draft" }).word).toBe("Queued");
    expect(personRow({ status: "replied", step: 1, finish_reason: "replied" }, j)).toEqual({ word: "Replied", tone: "green", step: "Stopped at step 1", next: "Stopped: replied" });
    expect(personRow({ status: "active", bad_address: true }, j).word).toBe("Invalid address");
  });
  it("filters people by who answered and by search words", () => {
    const ppl = [{ status: "active", name: "Ann Lee", company: "Acme" }, { status: "booked", name: "Bo", email: "bo@x.test" }, { status: "replied", company: "Acme Dental" }];
    expect(filterPeople(ppl, "replied", "")).toHaveLength(2);
    expect(filterPeople(ppl, "all", "acme")).toHaveLength(2);
    expect(filterPeople(ppl, "active", "")).toHaveLength(1);
  });
});

describe("the new campaign's launch checklist", () => {
  const box = { email: "sales@x.test", status: "active" };
  it("asks for a written first email and a mailbox, and never blocks on people", () => {
    const r = builderChecks({ steps: [{ channel: "email", subject: "", body: "Hi {{first_name}},\n\n" }], mailboxes: [] });
    expect(r.items.map((x) => [x.id, x.level])).toEqual([["people", "ok"], ["step1", "must"], ["source", "should"], ["mailbox", "must"]]);
    expect(r).toMatchObject({ ready: 1, total: 4, must: 2 });
  });
  it("is all ready with a written email that names the source and a sending mailbox", () => {
    const r = builderChecks({ steps: [{ channel: "email", subject: "Hi", body: "Hi,\n\n{{source_line}} We help." }], listName: "Leeds", listCount: 24, mailboxes: [box, { email: "b@x.test", status: "warming" }] });
    expect(r.must).toBe(0);
    expect(r.ready).toBe(r.total);
    expect(r.items[0].text).toBe("24 people from Leeds");
    expect(r.items.at(-1).text).toBe("Sending from sales@x.test and 1 more");
  });
  it("points at a later email with no message", () => {
    const r = builderChecks({ steps: [{ channel: "email", subject: "A", body: "B {{source_line}}" }, { channel: "email", body: "" }], mailboxes: [box] });
    expect(r.items.find((x) => x.id === "empty")).toMatchObject({ level: "must", step: 1, text: "Step 2 has no message" });
  });
});
