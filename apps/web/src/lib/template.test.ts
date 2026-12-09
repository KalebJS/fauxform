import { describe, expect, it } from "vitest";

import {
  joinLines,
  pageMapEntries,
  pageMapObject,
  parseLines,
  sequenceEntry,
  sequenceRow,
} from "./template";

describe("template helpers", () => {
  it("keeps simple sequence entries as strings and flags as mappings", () => {
    expect(sequenceRow("summary")).toEqual({
      pageType: "summary",
      repeat: false,
      optional: false,
    });
    expect(sequenceRow({ page_type: "detail", repeat: true })).toEqual({
      pageType: "detail",
      repeat: true,
      optional: false,
    });

    expect(sequenceEntry("summary", { repeat: true })).toEqual({
      page_type: "summary",
      repeat: true,
    });
    expect(sequenceEntry({ page_type: "detail", repeat: true }, { repeat: false })).toBe(
      "detail",
    );
  });

  it("preserves unknown keys on sequence mappings", () => {
    expect(
      sequenceEntry({ page_type: "detail", note: "keep" }, { optional: true }),
    ).toEqual({ page_type: "detail", note: "keep", optional: true });
  });

  it("normalizes page-map entries in page order", () => {
    expect(pageMapEntries({ 4: "detail", 1: "summary" })).toEqual([
      [1, "summary"],
      [4, "detail"],
    ]);
    expect(pageMapObject([[1, "summary"], [4, "detail"]])).toEqual({
      "1": "summary",
      "4": "detail",
    });
  });

  it("parses one value per line and ignores blanks", () => {
    expect(parseLines(" alpha \n\n beta\n")).toEqual(["alpha", "beta"]);
    expect(joinLines(["alpha", "beta"])).toBe("alpha\nbeta");
    expect(joinLines(undefined)).toBe("");
  });
});
