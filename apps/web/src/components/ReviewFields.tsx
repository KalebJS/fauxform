import { useMemo, useState } from "react";
import { ImageOff, ListChecks } from "lucide-react";

import type { ManifestField, ManifestPage, ManifestRecord } from "@/api/types";
import { Lightbox } from "@/components/Lightbox";
import {
  Badge,
  Checkbox,
  EmptyState,
  Select,
} from "@/components/ui";
import { formatNumber, statusTone } from "@/lib/format";
import {
  afterCropUrl,
  allFields,
  beforeCropUrl,
  fieldSourceLabel,
  pageNeedsReview,
  pageRecords,
  recordLabel,
  reviewKey,
} from "@/lib/manifest";
import { isReviewed, setReviewed } from "@/lib/storage";

type ReviewFieldsProps = {
  records: ManifestRecord[];
  out: string;
};

type Row = {
  record: ManifestRecord;
  recordIndex: number;
  field: ManifestField;
};

type LightboxState = {
  src: string;
  title: string;
  meta: unknown;
};

export function ReviewFields({ records, out }: ReviewFieldsProps) {
  const [docFilter, setDocFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [hideReviewed, setHideReviewed] = useState(false);
  const [reviewedTick, setReviewedTick] = useState(0);
  const [lightbox, setLightbox] = useState<LightboxState | null>(null);

  const rows = useMemo<Row[]>(
    () =>
      records.flatMap((record, recordIndex) =>
        allFields(record).map((field) => ({ record, recordIndex, field })),
      ),
    [records],
  );

  const parseByPage = useMemo(() => {
    const map = new Map<string, ManifestPage>();
    records.forEach((record, recordIndex) => {
      for (const page of pageRecords(record)) {
        map.set(`${recordIndex}|${page.page}`, page);
      }
    });
    return map;
  }, [records]);

  const statuses = useMemo(() => {
    const found = new Set<string>();
    rows.forEach((row) => {
      if (row.field.status) found.add(String(row.field.status));
    });
    return [...found].sort();
  }, [rows]);

  const sources = useMemo(() => {
    const found = new Set<string>();
    rows.forEach((row) => found.add(String(row.field.source ?? "manual")));
    return [...found].sort();
  }, [rows]);

  const reviewedCount = useMemo(
    () => rows.filter((row) => isReviewed(reviewKey(out, row.record, row.field))).length,
    [out, reviewedTick, rows],
  );

  const visibleRows = useMemo(() => {
    return rows.filter((row) => {
      if (docFilter !== "all" && String(row.recordIndex) !== docFilter) return false;
      if (statusFilter !== "all" && String(row.field.status ?? "") !== statusFilter) return false;
      if (
        sourceFilter !== "all" &&
        String(row.field.source ?? "manual") !== sourceFilter
      ) {
        return false;
      }
      if (hideReviewed && isReviewed(reviewKey(out, row.record, row.field))) return false;
      return true;
    });
  }, [docFilter, hideReviewed, out, reviewedTick, rows, sourceFilter, statusFilter]);

  const toggleReviewed = (row: Row, checked: boolean) => {
    setReviewed(reviewKey(out, row.record, row.field), checked);
    setReviewedTick((value) => value + 1);
  };

  const failed = records.filter((record) => record.error);

  if (!rows.length) {
    return (
      <EmptyState
        icon={<ListChecks className="h-6 w-6" />}
        title="No field rows in this manifest"
        description="Run a batch with at least one field, or choose a different output directory."
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {failed.length ? (
        <div className="rounded-lg border border-bad/20 bg-bad-soft px-3 py-2 text-[11px] text-bad">
          <div className="font-semibold">{failed.length} document error(s)</div>
          {failed.map((record, index) => (
            <div key={index} className="mt-0.5 break-words">
              {recordLabel(record)}: {record.error}
            </div>
          ))}
        </div>
      ) : null}

      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Document
          <Select
            className="w-56"
            value={docFilter}
            onChange={(event) => setDocFilter(event.target.value)}
          >
            <option value="all">All documents</option>
            {records.map((record, index) => (
              <option key={`${record.input}-${index}`} value={String(index)}>
                {recordLabel(record)}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Status
          <Select
            className="w-48"
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
          >
            <option value="all">All statuses</option>
            {statuses.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Source
          <Select
            className="w-48"
            value={sourceFilter}
            onChange={(event) => setSourceFilter(event.target.value)}
          >
            <option value="all">All sources</option>
            {sources.map((source) => (
              <option key={source} value={source}>
                {source}
              </option>
            ))}
          </Select>
        </label>
        <Checkbox
          label="Hide reviewed"
          checked={hideReviewed}
          onChange={setHideReviewed}
          className="pb-1.5"
        />
        <div className="ml-auto pb-1.5 text-[11px] text-muted">
          <span className="font-semibold text-ink">
            {reviewedCount} / {rows.length}
          </span>{" "}
          reviewed
        </div>
      </div>

      <div className="overflow-auto rounded-lg border border-line bg-panel">
        <table className="w-full min-w-[1040px] border-collapse text-[11px]">
          <thead className="bg-slate-50 text-left text-[10px] uppercase tracking-wide text-muted">
            <tr>
              <th className="px-2 py-2">Ok</th>
              <th className="px-2 py-2">Document</th>
              <th className="px-2 py-2">Page</th>
              <th className="px-2 py-2">Field</th>
              <th className="px-2 py-2">Status</th>
              <th className="px-2 py-2">Before</th>
              <th className="px-2 py-2">After</th>
              <th className="px-2 py-2">Old → New</th>
              <th className="px-2 py-2">Anchor</th>
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((row) => {
              const before = beforeCropUrl(row.record, out, row.field);
              const after = afterCropUrl(row.record, out, row.field);
              const key = reviewKey(out, row.record, row.field);
              const reviewed = isReviewed(key);
              const page = parseByPage.get(
                `${row.recordIndex}|${row.field.page}`,
              );
              const source = String(row.field.source ?? "manual");
              return (
                <tr key={`${row.record.input}-${row.field.page}-${row.field.name}-${row.recordIndex}`} className="border-t border-line align-top">
                  <td className="px-2 py-2">
                    <Checkbox
                      label=""
                      ariaLabel={`Mark ${row.field.name} reviewed`}
                      checked={reviewed}
                      onChange={(checked) => toggleReviewed(row, checked)}
                    />
                  </td>
                  <td className="max-w-[180px] px-2 py-2">
                    <div className="truncate font-medium" title={row.record.input}>
                      {recordLabel(row.record)}
                    </div>
                    {page && pageNeedsReview(page) ? (
                      <div className="mt-0.5">
                        <Badge tone={page.parse?.fallback ? "bad" : "warn"}>
                          {page.parse?.fallback
                            ? "fallback"
                            : page.parse?.escalated
                              ? "escalated"
                              : "review"}
                        </Badge>
                      </div>
                    ) : null}
                    {row.record.warnings?.length ? (
                      <div className="mt-0.5 text-[10px] text-warn" title={row.record.warnings.join("\n")}>
                        {row.record.warnings.length} warning(s)
                      </div>
                    ) : null}
                  </td>
                  <td className="px-2 py-2 tabular-nums">{row.field.page}</td>
                  <td className="px-2 py-2">
                    <div className="font-medium">{row.field.name}</div>
                    <div className="text-[10px] text-muted">
                      {row.field.kind}
                      {row.field.page_type ? ` · ${row.field.page_type}` : ""}
                    </div>
                    {source !== "manual" ? (
                      <div className="mt-1 flex flex-wrap gap-1">
                        <Badge tone={source === "runtime_pii" ? "info" : "purple"}>
                          {fieldSourceLabel(row.field)}
                        </Badge>
                        {row.field.redaction_style ? (
                          <Badge>{row.field.redaction_style}</Badge>
                        ) : null}
                        {row.field.pii_type ? (
                          <Badge tone="purple">{row.field.pii_type}</Badge>
                        ) : null}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-2 py-2">
                    {row.field.status ? (
                      <Badge tone={statusTone(row.field.status)}>{row.field.status}</Badge>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-2">
                    {before ? (
                      <button
                        type="button"
                        onClick={() =>
                          setLightbox({
                            src: before,
                            title: `${row.field.name} · before`,
                            meta: { record: row.record.input, field: row.field },
                          })
                        }
                      >
                        <img
                          src={before}
                          alt={`${row.field.name} before`}
                          loading="lazy"
                          className="max-h-16 max-w-44 rounded border border-line bg-white"
                        />
                      </button>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-muted">
                        <ImageOff className="h-3 w-3" /> —
                      </span>
                    )}
                  </td>
                  <td className="px-2 py-2">
                    {after ? (
                      <button
                        type="button"
                        onClick={() =>
                          setLightbox({
                            src: after,
                            title: `${row.field.name} · after`,
                            meta: { record: row.record.input, output: row.record.output, field: row.field },
                          })
                        }
                      >
                        <img
                          src={after}
                          alt={`${row.field.name} after`}
                          loading="lazy"
                          className="max-h-16 max-w-44 rounded border border-line bg-white"
                        />
                      </button>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-muted">
                        <ImageOff className="h-3 w-3" /> —
                      </span>
                    )}
                  </td>
                  <td className="max-w-[260px] px-2 py-2">
                    <div className="truncate font-mono text-[10px] text-slate-600" title={row.field.old_text ?? ""}>
                      {row.field.old_text || "(empty)"}
                    </div>
                    <div className="truncate font-mono text-[10px] text-ink" title={row.field.new_text ?? ""}>
                      → {row.field.new_text || "(blank)"}
                    </div>
                  </td>
                  <td className="px-2 py-2 tabular-nums">
                    {row.field.anchor_score == null
                      ? "—"
                      : formatNumber(row.field.anchor_score, 3)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!visibleRows.length ? (
          <div className="px-4 py-8 text-center text-xs text-muted">
            No rows match the current filters.
          </div>
        ) : null}
      </div>

      {lightbox ? (
        <Lightbox
          src={lightbox.src}
          title={lightbox.title}
          meta={lightbox.meta}
          onClose={() => setLightbox(null)}
        />
      ) : null}
    </div>
  );
}
