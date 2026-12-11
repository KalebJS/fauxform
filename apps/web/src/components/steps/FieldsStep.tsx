import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  ArrowLeft,
  ArrowRight,
  Crosshair,
  ListOrdered,
  Save,
  ScanLine,
  ShieldAlert,
  Sparkles,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";

import type { Box } from "@/api/types";
import { usePdfInfo } from "@/api/queries";
import { FieldEditor } from "@/components/FieldEditor";
import { FieldList } from "@/components/FieldList";
import { PageCanvas } from "@/components/PageCanvas";
import { PiiPanel } from "@/components/PiiPanel";
import {
  Badge,
  Button,
  EmptyState,
  Spinner,
} from "@/components/ui";import { boxLabel } from "@/lib/coords";
import {
  fieldEntityKeys,
  fieldsForView,
  newField,
  parsePolicyFor,
  parseRegionProblem,
  referencePageFor,
} from "@/lib/config";
import { pageUrl } from "@/lib/urls";
import { useConfig } from "@/state/config";

export function FieldsStep() {
  const config = useConfig();
  const search = useSearch({ from: "/fields" });
  const navigate = useNavigate();

  const [rightTab, setRightTab] = useState<"fields" | "pii">("fields");
  const [readout, setReadout] = useState<Box | null>(null);

  const raw = config.raw;
  const referencePdf = search.pdf || String(raw?.reference?.pdf ?? "");
  const info = usePdfInfo(referencePdf || undefined);
  const dpi = Number(raw?.reference?.dpi ?? 150) || 150;

  const availableTypes = config.pageTypes;
  const pageType = useMemo(() => {
    const requested = search.pageType;
    if (requested && availableTypes.some(([name]) => name === requested)) return requested;
    return availableTypes[0]?.[0] ?? "page_1";
  }, [availableTypes, search.pageType]);

  const referencePage = raw ? referencePageFor(raw, pageType) : 1;
  const viewPage = referencePage;

  const canvasFields = useMemo(
    () => (raw ? fieldsForView(config.fields, pageType) : []),
    [config.fields, pageType, raw],
  );

  const selectedField =
    config.selected >= 0 ? config.fields[config.selected] : undefined;
  const parsePolicy = raw ? parsePolicyFor(raw, pageType) : undefined;
  const parseWarning = raw ? parseRegionProblem(raw, pageType) : null;

  const save = useCallback(async () => {
    if (!config.dirty) return;
    try {
      await config.save();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    }
  }, [config]);

  if (!raw) {
    return (
      <EmptyState
        icon={<ScanLine className="h-7 w-7" />}
        title="No fields loaded"
        description="Create or open a project in Document first. The field annotator edits the reference page in PDF points."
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

  const setPageType = (next: string) => {
    const nextPage = referencePageFor(raw, next);
    void navigate({
      to: "/fields",
      search: { ...search, pageType: next, page: nextPage },
      replace: true,
    });
  };

  const selectField = (index: number) => {
    config.select(index);
    const field = config.fields[index];
    if (!field) return;
    if (field.page_type && field.page_type !== pageType) {
      void navigate({
        to: "/fields",
        search: {
          ...search,
          pageType: field.page_type,
          page: referencePageFor(raw, field.page_type),
        },
        replace: true,
      });
    }
  };

  const addCenterField = () => {
    const pageInfo = info.data?.pages.find((page) => page.page === viewPage) ?? info.data?.pages[0];
    const width = pageInfo?.width_pt ?? 612;
    const height = pageInfo?.height_pt ?? 792;
    const cx = width / 2;
    const cy = height / 2;
    const field = newField({
      box: [cx - 40, cy - 10, cx + 40, cy + 10],
      pageType,
      existing: config.fields,
    });
    config.addField(field);
  };

  const onCreate = (box: Box) => {
    const field = newField({
      box,
      pageType,
      existing: config.fields,
    });
    config.addField(field);
  };

  return (
    <div className="flex h-full min-h-0 gap-3">
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap items-center gap-1">
            {config.pageTypes.length ? (
              config.pageTypes.map(([name, page]) => (
                <button
                  key={name}
                  type="button"
                  onClick={() => setPageType(name)}
                  className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-[11px] font-medium transition ${
                    name === pageType
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line bg-panel text-muted hover:bg-slate-50"
                  }`}
                >
                  {name}
                  <span className="text-[9px] opacity-70">p{page}</span>
                </button>
              ))
            ) : (
              <span className="text-[11px] text-bad">
                This config has no page types. Fix reference.pages in the YAML.
              </span>
            )}
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-1">
            <span className="mr-1 font-mono text-[10px] text-muted">
              Box (pt): {readout ? boxLabel(readout) : "—"}
            </span>
            <Button size="xs" variant="ghost" onClick={addCenterField}>
              <Crosshair className="h-3 w-3" />
              Add at center
            </Button>
            <Button size="xs" variant="ghost" onClick={config.sortFields}>
              <ListOrdered className="h-3 w-3" />
              Sort
            </Button>
            <Button
              size="xs"
              variant="ghost"
              onClick={() => {
                if (window.confirm("Clear all fields? This cannot be undone after saving.")) {
                  config.clearFields();
                }
              }}
            >
              <Trash2 className="h-3 w-3" />
              Clear
            </Button>
            <Button
              size="xs"
              variant="primary"
              onClick={() => void save()}
              disabled={!config.dirty || !config.configPath}
            >
              <Save className="h-3 w-3" />
              Save
            </Button>
          </div>
        </div>

        {parsePolicy ? (
          <div
            className={`rounded-lg border px-3 py-2 text-[11px] leading-5 ${
              parseWarning
                ? "border-warn/30 bg-warn-soft text-warn"
                : "border-line bg-slate-50 text-muted"
            }`}
          >
            <div className="flex flex-wrap items-center gap-2 font-semibold">
              <ShieldAlert className="h-3.5 w-3.5" />
              Dynamic parse: {parsePolicy.action ?? "redact_all"} ·{" "}
              {parsePolicy.redaction_style ?? "bar"}
              <Badge tone={parseWarning ? "warn" : "info"}>{pageType}</Badge>
            </div>
            <div>
              Static fields on this page type must stay outside the parse region;
              fields are not hidden and keep routing normally.
            </div>
            {parseWarning ? <div>• {parseWarning}</div> : null}
          </div>
        ) : null}

        {info.isLoading ? (
          <div className="flex items-center gap-2 px-1 text-xs text-muted">
            <Spinner /> Loading page geometry…
          </div>
        ) : null}

        <div className="min-h-0 flex-1">
          <PageCanvas
            src={referencePdf ? pageUrl(referencePdf, viewPage, dpi) : ""}
            dpi={dpi}
            fields={canvasFields}
            selected={config.selected}
            disabled={viewPage !== referencePage}
            onSelect={selectField}
            onCreate={onCreate}
            onUpdate={(index, box) => config.updateField(index, { box })}
            onReadout={setReadout}
            emptyMessage={
              referencePdf
                ? "Page not available."
                : "Set a reference PDF in Document to start annotating."
            }
          />
        </div>

        <div className="flex shrink-0 items-center justify-between gap-2 px-1">
          <Link
            to="/template"
            search={search}
            className="inline-flex h-8 items-center gap-1 rounded-md px-2 text-xs font-medium text-muted hover:bg-slate-100"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Template
          </Link>
          <div className="flex items-center gap-2 text-[11px] text-muted">
            {config.dirty ? (
              <Badge tone="warn">save before running</Badge>
            ) : (
              <span>{config.fields.length} field(s) in config</span>
            )}
            <Link
              to="/run"
              search={search}
              className="inline-flex h-8 items-center gap-1 rounded-md bg-accent px-2.5 text-xs font-medium text-white hover:bg-blue-700"
            >
              Run
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </div>

      <div className="flex w-[380px] shrink-0 flex-col overflow-hidden rounded-lg border border-line bg-panel">
        <div className="flex shrink-0 border-b border-line">
          <button
            type="button"
            onClick={() => setRightTab("fields")}
            className={`flex h-9 flex-1 items-center justify-center gap-1.5 text-xs font-medium ${
              rightTab === "fields" ? "border-b-2 border-accent text-accent" : "text-muted"
            }`}
          >
            <ScanLine className="h-3.5 w-3.5" />
            Fields
            <span className="text-[10px] opacity-70">{config.fields.length}</span>
          </button>
          <button
            type="button"
            onClick={() => setRightTab("pii")}
            className={`flex h-9 flex-1 items-center justify-center gap-1.5 text-xs font-medium ${
              rightTab === "pii" ? "border-b-2 border-accent text-accent" : "text-muted"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            PII
          </button>
        </div>

        {rightTab === "fields" ? (
          <div className="flex min-h-0 flex-1 flex-col">
            <div className="min-h-0 flex-1 overflow-auto">
              <FieldList
                config={raw}
                fields={config.fields}
                selected={config.selected}
                onSelect={selectField}
              />
            </div>
            <div className="max-h-[54%] min-h-[180px] shrink-0 overflow-auto border-t border-line">
              {selectedField ? (
                <FieldEditor
                  config={{ ...raw, fields: config.fields }}
                  field={selectedField}
                  onChange={(patch) => config.updateField(config.selected, patch)}
                  onDuplicate={() => config.duplicateField(config.selected)}
                  onDelete={() => config.deleteField(config.selected)}
                />
              ) : (
                <div className="flex h-full min-h-44 items-center justify-center px-5 text-center text-xs text-muted">
                  Select a field card or draw a box on the page to edit its name, kind,
                  generator and options.
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <PiiPanel
              configPath={config.configPath}
              pdf={referencePdf}
              page={referencePage}
              pageType={pageType}
              pii={raw?.pii}
              entityKeys={fieldEntityKeys(config.fields)}
              dirty={config.dirty}
              onAccepted={config.reload}
            />
          </div>
        )}
      </div>
    </div>
  );
}
