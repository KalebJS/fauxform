import { Link, useSearch } from "@tanstack/react-router";
import { ArrowRight, FileSearch, LayoutTemplate } from "lucide-react";

import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  InlineCode,
  Stat,
} from "@/components/ui";
import { basename } from "@/lib/format";
import { pageUrl } from "@/lib/urls";
import { useConfig } from "@/state/config";
import type { RecognitionConfig } from "@/api/types";

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((entry) => String(entry));
}

function ruleRows(recognition: RecognitionConfig | undefined) {
  return Array.isArray(recognition?.rules) ? recognition.rules : [];
}

function sequenceRows(recognition: RecognitionConfig | undefined) {
  return Array.isArray(recognition?.sequence) ? recognition.sequence : [];
}

function preprocessValue(config: ReturnType<typeof useConfig>, key: string, fallback: string) {
  const raw = config.raw?.preprocess as Record<string, unknown> | undefined;
  const value = raw?.[key];
  if (value === undefined || value === null) return fallback;
  return String(value);
}

export function TemplateStep() {
  const config = useConfig();
  const search = useSearch({ from: "/template" });
  const reference = search.pdf || String(config.raw?.reference?.pdf ?? "");

  if (!config.raw) {
    return (
      <EmptyState
        icon={<LayoutTemplate className="h-7 w-7" />}
        title="No template loaded"
        description="Open a config in the Document step to inspect its page types, recognition rules and preprocessing."
        action={
          <Link
            to="/document"
            search={search}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3 text-sm font-medium text-white hover:bg-blue-700"
          >
            Go to Document
          </Link>
        }
      />
    );
  }

  const recognition = config.raw.recognition;
  const defaults = config.raw.defaults ?? {};
  const rules = ruleRows(recognition);
  const sequence = sequenceRows(recognition);
  const pageMap = recognition?.page_map ?? {};

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-3">
      <div className="grid gap-3 md:grid-cols-3">
        <Stat label="Config" value={`${config.raw.name || "untitled"} · v${config.raw.version ?? 1}`} />
        <Stat label="Reference PDF" value={basename(reference) || "—"} />
        <Stat
          label="Routing"
          value={`${config.pageTypes.length} page type(s) · ${rules.length} rule(s) · ${sequence.length} step(s)`}
        />
      </div>

      <Card>
        <CardHeader
          title="Page types"
          description="Reference pages and their field counts. These drive v2 field routing."
        />
        <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
          {config.pageTypes.map(([pageType, page]) => {
            const typed = config.fields.filter((field) =>
              field.page_type ? field.page_type === pageType : false,
            );
            const legacy = config.fields.filter(
              (field) => !field.page_type && Number(field.page ?? 0) === page,
            );
            const fields = config.isV2 ? typed : legacy;
            return (
              <div
                key={pageType}
                className="overflow-hidden rounded-lg border border-line bg-panel"
              >
                <div className="aspect-[8.5/11] overflow-hidden bg-slate-100">
                  {reference ? (
                    <img
                      src={pageUrl(reference, page, 80)}
                      alt={`${pageType} reference page`}
                      loading="lazy"
                      className="h-full w-full object-contain"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-muted">
                      No reference PDF
                    </div>
                  )}
                </div>
                <div className="flex flex-col gap-2 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="truncate text-sm font-semibold">{pageType}</div>
                    <Badge>p{page}</Badge>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    <Badge tone={fields.length ? "ok" : "warn"}>{fields.length} fields</Badge>
                    {config.isV2 && legacy.length ? (
                      <Badge tone="warn">{legacy.length} untyped legacy fields</Badge>
                    ) : null}
                  </div>
                  <Link
                    to="/fields"
                    search={{ ...search, pageType, page }}
                    className="mt-1 inline-flex h-8 items-center justify-center gap-1 rounded-md border border-line bg-panel text-xs font-medium hover:bg-slate-50"
                  >
                    Annotate fields
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      </Card>

      <div className="grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Recognition"
            description="Read-only in the alpha. Edit rules and sequence in YAML."
          />
          <div className="flex flex-col gap-3 p-4">
            <div className="grid grid-cols-2 gap-2">
              <Stat label="OCR" value={recognition?.ocr ?? "auto"} />
              <Stat label="Engine" value={recognition?.ocr_engine ?? "auto"} />
              <Stat label="Min chars" value={String(recognition?.ocr_min_chars ?? 20)} />
              <Stat label="Min confidence" value={String(recognition?.min_confidence ?? 0.6)} />
            </div>

            <div>
              <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                Rules
              </div>
              {rules.length ? (
                <div className="flex flex-col gap-1.5">
                  {rules.map((rule, index) => {
                    const pageType = String(rule.page_type ?? "?");
                    const groups = [
                      ["any", stringList(rule.text_any)],
                      ["all", stringList(rule.text_all)],
                      ["none", stringList(rule.text_none)],
                      ["regex", stringList(rule.regex)],
                    ].filter(([, values]) => values.length);
                    return (
                      <div key={index} className="rounded-md border border-line px-2.5 py-2 text-[11px]">
                        <div className="mb-1 flex items-center gap-1.5">
                          <Badge tone="info">{pageType}</Badge>
                          <span className="text-muted">rule {index + 1}</span>
                        </div>
                        {groups.map(([label, values]) => (
                          <div key={String(label)} className="flex gap-1.5 py-0.5">
                            <span className="w-9 shrink-0 text-muted">{String(label)}</span>
                            <span className="min-w-0 break-words text-slate-700">
                              {(values as string[]).join(", ")}
                            </span>
                          </div>
                        ))}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="text-[11px] text-muted">No text rules.</div>
              )}
            </div>

            <div>
              <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                Sequence
              </div>
              {sequence.length ? (
                <div className="flex flex-wrap items-center gap-1">
                  {sequence.map((entry, index) => {
                    const item = typeof entry === "string" ? null : entry;
                    const pageType = item ? String(item.page_type ?? "?") : String(entry);
                    const flags = [
                      item?.repeat ? "repeat" : "",
                      item?.optional ? "optional" : "",
                    ].filter(Boolean);
                    return (
                      <span key={index} className="inline-flex items-center gap-1">
                        <Badge tone="purple">
                          {pageType}
                          {flags.length ? ` · ${flags.join(" · ")}` : ""}
                        </Badge>
                        {index < sequence.length - 1 ? (
                          <ArrowRight className="h-3 w-3 text-slate-400" />
                        ) : null}
                      </span>
                    );
                  })}
                </div>
              ) : (
                <div className="text-[11px] text-muted">No sequence declared.</div>
              )}
            </div>

            <div>
              <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                Page map overrides
              </div>
              {Object.keys(pageMap).length ? (
                <div className="flex flex-wrap gap-1">
                  {Object.entries(pageMap).map(([page, pageType]) => (
                    <Badge key={page} tone="warn">
                      p{page} → {String(pageType)}
                    </Badge>
                  ))}
                </div>
              ) : (
                <div className="text-[11px] text-muted">None.</div>
              )}
            </div>
          </div>
        </Card>

        <div className="flex flex-col gap-3">
          <Card>
            <CardHeader
              title="Preprocess"
              description="Read-only in the alpha. Edit the YAML to change normalization."
            />
            <div className="grid grid-cols-2 gap-2 p-4">
              <Stat label="Auto rotate" value={preprocessValue(config, "auto_rotate", "true")} />
              <Stat label="Crop" value={preprocessValue(config, "crop", "content")} />
              <Stat label="Deskew" value={preprocessValue(config, "deskew", "straighten")} />
              <Stat label="Margin (pt)" value={preprocessValue(config, "margin_pt", "6")} />
            </div>
          </Card>

          <Card>
            <CardHeader title="Defaults" description="Fallback search and font settings." />
            <div className="flex flex-col gap-1 p-4">
              {Object.keys(defaults).length ? (
                Object.entries(defaults).map(([key, value]) => (
                  <div
                    key={key}
                    className="flex items-baseline justify-between gap-3 border-b border-line/60 py-1 text-[11px] last:border-0"
                  >
                    <span className="text-muted">{key}</span>
                    <span className="font-mono text-slate-700">{String(value)}</span>
                  </div>
                ))
              ) : (
                <div className="text-[11px] text-muted">No defaults set.</div>
              )}
              <div className="mt-2 flex items-center gap-1.5 text-[11px] text-muted">
                <FileSearch className="h-3.5 w-3.5" />
                Rules and sequence are editable in{" "}
                <InlineCode>{basename(config.configPath) || "the YAML"}</InlineCode>
              </div>
            </div>
          </Card>
        </div>
      </div>

      <div className="flex items-center justify-end gap-2">
        <Link
          to="/fields"
          search={search}
          className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3 text-sm font-medium text-white hover:bg-blue-700"
        >
          Continue to fields
          <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </div>
  );
}
