import { describe, expect, it } from "vitest";

import { defaultSearch, searchSchema } from "@/lib/search";

describe("search schema", () => {
  it("keeps optional params absent", () => {
    const parsed = searchSchema.parse({});
    expect(parsed.page).toBeUndefined();
    expect(parsed.mode).toBeUndefined();
    expect(parsed.doc).toBeUndefined();
    expect(defaultSearch).toEqual({});
  });

  it("coerces numeric params from the URL", () => {
    const parsed = searchSchema.parse({ page: "3", doc: "2", mode: "pages" });
    expect(parsed.page).toBe(3);
    expect(parsed.doc).toBe(2);
    expect(parsed.mode).toBe("pages");
  });

  it("drops invalid values instead of failing the route", () => {
    const parsed = searchSchema.parse({ page: "nope", mode: "nope", doc: "-1" });
    expect(parsed.page).toBeUndefined();
    expect(parsed.mode).toBeUndefined();
    expect(parsed.doc).toBeUndefined();
  });
});
