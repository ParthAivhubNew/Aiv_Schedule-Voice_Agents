import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Pager } from "./Pager";

const next = (props) => renderToStaticMarkup(<Pager page={1} size={25} total={200} capped pageable={Infinity} shown={24} onPage={() => {}} {...props} />)
  .match(/<button[^>]*aria-label="Next page"[^>]*>/)[0];

describe("Pager", () => {
  it("offers the next page when the server says there is one, even after a short page", () => {
    expect(next({ more: true })).not.toContain("disabled");
    expect(next({ more: false, shown: 25 })).toContain("disabled");
  });
  it("still works the last page out itself when it is not told", () => {
    expect(next({})).toContain("disabled");
    expect(next({ shown: 25 })).not.toContain("disabled");
  });
});
