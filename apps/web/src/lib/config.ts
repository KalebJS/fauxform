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

export function pageTypes(config: ConfigRaw): [string, number][] {
  const pages = config.reference?.pages ?? {};
  return Object.entries(pages)
    .map(([pageType, page]) => [pageType, Number(page)] as [string, number])
    .filter(([, page]) => Number.isFinite(page));
}

export function referencePageFor(config: ConfigRaw, pageType: string): number {
  const page = config.reference?.pages?.[pageType];
  return page != null ? Number(page) : 1;
}

/**
 * Patch that swaps the reference PDF.
 *
 * Page-type reference indices are kept: the caller must verify the mapping for
 * the new PDF, and fields keep routing until then.
 */
export function changeReferencePdf(
  _config: ConfigRaw,
  pdf: string,
): Partial<ReferenceConfig> {
  return { pdf };
}

export function pageTypeFor(config: ConfigRaw, page: number): string | null {
  const entry = pageTypes(config).find(([, candidate]) => candidate === page);
  return entry ? entry[0] : null;
}

export function fieldsForView(
  fields: FieldConfig[],
  pageType: string,
): Array<{ index: number; field: FieldConfig }> {
  return fields
    .map((field, index) => ({ field, index }))
    .filter(({ field }) => field.page_type === pageType);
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

export function newField(options: {
  box: Box;
  pageType: string;
  existing: FieldConfig[];
}): FieldConfig {
  return {
    name: uniqueFieldName(options.existing),
    page_type: options.pageType,
    kind: "text",
    box: options.box,
    generator: { type: "person_name" },
    verify: true,
  };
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
  return cleanValue(field) as FieldConfig;
}

/**
 * Preserve the entire raw config (recognition/preprocess/reference.pages,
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
