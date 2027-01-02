import { describe, expect, it } from "vitest";
import { waitingPictures } from "./waitingPictures";

const pics = [{ id: "med_1", url: "/m/1.jpg" }];
const sent = { role: "user", text: "use this", pictures: pics };

describe("waitingPictures", () => {
  it("keeps pictures while the assistant is only asking", () => {
    expect(waitingPictures([sent, { role: "assistant", text: "Which post?" }])).toEqual(pics);
  });
  it("lets go once a card was made or the talk moved on", () => {
    expect(waitingPictures([sent, { role: "assistant", proposals: [{ kind: "picture" }] }])).toEqual([]);
    const talk = [{ role: "user", text: "a" }, { role: "assistant", text: "b" }];
    expect(waitingPictures([sent, { role: "assistant", text: "?" }, ...talk, ...talk])).toEqual([]);
    expect(waitingPictures([])).toEqual([]);
  });
});
