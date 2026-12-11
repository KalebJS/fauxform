import { useEffect, useRef, useState } from "react";
import { ChevronDown, Plus, Trash2 } from "lucide-react";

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
import { cn } from "@/lib/cn";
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
const PRIMARY_RULE_KEY = ["text_any", "Any text"] as const;
const ADVANCED_RULE_KEYS = [
  ["text_all", "All text"],
  ["text_none", "None of"],
  ["regex", "Regex"],
] as const;

type RuleKey =
  | (typeof PRIMARY_RULE_KEY)[0]
  | (typeof ADVANCED_RULE_KEYS)[number][0];

function advancedConditionCount(rule: Record<string, unknown>): number {
  return ADVANCED_RULE_KEYS.reduce((count, [key]) => {
    const value = rule[key];
    return count + (Array.isArray(value) && value.length ? 1 : 0);
  }, 0);
}

function LinesEditor({
  label,
  values,
  autoFocus = false,
  onChange,
}: {
  label: string;
  values: unknown;
  autoFocus?: boolean;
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
        autoFocus={autoFocus}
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

function RuleCard({
  rule,
  index,
  pageTypeNames,
  autoFocus,
  onPageTypeChange,
  onConditionChange,
  onRemove,
}: {
  rule: Record<string, unknown>;
  index: number;
  pageTypeNames: string[];
  autoFocus: boolean;
  onPageTypeChange: (pageType: string) => void;
  onConditionChange: (key: RuleKey, values: string[]) => void;
  onRemove: () => void;
}) {
  const advancedCount = advancedConditionCount(rule);
  const hasPrimary =
    Array.isArray(rule.text_any) && rule.text_any.length > 0;
  // Advanced-only rules would otherwise look empty, so open them once.
  const [showAdvanced, setShowAdvanced] = useState(
    advancedCount > 0 && !hasPrimary,
  );

  return (
    <div
      className={cn(
        "rounded-md border p-2.5",
        ruleHasCondition(rule)
          ? "border-line bg-slate-50/60"
          : "border-dashed border-line bg-panel",
      )}
    >
      <div className="mb-2 flex items-center gap-2">
        <Badge tone="info">rule {index + 1}</Badge>
        <Select
          aria-label={`Rule ${index + 1} page type`}
          className="w-44"
          value={String(rule.page_type ?? pageTypeNames[0] ?? "")}
          onChange={(event) => onPageTypeChange(event.target.value)}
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
          onClick={onRemove}
        >
          <Trash2 className="h-3 w-3" />
        </Button>
      </div>
      <LinesEditor
        label={`Rule ${index + 1} ${PRIMARY_RULE_KEY[1]}`}
        values={rule[PRIMARY_RULE_KEY[0]]}
        autoFocus={autoFocus}
        onChange={(values) => onConditionChange(PRIMARY_RULE_KEY[0], values)}
      />
      <button
        type="button"
        className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-muted hover:text-ink"
        aria-expanded={showAdvanced}
        onClick={() => setShowAdvanced((value) => !value)}
      >
        <ChevronDown
          className={cn("h-3 w-3 transition", showAdvanced && "rotate-180")}
        />
        More conditions{advancedCount ? ` (${advancedCount})` : ""}
      </button>
      {showAdvanced ? (
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          {ADVANCED_RULE_KEYS.map(([key, label]) => (
            <LinesEditor
              key={key}
              label={`Rule ${index + 1} ${label}`}
              values={rule[key]}
              onChange={(values) => onConditionChange(key, values)}
            />
          ))}
        </div>
      ) : null}
    </div>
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
  const [focusIndex, setFocusIndex] = useState<number | null>(null);

  const updateRule = (index: number, key: RuleKey, values: string[]) => {
    const next = rules.map((rule, candidate) => {
      if (candidate !== index) return rule;
      const copy = { ...rule };
      if (values.length) copy[key] = values;
      else delete copy[key];
      return copy;
    });
    // Empty rules stay editable here and are dropped by buildSavePayload.
    onChange({ rules: next });
  };

  const updateRulePageType = (index: number, pageType: string) => {
    onChange({
      rules: rules.map((rule, candidate) =>
        candidate === index ? { ...rule, page_type: pageType } : rule,
      ),
    });
  };

  const addRule = () => {
    setFocusIndex(rules.length);
    onChange({ rules: [...rules, { page_type: fallbackPageType }] });
  };

  const removeRule = (index: number) => {
    onChange({ rules: rules.filter((_, position) => position !== index) });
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
              disabled={!pageTypeNames.length}
              onClick={addRule}
            >
              <Plus className="h-3 w-3" />
              Add rule
            </Button>
          </div>
          {rules.length ? (
            <div className="flex flex-col gap-2">
              {rules.map((rule, index) => (
                <RuleCard
                  key={index}
                  rule={rule}
                  index={index}
                  pageTypeNames={pageTypeNames}
                  autoFocus={focusIndex === index}
                  onPageTypeChange={(pageType) =>
                    updateRulePageType(index, pageType)
                  }
                  onConditionChange={(key, values) =>
                    updateRule(index, key, values)
                  }
                  onRemove={() => removeRule(index)}
                />
              ))}
            </div>
          ) : (
            <div className="text-[11px] text-muted">No text rules.</div>
          )}
          {rules.length ? (
            <p className="mt-1.5 text-[10px] text-muted">
              Empty rules are ignored when you save.
            </p>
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
