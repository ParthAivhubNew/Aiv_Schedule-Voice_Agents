import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SocialGuide, guideState, startsOnBrand } from "./SocialGuide";

const none = { ready: true, brandSaved: false, connected: false, posts: 0, waiting: 0, approvedEver: false, upcoming: false, nextDate: "" };
const done = { ...none, brandSaved: true, connected: true, posts: 3, approvedEver: true };

describe("the guide at the top of Social", () => {
  it("walks a new company through brand, account, first post and approval, in that order", () => {
    expect(guideState(none).current.id).toBe("brand");
    expect(guideState({ ...none, brandSaved: true }).current.id).toBe("account");
    expect(guideState({ ...none, brandSaved: true, connected: true }).current.id).toBe("post");
    expect(guideState({ ...none, brandSaved: true, connected: true, posts: 1, waiting: 1 })).toMatchObject({ mode: "setup", number: 4 });
  });
  it("opens Social on Brand look only for a company with nothing set up", () => {
    expect(startsOnBrand(none)).toBe(true);
    expect(startsOnBrand({ ...none, brandSaved: null })).toBe(false);
    expect(startsOnBrand({ ...none, posts: 2 })).toBe(false);
    expect(startsOnBrand({ ...none, connected: true })).toBe(false);
  });
  it("keeps pointing at the next thing once setup is done", () => {
    expect(guideState({ ...done, waiting: 2 })).toMatchObject({ page: "approvals", title: "2 posts are waiting for you" });
    expect(guideState(done)).toMatchObject({ page: "assistant", button: "Plan more posts" });
    expect(guideState({ ...done, upcoming: true, nextDate: "2027-01-04" })).toMatchObject({ calm: true });
  });
  it("shows one button for the step, and words instead when the person is already on that page", () => {
    const away = renderToStaticMarkup(<SocialGuide facts={none} page="plan" onGo={() => {}} />);
    expect(away).toContain("Step 1 of 4");
    expect(away).toContain("Create my brand");
    const here = renderToStaticMarkup(<SocialGuide facts={none} page="theme" onGo={() => {}} />);
    expect(here).toContain("You are in the right place");
    expect(here).not.toContain("Create my brand");
    expect(renderToStaticMarkup(<SocialGuide facts={{ ...none, brandSaved: null }} page="plan" onGo={() => {}} />)).toBe("");
  });
});
