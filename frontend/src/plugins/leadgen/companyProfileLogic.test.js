import { describe, expect, it } from "vitest";
import { doneCount, footerLines, introLines, sectionStates } from "./companyProfileLogic";

describe("Company profile section states", () => {
  it("shows no status for an answer that has not loaded", () => {
    const s = sectionStates({ writing: null, icp: null, lia: null });
    expect(s).toEqual({ about: null, ideal: null, footer: null, lia: null });
    expect(doneCount(s)).toBe(0);
  });

  it("marks each section done from what was saved", () => {
    const writing = { missing: [], edit: { legal_name: "Acme Ltd", postal_address: "1 High St, Reading" } };
    const s = sectionStates({ writing, icp: { icp: { sic_codes: ["56102"] } }, lia: { saved: true } });
    expect(s.about.label).toBe("Done");
    expect(s.footer.label).toBe("Done");
    expect(s.ideal.label).toBe("Done");
    expect(s.lia.label).toBe("Saved");
    expect(doneCount(s)).toBe(4);
  });

  it("keeps a section open until its own answers exist", () => {
    const writing = { missing: ["what your business does"], edit: { legal_name: "Acme Ltd", postal_address: "  " } };
    const s = sectionStates({ writing, icp: { icp: {} }, lia: { saved: false } });
    expect(s.about).toEqual({ done: false, label: "To do" });
    expect(s.footer).toEqual({ done: false, label: "To do" });
    expect(s.ideal).toEqual({ done: false, label: "Not set" });
    expect(s.lia).toEqual({ done: false, label: "Draft" });
    expect(doneCount(s)).toBe(0);
  });
});

describe("the live examples", () => {
  it("builds the introduction only from what was typed and brackets the gaps", () => {
    const empty = introLines({});
    expect(empty.lines[0]).toBe("Hi [first name],");
    expect(empty.lines[1]).toContain("[your name]");
    expect(empty.lines[1]).toContain("[your company]");
    expect(empty.tone).toBe("");
    const full = introLines({ sender_name: "Priya Shah", sender_title: "Founder", company: "Acme", sells: "Bookkeeping for small shops.", audience: "owner-run shops.", offer: "a free 15-minute review", tone: "friendly" });
    expect(full.lines[1]).toBe("I'm Priya Shah, Founder, at Acme. Bookkeeping for small shops.");
    expect(full.lines[2]).toBe("We work with owner-run shops. a free 15-minute review?");
    expect(full.tone).toBe("friendly");
  });

  it("lowers the first letter of who it is for when it sits mid-sentence, but not a name or an acronym", () => {
    const line = (audience) => introLines({ audience }).lines[2];
    expect(line("Owner-run small businesses")).toBe("We work with owner-run small businesses.");
    expect(line("UK accountancy firms")).toBe("We work with UK accountancy firms.");
    expect(line("SMEs in Leeds")).toBe("We work with SMEs in Leeds.");
    expect(line("British manufacturers")).toBe("We work with British manufacturers.");
  });

  it("shows the sender line printed at the bottom of every email", () => {
    expect(footerLines({}).sender).toContain("[registered company name");
    expect(footerLines({ legal_name: "Acme Ltd", postal_address: "1 High St\nReading RG1" }).sender).toBe("Acme Ltd · 1 High St, Reading RG1");
  });
});
