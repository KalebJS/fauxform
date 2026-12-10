import type {
  Box,
  ConfigRaw,
  FieldConfig,
  Generator,
  ReferenceConfig,
} from "@/api/types";
import { basename, dirname, joinPath } from "@/lib/format";
import { ruleHasCondition } from "@/lib/template";

/**
 * Default name and config path for a new project. The YAML sits beside the
 * reference PDF, matching `formmask init`'s documented layout.
 */
export function defaultProjectName(pdf: string): string {
  return basename(pdf).replace(/\.[^.]+$/, "");
}

export function defaultProjectPath(pdf: string): string {
  const name = defaultProjectName(pdf);
  return name ? joinPath(dirname(pdf), `${name}.yaml`) : "";
}

export function isV2Config(config: ConfigRaw | null | undefined): boolean {
  if (!config) return false;
  if ((config.version ?? 1) >= 2) return true;
  return Boolean(
    config.reference?.pages && Object.keys(config.reference.pages).length > 0,
  );
}

export function pageTypes(config: ConfigRaw): [string, number][] {
  if (isV2Config(config)) {
    const pages = config.reference?.pages ?? {};
    const entries = Object.entries(pages)
      .map(([pageType, page]) => [pageType, Number(page)] as [string, number])
      .filter(([, page]) => Number.isFinite(page));
    if (entries.length) return entries;
  }
  return [["page_1", Number(config.reference?.page ?? 1)]];
}

export function referencePageFor(config: ConfigRaw, pageType: string): number {
  if (isV2Config(config)) {
    const page = config.reference?.pages?.[pageType];
    if (page != null) return Number(page);
  }
  return Number(config.reference?.page ?? 1);
}

/**
 * Patch that swaps the reference PDF.
 *
 * v2 page-type reference indices are kept: dropping `reference.pages` while
 * fields still carry `page_type` makes the next save fail with an unknown
 * page type. The caller must verify the page mapping for the new PDF (and can
 * remap page types in the template step); fields keep routing until then.
 */
export function changeReferencePdf(
  _config: ConfigRaw,
  pdf: string,
  page = 1,
): Partial<ReferenceConfig> {
  return { pdf, page };
}

/**
 * Page the field annotator should display.
 *
 * Field boxes are always stored in the reference page's point frame. v1 boxes
 * use `reference.page`; v2 boxes use the page type's `reference.pages` entry.
 * A requested target page is not an annotator frame, so the view stays pinned
 * to the reference page for both config versions.
 */
export function annotatorPageFor(
  config: ConfigRaw,
  pageType: string,
  _requestedPage?: number | null,
): number {
  return referencePageFor(config, pageType);
}

export function pageTypeFor(config: ConfigRaw, page: number): string | null {
  if (!isV2Config(config)) return "page_1";
  const entry = pageTypes(config).find(([, candidate]) => candidate === page);
  return entry ? entry[0] : null;
}

export function fieldPage(field: FieldConfig): number {
  return Number(field.page ?? 1);
}

export function fieldsForView(
  config: ConfigRaw,
  fields: FieldConfig[],
  pageType: string,
  page: number,
): Array<{ index: number; field: FieldConfig }> {
  if (isV2Config(config)) {
    return fields
      .map((field, index) => ({ field, index }))
      .filter(({ field }) => {
        if (field.page_type) return field.page_type === pageType;
        return Number(field.page ?? 0) === page;
      });
  }
  // v1 boxes are reference-page points for every target page.
  return fields.map((field, index) => ({ field, index }));
}

export function uniqueFieldName(existing: FieldConfig[], base = "field"): string {
  const used = new Set(existing.map((field) => field.name));
  let index = existing.length + 1;
  let name = `${base}_${index}`;
  while (used.has(name)) {
    index += 1;
    name = `${base}_${index}`;
  }
  return name;
}

export function newField(
  config: ConfigRaw,
  options: {
    box: Box;
    pageType?: string;
    page?: number;
    existing: FieldConfig[];
  },
): FieldConfig {
  const field: FieldConfig = {
    name: uniqueFieldName(options.existing),
    kind: "text",
    box: options.box,
    generator: { type: "person_name" },
    verify: true,
  };
  if (isV2Config(config)) {
    if (options.pageType) field.page_type = options.pageType;
  } else if (options.page != null) {
    // v1 boxes are reference-frame; without a page pin the parser defaults the
    // target to page 1, matching the inline workbench. Never reuse
    // reference.page here: it is the frame page, not the output page.
    field.page = options.page;
  }
  return field;
}

export function cloneField(field: FieldConfig, existing: FieldConfig[]): FieldConfig {
  const clone: FieldConfig = JSON.parse(JSON.stringify(field));
  clone.name = uniqueFieldName(existing, "field");
  const box = Array.isArray(field.box) ? field.box : [0, 0, 100, 20];
  clone.box = [box[0] + 10, box[1] + 10, box[2] + 10, box[3] + 10];
  return clone;
}

export function generatorType(field: FieldConfig): string {
  const generator = field.generator;
  if (!generator) return "blank";
  if (typeof generator === "string") return generator;
  return String((generator as Generator).type || "blank");
}

export function generatorLabel(field: FieldConfig): string {
  const generator = field.generator;
  if (!generator || typeof generator === "string") return generatorType(field);
  const type = String(generator.type || "blank");
  const key = generator.key ? ` · ${String(generator.key)}` : "";
  return `${type}${key}`;
}

function cleanValue(value: unknown): unknown {
  if (value === undefined) return undefined;
  if (Array.isArray(value)) return value.map(cleanValue);
  if (value && typeof value === "object") {
    const output: Record<string, unknown> = {};
    for (const [key, entry] of Object.entries(value)) {
      const cleaned = cleanValue(entry);
      if (cleaned !== undefined) output[key] = cleaned;
    }
    return output;
  }
  return value;
}

export function cleanField(field: FieldConfig): FieldConfig {
  const cleaned = cleanValue(field) as FieldConfig;
  // The unselected page-type option must not be persisted as an empty string;
  // the config validator treats it as an invalid page type.
  if (cleaned.page_type === "") delete cleaned.page_type;
  return cleaned;
}

/**
 * Preserve the entire raw config (v2 recognition/preprocess/reference.pages,
 * anchors, defaults, unknown keys) and replace only the field list.
 */
export function buildSavePayload(
  raw: ConfigRaw,
  fields: FieldConfig[],
): ConfigRaw {
  const payload = cleanValue(raw) as ConfigRaw;
  payload.fields = fields.map(cleanField);
  const rules = payload.recognition?.rules;
  if (Array.isArray(rules)) {
    payload.recognition = {
      ...payload.recognition,
      rules: rules.filter(ruleHasCondition),
    };
  }
  delete (payload as unknown as { path?: unknown }).path;
  delete (payload as unknown as { valid?: unknown }).valid;
  delete (payload as unknown as { validation_error?: unknown }).validation_error;
  return payload;
}
