import type {
  Box,
  ManifestField,
  ManifestPage,
  ManifestRecord,
} from "@/api/types";
import { joinPath } from "@/lib/format";
import { cropUrl } from "@/lib/urls";

export function manifestRecords(
  payload: ManifestRecord[] | { docs: ManifestRecord[] } | null | undefined,
): ManifestRecord[] {
  if (!payload) return [];
  if (Array.isArray(payload)) return payload;
  return Array.isArray(payload.docs) ? payload.docs : [];
}

export function pageRecords(record: ManifestRecord): ManifestPage[] {
  if (Array.isArray(record.pages) && record.pages.length) {
    return [...record.pages].sort((a, b) => a.page - b.page);
  }
  const grouped = new Map<number, ManifestPage>();
  for (const field of record.fields ?? []) {
    const page = Number(field.page ?? 1);
    if (!grouped.has(page)) {
      grouped.set(page, {
        page,
        page_type: field.page_type ?? null,
        status: record.status ?? "masked",
        fields: [],
        warnings: [],
      });
    }
    grouped.get(page)?.fields?.push(field);
  }
  if (grouped.size) return [...grouped.values()].sort((a, b) => a.page - b.page);

  const count = Number(record.page_count ?? 0);
  return Array.from({ length: count }, (_, index) => ({
    page: index + 1,
    page_type: null,
    status: record.status ?? "unrecognized",
    fields: [],
    warnings: [],
  }));
}

export function allFields(record: ManifestRecord): ManifestField[] {
  if (Array.isArray(record.fields) && record.fields.length) return record.fields;
  return pageRecords(record).flatMap((page) => page.fields ?? []);
}

export function fieldPage(field: ManifestField): number {
  return Number(field.page ?? 1);
}

export function fieldBox(
  field: ManifestField,
  frame: "source" | "target" | "reference",
): number[] | null {
  const keys =
    frame === "source"
      ? ["box_source", "box_ref", "box_target", "box"]
      : frame === "target"
        ? // Never fall back to the reference/source box: a failed field has no
          // target-frame box and cropping the output there would show the
          // wrong part of the page.
          ["box_target"]
        : ["box_ref", "box_target", "box_source", "box"];
  for (const key of keys) {
    const value = field[key as keyof ManifestField];
    if (Array.isArray(value) && value.length === 4) return value;
  }
  return null;
}

export function beforeCropUrl(
  record: ManifestRecord,
  _out: string,
  field: ManifestField,
): string | null {
  const page = fieldPage(field);
  const pageCount = Number(record.page_count ?? 0);
  if (Number.isFinite(pageCount) && pageCount > 0 && page > pageCount) {
    // The field is pinned to a page the input does not have; cropping it
    // would only produce an image error.
    return null;
  }
  const pdf = record.input_path || record.input;
  const box = fieldBox(field, "source");
  return cropUrl(pdf, page, box);
}

export function afterCropUrl(
  record: ManifestRecord,
  out: string,
  field: ManifestField,
): string | null {
  const pdf = joinPath(out, record.output);
  const box = fieldBox(field, "target");
  return cropUrl(pdf, fieldPage(field), box);
}

export function reviewKey(
  out: string,
  record: ManifestRecord,
  field: ManifestField,
): string {
  const run = record.run_id ? `${record.run_id}.` : "";
  return `fauxform.web.reviewed.${out}.${run}${record.input}.${fieldPage(field)}.${field.name}`;
}

export function pageSize(
  page: ManifestPage,
  frame: "source" | "normalized",
): [number, number] {
  const preprocess = page.preprocess ?? {};
  if (frame === "source") {
    return [
      Number(preprocess.source_width ?? 612),
      Number(preprocess.source_height ?? 792),
    ];
  }
  return [
    Number(preprocess.normalized_width ?? 612),
    Number(preprocess.normalized_height ?? 792),
  ];
}

export type OverlayItem = {
  box: Box;
  label: string;
  color: string;
};

export function pageOverlayItems(
  page: ManifestPage,
  frame: "source" | "target",
): OverlayItem[] {
  const items: OverlayItem[] = [];
  for (const field of page.fields ?? []) {
    const raw = fieldBox(field, frame === "source" ? "source" : "target");
    if (!raw || raw.length !== 4) continue;
    items.push({
      box: [raw[0], raw[1], raw[2], raw[3]],
      label: field.name,
      color: colorForField(field),
    });
  }
  return items;
}

export function colorForField(field: ManifestField): string {
  const source = String(field.source ?? "");
  if (source === "runtime_parse") return "#d97706";
  if (source === "runtime_pii") return "#0f766e";
  if (source === "auto_pii") return "#7e22ce";
  return colorForStatus(field.status);
}

export function colorForStatus(status: string | null | undefined): string {
  const value = String(status || "");
  if (
    value.includes("verify-failed") ||
    value.includes("not-located") ||
    value.includes("anchor-missing") ||
    value.includes("outside-page") ||
    value.includes("overlay-missing") ||
    value.includes("degenerate-box") ||
    value.includes("page-not-present") ||
    value.includes("page-type-mismatch") ||
    value.includes("registration-failed") ||
    value.includes("masking-failed")
  ) {
    return "#c62828";
  }
  if (value.includes("signature") || value.includes("overlay")) return "#6a1b9a";
  if (value.includes("raster")) return "#ef6c00";
  if (value.includes("erased")) return "#1565c0";
  if (value.includes("replaced")) return "#2e7d32";
  return "#455a64";
}

export function recordLabel(record: ManifestRecord): string {
  return record.input || record.input_path || "document";
}

export function pageTypeLabel(page: ManifestPage): string {
  return page.page_type || "unrecognized";
}

/** Short human label for a page's dynamic parse record. */
export function pageParseLabel(page: ManifestPage): string {
  const parse = page.parse;
  if (!parse) return "";
  const action = parse.action ?? "redact_all";
  const style = parse.redaction_style ?? "bar";
  const detections = Number(parse.detections ?? 0);
  if (action === "redact_detected") {
    return `detect · ${style} · ${detections} span(s)`;
  }
  return `${action} · ${style}`;
}

export function pageNeedsReview(page: ManifestPage): boolean {
  const parse = page.parse;
  if (!parse) return false;
  return Boolean(
    parse.review_required ||
      parse.fallback ||
      parse.escalated ||
      parse.action === "redact_detected",
  );
}

export function recordNeedsReview(record: ManifestRecord): boolean {
  if (record.review_required) return true;
  return pageRecords(record).some(pageNeedsReview);
}

/** Where a manifest field row came from: manual config or runtime parse. */
export function fieldSourceLabel(field: ManifestField): string {
  const source = String(field.source ?? "manual");
  if (source === "runtime_parse") return "parse region";
  if (source === "runtime_pii") return "detected span";
  if (source === "auto_pii") return "accepted PII";
  return source;
}
