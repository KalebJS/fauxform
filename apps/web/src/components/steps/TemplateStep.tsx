import { Link, useSearch } from "@tanstack/react-router";
import { ArrowRight, FileSearch, LayoutTemplate } from "lucide-react";

import { PiiSettingsEditor } from "@/components/PiiSettingsEditor";
import { PreprocessEditor } from "@/components/PreprocessEditor";
import { RecognitionEditor } from "@/components/RecognitionEditor";
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  InlineCode,
  Stat,
} from "@/components/ui";
import { basename } from "@/lib/format";
import { isV2Config } from "@/lib/config";
import { pageUrl } from "@/lib/urls";
import { useConfig } from "@/state/config";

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

  const defaults = config.raw.defaults ?? {};

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-3">
      <div className="grid gap-3 md:grid-cols-3">
        <Stat label="Config" value={`${config.raw.name || "untitled"} · v${config.raw.version ?? 1}`} />
        <Stat label="Reference PDF" value={basename(reference) || "—"} />
        <Stat
          label="Routing"
          value={`${config.pageTypes.length} page type(s) · ${Array.isArray(config.raw.recognition?.rules) ? config.raw.recognition.rules.length : 0} rule(s) · ${Array.isArray(config.raw.recognition?.sequence) ? config.raw.recognition.sequence.length : 0} step(s)`}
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
        <RecognitionEditor
          recognition={config.raw.recognition}
          pageTypes={config.pageTypes}
          onChange={config.updateRecognition}
        />

        <div className="flex flex-col gap-3">
          <PreprocessEditor
            preprocess={config.raw.preprocess}
            v2={isV2Config(config.raw)}
            onChange={config.updatePreprocess}
          />

          <PiiSettingsEditor pii={config.raw.pii} onChange={config.updatePii} />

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
                Routing and preprocess save with the config; other keys stay in{" "}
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
