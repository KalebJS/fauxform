import { useEffect, useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";

import type { RecognitionConfig } from "@/api/types";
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
import {
  joinLines,
  pageMapEntries,
  pageMapObject,
  parseLines,
  ruleHasCondition,
  sequenceEntry,
  sequenceRow,
} from "@/lib/template";

type RecognitionEditorProps = {
  recognition: RecognitionConfig | undefined;
  pageTypes: [string, number][];
  onChange: (patch: Partial<RecognitionConfig>) => void;
};

const OCR_MODES = ["auto", "never", "always"];
const OCR_ENGINES = ["auto", "native", "tesseract", "rapidocr"];
const RULE_KEYS = [
  ["text_any", "Any text"],
  ["text_all", "All text"],
  ["text_none", "None of"],
  ["regex", "Regex"],
] as const;

type RuleKey = (typeof RULE_KEYS)[number][0];

function LinesEditor({
  label,
  values,
  onChange,
}: {
  label: string;
  values: unknown;
  onChange: (values: string[]) => void;
}) {
  const external = joinLines(values);
  const [text, setText] = useState(external);
  const lastEmitted = useRef(external);

  useEffect(() => {
    if (external !== lastEmitted.current) {
      setText(external);
      lastEmitted.current = external;
    }
  }, [external]);

  return (
    <label className="flex flex-col gap-1">
      <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
        {label}
      </span>
      <textarea
        aria-label={label}
        className="min-h-[54px] w-full resize-y rounded-md border border-line bg-panel px-2 py-1 font-mono text-[11px] text-ink placeholder:text-slate-400 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
        value={text}
        placeholder="one per line"
        spellCheck={false}
        onChange={(event) => {
          const next = event.target.value;
          setText(next);
          const parsed = parseLines(next);
          lastEmitted.current = parsed.join("\n");
          onChange(parsed);
        }}
      />
    </label>
  );
}

function NumberInput({
  label,
  value,
  min,
  max,
  step,
  onChange,
}: {
  label: string;
  value: unknown;
  min?: number;
  max?: number;
  step?: number;
  onChange: (value: number | undefined) => void;
}) {
  return (
    <Field label={label}>
      <Input
        aria-label={label}
        type="number"
        min={min}
        max={max}
        step={step}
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
    </Field>
  );
}

export function RecognitionEditor({
  recognition,
  pageTypes,
  onChange,
}: RecognitionEditorProps) {
  const rules = Array.isArray(recognition?.rules) ? recognition.rules : [];
  const sequence = Array.isArray(recognition?.sequence) ? recognition.sequence : [];
  const pageMap = (recognition?.page_map ?? {}) as Record<string, unknown>;
  const pageTypeNames = pageTypes.map(([name]) => name);
  const fallbackPageType = pageTypeNames[0] ?? "page_1";
  const mapRows = pageMapEntries(pageMap);
  const [draftPageType, setDraftPageType] = useState<string | null>(null);

  const updateRule = (index: number, key: RuleKey, values: string[]) => {
    const next = rules
      .map((rule, candidate) => {
        if (candidate !== index) return rule;
        const copy = { ...rule };
        if (values.length) copy[key] = values;
        else delete copy[key];
        return copy;
      })
      // Clearing the last condition would leave a rule that can never match.
      .filter(ruleHasCondition);
    onChange({ rules: next });
  };

  const commitDraftRule = (key: RuleKey, values: string[]) => {
    if (!values.length || draftPageType === null) return;
    onChange({
      rules: [...rules, { page_type: draftPageType, [key]: values }],
    });
    setDraftPageType(null);
  };

  const updateSequence = (
    index: number,
    patch: Partial<{ pageType: string; repeat: boolean; optional: boolean }>,
  ) => {
    const next = sequence.map((entry, candidate) =>
      candidate === index ? sequenceEntry(entry, patch) : entry,
    );
    onChange({ sequence: next });
  };

  const commitPageMap = (entries: Array<[number, string]>) => {
    const object = pageMapObject(entries);
    onChange({ page_map: Object.keys(object).length ? object : undefined });
  };

  return (
    <Card>
      <CardHeader
        title="Recognition"
        description="OCR policy, text rules, document sequence and page-map overrides. Changes save with the config."
      />
      <div className="flex flex-col gap-4 p-4">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <Field label="OCR">
            <Select
              aria-label="OCR mode"
              value={recognition?.ocr ?? "auto"}
              onChange={(event) => onChange({ ocr: event.target.value })}
            >
              {OCR_MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {mode}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Engine">
            <Select
              aria-label="OCR engine"
              value={recognition?.ocr_engine ?? "auto"}
              onChange={(event) => onChange({ ocr_engine: event.target.value })}
            >
              {OCR_ENGINES.map((engine) => (
                <option key={engine} value={engine}>
                  {engine}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Language">
            <Input
              aria-label="OCR language"
              value={String(recognition?.ocr_language ?? "eng")}
              spellCheck={false}
              onChange={(event) => onChange({ ocr_language: event.target.value })}
            />
          </Field>
          <NumberInput
            label="Min chars"
            min={0}
            step={1}
            value={recognition?.ocr_min_chars ?? 20}
            onChange={(value) => onChange({ ocr_min_chars: value })}
          />
          <NumberInput
            label="Min confidence"
            min={0}
            max={1}
            step={0.05}
            value={recognition?.min_confidence ?? 0.6}
            onChange={(value) => onChange({ min_confidence: value })}
          />
          <div className="flex items-end pb-1.5">
            <Checkbox
              label="Layout fallback"
              checked={recognition?.layout_fallback ?? true}
              onChange={(checked) => onChange({ layout_fallback: checked })}
            />
          </div>
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Rules
            </span>
            <Button
              size="xs"
              variant="ghost"
              disabled={draftPageType !== null}
              onClick={() => setDraftPageType(fallbackPageType)}
            >
              <Plus className="h-3 w-3" />
              Add rule
            </Button>
          </div>
          {rules.length ? (
            <div className="flex flex-col gap-2">
              {rules.map((rule, index) => (
                <div
                  key={index}
                  className="rounded-md border border-line bg-slate-50/60 p-2.5"
                >
                  <div className="mb-2 flex items-center gap-2">
                    <Badge tone="info">rule {index + 1}</Badge>
                    <Select
                      aria-label={`Rule ${index + 1} page type`}
                      className="w-44"
                      value={String(rule.page_type ?? fallbackPageType)}
                      onChange={(event) => {
                        const next = rules.map((candidate, position) =>
                          position === index
                            ? { ...candidate, page_type: event.target.value }
                            : candidate,
                        );
                        onChange({ rules: next });
                      }}
                    >
                      {pageTypeNames.map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                    </Select>
                    <Button
                      size="xs"
                      variant="ghost"
                      className="ml-auto text-bad hover:bg-bad-soft"
                      aria-label={`Remove rule ${index + 1}`}
                      onClick={() =>
                        onChange({
                          rules: rules.filter((_, position) => position !== index),
                        })
                      }
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {RULE_KEYS.map(([key, label]) => (
                      <LinesEditor
                        key={key}
                        label={`Rule ${index + 1} ${label}`}
                        values={rule[key]}
                        onChange={(values) => updateRule(index, key, values)}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-[11px] text-muted">No text rules.</div>
          )}
          {draftPageType !== null ? (
            <div className="mt-2 rounded-md border border-dashed border-line bg-slate-50/60 p-2.5">
              <div className="mb-2 flex items-center gap-2">
                <Badge tone="info">new rule</Badge>
                <Select
                  aria-label="New rule page type"
                  className="w-44"
                  value={draftPageType}
                  onChange={(event) => setDraftPageType(event.target.value)}
                >
                  {pageTypeNames.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </Select>
                <Button
                  size="xs"
                  variant="ghost"
                  className="ml-auto text-bad hover:bg-bad-soft"
                  aria-label="Cancel new rule"
                  onClick={() => setDraftPageType(null)}
                >
                  <Trash2 className="h-3 w-3" />
                </Button>
              </div>
              <p className="text-[11px] text-muted">
                Enter at least one condition to create the rule.
              </p>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {RULE_KEYS.map(([key, label]) => (
                  <LinesEditor
                    key={key}
                    label={`New rule ${label}`}
                    values={[]}
                    onChange={(values) => commitDraftRule(key, values)}
                  />
                ))}
              </div>
            </div>
          ) : null}
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Sequence
            </span>
            <Button
              size="xs"
              variant="ghost"
              onClick={() => onChange({ sequence: [...sequence, fallbackPageType] })}
            >
              <Plus className="h-3 w-3" />
              Add step
            </Button>
          </div>
          {sequence.length ? (
            <div className="flex flex-col gap-1.5">
              {sequence.map((entry, index) => {
                const row = sequenceRow(entry);
                return (
                  <div key={index} className="flex flex-wrap items-center gap-2">
                    <span className="w-10 text-[10px] text-muted">{index + 1}.</span>
                    <Select
                      aria-label={`Sequence step ${index + 1} page type`}
                      className="w-44"
                      value={row.pageType}
                      onChange={(event) =>
                        updateSequence(index, { pageType: event.target.value })
                      }
                    >
                      {pageTypeNames.map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                    </Select>
                    <Checkbox
                      label="repeat"
                      checked={row.repeat}
                      onChange={(checked) => updateSequence(index, { repeat: checked })}
                    />
                    <Checkbox
                      label="optional"
                      checked={row.optional}
                      onChange={(checked) =>
                        updateSequence(index, { optional: checked })
                      }
                    />
                    <Button
                      size="xs"
                      variant="ghost"
                      className="ml-auto text-bad hover:bg-bad-soft"
                      aria-label={`Remove sequence step ${index + 1}`}
                      onClick={() =>
                        onChange({
                          sequence: sequence.filter(
                            (_, position) => position !== index,
                          ),
                        })
                      }
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-[11px] text-muted">No sequence declared.</div>
          )}
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Page map overrides
            </span>
            <Button
              size="xs"
              variant="ghost"
              disabled={!pageTypeNames.length}
              onClick={() => {
                const page = mapRows.length
                  ? Math.max(...mapRows.map(([value]) => value)) + 1
                  : 1;
                commitPageMap([...mapRows, [page, fallbackPageType]]);
              }}
            >
              <Plus className="h-3 w-3" />
              Add override
            </Button>
          </div>
          {mapRows.length ? (
            <div className="flex flex-col gap-1.5">
              {mapRows.map(([page, pageType], index) => (
                <div key={`${page}-${index}`} className="flex items-center gap-2">
                  <span className="text-[11px] text-muted">p</span>
                  <Input
                    aria-label={`Page map row ${index + 1} page`}
                    type="number"
                    min={1}
                    className="w-20"
                    value={String(page)}
                    onChange={(event) => {
                      const parsed = Math.max(1, Math.trunc(Number(event.target.value) || 1));
                      commitPageMap(
                        mapRows.map(([value, type], position) =>
                          position === index ? [parsed, type] : [value, type],
                        ),
                      );
                    }}
                  />
                  <span className="text-[11px] text-muted">→</span>
                  <Select
                    aria-label={`Page map row ${index + 1} page type`}
                    className="w-44"
                    value={pageType}
                    onChange={(event) =>
                      commitPageMap(
                        mapRows.map(([value, type], position) =>
                          position === index ? [value, event.target.value] : [value, type],
                        ),
                      )
                    }
                  >
                    {pageTypeNames.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </Select>
                  <Button
                    size="xs"
                    variant="ghost"
                    className="text-bad hover:bg-bad-soft"
                    aria-label={`Remove page map row ${index + 1}`}
                    onClick={() =>
                      commitPageMap(
                        mapRows.filter((_, position) => position !== index),
                      )
                    }
                  >
                    <Trash2 className="h-3 w-3" />
                  </Button>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-[11px] text-muted">None.</div>
          )}
        </div>
      </div>
    </Card>
  );
}
