import type {
  Box,
  ConfigRaw,
  FieldConfig,
  Generator,
  ParseFallback,
  ParsePolicy,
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

export const PARSE_ACTIONS = ["redact_all", "redact_detected"] as const;
export const PARSE_REDACTION_STYLES = ["bar", "erase"] as const;
export const PARSE_OCR_MODES = ["auto", "always", "never"] as const;
export const PARSE_ON_LOW_OCR = ["redact_all", "review", "fail"] as const;
export const PARSE_DETECTORS = ["forms", "regex", "presidio"] as const;
export const PARSE_OCR_ENGINE = "rapidocr";

/** Defaults written when a page type is switched to a dynamic parse policy. */
export function defaultParsePolicy(): ParsePolicy {
  return {
    mode: "dynamic",
    action: "redact_all",
    redaction_style: "bar",
    ocr: "auto",
    ocr_engine: PARSE_OCR_ENGINE,
    detectors: ["forms", "regex"],
  };
}

export function parsePolicies(
  config: ConfigRaw | null | undefined,
): Record<string, ParsePolicy> {
  return config?.parse?.pages ?? {};
}

export function parsePolicyFor(
  config: ConfigRaw | null | undefined,
  pageType: string | null | undefined,
): ParsePolicy | undefined {
  if (!pageType) return undefined;
  return parsePolicies(config)[pageType];
}

function withParsePageType(
  parse: ConfigRaw["parse"],
  remap: (pageType: string) => string | null,
): ConfigRaw["parse"] {
  if (!parse?.pages) return parse;
  const pages: Record<string, ParsePolicy> = {};
  for (const [pageType, policy] of Object.entries(parse.pages)) {
    const mapped = remap(pageType);
    if (mapped !== null) pages[mapped] = policy;
  }
  return { ...parse, pages };
}

function withoutEmptyParse(parse: ConfigRaw["parse"]): ConfigRaw["parse"] {
  if (!parse) return undefined;
  const next = { ...parse };
  if (next.pages && !Object.keys(next.pages).length) delete next.pages;
  if (!next.pages && !next.fallback) return undefined;
  return next;
}

/** Add, patch or remove (`policy === null`) one page type's parse policy. */
export function setConfigParsePolicy(
  config: ConfigRaw,
  pageType: string,
  patch: Partial<ParsePolicy> | null,
): ConfigRaw {
  if (!(pageType in (config.reference?.pages ?? {}))) return config;
  const current = config.parse ?? {};
  const pages = { ...(current.pages ?? {}) };
  if (patch === null) {
    delete pages[pageType];
  } else {
    pages[pageType] = { ...pages[pageType], ...patch };
  }
  const parse = withoutEmptyParse({ ...current, pages });
  if (!parse) {
    const rest = { ...config };
    delete rest.parse;
    return rest;
  }
  return { ...config, parse };
}

/** Patch the global fallback policy. */
export function setConfigParseFallback(
  config: ConfigRaw,
  patch: Partial<ParseFallback>,
): ConfigRaw {
  const current = config.parse ?? {};
  const fallback: ParseFallback = {
    ...(current.fallback ?? {}),
    ...patch,
  };
  const parse = withoutEmptyParse({ ...current, fallback });
  if (!parse) {
    const rest = { ...config };
    delete rest.parse;
    return rest;
  }
  return { ...config, parse };
}

/** Intersection area of two boxes in the same coordinate frame. */
export function boxIntersectionArea(left: number[], right: number[]): number {
  if (left.length !== 4 || right.length !== 4) return 0;
  const width = Math.min(left[2], right[2]) - Math.max(left[0], right[0]);
  const height = Math.min(left[3], right[3]) - Math.max(left[1], right[1]);
  return width > 0 && height > 0 ? width * height : 0;
}

/** Minimal overlap that matters; sub-point rounding is not a collision. */
const MIN_PARSE_OVERLAP = 0.5;

export function validRegion(region: unknown): region is Box {
  if (!Array.isArray(region) || region.length !== 4) return false;
  if (!region.every((value) => Number.isFinite(Number(value)))) return false;
  return Number(region[2]) > Number(region[0]) && Number(region[3]) > Number(region[1]);
}

/**
 * Why a dynamic policy's region conflicts with static fields, if it does.
 *
 * Mirrors the backend guard so the editor can warn before a run fails. The
 * region is in reference-page points for the page type and an omitted region is
 * the whole page.
 */
export function parseRegionProblem(
  config: ConfigRaw,
  pageType: string,
): string | null {
  const policy = parsePolicyFor(config, pageType);
  if (!policy) return null;
  const fields = (config.fields ?? []).filter(
    (field) => field.page_type === pageType,
  );
  if (!fields.length) return null;
  if (policy.region == null) {
    const names = fields.map((field) => field.name).join(", ");
    return `No region set, so the whole page is redacted and covers ${fields.length} static field(s): ${names}. Set a region below the header.`;
  }
  if (!validRegion(policy.region)) {
    return "Parse region must have four finite points with positive width and height.";
  }
  const region = policy.region;
  const overlapping = fields.filter(
    (field) =>
      Array.isArray(field.box) &&
      boxIntersectionArea(field.box, region) > MIN_PARSE_OVERLAP,
  );
  if (!overlapping.length) return null;
  return `Static field(s) ${overlapping.map((field) => field.name).join(", ")} intersect the parse region. Move the region or the fields; the run fails closed on overlap.`;
}

export function isDynamicPageType(
  config: ConfigRaw | null | undefined,
  pageType: string,
): boolean {
  return parsePolicyFor(config, pageType) != null;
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
  const parse = withParsePageType(config.parse, (pageType) =>
    pageType === from ? name : pageType,
  );
  if (parse) nextConfig.parse = parse;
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
  const parse = withParsePageType(config.parse, (pageType) =>
    pageType === name ? null : pageType,
  );
  const cleanedParse = withoutEmptyParse(parse);
  if (cleanedParse) nextConfig.parse = cleanedParse;
  else delete nextConfig.parse;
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
