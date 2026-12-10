import { describe, expect, it } from "vitest";

import type { ConfigRaw } from "@/api/types";
import {
  addConfigPageType,
  buildSavePayload,
  changeReferencePdf,
  defaultProjectName,
  defaultProjectPath,
  entityKeys,
  fieldEntityKeys,
  fieldsForView,
  newField,
  nextPageTypeName,
  nextPageTypePage,
  pageTypeFor,
  pageTypes,
  referencePageFor,
  removeConfigPageType,
  renameConfigPageType,
  setConfigPageTypePage,
} from "@/lib/config";

const config: ConfigRaw = {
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

describe("config helpers", () => {
  it("derives a new project name and sibling config path", () => {
    expect(defaultProjectName("/tmp/scans/acct.form.pdf")).toBe("acct.form");
    expect(defaultProjectPath("/tmp/scans/acct.pdf")).toBe("/tmp/scans/acct.yaml");
    expect(defaultProjectPath("form.pdf")).toBe("./form.yaml");
    expect(defaultProjectPath("")).toBe("");
  });

  it("lists reference page types", () => {
    expect(pageTypes(config)).toEqual([
      ["summary", 1],
      ["detail", 2],
    ]);
    expect(referencePageFor(config, "detail")).toBe(2);
    expect(referencePageFor(config, "missing")).toBe(1);
    expect(pageTypeFor(config, 2)).toBe("detail");
    expect(pageTypeFor(config, 3)).toBeNull();
  });

  it("lists sorted, unique entity keys from field generators", () => {
    expect(entityKeys(config)).toEqual(["holder"]);
    expect(entityKeys(null)).toEqual([]);
    expect(fieldEntityKeys(config.fields)).toEqual(["holder"]);
    expect(fieldEntityKeys(undefined)).toEqual([]);

    const keyed: ConfigRaw = {
      ...config,
      fields: [
        ...config.fields,
        {
          name: "unkeyed",
          page_type: "summary",
          kind: "text",
          box: [0, 0, 1, 1],
          generator: { type: "email" },
        },
        {
          name: "duplicate",
          page_type: "summary",
          kind: "text",
          box: [0, 0, 1, 1],
          generator: { type: "email", key: " holder " },
        },
        {
          name: "customer",
          page_type: "summary",
          kind: "text",
          box: [0, 0, 1, 1],
          generator: { type: "email", key: "customer" },
        },
      ],
    };
    expect(entityKeys(keyed)).toEqual(["customer", "holder"]);
  });

  it("suggests the next page type name and reference page", () => {
    expect(nextPageTypeName({ page_1: 1, page_3: 3 })).toBe("page_4");
    expect(nextPageTypePage({ summary: 1, detail: 2 })).toBe(3);
    expect(nextPageTypePage({})).toBe(1);
  });

  it("adds and retargets page types without dropping existing keys", () => {
    const added = addConfigPageType(config, "cover", 3);
    expect(pageTypes(added)).toEqual([
      ["summary", 1],
      ["detail", 2],
      ["cover", 3],
    ]);
    expect(addConfigPageType(added, "cover", 4)).toBe(added);
    expect(addConfigPageType(added, "", 4)).toBe(added);

    const moved = setConfigPageTypePage(added, "detail", 5);
    expect(referencePageFor(moved, "detail")).toBe(5);
    expect(referencePageFor(moved, "summary")).toBe(1);
  });

  it("renames a page type across fields and recognition", () => {
    const renamed = renameConfigPageType(
      {
        ...config,
        recognition: {
          ...config.recognition,
          rules: [{ page_type: "summary", text_any: ["Summary"] }],
          sequence: ["summary", { page_type: "detail", repeat: true }],
          page_map: { 1: "summary", 2: "detail" },
        },
        fields: [
          ...config.fields,
          { name: "detail_field", page_type: "detail", kind: "text", box: [0, 0, 1, 1] },
        ],
      },
      "summary",
      "cover",
    );

    expect(pageTypes(renamed)).toEqual([
      ["cover", 1],
      ["detail", 2],
    ]);
    expect(renamed.fields.map((field) => field.page_type)).toEqual([
      "cover",
      "detail",
    ]);
    expect(renamed.recognition?.rules?.[0]?.page_type).toBe("cover");
    expect(renamed.recognition?.sequence).toEqual([
      "cover",
      { page_type: "detail", repeat: true },
    ]);
    expect(renamed.recognition?.page_map).toEqual({ 1: "cover", 2: "detail" });

    const duplicate = renameConfigPageType(renamed, "cover", "detail");
    expect(duplicate).toBe(renamed);
  });

  it("removes a page type and its dependent fields and routing references", () => {
    const removed = removeConfigPageType(
      {
        ...config,
        recognition: {
          ...config.recognition,
          rules: [
            { page_type: "summary", text_any: ["Summary"] },
            { page_type: "detail", text_any: ["Detail"] },
          ],
          sequence: ["summary", { page_type: "detail", optional: true }],
          page_map: { 1: "summary", 2: "detail" },
        },
        fields: [
          ...config.fields,
          { name: "detail_field", page_type: "detail", kind: "text", box: [0, 0, 1, 1] },
        ],
      },
      "detail",
    );

    expect(pageTypes(removed)).toEqual([["summary", 1]]);
    expect(removed.fields.map((field) => field.name)).toEqual(["holder"]);
    expect(removed.recognition?.rules).toEqual([
      { page_type: "summary", text_any: ["Summary"] },
    ]);
    expect(removed.recognition?.sequence).toEqual(["summary"]);
    expect(removed.recognition?.page_map).toEqual({ 1: "summary" });
  });

  it("creates fields with a page type and no page pin", () => {
    const field = newField({
      box: [10, 20, 30, 40],
      pageType: "summary",
      existing: [],
    });
    expect(field.page_type).toBe("summary");
    expect(field.page).toBeUndefined();
    expect(field.generator).toEqual({ type: "person_name" });
  });

  it("keeps page-type references when the reference PDF changes", () => {
    const changed = changeReferencePdf(config, "replacement.pdf");
    expect(changed.pdf).toBe("replacement.pdf");
    expect("page" in changed).toBe(false);
    expect("pages" in changed).toBe(false);

    // Merging the patch must leave page types and field routing intact so the
    // next save still validates.
    const next = {
      ...config,
      reference: { ...config.reference, ...changed },
    };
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
        ...config,
        recognition: {
          ...config.recognition,
          rules: [
            { page_type: "summary", text_any: ["Summary"] },
            { page_type: "detail", text_any: [], text_all: [] },
          ],
        },
      },
      config.fields,
    );

    expect(payload.recognition?.rules).toEqual([
      { page_type: "summary", text_any: ["Summary"] },
    ]);
  });

  it("selects fields by page type", () => {
    const fields = [
      ...config.fields,
      { name: "pinned", page_type: "summary", page: 3, kind: "text", box: [0, 0, 1, 1] },
      { name: "detail_field", page_type: "detail", kind: "text", box: [0, 0, 1, 1] },
    ];
    expect(fieldsForView(fields, "summary").map((item) => item.field.name)).toEqual([
      "holder",
      "pinned",
    ]);
    expect(fieldsForView(fields, "detail").map((item) => item.field.name)).toEqual([
      "detail_field",
    ]);
  });
});

describe("save payload", () => {
  it("preserves config keys and unknown top-level keys", () => {
    const payload = buildSavePayload(config, config.fields);
    expect(payload.version).toBe(2);
    expect(payload.reference.pages).toEqual({ summary: 1, detail: 2 });
    expect(payload.recognition).toEqual(config.recognition);
    expect(payload.preprocess).toEqual(config.preprocess);
    expect(payload.custom).toEqual({ keep: true });
    expect(payload.fields).toHaveLength(1);
  });

  it("does not mutate the raw config and drops response-only keys", () => {
    const raw = {
      ...config,
      path: "/tmp/statement.yaml",
      valid: true,
      validation_error: null,
    } as ConfigRaw;
    const payload = buildSavePayload(raw, config.fields);
    expect((payload as unknown as { path?: unknown }).path).toBeUndefined();
    expect((payload as unknown as { valid?: unknown }).valid).toBeUndefined();
    expect((payload as unknown as { validation_error?: unknown }).validation_error).toBeUndefined();
    expect(raw.path).toBe("/tmp/statement.yaml");
    expect(payload.fields).not.toBe(raw.fields);
  });

  it("drops undefined generator options", () => {
    const field = {
      ...config.fields[0],
      generator: { type: "digits", separator: undefined, groups: [4, 4] },
    };
    const payload = buildSavePayload(config, [field]);
    expect(payload.fields[0].generator).toEqual({ type: "digits", groups: [4, 4] });
  });
});
