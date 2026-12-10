import { describe, expect, it } from "vitest";

import { statusTone } from "@/lib/format";

describe("statusTone", () => {
  it("marks every structural field failure as bad", () => {
    for (const status of [
      "not-located",
      "anchor-missing",
      "anchor-missing-verify-failed",
      "outside-page",
      "overlay-missing",
      "overlay-missing-verify-failed",
      "degenerate-box",
      "page-not-present",
      "masking-failed",
    ]) {
      expect(statusTone(status)).toBe("bad");
    }
  });

  it("keeps successful replacements and overlays positive", () => {
    for (const status of ["replaced", "replaced-raster", "erased", "overlay", "masked"]) {
      expect(statusTone(status)).toBe("ok");
    }
  });
});
