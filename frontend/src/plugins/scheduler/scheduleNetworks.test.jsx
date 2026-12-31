import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { ScheduleWindow } from "./ScheduleWindow";

vi.mock("../../api/apiClient", () => ({ api: {} }));

const NETS = ["LinkedIn", "X", "Facebook", "Instagram", "Threads", "Telegram", "Reddit"];
const page = (connected) => renderToStaticMarkup(<ScheduleWindow open onClose={() => {}} connected={connected} />);
const shown = (html) => NETS.filter((n) => html.includes(`>${n}</button>`));

it("the Schedule window offers every network and says which have no account", () => {
  expect(shown(page(["linkedin", "facebook"]))).toEqual(["LinkedIn", "Facebook"]);
  expect(page(["linkedin", "facebook"])).toContain("X (not connected)");
  expect(page(["linkedin", "facebook"])).not.toContain("saved as drafts");
  expect(shown(page(null))).toEqual(NETS);
  expect(page([])).toContain("LinkedIn (not connected)");
  expect(page([])).toContain("saved as drafts");
});
