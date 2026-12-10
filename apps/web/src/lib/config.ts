import type {
  Box,
  ConfigRaw,
  FieldConfig,
  Generator,
  RecognitionConfig,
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

/** Next unused `page_N` name for a new page type. */
export function nextPageTypeName(pages: Record<string, number>): string {
  let index = Object.keys(pages).length + 1;
  while (`page_${index}` in pages) index += 1;
  return `page_${index}`;
}

/** First page number not already used as a page-type reference page. */
export function nextPageTypePage(pages: Record<string, number>): number {
  const used = new Set(
    Object.values(pages)
      .map((page) => Number(page))
      .filter((page) => Number.isFinite(page)),
  );
  let page = 1;
  while (used.has(page)) page += 1;
  return page;
}

function withRecognitionPageType(
  recognition: ConfigRaw["recognition"],
  remap: (pageType: string) => string | null,
): ConfigRaw["recognition"] {
  if (!recognition) return recognition;
  const next = { ...recognition };

  if (Array.isArray(recognition.rules)) {
    next.rules = recognition.rules.flatMap((rule) => {
      if (!rule || typeof rule !== "object") return [rule];
      const pageType = typeof rule.page_type === "string" ? rule.page_type : null;
      if (!pageType) return [rule];
      const mapped = remap(pageType);
      if (mapped === null) return [];
      return mapped === pageType ? [rule] : [{ ...rule, page_type: mapped }];
    });
  }

  if (Array.isArray(recognition.sequence)) {
    const nextSequence: NonNullable<RecognitionConfig["sequence"]> = [];
    for (const entry of recognition.sequence) {
      if (typeof entry === "string") {
        const mapped = remap(entry);
        if (mapped !== null) nextSequence.push(mapped);
        continue;
      }
      if (!entry || typeof entry !== "object") {
        nextSequence.push(entry);
        continue;
      }
      const pageType = typeof entry.page_type === "string" ? entry.page_type : null;
      if (!pageType) {
        nextSequence.push(entry);
        continue;
      }
      const mapped = remap(pageType);
      if (mapped === null) continue;
      nextSequence.push(
        mapped === pageType ? entry : { ...entry, page_type: mapped },
      );
    }
    next.sequence = nextSequence;
  }

  if (recognition.page_map) {
    const entries = Object.entries(recognition.page_map).flatMap(([page, value]) => {
      const pageType = String(value);
      const mapped = remap(pageType);
      return mapped === null ? [] : [[page, mapped] as const];
    });
    if (entries.length) {
      next.page_map = Object.fromEntries(entries);
    } else {
      delete next.page_map;
    }
  }

  return next;
}

export function addConfigPageType(
  config: ConfigRaw,
  name: string,
  page: number,
): ConfigRaw {
  const pageType = name.trim();
  const pages = config.reference?.pages ?? {};
  if (!pageType || pageType in pages || !Number.isInteger(page) || page < 1) {
    return config;
  }
  return {
    ...config,
    reference: { ...config.reference, pages: { ...pages, [pageType]: page } },
  };
}

export function setConfigPageTypePage(
  config: ConfigRaw,
  name: string,
  page: number,
): ConfigRaw {
  const pages = config.reference?.pages ?? {};
  if (!(name in pages) || !Number.isInteger(page) || page < 1) return config;
  if (Number(pages[name]) === page) return config;
  return {
    ...config,
    reference: { ...config.reference, pages: { ...pages, [name]: page } },
  };
}

export function renameConfigPageType(
  config: ConfigRaw,
  from: string,
  to: string,
): ConfigRaw {
  const name = to.trim();
  const pages = config.reference?.pages ?? {};
  if (!(from in pages) || !name || name === from || name in pages) return config;

  const nextPages: Record<string, number> = {};
  for (const [pageType, page] of Object.entries(pages)) {
    nextPages[pageType === from ? name : pageType] = page;
  }
  const nextConfig: ConfigRaw = {
    ...config,
    reference: { ...config.reference, pages: nextPages },
    fields: (config.fields ?? []).map((field) =>
      field.page_type === from ? { ...field, page_type: name } : field,
    ),
  };
  const recognition = withRecognitionPageType(config.recognition, (pageType) =>
    pageType === from ? name : pageType,
  );
  if (recognition) nextConfig.recognition = recognition;
  return nextConfig;
}

export function removeConfigPageType(config: ConfigRaw, name: string): ConfigRaw {
  const pages = config.reference?.pages ?? {};
  if (!(name in pages)) return config;
  const nextPages = { ...pages };
  delete nextPages[name];

  const nextConfig: ConfigRaw = {
    ...config,
    reference: { ...config.reference, pages: nextPages },
    fields: (config.fields ?? []).filter((field) => field.page_type !== name),
  };
  const recognition = withRecognitionPageType(config.recognition, (pageType) =>
    pageType === name ? null : pageType,
  );
  if (recognition) nextConfig.recognition = recognition;
  return nextConfig;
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

/**
 * Every non-empty `generator.key` in the config, sorted for the entity picker.
 *
 * This is the same set the pipeline passes to `infer_entities` as
 * `existing_keys`, so a key typed by hand is just as valid a merge target as
 * one accepted from a PII suggestion.
 */
export function fieldEntityKeys(
  fields: FieldConfig[] | null | undefined,
): string[] {
  const keys = new Set<string>();
  for (const field of fields ?? []) {
    const generator = field.generator;
    if (!generator || typeof generator === "string") continue;
    const key = String(generator.key ?? "").trim();
    if (key) keys.add(key);
  }
  return [...keys].sort((left, right) => left.localeCompare(right));
}

export function entityKeys(config: ConfigRaw | null | undefined): string[] {
  return fieldEntityKeys(config?.fields);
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
