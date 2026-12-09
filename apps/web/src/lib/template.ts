export type SequenceEntry = string | Record<string, unknown>;

export const RULE_CONDITION_KEYS = [
  "text_any",
  "text_all",
  "text_none",
  "regex",
] as const;

/** A recognition rule with no text/regex condition can never match anything. */
export function ruleHasCondition(rule: unknown): boolean {
  if (!rule || typeof rule !== "object") return false;
  const record = rule as Record<string, unknown>;
  return RULE_CONDITION_KEYS.some((key) => {
    const value = record[key];
    return Array.isArray(value) && value.length > 0;
  });
}

export type SequenceRow = {
  pageType: string;
  repeat: boolean;
  optional: boolean;
};

export function sequenceRow(entry: SequenceEntry): SequenceRow {
  if (typeof entry === "string") {
    return { pageType: entry, repeat: false, optional: false };
  }
  return {
    pageType: String(entry.page_type ?? ""),
    repeat: Boolean(entry.repeat),
    optional: Boolean(entry.optional),
  };
}

/**
 * Keep simple entries as strings and only emit a mapping when a flag is set.
 * Unknown keys on an edited mapping are preserved.
 */
export function sequenceEntry(
  entry: SequenceEntry,
  patch: Partial<SequenceRow>,
): SequenceEntry {
  const base: Record<string, unknown> =
    typeof entry === "string" ? { page_type: entry } : { ...entry };
  const next: Record<string, unknown> = {
    ...base,
    ...(patch.pageType !== undefined ? { page_type: patch.pageType } : {}),
    ...(patch.repeat !== undefined ? { repeat: patch.repeat } : {}),
    ...(patch.optional !== undefined ? { optional: patch.optional } : {}),
  };
  if (!next.repeat) delete next.repeat;
  if (!next.optional) delete next.optional;
  const keys = Object.keys(next);
  if (keys.length === 1 && keys[0] === "page_type") return String(next.page_type);
  return next;
}

export function pageMapEntries(
  pageMap: Record<string, unknown> | undefined,
): Array<[number, string]> {
  return Object.entries(pageMap ?? {})
    .map(([page, pageType]) => [Number(page), String(pageType)] as [number, string])
    .filter(([page]) => Number.isFinite(page) && page >= 1)
    .sort((a, b) => a[0] - b[0]);
}

export function pageMapObject(entries: Array<[number, string]>): Record<string, string> {
  const result: Record<string, string> = {};
  for (const [page, pageType] of entries) {
    result[String(page)] = pageType;
  }
  return result;
}

/** One value per line; blank lines are ignored. */
export function parseLines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

export function joinLines(values: unknown): string {
  if (!Array.isArray(values)) return "";
  return values.map((value) => String(value)).join("\n");
}
