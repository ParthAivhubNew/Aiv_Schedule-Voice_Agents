import { beforeEach, describe, expect, it, vi } from "vitest";

const asked = [];
vi.mock("./Dialogs", () => ({ askConfirm: vi.fn(async (d) => { asked.push(d); return false; }) }));
vi.mock("../../utils/route", () => ({ navigateHash: vi.fn() }));

const { offerIfNew } = await import("./listOffer");

beforeEach(() => { asked.length = 0; });

describe("an import asks once", () => {
  const list = { id: "l1", name: "Kevin Winchester", count: 12, created: true };
  it("one dialog holds the list, the areas note and the exclusion note", async () => {
    await offerIfNew({ list, added: 12, matched: 0, outside: 10, rows: 12, areas: ["HA0", "LS1"], excluded_total: 1, excluded: [{ name: "Care Ltd" }] });
    expect(asked).toHaveLength(1);
    expect(asked[0].title).toMatch(/Kevin Winchester/);
    expect(asked[0].body).toMatch(/outside your areas/);
    expect(asked[0].body).toMatch(/exclusion list/);
    expect(asked[0].confirm).toBe("Go to Lists");
  });
  it("with no list to offer it is a single notice, and with nothing to say it asks nothing", async () => {
    await offerIfNew({ list: { id: "u", name: "Unsorted", count: 3 }, added: 3, outside: 3, rows: 3, areas: ["HA0"] });
    expect(asked).toHaveLength(1);
    expect(asked[0].notice).toBe(true);
    asked.length = 0;
    await offerIfNew({ list: { id: "u", name: "Unsorted", count: 3 }, added: 3 });
    expect(asked).toHaveLength(0);
  });
});
