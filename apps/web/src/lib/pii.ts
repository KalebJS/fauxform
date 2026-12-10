import type { ManifestRecord, PiiCandidate, PiiQueueRow } from "@/api/types";

/** Stable identity for a candidate within one scan result. */
export function piiCandidateKey(candidate: PiiCandidate): string {
  const box = [
    candidate.box_ref,
    candidate.box_source,
    candidate.box_target,
    candidate.box,
  ].find((value) => Array.isArray(value) && value.length === 4);
  return [
    candidate.page,
    candidate.pii_type,
    candidate.text,
    box ? box.join(",") : "",
  ].join("|");
}

/** Stable identity for a queued candidate across queue refetches. */
export function piiQueueKey(row: PiiQueueRow, out?: string | null): string {
  const box = piiQueueBox(row);
  return [
    out ?? "",
    row.run_id ?? "",
    row.config ?? "",
    row.output ?? "",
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

export function piiQueueConfig(
  row: PiiQueueRow,
  records: ManifestRecord[] = [],
): string | null {
  if (row.config) return row.config;
  const record =
    records.find((item) => Boolean(row.run_id) && item.run_id === row.run_id) ??
    records.find(
      (item) => Boolean(row.input_path) && item.input_path === row.input_path,
    ) ??
    records.find(
      (item) =>
        item.input === row.input &&
        (row.output ? item.output === row.output : true),
    ) ??
    records.find((item) => item.input === row.input);
  return record?.config ?? null;
}

/**
 * Normalize a config path for comparison.
 *
 * The API reports absolute paths, but manifests may contain paths written by
 * an older server (relative, `./`-prefixed or with redundant separators).
 * The browser cannot resolve symlinks or relative paths against the server
 * cwd, so only lexical normalization is possible here.
 */
export function normalizeConfigPath(path: string | null | undefined): string | null {
  if (!path) return null;
  const normalized = path.replace(/\\/g, "/");
  const absolute = normalized.startsWith("/");
  const parts: string[] = [];
  for (const part of normalized.split("/")) {
    if (!part || part === ".") continue;
    if (part === "..") {
      if (parts.length && parts[parts.length - 1] !== "..") parts.pop();
      else if (!absolute) parts.push("..");
      continue;
    }
    parts.push(part);
  }
  return (absolute ? "/" : "") + parts.join("/");
}

export function sameConfigPath(
  left: string | null | undefined,
  right: string | null | undefined,
): boolean {
  const normalizedLeft = normalizeConfigPath(left);
  const normalizedRight = normalizeConfigPath(right);
  return normalizedLeft != null && normalizedLeft === normalizedRight;
}

export function piiQueueLabel(row: PiiQueueRow): string {
  return row.input || row.input_path || "document";
}
