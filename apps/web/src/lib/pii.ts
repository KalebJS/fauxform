import type { ManifestRecord, PiiQueueRow } from "@/api/types";

/** Stable identity for a queued candidate across queue refetches. */
export function piiQueueKey(row: PiiQueueRow): string {
  const box = piiQueueBox(row);
  return [
    row.input ?? "",
    row.page,
    row.pii_type,
    row.text,
    box ? box.join(",") : "",
  ].join("|");
}

export function piiQueueBox(row: PiiQueueRow): number[] | null {
  for (const candidate of [row.box_source, row.box, row.box_target, row.box_ref]) {
    if (Array.isArray(candidate) && candidate.length === 4) return candidate;
  }
  return null;
}

export function piiQueuePdf(row: PiiQueueRow, records: ManifestRecord[]): string {
  if (row.input_path) return row.input_path;
  const record = records.find((item) => item.input === row.input);
  return record?.input_path || record?.input || row.input || "";
}

export function piiQueueConfig(records: ManifestRecord[]): string | null {
  const record = records.find((item) => Boolean(item.config));
  return record?.config ?? null;
}

export function piiQueueLabel(row: PiiQueueRow): string {
  return row.input || row.input_path || "document";
}
