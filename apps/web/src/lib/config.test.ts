import { describe, expect, it } from "vitest";

import type { ConfigRaw } from "@/api/types";
import {
  annotatorPageFor,
  buildSavePayload,
  changeReferencePdf,
  defaultProjectName,
  defaultProjectPath,
  fieldPage,
  fieldsForView,
  isV2Config,
  newField,
  pageTypes,
  referencePageFor,
} from "@/lib/config";

const v2: ConfigRaw = {
  version: 2,
  name: "statement",
  reference: { pdf: "statement.pdf", dpi: 150, pages: { summary: 1, detail: 2 } },
  recognition: { ocr: "auto", rules: [{ page_type: "summary", text_any: ["Summary"] }] },
  preprocess: { deskew: "straighten" },
  custom: { keep: true },
  fields: [
    {
      name: "holder",
      page_type: "summary",
      kind: "text",
      box: [10, 10, 100, 20],
      generator: { type: "person_name", key: "holder" },
    },
  ],
};

const v1: ConfigRaw = {
  version: 1,
  name: "form",
  reference: { pdf: "form.pdf", page: 1, dpi: 150 },
  defaults: { search_radius: 60 },
  fields: [
    {
      name: "holder",
      page: 1,
      kind: "text",
      box: [10, 10, 100, 20],
      generator: { type: "person_name" },
    },
  ],
};

describe("config helpers", () => {
  it("derives a new project name and sibling config path", () => {
    expect(defaultProjectName("/tmp/scans/acct.form.pdf")).toBe("acct.form");
    expect(defaultProjectPath("/tmp/scans/acct.pdf")).toBe("/tmp/scans/acct.yaml");
    expect(defaultProjectPath("form.pdf")).toBe("./form.yaml");
    expect(defaultProjectPath("")).toBe("");
  });

  it("detects v2 by version or reference.pages", () => {
    expect(isV2Config(v2)).toBe(true);
    expect(isV2Config({ ...v1, version: 2 })).toBe(true);
    expect(isV2Config({ ...v1, reference: { ...v1.reference, pages: { a: 1 } } })).toBe(true);
    expect(isV2Config(v1)).toBe(false);
  });

  it("lists reference page types", () => {
    expect(pageTypes(v2)).toEqual([
      ["summary", 1],
      ["detail", 2],
    ]);
    expect(pageTypes(v1)).toEqual([["page_1", 1]]);
    expect(referencePageFor(v2, "detail")).toBe(2);
  });

  it("creates v2 fields with page_type and no page pin", () => {
    const field = newField(v2, {
      box: [10, 20, 30, 40],
      pageType: "summary",
      existing: [],
    });
    expect(field.page_type).toBe("summary");
    expect(field.page).toBeUndefined();
    expect(field.generator).toEqual({ type: "person_name" });
  });

  it("leaves new v1 fields unpinned so they default to page 1", () => {
    const field = newField(
      { ...v1, reference: { ...v1.reference, page: 2 } },
      { box: [10, 20, 30, 40], existing: [] },
    );
    expect(field.page).toBeUndefined();
    expect(field.page_type).toBeUndefined();
    expect(fieldPage(field)).toBe(1);
  });

  it("honours an explicit v1 target page", () => {
    const field = newField(v1, { box: [10, 20, 30, 40], page: 3, existing: [] });
    expect(field.page).toBe(3);
    expect(field.page_type).toBeUndefined();
    expect(fieldPage(field)).toBe(3);
  });

  it("keeps page-type references when the reference PDF changes", () => {
    const same = changeReferencePdf(v2, "statement.pdf");
    expect("pages" in same).toBe(false);

    const changed = changeReferencePdf(v2, "replacement.pdf");
    expect(changed.pdf).toBe("replacement.pdf");
    expect(changed.page).toBe(1);
    expect("pages" in changed).toBe(false);

    // Merging the patch must leave page types and field routing intact so the
    // next save still validates.
    const next = {
      ...v2,
      reference: { ...v2.reference, ...changed },
    };
    expect(isV2Config(next)).toBe(true);
    expect(pageTypes(next)).toEqual([
      ["summary", 1],
      ["detail", 2],
    ]);
    const payload = buildSavePayload(next, next.fields);
    expect(payload.reference.pages).toEqual({ summary: 1, detail: 2 });
    expect(payload.fields[0].page_type).toBe("summary");
  });

  it("drops recognition rules without a condition when saving", () => {
    const payload = buildSavePayload(
      {
        ...v2,
        recognition: {
          ...v2.recognition,
          rules: [
            { page_type: "summary", text_any: ["Summary"] },
            { page_type: "detail", text_any: [], text_all: [] },
          ],
        },
      },
      v2.fields,
    );

    expect(payload.recognition?.rules).toEqual([
      { page_type: "summary", text_any: ["Summary"] },
    ]);
  });

  it("pins the annotator to the reference page for both versions", () => {
    expect(annotatorPageFor(v1, "page_1", 2)).toBe(1);
    expect(annotatorPageFor({ ...v1, reference: { ...v1.reference, page: 2 } }, "page_1", 1)).toBe(
      2,
    );
    expect(annotatorPageFor(v2, "summary", 2)).toBe(1);
    expect(annotatorPageFor(v2, "detail", 1)).toBe(2);
  });

  it("selects fields for the viewed page or page type", () => {
    const v2Fields = [
      ...v2.fields,
      { name: "pinned", page_type: "summary", page: 3, kind: "text", box: [0, 0, 1, 1] },
      { name: "detail_field", page_type: "detail", kind: "text", box: [0, 0, 1, 1] },
    ];
    expect(fieldsForView(v2, v2Fields, "summary", 1).map((item) => item.field.name)).toEqual([
      "holder",
      "pinned",
    ]);
    const v1Fields = [
      ...v1.fields,
      { name: "page_two", page: 2, kind: "text", box: [0, 0, 1, 1] },
    ];
    expect(fieldsForView(v1, v1Fields, "page_1", 1).map((item) => item.field.name)).toEqual([
      "holder",
      "page_two",
    ]);
    expect(fieldsForView(v1, v1Fields, "page_1", 2).map((item) => item.field.name)).toEqual([
      "holder",
      "page_two",
    ]);
  });
});

describe("save payload", () => {
  it("preserves v2 keys and unknown top-level keys", () => {
    const payload = buildSavePayload(v2, v2.fields);
    expect(payload.version).toBe(2);
    expect(payload.reference.pages).toEqual({ summary: 1, detail: 2 });
    expect(payload.recognition).toEqual(v2.recognition);
    expect(payload.preprocess).toEqual(v2.preprocess);
    expect(payload.custom).toEqual({ keep: true });
    expect(payload.fields).toHaveLength(1);
  });

  it("does not mutate the raw config and drops response-only keys", () => {
    const raw = {
      ...v2,
      path: "/tmp/statement.yaml",
      valid: true,
      validation_error: null,
    } as ConfigRaw;
    const payload = buildSavePayload(raw, v2.fields);
    expect((payload as unknown as { path?: unknown }).path).toBeUndefined();
    expect((payload as unknown as { valid?: unknown }).valid).toBeUndefined();
    expect((payload as unknown as { validation_error?: unknown }).validation_error).toBeUndefined();
    expect(raw.path).toBe("/tmp/statement.yaml");
    expect(payload.fields).not.toBe(raw.fields);
  });

  it("drops an empty page type", () => {
    const payload = buildSavePayload(v2, [{ ...v2.fields[0], page_type: "" }]);
    expect(payload.fields[0].page_type).toBeUndefined();
    expect("page_type" in payload.fields[0]).toBe(false);
  });

  it("drops undefined generator options", () => {
    const field = {
      ...v2.fields[0],
      generator: { type: "digits", separator: undefined, groups: [4, 4] },
    };
    const payload = buildSavePayload(v2, [field]);
    expect(payload.fields[0].generator).toEqual({ type: "digits", groups: [4, 4] });
  });
});
