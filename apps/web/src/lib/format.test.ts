import { describe, expect, it } from "vitest";

import { isTerminalJobState, statusTone } from "@/lib/format";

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
      "page-type-mismatch",
      "registration-failed",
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

describe("isTerminalJobState", () => {
  it("stops polling for needs-review as well as the other terminal states", () => {
    for (const state of ["done", "verify-failed", "needs-review", "cancelled", "error"]) {
      expect(isTerminalJobState(state)).toBe(true);
    }
    for (const state of ["queued", "running", undefined, null]) {
      expect(isTerminalJobState(state)).toBe(false);
    }
  });
});
