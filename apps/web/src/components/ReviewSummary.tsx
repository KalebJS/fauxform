import { useMemo } from "react";
import { AlertTriangle, FileCheck2, Files, ScanLine } from "lucide-react";

import type { ManifestRecord } from "@/api/types";
import { Badge, Stat } from "@/components/ui";
import { allFields, pageRecords } from "@/lib/manifest";
import { statusTone } from "@/lib/format";

type ReviewSummaryProps = {
  records: ManifestRecord[];
};

function recordVerified(record: ManifestRecord): boolean | null {
  if (record.verify && typeof record.verify.ok === "boolean") return record.verify.ok;
  const checks = pageRecords(record)
    .map((page) => page.verify)
    .filter((verify): verify is NonNullable<typeof verify> => Boolean(verify));
  if (!checks.length) return null;
  return checks.every((verify) => verify.ok !== false);
}

export function ReviewSummary({ records }: ReviewSummaryProps) {
  const summary = useMemo(() => {
    const statuses = new Map<string, number>();
    let pages = 0;
    let fields = 0;
    let unmatched = 0;
    let warnings = 0;
    let pageTypeWarnings = 0;
    let failedDocs = 0;
    let verifyOk = 0;
    let verifyFailed = 0;
    let verifyUnknown = 0;

    for (const record of records) {
      if (record.error) failedDocs += 1;
      const pageRows = pageRecords(record);
      pages += pageRows.length;
      fields += allFields(record).length;
      // Manifest v2 stores the deduped union at the document level while
      // pages keep their own copies. Count unique strings per document.
      const recordWarnings = new Set<string>(record.warnings ?? []);
      for (const page of pageRows) {
        for (const warning of page.warnings ?? []) recordWarnings.add(warning);
      }
      warnings += recordWarnings.size;
      pageTypeWarnings += [...recordWarnings].filter((warning) =>
        warning.includes("has configured fields but no page"),
      ).length;
      unmatched += pageRows.filter((page) => !page.page_type).length;

      const verified = recordVerified(record);
      if (verified === true) verifyOk += 1;
      else if (verified === false) verifyFailed += 1;
      else verifyUnknown += 1;

      for (const field of allFields(record)) {
        const status = String(field.status ?? "unknown");
        statuses.set(status, (statuses.get(status) ?? 0) + 1);
      }
    }

    return {
      pages,
      fields,
      unmatched,
      warnings,
      pageTypeWarnings,
      failedDocs,
      verifyOk,
      verifyFailed,
      verifyUnknown,
      statuses: [...statuses.entries()].sort((a, b) => b[1] - a[1]),
    };
  }, [records]);

  if (!records.length) return null;

  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
      <Stat
        label="Documents"
        value={
          <span className="inline-flex items-center gap-1.5">
            <Files className="h-4 w-4 text-muted" />
            {records.length}
            {summary.failedDocs ? (
              <Badge tone="bad">{summary.failedDocs} error(s)</Badge>
            ) : null}
          </span>
        }
      />
      <Stat label="Pages / fields" value={`${summary.pages} / ${summary.fields}`} />
      <Stat
        label="Verification"
        value={
          <span className="inline-flex items-center gap-1.5">
            <FileCheck2 className="h-4 w-4 text-muted" />
            {summary.verifyOk} / {summary.verifyOk + summary.verifyFailed}
            {summary.verifyFailed ? (
              <Badge tone="bad">{summary.verifyFailed} failed</Badge>
            ) : summary.verifyUnknown ? (
              <Badge>{summary.verifyUnknown} unchecked</Badge>
            ) : null}
          </span>
        }
      />
      <Stat
        label="Unmatched pages"
        value={
          <span className="inline-flex items-center gap-1.5">
            <ScanLine className="h-4 w-4 text-muted" />
            {summary.unmatched}
          </span>
        }
      />
      <Stat
        label="Warnings"
        value={
          <span className="inline-flex items-center gap-1.5">
            <AlertTriangle className="h-4 w-4 text-muted" />
            {summary.warnings}
            {summary.pageTypeWarnings ? (
              <Badge tone="warn">
                {summary.pageTypeWarnings} page type
                {summary.pageTypeWarnings === 1 ? "" : "s"} missing
              </Badge>
            ) : null}
          </span>
        }
      />
      {summary.statuses.length ? (
        <div className="sm:col-span-2 xl:col-span-5">
          <div className="flex flex-wrap items-center gap-1.5 rounded-md border border-line bg-panel px-3 py-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Field status
            </span>
            {summary.statuses.map(([status, count]) => (
              <Badge key={status} tone={statusTone(status)}>
                {status} · {count}
              </Badge>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
