import { useEffect, useState } from "react";
import { Link, useSearch } from "@tanstack/react-router";
import { ArrowRight, FileSearch, LayoutTemplate, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { usePdfInfo } from "@/api/queries";
import { ParseEditor } from "@/components/ParseEditor";
import { PiiSettingsEditor } from "@/components/PiiSettingsEditor";
import { PreprocessEditor } from "@/components/PreprocessEditor";
import { RecognitionEditor } from "@/components/RecognitionEditor";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  InlineCode,
  Input,
  Stat,
} from "@/components/ui";
import { nextPageTypeName, nextPageTypePage, parsePolicyFor } from "@/lib/config";
import { basename } from "@/lib/format";
import { pageUrl } from "@/lib/urls";
import { useConfig } from "@/state/config";

function PageTypeNameInput({
  name,
  existing,
  onRename,
}: {
  name: string;
  existing: string[];
  onRename: (from: string, to: string) => void;
}) {
  const [draft, setDraft] = useState(name);

  useEffect(() => {
    setDraft(name);
  }, [name]);

  const commit = () => {
    const next = draft.trim();
    if (!next) {
      toast.error("Page type names must not be empty.");
      setDraft(name);
      return;
    }
    if (next !== name && existing.includes(next)) {
      toast.error(`Page type ${next} already exists.`);
      setDraft(name);
      return;
    }
    if (next !== name) onRename(name, next);
  };

  return (
    <Input
      aria-label={`Page type ${name} name`}
      className="h-7 font-semibold"
      value={draft}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          event.currentTarget.blur();
        }
      }}
      spellCheck={false}
    />
  );
}

function PageTypePageInput({
  name,
  page,
  max,
  onCommit,
}: {
  name: string;
  page: number;
  max?: number;
  onCommit: (page: number) => void;
}) {
  const [draft, setDraft] = useState(String(page));

  useEffect(() => {
    setDraft(String(page));
  }, [page]);

  const valid = (candidate: number) =>
    Number.isInteger(candidate) && candidate >= 1 && (max == null || candidate <= max);

  const commit = () => {
    const parsed = Math.trunc(Number(draft));
    if (!valid(parsed)) {
      toast.error(
        max == null
          ? "Reference page must be an integer >= 1."
          : `Reference page must be between 1 and ${max}.`,
      );
      setDraft(String(page));
      return;
    }
    setDraft(String(parsed));
    if (parsed !== page) onCommit(parsed);
  };

  return (
    <Input
      aria-label={`Page type ${name} reference page`}
      className="h-7 w-20"
      type="number"
      min={1}
      max={max}
      value={draft}
      onChange={(event) => {
        const raw = event.target.value;
        setDraft(raw);
        const parsed = Math.trunc(Number(raw));
        if (valid(parsed) && parsed !== page) onCommit(parsed);
      }}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          event.currentTarget.blur();
        }
      }}
    />
  );
}

export function TemplateStep() {
  const config = useConfig();
  const search = useSearch({ from: "/template" });
  const reference = search.pdf || String(config.raw?.reference?.pdf ?? "");
  const info = usePdfInfo(reference || undefined);
  const pageCount = info.data?.page_count;

  if (!config.raw) {
    return (
      <EmptyState
        icon={<LayoutTemplate className="h-7 w-7" />}
        title="No template loaded"
        description="Create or open a project in the Document step to inspect its page types, recognition rules and preprocessing."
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
        <Stat label="Config" value={`${config.raw.name || "untitled"} · v${config.raw.version ?? 2}`} />
        <Stat label="Reference PDF" value={basename(reference) || "—"} />
        <Stat
          label="Routing"
          value={`${config.pageTypes.length} page type(s) · ${Array.isArray(config.raw.recognition?.rules) ? config.raw.recognition.rules.length : 0} rule(s) · ${Array.isArray(config.raw.recognition?.sequence) ? config.raw.recognition.sequence.length : 0} step(s)`}
        />
      </div>

      <Card>
        <CardHeader
          title="Page types"
          description="Each page type is a label mapped to one reference page. Add, rename, retarget or remove them here; field boxes stay in the reference page's points."
          actions={
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                const pages = Object.fromEntries(config.pageTypes);
                const suggested = nextPageTypePage(pages);
                config.addPageType(
                  nextPageTypeName(pages),
                  pageCount && suggested > pageCount ? pageCount : suggested,
                );
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              Add page type
            </Button>
          }
        />
        {!config.pageTypes.length ? (
          <div className="px-4 py-6 text-xs text-muted">
            No page types yet. Use Add page type to label a reference page.
          </div>
        ) : null}
        <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
          {config.pageTypes.map(([pageType, page]) => {
            const fields = config.fields.filter(
              (field) => field.page_type === pageType,
            );
            const policy = parsePolicyFor(config.raw, pageType);
            const lastPageType = config.pageTypes.length <= 1;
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
                  <div className="flex items-start gap-1.5">
                    <PageTypeNameInput
                      name={pageType}
                      existing={config.pageTypes.map(([name]) => name)}
                      onRename={config.renamePageType}
                    />
                    <Button
                      size="xs"
                      variant="ghost"
                      className="text-bad hover:bg-bad-soft"
                      aria-label={`Remove page type ${pageType}`}
                      title={
                        lastPageType
                          ? "A config needs at least one page type."
                          : `Remove page type ${pageType}`
                      }
                      disabled={lastPageType}
                      onClick={() => {
                        const fieldNote = fields.length
                          ? ` and its ${fields.length} field(s)`
                          : "";
                        if (
                          !window.confirm(
                            `Remove page type ${pageType}${fieldNote}? ` +
                              "Its recognition rules, sequence steps and page-map entries are removed too.",
                          )
                        ) {
                          return;
                        }
                        config.removePageType(pageType);
                      }}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                  <label className="flex items-center gap-2 text-[11px] text-muted">
                    Reference page
                    <PageTypePageInput
                      name={pageType}
                      page={page}
                      max={pageCount}
                      onCommit={(nextPage) =>
                        config.setPageTypePage(pageType, nextPage)
                      }
                    />
                  </label>
                  <div className="flex flex-wrap gap-1">
                    <Badge tone={fields.length ? "ok" : "warn"}>{fields.length} fields</Badge>
                    {policy ? (
                      <Badge tone="warn">
                        dynamic · {policy.action ?? "redact_all"}
                      </Badge>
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

      <ParseEditor
        config={config.raw}
        pageTypes={config.pageTypes}
        referencePdf={reference}
        pages={info.data?.pages}
        onPolicyChange={config.updateParsePolicy}
        onFallbackChange={config.updateParseFallback}
      />

      <div className="grid gap-3 lg:grid-cols-2">
        <RecognitionEditor
          recognition={config.raw.recognition}
          pageTypes={config.pageTypes}
          onChange={config.updateRecognition}
        />

        <div className="flex flex-col gap-3">
          <PreprocessEditor
            preprocess={config.raw.preprocess}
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
