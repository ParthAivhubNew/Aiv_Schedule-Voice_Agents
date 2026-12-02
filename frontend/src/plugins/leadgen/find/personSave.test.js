import { describe, expect, it } from "vitest";
import { asPersonAccount, personKey, personName, sameName } from "./findLogic";

const person = {
  id: "p1", name: "LEE, Ann", first_name: "Ann", last_name: "Lee", role: "Director", appointed_on: "2019-03-01",
  company: { id: "c1", name: "Atapos Heating Ltd", postcode: "BN1 4AA", region: "Brighton", phone: "01273 111111", website: "atapos.example", registration_number: "01234567" },
};

describe("a person saved from Find Leads", () => {
  it("is a contact with the company's details on the same row", () => {
    const a = asPersonAccount(person);
    expect(a.contact_name).toBe("Ann Lee");
    expect(a.contact_title).toBe("Director");
    expect(a.name).toBe("Atapos Heating Ltd");
    expect([a.phone, a.website, a.postcode, a.region, a.registration_number]).toEqual(["01273 111111", "atapos.example", "BN1 4AA", "Brighton", "01234567"]);
    expect(a.business_record_id).toBe("c1");
    expect(a.notes).toContain("Director at Atapos Heating Ltd");
    expect(a.notes).toContain("on the register since 2019-03-01");
  });

  it("carries the work email found for them, and never overwrites with an empty one", () => {
    expect(asPersonAccount(person, "ann@atapos.example").email).toBe("ann@atapos.example");
    expect(asPersonAccount(person, "").email).toBe("");
  });

  it("keys two people at one company apart, and a person the same however the name is written", () => {
    const other = { ...person, id: "p2", name: "COLE, Tom", first_name: "Tom", last_name: "Cole" };
    expect(personKey(person)).not.toBe(personKey(other));
    expect(personKey(person)).toBe("c1:ann lee");
    expect(sameName(" ANN lee ", personName(person))).toBe(true);
    expect(personName({ name: "LEE, Ann" })).toBe("LEE, Ann");
  });
});
