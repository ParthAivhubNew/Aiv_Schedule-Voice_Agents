import { describe, expect, it } from "vitest";
import { logoBox, movePlace } from "./logoPlace";

const wide = { width: 1600, height: 900, logoRatio: 0.4 };
const spot = { x: 50, y: 50, size: 20, opacity: 100, backed: false };

describe("placing the logo by hand", () => {
  it("sits where the server draws it", () => {
    const b = logoBox(spot, wide);
    expect(b.w).toBeCloseTo(0.2);
    expect(b.h).toBeCloseTo(128 / 900);
    expect(b.left).toBeCloseTo(0.4);
  });

  it("follows the pointer and stops at the edges", () => {
    const b = logoBox(movePlace(spot, wide, 0.1, -0.05), wide);
    expect(b.left).toBeCloseTo(0.5);
    expect(movePlace(spot, wide, 5, -5)).toMatchObject({ x: 100, y: 0 });
  });

  it("never lets a tall logo take over the picture", () => {
    expect(logoBox({ ...spot, size: 60 }, { ...wide, logoRatio: 3 }).h).toBeCloseTo(0.6);
  });
});
