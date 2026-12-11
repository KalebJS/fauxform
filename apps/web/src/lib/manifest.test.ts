import { describe, expect, it } from "vitest";

import type { ManifestRecord } from "@/api/types";
import {
  afterCropUrl,
  allFields,
  beforeCropUrl,
  colorForStatus,
  fieldBox,
  fieldSourceLabel,
  manifestRecords,
  pageNeedsReview,
  pageParseLabel,
  pageRecords,
  reviewKey,
} from "@/lib/manifest";

const field = {
  name: "holder",
  page: 1,
  kind: "text",
  box: [10, 10, 100, 20],
  box_source: [12, 12, 102, 22],
  box_target: [14, 14, 104, 24],
  box_ref: [16, 16, 106, 26],
  status: "replaced",
};

const record: ManifestRecord = {
  input: "a.pdf",
  input_path: "/tmp/a.pdf",
  output: "a.masked.pdf",
  page_count: 2,
  fields: [field],
  pages: [
    {
      page: 1,
      page_type: "summary",
      status: "masked",
      fields: [field],
    },
    {
      page: 2,
      page_type: "detail",
      status: "masked",
      fields: [],
    },
  ],
};

describe("manifest helpers", () => {
  it("normalizes array and object payloads", () => {
    expect(manifestRecords([record])).toEqual([record]);
    expect(manifestRecords({ docs: [record] })).toEqual([record]);
    expect(manifestRecords(null)).toEqual([]);
  });

  it("uses v2 pages when present", () => {
    expect(pageRecords(record).map((page) => page.page_type)).toEqual(["summary", "detail"]);
    expect(allFields(record)).toEqual([field]);
  });

  it("falls back to grouping fields by page", () => {
    const fallback: ManifestRecord = {
      input: "b.pdf",
      page_count: 2,
      fields: [{ ...field, page: 2 }],
    };
    expect(pageRecords(fallback).map((page) => page.page)).toEqual([2]);
  });

  it("creates placeholder pages when a record has no fields", () => {
    const empty: ManifestRecord = { input: "c.pdf", page_count: 3 };
    expect(pageRecords(empty).map((page) => page.page)).toEqual([1, 2, 3]);
  });

  it("builds before and after crop URLs", () => {
    const before = beforeCropUrl(record, "out", field);
    expect(before).toContain("pdf=%2Ftmp%2Fa.pdf");
    expect(before).toContain("page=1");
    expect(before).toContain("box=12%2C12%2C102%2C22");

    const after = afterCropUrl(record, "out", field);
    expect(after).toContain("pdf=out%2Fa.masked.pdf");
    expect(after).toContain("box=14%2C14%2C104%2C24");
  });

  it("keys review state by output, input, page and field", () => {
    expect(reviewKey("out", record, field)).toBe(
      "formmask.web.reviewed.out.a.pdf.1.holder",
    );
  });

  it("includes the run id so a rerun is not pre-reviewed", () => {
    expect(reviewKey("out", { ...record, run_id: "run-1" }, field)).toBe(
      "formmask.web.reviewed.out.run-1.a.pdf.1.holder",
    );
  });

  it("prefers frame-specific boxes with fallbacks", () => {
    expect(fieldBox(field, "source")).toEqual([12, 12, 102, 22]);
    expect(fieldBox(field, "target")).toEqual([14, 14, 104, 24]);
    expect(fieldBox(field, "reference")).toEqual([16, 16, 106, 26]);
    expect(fieldBox({ ...field, box_source: undefined }, "source")).toEqual([16, 16, 106, 26]);
  });

  it("does not show a source crop for a page outside the document", () => {
    const missing = { ...field, page: 2 };
    const onePage = { ...record, page_count: 1, fields: [missing] };
    expect(beforeCropUrl(onePage, "out", missing)).toBeNull();
    expect(beforeCropUrl({ ...record, page_count: 2 }, "out", missing)).toContain(
      "page=2",
    );
  });

  it("does not show a target crop for a field with no target box", () => {
    const failed = {
      ...field,
      box_target: undefined,
      status: "anchor-missing-verify-failed",
    };
    expect(fieldBox(failed, "target")).toBeNull();
    expect(afterCropUrl(record, "out", failed)).toBeNull();
    expect(beforeCropUrl(record, "out", failed)).toContain("box=12%2C12%2C102%2C22");
  });

  it("uses an alarming color for failures and a distinct one for overlays", () => {
    for (const status of [
      "not-located",
      "anchor-missing",
      "outside-page",
      "overlay-missing",
      "degenerate-box",
      "page-not-present",
      "page-type-mismatch",
      "registration-failed",
    ]) {
      expect(colorForStatus(status)).toBe("#c62828");
    }
    expect(colorForStatus("overlay")).toBe("#6a1b9a");
  });

  it("labels dynamic parse pages and runtime field sources", () => {
    const region = {
      page: 3,
      page_type: "notes",
      parse: {
        mode: "dynamic",
        action: "redact_all",
        redaction_style: "bar",
        fallback: false,
        escalated: false,
        review_required: false,
      },
    };
    expect(pageParseLabel(region)).toBe("redact_all · bar");
    expect(pageNeedsReview(region)).toBe(false);

    expect(
      pageParseLabel({
        ...region,
        parse: { ...region.parse, action: "redact_detected", detections: 4 },
      }),
    ).toBe("detect · bar · 4 span(s)");
    expect(
      pageNeedsReview({
        ...region,
        parse: { ...region.parse, action: "redact_detected", detections: 4 },
      }),
    ).toBe(true);

    const fallback = { ...region, parse: { ...region.parse, fallback: true } };
    expect(pageNeedsReview(fallback)).toBe(true);

    expect(
      fieldSourceLabel({ ...field, source: "runtime_parse", redaction_style: "bar" }),
    ).toBe("parse region");
    expect(fieldSourceLabel({ ...field, source: "runtime_pii" })).toBe("detected span");
    expect(fieldSourceLabel(field)).toBe("manual");
  });
});
