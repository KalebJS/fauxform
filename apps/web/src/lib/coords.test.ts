import { describe, expect, it } from "vitest";

import {
  boxFromDrag,
  clampBox,
  cssToPt,
  normalizeBox,
  pointInBox,
  ptToCss,
} from "@/lib/coords";

const DPI = 150;
const PAGE_WIDTH_PT = 612;
const PAGE_HEIGHT_PT = 792;
const NATURAL_WIDTH = (PAGE_WIDTH_PT * DPI) / 72;
const NATURAL_HEIGHT = (PAGE_HEIGHT_PT * DPI) / 72;

const rect = {
  left: 20,
  top: 30,
  width: 600,
  height: (600 * NATURAL_HEIGHT) / NATURAL_WIDTH,
};

describe("coordinate conversion", () => {
  it("round-trips a CSS point to PDF points and back", () => {
    const relative = [200, 100];
    const [ptX, ptY] = cssToPt(
      rect.left + relative[0],
      rect.top + relative[1],
      rect,
      NATURAL_WIDTH,
      NATURAL_HEIGHT,
      DPI,
    );
    expect(ptX).toBeCloseTo(200 * (NATURAL_WIDTH / rect.width) * (72 / DPI), 5);
    expect(ptY).toBeCloseTo(100 * (NATURAL_HEIGHT / rect.height) * (72 / DPI), 5);

    const [cssX, cssY] = ptToCss(
      ptX,
      ptY,
      { left: 0, top: 0, width: rect.width, height: rect.height },
      NATURAL_WIDTH,
      NATURAL_HEIGHT,
      DPI,
    );
    expect(cssX).toBeCloseTo(relative[0], 5);
    expect(cssY).toBeCloseTo(relative[1], 5);
  });

  it("derives the scale from rendered width, not a 1:1 assumption", () => {
    const [ptX] = cssToPt(
      rect.left + 200,
      rect.top + 100,
      rect,
      NATURAL_WIDTH,
      NATURAL_HEIGHT,
      DPI,
    );
    // 600 css px represent 612 pt at 150 dpi.
    expect(ptX).toBeCloseTo(204, 5);
  });
});

describe("box helpers", () => {
  it("normalizes a reverse drag", () => {
    expect(boxFromDrag([100, 100], [40, 50])).toEqual([40, 50, 100, 100]);
    expect(normalizeBox([5, 9, 1, 2])).toEqual([1, 2, 5, 9]);
  });

  it("clamps boxes to the page", () => {
    expect(clampBox([-10, -20, 700, 900], 612, 792)).toEqual([0, 0, 612, 792]);
    expect(clampBox([300, 300, 10, 10], 612, 792)).toEqual([10, 10, 300, 300]);
  });

  it("hit-tests points", () => {
    expect(pointInBox([20, 30], [10, 20, 40, 50])).toBe(true);
    expect(pointInBox([5, 30], [10, 20, 40, 50])).toBe(false);
  });
});
