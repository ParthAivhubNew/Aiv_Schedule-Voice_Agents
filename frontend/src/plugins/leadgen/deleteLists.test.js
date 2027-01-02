import { describe, expect, it, vi } from "vitest";
import { askAndDelete, deleteLists, deleteQuestion } from "./deleteLists";

const view = { id: "lst_unsorted", name: "Unsorted", virtual: true, ids: ["1", "2", "3"] };
const leeds = { id: "l1", name: "Leeds", ids: ["8", "9"] };
const fake = (loose = view.ids) => ({
  listLeadLists: vi.fn(async () => ({ lists: [leeds, { ...view, ids: loose }] })),
  deleteLeadAccounts: vi.fn(async (ids) => ({ deleted: ids.length, locked: [] })),
  deleteLeadList: vi.fn(async () => ({ ok: true })),
});

describe("deleting lists", () => {
  it("warns that Unsorted takes its companies with it, and that a normal list does not", () => {
    expect(deleteQuestion([view])).toMatchObject({ title: "Delete the 3 companies in no list?", confirm: "Delete 3 companies", danger: true });
    expect(deleteQuestion([view]).body).toContain("can't be undone");
    expect(deleteQuestion([leeds])).toMatchObject({ title: "Delete the list Leeds?" });
    expect(deleteQuestion([leeds]).body).toContain("stay in your account");
    const both = deleteQuestion([view, leeds]);
    expect(both.title).toBe("Delete 1 list and the 3 companies in no list?");
    expect(both.body).toContain("Leeds");
  });
  it("deletes only the companies shown that are still in no list", async () => {
    const api = fake(["1", "3", "new"]);
    expect(await deleteLists([view], api)).toBe("Deleted 2 companies.");
    expect(api.deleteLeadAccounts.mock.calls).toEqual([[["1", "3"]]]);
    expect(api.deleteLeadList).not.toHaveBeenCalled();
  });
  it("never deletes the companies of a normal list ticked with it", async () => {
    const api = fake();
    expect(await deleteLists([leeds, view], api)).toBe("Deleted 3 companies. Deleted 1 list.");
    expect(api.deleteLeadAccounts.mock.calls).toEqual([[["1", "2", "3"]]]);
    expect(api.deleteLeadList.mock.calls).toEqual([["l1"]]);
  });
  it("goes in parts of 500 and says what was kept or failed", async () => {
    const ids = Array.from({ length: 501 }, (_, i) => String(i));
    const api = fake(ids);
    api.deleteLeadAccounts.mockResolvedValueOnce({ deleted: 499, locked: ["7"] }).mockRejectedValueOnce(new Error("No connection."));
    expect(await deleteLists([{ ...view, ids }], api)).toBe("Deleted 499 companies, then stopped. No connection.");
    const list = fake();
    list.deleteLeadList.mockRejectedValueOnce(new Error("Busy."));
    expect(await deleteLists([leeds], list)).toBe("Busy.");
  });
  it("does nothing when the person cancels or everything is being checked", async () => {
    const api = fake();
    expect(await askAndDelete([view], { api, ask: async () => false, locked: new Set() })).toBeNull();
    expect(await askAndDelete([view], { api, ask: async () => true, locked: new Set(["2"]) })).toBeNull();
    expect(api.deleteLeadAccounts).not.toHaveBeenCalled();
  });
});
