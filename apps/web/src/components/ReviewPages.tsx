import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckSquare, FileSearch } from "lucide-react";

import type { ManifestRecord } from "@/api/types";
import { PageOverlay } from "@/components/PageOverlay";
import { Badge, Card, CardHeader, Checkbox, EmptyState, Stat } from "@/components/ui";
import {
  formatNumber,
  formatPct,
  joinPath,
  statusTone,
} from "@/lib/format";
import {
  pageNeedsReview,
  pageOverlayItems,
  pageParseLabel,
  pageRecords,
  pageSize,
  pageTypeLabel,
  recordLabel,
} from "@/lib/manifest";
import { pageUrl } from "@/lib/urls";

type ReviewPagesProps = {
  records: ManifestRecord[];
  out: string;
  docIndex: number;
  onDocChange: (index: number) => void;
};

function firstPageIndex(pages: ReturnType<typeof pageRecords>): number {
  const index = pages.findIndex((page) => (page.fields?.length ?? 0) > 0);
  return index >= 0 ? index : 0;
}

export function ReviewPages({ records, out, docIndex, onDocChange }: ReviewPagesProps) {
  const record = records[docIndex] ?? records[0];
  const pages = useMemo(() => (record ? pageRecords(record) : []), [record]);
  const [pageIndex, setPageIndex] = useState(0);
  const [highlight, setHighlight] = useState(-1);
  const [showBoxes, setShowBoxes] = useState(true);
  const [showLabels, setShowLabels] = useState(false);
  const [onlyReview, setOnlyReview] = useState(false);

  const shownPages = useMemo(
    () => (onlyReview ? pages.filter(pageNeedsReview) : pages),
    [onlyReview, pages],
  );

  useEffect(() => {
    setPageIndex(firstPageIndex(shownPages));
    setHighlight(-1);
  }, [shownPages, record]);

  if (!record || !pages.length) {
    return (
      <EmptyState
        icon={<FileSearch className="h-6 w-6" />}
        title="No page records"
        description="This manifest has no page data. Choose another output directory or run a batch."
      />
    );
  }

  if (!shownPages.length) {
    return (
      <EmptyState
        icon={<FileSearch className="h-6 w-6" />}
        title="No pages need review"
        description="No page in this document has a fallback, escalation or dynamic detection flag. Turn off the review filter to inspect every page."
        action={
          <button
            type="button"
            className="rounded-md border border-line bg-panel px-2.5 py-1 text-xs font-medium"
            onClick={() => setOnlyReview(false)}
          >
            Show all pages
          </button>
        }
      />
    );
  }

  const page = shownPages[Math.min(pageIndex, shownPages.length - 1)];
  const beforePdf = record.input_path || record.input;
  const afterPdf = record.output ? joinPath(out, record.output) : "";
  const beforeSrc = beforePdf ? pageUrl(beforePdf, page.page, 150) : "";
  const afterSrc = afterPdf ? pageUrl(afterPdf, page.page, 150) : "";
  const sourceItems = pageOverlayItems(page, "source");
  const targetItems = pageOverlayItems(page, "target");
  const [sourceWidth, sourceHeight] = pageSize(page, "source");
  const [targetWidth, targetHeight] = pageSize(page, "normalized");
  const verify = page.verify;
  const registration = page.registration;
  const recognition = page.recognition;
  const warnings = [
    ...new Set([
      ...(record.warnings ?? []),
      ...(page.warnings ?? []),
      ...(registration?.warning ? [registration.warning] : []),
    ]),
  ];

  return (
    <div className="grid gap-3 lg:grid-cols-[250px_minmax(0,1fr)]">
      <div className="flex flex-col gap-3">
        <Card>
          <CardHeader title="Documents" />
          <div className="flex flex-col gap-1 p-2">
            {records.map((item, index) => (
              <button
                key={`${item.input}-${index}`}
                type="button"
                onClick={() => onDocChange(index)}
                className={`rounded-md border px-2 py-1.5 text-left text-[11px] transition ${
                  index === docIndex
                    ? "border-accent bg-accent-soft"
                    : "border-transparent bg-slate-50 hover:border-line hover:bg-white"
                }`}
              >
                <div className="truncate font-semibold">{recordLabel(item)}</div>
                <div className="text-[10px] text-muted">
                  {item.page_count ?? pageRecords(item).length} page(s) · {item.status ?? "done"}
                </div>
              </button>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Pages"
            actions={
              <Checkbox
                label="Needs review"
                ariaLabel="Only pages needing review"
                checked={onlyReview}
                onChange={setOnlyReview}
              />
            }
          />
          <div className="flex flex-col gap-1 p-2">
            {shownPages.map((item, index) => (
              <button
                key={item.page}
                type="button"
                onClick={() => {
                  setPageIndex(index);
                  setHighlight(-1);
                }}
                className={`rounded-md border px-2 py-1.5 text-left text-[11px] transition ${
                  index === pageIndex
                    ? "border-accent bg-accent-soft"
                    : "border-transparent bg-slate-50 hover:border-line hover:bg-white"
                }`}
              >
                <div className="flex items-center gap-1.5">
                  <span className="font-bold text-accent">{item.page}</span>
                  <span className="min-w-0 flex-1 truncate">{pageTypeLabel(item)}</span>
                  <Badge tone={statusTone(item.status)}>{item.status ?? "—"}</Badge>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[10px] text-muted">
                  {(item.fields?.length ?? 0)} field(s)
                  {item.verify?.status ? ` · verify ${item.verify.status}` : ""}
                  {item.parse ? <Badge tone="warn">{item.parse.action ?? "dynamic"}</Badge> : null}
                  {item.parse?.fallback ? <Badge tone="bad">fallback</Badge> : null}
                  {item.parse?.escalated ? <Badge tone="warn">escalated</Badge> : null}
                </div>
              </button>
            ))}
          </div>
        </Card>
      </div>

      <div className="flex min-w-0 flex-col gap-3">
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold">
                  Page {page.page} · {pageTypeLabel(page)}
                </h2>
                <Badge tone={statusTone(page.status)}>{page.status ?? "—"}</Badge>
                {verify?.status ? <Badge tone={statusTone(verify.status)}>verify {verify.status}</Badge> : null}
                {page.parse ? (
                  <Badge tone="warn">{page.parse.action ?? "dynamic"}</Badge>
                ) : null}
                {page.parse?.fallback ? <Badge tone="bad">fallback</Badge> : null}
                {page.parse?.escalated ? <Badge tone="warn">escalated</Badge> : null}
                {page.parse?.review_required ? <Badge tone="warn">review</Badge> : null}
              </div>
              <div className="mt-0.5 truncate text-[11px] text-muted">
                {record.input} · {record.fields?.length ?? 0} flattened field(s)
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 px-4 pb-3 xl:grid-cols-3">
            <Stat
              label="Recognition"
              value={`${recognition?.method ?? "—"} · conf ${formatNumber(recognition?.confidence, 2)}`}
            />
            <Stat label="Reference page" value={page.reference_page == null ? "—" : `p${page.reference_page}`} />
            <Stat
              label="Registration"
              value={
                registration
                  ? `${registration.method ?? "—"} · ${formatPct(registration.inlier_ratio, 1)} inliers`
                  : "not registered"
              }
            />
            <Stat
              label="Scale / angle"
              value={
                registration
                  ? `${formatNumber(registration.scale, 4)} · ${formatNumber(registration.angle_deg, 2)}°`
                  : "—"
              }
            />
            <Stat
              label="Deskew"
              value={page.deskew ? `${page.deskew.mode ?? "—"} · ${formatNumber(page.deskew.angle_deg, 2)}°` : "none"}
            />
            <Stat
              label="Verification"
              value={
                verify
                  ? `${verify.ok === false ? "verification failed" : verify.old_removed === false ? "old text remains" : "old text removed"} · outside ${formatPct(verify.changed_outside_fields, 3)}`
                  : "—"
              }
            />
            <Stat
              label="Parse"
              value={
                page.parse
                  ? `${pageParseLabel(page)}${page.parse.review_required ? " · review" : ""}`
                  : "static fields only"
              }
            />
          </div>

          {page.parse?.fallback ? (
            <div className="mx-4 mb-3 rounded-md border border-bad/30 bg-bad-soft px-3 py-2 text-[11px] leading-5 text-bad">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-3.5 w-3.5" />
                Dynamic fallback page
              </div>
              Recognition could not route this page, so the whole page (or configured
              fallback region) was redacted. A static page whose recognition failed is
              destroyed by design; inspect the output before delivery.
            </div>
          ) : null}

          {page.parse?.escalated ? (
            <div className="mx-4 mb-3 rounded-md border border-warn/30 bg-warn-soft px-3 py-2 text-[11px] leading-5 text-warn">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-3.5 w-3.5" />
                Escalated to full-region redaction
              </div>
              {page.parse.escalation_reason ?? "Detection was replaced by a region bar."}
            </div>
          ) : null}

          {warnings.length ? (
            <div className="mx-4 mb-3 rounded-md border border-warn/30 bg-warn-soft px-3 py-2 text-[11px] leading-5 text-warn">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-3.5 w-3.5" />
                Page warnings
              </div>
              {warnings.map((warning, index) => (
                <div key={index}>• {warning}</div>
              ))}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-4 border-t border-line px-4 py-2 text-[11px] text-muted">
            <Checkbox label="Boxes" checked={showBoxes} onChange={setShowBoxes} />
            <Checkbox label="Field labels" checked={showLabels} onChange={setShowLabels} />
            <span>
              {showBoxes || showLabels
                ? "Click a field row to highlight its box."
                : "Clean page view — turn boxes or labels back on to inspect fields."}
            </span>
          </div>

          <div className="grid gap-3 p-4 md:grid-cols-2">
            <figure className="m-0 overflow-hidden rounded-lg border border-line">
              <figcaption className="border-b border-line px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                Before
              </figcaption>
              <PageOverlay
                src={beforeSrc}
                items={sourceItems}
                widthPt={sourceWidth}
                heightPt={sourceHeight}
                selected={highlight}
                showBoxes={showBoxes}
                showLabels={showLabels}
                alt="Before page"
              />
            </figure>
            <figure className="m-0 overflow-hidden rounded-lg border border-line">
              <figcaption className="border-b border-line px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                After
              </figcaption>
              <PageOverlay
                src={afterSrc}
                items={targetItems}
                widthPt={targetWidth}
                heightPt={targetHeight}
                selected={highlight}
                showBoxes={showBoxes}
                showLabels={showLabels}
                alt="After page"
              />
            </figure>
          </div>
        </Card>

        <Card>
          <CardHeader title="Fields" description="Masked fields on this page." />
          <div className="overflow-auto">
            <table className="w-full border-collapse text-[11px]">
              <thead className="bg-slate-50 text-left text-[10px] uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-3 py-2">Field</th>
                  <th className="px-3 py-2">Kind</th>
                  <th className="px-3 py-2">Source</th>
                  <th className="px-3 py-2">Redaction</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Old → New</th>
                  <th className="px-3 py-2">Anchor</th>
                </tr>
              </thead>
              <tbody>
                {(page.fields ?? []).map((field, index) => (
                  <tr
                    key={`${field.name}-${index}`}
                    className={`cursor-pointer border-t border-line align-top hover:bg-slate-50 ${
                      index === highlight ? "bg-accent-soft" : ""
                    }`}
                    onClick={() => setHighlight(index)}
                  >
                    <td className="px-3 py-2 font-medium">{field.name}</td>
                    <td className="px-3 py-2">{field.kind}</td>
                    <td className="px-3 py-2">
                      <Badge tone={field.source === "runtime_pii" ? "info" : field.source === "runtime_parse" ? "warn" : "neutral"}>
                        {field.source ?? "manual"}
                      </Badge>
                    </td>
                    <td className="px-3 py-2">{field.redaction_style ?? "erase"}</td>
                    <td className="px-3 py-2">
                      <Badge tone={statusTone(field.status)}>{field.status ?? "—"}</Badge>
                    </td>
                    <td className="max-w-[360px] px-3 py-2">
                      <div className="truncate font-mono text-[10px]" title={field.old_text ?? ""}>
                        {field.old_text || "(empty)"}
                      </div>
                      <div className="truncate font-mono text-[10px]" title={field.new_text ?? ""}>
                        → {field.new_text || "(blank)"}
                      </div>
                    </td>
                    <td className="px-3 py-2 tabular-nums">
                      {field.anchor_score == null ? "—" : formatNumber(field.anchor_score, 3)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!(page.fields?.length) ? (
              <div className="flex items-center gap-2 px-4 py-6 text-xs text-muted">
                <CheckSquare className="h-4 w-4" />
                No fields on this page.
              </div>
            ) : null}
          </div>
          <details className="border-t border-line px-4 py-2">
            <summary className="cursor-pointer text-[11px] text-muted">Raw page manifest</summary>
            <pre className="mt-2 max-h-80 overflow-auto rounded-md bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
              {JSON.stringify(page, null, 2)}
            </pre>
          </details>
        </Card>
      </div>
    </div>
  );
}
