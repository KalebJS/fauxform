import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ShieldAlert } from "lucide-react";

import type {
  Box,
  ConfigRaw,
  ParseFallback,
  ParsePolicy,
  PdfPageInfo,
} from "@/api/types";
import { PageCanvas, type CanvasField } from "@/components/PageCanvas";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Checkbox,
  Field,
  Input,
  Select,
} from "@/components/ui";
import { cn } from "@/lib/cn";
import {
  PARSE_ACTIONS,
  PARSE_DETECTORS,
  PARSE_OCR_ENGINE,
  PARSE_OCR_MODES,
  PARSE_ON_LOW_OCR,
  PARSE_REDACTION_STYLES,
  defaultParsePolicy,
  parsePolicyFor,
  parseRegionProblem,
  validRegion,
} from "@/lib/config";
import { pageUrl } from "@/lib/urls";

/** Parse regions use amber so they never look like a static field box. */
const PARSE_ACCENT = "#d97706";
const PARSE_PAGE_TYPE_KEY = "fauxform:parse-page-type";

function initialPageType(names: string[]): string {
  if (typeof window !== "undefined") {
    try {
      const stored = window.sessionStorage.getItem(PARSE_PAGE_TYPE_KEY);
      if (stored && names.includes(stored)) return stored;
    } catch {
      // Storage can be unavailable in private contexts; fall back to the first.
    }
  }
  return names[0] ?? "";
}

type ParseEditorProps = {
  config: ConfigRaw;
  pageTypes: [string, number][];
  referencePdf: string;
  pages?: PdfPageInfo[];
  onPolicyChange: (pageType: string, patch: Partial<ParsePolicy> | null) => void;
  onFallbackChange: (patch: Partial<ParseFallback>) => void;
};

function defaultRegion(page: PdfPageInfo | undefined): Box {
  const width = page?.width_pt ?? 612;
  const height = page?.height_pt ?? 792;
  // Start below a typical printed header and above a footer/signature row.
  return [Math.round(width * 0.06), Math.round(height * 0.11), Math.round(width * 0.94), Math.round(height * 0.9)];
}

function regionOutsidePage(region: number[], page: PdfPageInfo | undefined): boolean {
  if (!page || !validRegion(region)) return false;
  return (
    region[0] < -1 ||
    region[1] < -1 ||
    region[2] > page.width_pt + 1 ||
    region[3] > page.height_pt + 1
  );
}

function CsvInput({
  label,
  value,
  placeholder,
  onChange,
}: {
  label: string;
  value: string[] | undefined;
  placeholder?: string;
  onChange: (values: string[] | undefined) => void;
}) {
  const external = (value ?? []).join(", ");
  const [text, setText] = useState(external);
  const lastEmitted = useRef(external);

  useEffect(() => {
    if (external !== lastEmitted.current) {
      setText(external);
      lastEmitted.current = external;
    }
  }, [external]);

  return (
    <Input
      aria-label={label}
      value={text}
      placeholder={placeholder}
      spellCheck={false}
      onChange={(event) => {
        const next = event.target.value;
        setText(next);
        const parsed = next
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean);
        lastEmitted.current = parsed.join(", ");
        onChange(parsed.length ? parsed : undefined);
      }}
    />
  );
}

function OptionalNumber({
  label,
  value,
  min,
  max,
  step,
  placeholder,
  onChange,
}: {
  label: string;
  value: number | null | undefined;
  min?: number;
  max?: number;
  step?: number;
  placeholder?: string;
  onChange: (value: number | undefined) => void;
}) {
  return (
    <Input
      aria-label={label}
      type="number"
      min={min}
      max={max}
      step={step}
      placeholder={placeholder}
      value={value == null ? "" : String(value)}
      onChange={(event) => {
        const raw = event.target.value;
        if (raw === "") {
          onChange(undefined);
          return;
        }
        const parsed = Number(raw);
        if (Number.isFinite(parsed)) onChange(parsed);
      }}
    />
  );
}

function RegionInputs({
  label,
  region,
  onChange,
}: {
  label: string;
  region: Box;
  onChange: (box: Box) => void;
}) {
  return (
    <div className="grid grid-cols-4 gap-1.5">
      {["x0", "y0", "x1", "y1"].map((key, position) => (
        <label key={key} className="flex flex-col gap-0.5">
          <span className="text-[9px] text-muted">{key}</span>
          <Input
            aria-label={`${label} ${key}`}
            type="number"
            step="0.1"
            value={Number(region[position] ?? 0)}
            onChange={(event) => {
              const parsed = Number(event.target.value);
              if (!Number.isFinite(parsed)) return;
              const next = [...region] as Box;
              next[position] = parsed;
              onChange(next);
            }}
          />
        </label>
      ))}
    </div>
  );
}

function Hint({ tone, children }: { tone: "warn" | "info"; children: React.ReactNode }) {
  return (
    <p
      className={
        tone === "warn"
          ? "rounded-md border border-warn/30 bg-warn-soft px-2.5 py-1.5 text-[11px] leading-4 text-warn"
          : "rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px] leading-4 text-muted"
      }
    >
      {children}
    </p>
  );
}

export function ParseEditor({
  config,
  pageTypes,
  referencePdf,
  pages,
  onPolicyChange,
  onFallbackChange,
}: ParseEditorProps) {
  const names = useMemo(() => pageTypes.map(([name]) => name), [pageTypes]);
  const [selected, setSelected] = useState(() => initialPageType(names));
  const [readout, setReadout] = useState<Box | null>(null);

  useEffect(() => {
    if (names.length && !names.includes(selected)) setSelected(names[0]);
  }, [names, selected]);

  const pageType = names.includes(selected) ? selected : names[0] ?? "";
  const policy = parsePolicyFor(config, pageType);
  const enabled = policy != null;
  const dynamicPageTypes = names.filter(
    (name) => parsePolicyFor(config, name) != null,
  );
  const referencePage = pageTypes.find(([name]) => name === pageType)?.[1] ?? 1;
  const pageInfo = pages?.find((page) => page.page === referencePage);
  const numericRegion =
    policy &&
    Array.isArray(policy.region) &&
    policy.region.length === 4 &&
    policy.region.every((value) => Number.isFinite(Number(value)))
      ? (policy.region as Box)
      : null;
  const region = policy && validRegion(policy.region) ? policy.region : null;
  const fallback = config.parse?.fallback ?? {};
  const fallbackOn = fallback.mode === "dynamic";
  const fallbackRegion =
    Array.isArray(fallback.region) &&
    fallback.region.length === 4 &&
    fallback.region.every((value) => Number.isFinite(Number(value)))
      ? (fallback.region as Box)
      : null;
  const regionProblem = enabled ? parseRegionProblem(config, pageType) : null;
  const outside =
    enabled && region ? regionOutsidePage(region, pageInfo) : false;
  const dpi = Number(config.reference?.dpi ?? 150) || 150;

  const patch = (value: Partial<ParsePolicy>) => onPolicyChange(pageType, value);

  const selectPageType = (name: string) => {
    setSelected(name);
    setReadout(null);
    try {
      window.sessionStorage.setItem(PARSE_PAGE_TYPE_KEY, name);
    } catch {
      // Selection persistence is a convenience; the editor still works.
    }
  };

  const canvasFields: CanvasField[] = region
    ? [
        {
          index: 0,
          field: {
            name: `${pageType} parse region`,
            page_type: pageType,
            kind: "region",
            box: region,
          },
        },
      ]
    : [];

  const setRegion = (box: Box) => patch({ region: box });

  return (
    <Card>
      <CardHeader
        title="Dynamic parse"
        description="Redact a freeform notes region or detect typed spans on a page type. Static fields still route normally but must sit outside the region."
        actions={
          dynamicPageTypes.length ? (
            <Badge tone="warn">{dynamicPageTypes.length} dynamic</Badge>
          ) : (
            <Badge>static</Badge>
          )
        }
      />
      <div className="flex flex-col gap-4 p-4">
        <div className="grid gap-2 sm:grid-cols-2">
          <Field label="Page type">
            <Select
              aria-label="Parse page type"
              value={pageType}
              onChange={(event) => selectPageType(event.target.value)}
              disabled={!names.length}
            >
              {names.map((name) => (
                <option key={name} value={name}>
                  {name}
                  {parsePolicyFor(config, name) ? " · dynamic" : ""}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-end pb-1.5">
            <Checkbox
              label="Dynamic parse"
              ariaLabel="Enable dynamic parse"
              checked={enabled}
              disabled={!pageType}
              onChange={(checked) =>
                onPolicyChange(pageType, checked ? defaultParsePolicy() : null)
              }
            />
          </div>
        </div>

        {dynamicPageTypes.length ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Dynamic page types
            </span>
            {dynamicPageTypes.map((name) => {
              const chipPolicy = parsePolicyFor(config, name);
              return (
                <button
                  key={name}
                  type="button"
                  aria-pressed={name === pageType}
                  title={`Edit the ${name} dynamic parse policy`}
                  onClick={() => selectPageType(name)}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium transition",
                    name === pageType
                      ? "border-warn/40 bg-warn-soft text-warn"
                      : "border-line bg-panel text-muted hover:bg-slate-50 hover:text-ink",
                  )}
                >
                  {name}
                  <span className="font-mono opacity-70">
                    {chipPolicy?.action ?? "dynamic"}
                  </span>
                </button>
              );
            })}
          </div>
        ) : null}

        {!enabled ? (
          <Hint tone="info">
            This page type uses static fields only. Enable dynamic parse to redact a
            freeform region (for example handwritten notes) or run best-effort PII
            detection inside one.
          </Hint>
        ) : (
          <>
            <div className="grid gap-2 sm:grid-cols-2">
              <Field
                label="Action"
                hint="redact_all never needs OCR and is the safe default for handwriting."
              >
                <Select
                  aria-label="Parse action"
                  value={policy?.action ?? "redact_all"}
                  onChange={(event) => {
                    const action = event.target.value;
                    if (action === "redact_detected") {
                      // A printed header can satisfy recognition's native-text
                      // check while the handwritten or raster body remains
                      // unread, so force OCR when detection is selected.
                      patch({
                        action,
                        ocr: "always",
                        ocr_engine: policy?.ocr_engine ?? PARSE_OCR_ENGINE,
                      });
                    } else {
                      patch({ action });
                    }
                  }}
                >
                  {PARSE_ACTIONS.map((action) => (
                    <option key={action} value={action}>
                      {action}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Redaction style" hint="The bar is drawn after text removal/inpainting.">
                <Select
                  aria-label="Parse redaction style"
                  value={policy?.redaction_style ?? "bar"}
                  onChange={(event) =>
                    patch({ redaction_style: event.target.value })
                  }
                >
                  {PARSE_REDACTION_STYLES.map((style) => (
                    <option key={style} value={style}>
                      {style}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            {regionProblem ? (
              <p className="rounded-md border border-warn/30 bg-warn-soft px-2.5 py-1.5 text-[11px] leading-4 text-warn">
                <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
                {regionProblem}
              </p>
            ) : null}
            {outside ? (
              <p className="rounded-md border border-warn/30 bg-warn-soft px-2.5 py-1.5 text-[11px] leading-4 text-warn">
                <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
                The region extends outside the reference page; the run fails closed.
              </p>
            ) : null}

            <div className="flex flex-col gap-2 rounded-md border border-line bg-slate-50/60 p-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                  Redaction region · reference page points
                </span>
                <div className="flex items-center gap-2">
                  <Checkbox
                    label="Whole page"
                    ariaLabel="Whole page region"
                    checked={policy?.region == null}
                    onChange={(checked) => {
                      if (checked) patch({ region: undefined });
                      else patch({ region: defaultRegion(pageInfo) });
                    }}
                  />
                  {numericRegion ? (
                    <Button size="xs" variant="ghost" onClick={() => patch({ region: undefined })}>
                      Clear
                    </Button>
                  ) : null}
                </div>
              </div>

              {numericRegion ? (
                <RegionInputs
                  label="Parse region"
                  region={numericRegion}
                  onChange={setRegion}
                />
              ) : (
                <p className="text-[11px] leading-4 text-muted">
                  No region: the whole page is redacted. A whole-page region is only
                  valid when this page type has no static fields.
                </p>
              )}

              <div className="h-[380px] min-h-0">
                <PageCanvas
                  src={referencePdf ? pageUrl(referencePdf, referencePage, dpi) : ""}
                  dpi={dpi}
                  fields={canvasFields}
                  selected={region ? 0 : -1}
                  disabled={!referencePdf}
                  onSelect={() => undefined}
                  onCreate={setRegion}
                  onUpdate={(_index, box) => setRegion(box)}
                  onReadout={setReadout}
                  accentColor={PARSE_ACCENT}
                  emptyMessage="Set a reference PDF to draw the parse region."
                />
              </div>
              <div className="flex items-center justify-between gap-2 text-[10px] text-muted">
                <span>
                  Drag to draw; drag the box to move it and the corner handle to resize.
                </span>
                <span className="font-mono">
                  {readout
                    ? readout.map((value) => Number(value).toFixed(1)).join(", ")
                    : numericRegion
                      ? numericRegion.map((value) => Number(value).toFixed(1)).join(", ")
                      : "whole page"}
                </span>
              </div>
            </div>

            {policy?.action === "redact_detected" ? (
              <div className="flex flex-col gap-2 rounded-md border border-line bg-panel p-2.5">
                <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Detection
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  <Field
                    label="OCR mode"
                    hint="always is recommended when a printed header would otherwise skip OCR."
                  >
                    <Select
                      aria-label="Parse OCR mode"
                      value={policy?.ocr ?? "auto"}
                      onChange={(event) =>
                        patch({
                          ocr: event.target.value,
                          ocr_engine: policy?.ocr_engine ?? PARSE_OCR_ENGINE,
                        })
                      }
                    >
                      {PARSE_OCR_MODES.map((mode) => (
                        <option key={mode} value={mode}>
                          {mode}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="OCR engine" hint="Detection is wired to RapidOCR (local, no network).">
                    <Select
                      aria-label="Parse OCR engine"
                      value={policy?.ocr_engine ?? PARSE_OCR_ENGINE}
                      onChange={(event) => patch({ ocr_engine: event.target.value })}
                    >
                      {policy?.ocr_engine && policy.ocr_engine !== PARSE_OCR_ENGINE ? (
                        <option value={policy.ocr_engine}>{policy.ocr_engine}</option>
                      ) : null}
                      <option value={PARSE_OCR_ENGINE}>{PARSE_OCR_ENGINE}</option>
                    </Select>
                  </Field>
                </div>

                <Field label="Detectors" hint="A configured detector that is unavailable follows on_low_ocr.">
                  <div className="flex flex-wrap gap-3">
                    {PARSE_DETECTORS.map((detector) => {
                      const current = policy?.detectors ?? ["forms", "regex"];
                      const checked = current.includes(detector);
                      return (
                        <Checkbox
                          key={detector}
                          label={detector}
                          ariaLabel={`Detector ${detector}`}
                          checked={checked}
                          disabled={checked && current.length === 1}
                          onChange={(next) =>
                            patch({
                              detectors: next
                                ? [...current, detector]
                                : current.filter((item) => item !== detector),
                            })
                          }
                        />
                      );
                    })}
                  </div>
                </Field>

                <Field
                  label="PII types"
                  hint="Comma separated. Unknown types are still redacted; every kept span gets a bar."
                >
                  <CsvInput
                    label="Parse types"
                    value={policy?.types}
                    placeholder="person, phone, email, ssn, account, date, address"
                    onChange={(types) => patch({ types })}
                  />
                </Field>

                <div className="grid gap-2 sm:grid-cols-3">
                  <Field label="Min confidence">
                    <OptionalNumber
                      label="Min confidence"
                      min={0}
                      max={1}
                      step={0.05}
                      value={policy?.min_confidence}
                      placeholder="config pii"
                      onChange={(value) => patch({ min_confidence: value })}
                    />
                  </Field>
                  <Field label="Min OCR confidence">
                    <OptionalNumber
                      label="Min OCR confidence"
                      min={0}
                      max={1}
                      step={0.05}
                      value={policy?.min_ocr_confidence}
                      placeholder="0.75"
                      onChange={(value) => patch({ min_ocr_confidence: value })}
                    />
                  </Field>
                  <Field label="Min OCR words">
                    <OptionalNumber
                      label="Min OCR words"
                      min={1}
                      step={1}
                      value={policy?.min_ocr_words}
                      placeholder="5"
                      onChange={(value) => patch({ min_ocr_words: value })}
                    />
                  </Field>
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  <Field label="Low-OCR ink fraction">
                    <OptionalNumber
                      label="Low OCR ink fraction"
                      min={0}
                      max={1}
                      step={0.001}
                      value={policy?.low_ocr_ink_fraction}
                      placeholder="0.01"
                      onChange={(value) => patch({ low_ocr_ink_fraction: value })}
                    />
                  </Field>
                  <Field
                    label="On low OCR"
                    hint="redact_all replaces detection with the full region bar."
                  >
                    <Select
                      aria-label="On low OCR"
                      value={policy?.on_low_ocr ?? "redact_all"}
                      onChange={(event) => patch({ on_low_ocr: event.target.value })}
                    >
                      {PARSE_ON_LOW_OCR.map((mode) => (
                        <option key={mode} value={mode}>
                          {mode}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>

                {policy?.ocr === "never" ? (
                  <Hint tone="warn">
                    OCR is disabled, so detection has no words to scan and the page
                    escalates or fails according to on_low_ocr.
                  </Hint>
                ) : null}
              </div>
            ) : null}
          </>
        )}

        <div className="flex flex-col gap-2 border-t border-line pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                Unrecognized pages
              </div>
              <p className="text-[11px] leading-4 text-muted">
                Opt-in fallback for a page the recognition cascade cannot route.
                Whole-page redaction is safe but destructive; review is always required.
              </p>
            </div>
            <Checkbox
              label="Redact unrecognized pages"
              ariaLabel="Fallback enabled"
              checked={fallbackOn}
              onChange={(checked) =>
                onFallbackChange(
                  checked
                    ? {
                        mode: "dynamic",
                        action: "redact_all",
                        redaction_style: fallback.redaction_style ?? "bar",
                      }
                    : { mode: "off" },
                )
              }
            />
          </div>

          {fallbackOn ? (
            <div className="grid gap-2 sm:grid-cols-2">
              <Field label="Action">
                <Select aria-label="Fallback action" value="redact_all" disabled>
                  <option value="redact_all">redact_all</option>
                </Select>
              </Field>
              <Field label="Redaction style">
                <Select
                  aria-label="Fallback redaction style"
                  value={fallback.redaction_style ?? "bar"}
                  onChange={(event) =>
                    onFallbackChange({ redaction_style: event.target.value })
                  }
                >
                  {PARSE_REDACTION_STYLES.map((style) => (
                    <option key={style} value={style}>
                      {style}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="sm:col-span-2">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                    Fallback region · target page points
                  </span>
                  <Checkbox
                    label="Whole page"
                    ariaLabel="Fallback whole page"
                    checked={fallback.region == null}
                    onChange={(checked) =>
                      onFallbackChange({
                        region: checked ? undefined : [36, 36, 576, 756],
                      })
                    }
                  />
                </div>
                {fallbackRegion ? (
                  <RegionInputs
                    label="Fallback region"
                    region={fallbackRegion}
                    onChange={(box) => onFallbackChange({ region: box })}
                  />
                ) : (
                  <p className="text-[11px] leading-4 text-muted">
                    Whole target page. Set a region only when every unrecognized page
                    shares a known safe inset.
                  </p>
                )}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </Card>
  );
}
