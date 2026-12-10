import { Copy, Trash2 } from "lucide-react";
import { useId, useState } from "react";

import type { ConfigRaw, FieldConfig, Generator } from "@/api/types";
import { Badge, Button, Checkbox, Field, Input, Select } from "@/components/ui";
import { generatorType, pageTypes } from "@/lib/config";

type FieldEditorProps = {
  config: ConfigRaw;
  field: FieldConfig;
  onChange: (patch: Partial<FieldConfig>) => void;
  onDuplicate: () => void;
  onDelete: () => void;
};

const KINDS = ["text", "blank", "region", "overlay_image"] as const;
const GENERATORS = [
  "person_name",
  "first_name",
  "last_name",
  "email",
  "phone",
  "digits",
  "date",
  "address",
  "street",
  "city",
  "state",
  "zip",
  "city_state_zip",
  "apt",
  "initial",
  "company",
  "template",
  "pick",
  "constant",
  "blank",
  "signature_scribble",
] as const;

function generatorOf(field: FieldConfig): Generator {
  if (!field.generator) return { type: "blank" };
  if (typeof field.generator === "string") return { type: field.generator };
  return field.generator;
}

function parseGroups(value: string): number[] {
  return value
    .split(/[\s,]+/)
    .filter(Boolean)
    .map(Number)
    .filter((number) => Number.isFinite(number) && number > 0);
}

function parseChoices(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function FieldEditor({
  config,
  field,
  onChange,
  onDuplicate,
  onDelete,
}: FieldEditorProps) {
  const generator = generatorOf(field);
  const type = generatorType(field);
  const box = Array.isArray(field.box) && field.box.length === 4 ? field.box : [0, 0, 0, 0];
  const types = pageTypes(config);
  const fieldKey = `${field.name ?? ""}|${field.page_type ?? ""}`;
  const entityListId = useId();
  const entityKeys = [
    ...new Set(
      (config.fields ?? [])
        .map((item) => {
          const value = item.generator;
          if (!value || typeof value === "string") return "";
          return String(value.key ?? "").trim();
        })
        .filter(Boolean),
    ),
  ].sort();
  const [pinDraftFor, setPinDraftFor] = useState<string | null>(null);
  const showPin = field.page != null || pinDraftFor === fieldKey;

  const updateGenerator = (patch: Partial<Generator>) => {
    onChange({ generator: { ...generator, ...patch } });
  };

  const updateBox = (position: number, value: string) => {
    const number = Number(value);
    if (!Number.isFinite(number)) return;
    const next = [...box];
    next[position] = number;
    onChange({ box: next });
  };

  return (
    <div className="flex flex-col gap-3 p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold">{field.name || "(unnamed)"}</div>
          <div className="mt-0.5 flex flex-wrap gap-1">
            <Badge>{field.kind || "text"}</Badge>
            <Badge tone="info">{type}</Badge>
            {field.source === "auto_pii" ? (
              <Badge tone="purple">
                {field.pii_type || "PII"}
                {field.confidence != null ? ` · ${Number(field.confidence).toFixed(2)}` : ""}
              </Badge>
            ) : null}
          </div>
        </div>
        <div className="flex shrink-0 gap-1">
          <Button size="xs" variant="ghost" onClick={onDuplicate} title="Duplicate field">
            <Copy className="h-3 w-3" />
          </Button>
          <Button size="xs" variant="ghost" onClick={onDelete} title="Delete field">
            <Trash2 className="h-3 w-3 text-bad" />
          </Button>
        </div>
      </div>

      <Field label="Name">
        <Input
          aria-label="Field name"
          value={field.name ?? ""}
          onChange={(event) => onChange({ name: event.target.value })}
          spellCheck={false}
        />
      </Field>

      <div className="grid grid-cols-2 gap-2">
        <Field label="Kind">
          <Select
            aria-label="Field kind"
            value={String(field.kind || "text")}
            onChange={(event) => {
              const kind = event.target.value;
              onChange({
                kind,
                ...(kind === "region" && !field.erase_graphics
                  ? { erase_graphics: "bands" }
                  : {}),
              });
            }}
          >
            {KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {kind}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Generator">
          <Select
            aria-label="Generator type"
            value={type}
            onChange={(event) => {
              const nextType = event.target.value;
              onChange({ generator: { ...generator, type: nextType } });
            }}
          >
            {GENERATORS.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      <div className="flex flex-col gap-2">
        <Field
          label="Page type"
          hint="Applies to every target page recognized as this type."
        >
          <Select
            aria-label="Page type"
            value={field.page_type ?? ""}
            onChange={(event) => onChange({ page_type: event.target.value })}
          >
            <option value="" disabled>
              — choose a page type —
            </option>
            {types.map(([pageType]) => (
              <option key={pageType} value={pageType}>
                {pageType}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex items-center justify-between gap-2">
          <Checkbox
            label="Pin to one target page"
            checked={showPin}
            onChange={(checked) => {
              if (checked) {
                // A pin is a target page number, not the reference page the
                // box was drawn on. Start empty so the user must name it.
                setPinDraftFor(fieldKey);
                return;
              }
              setPinDraftFor(null);
              onChange({ page: undefined });
            }}
          />
          {showPin ? (
            <Input
              type="number"
              min={1}
              className="w-24"
              aria-label="Target page"
              placeholder="target page"
              value={field.page == null ? "" : Number(field.page)}
              onChange={(event) => {
                const value = event.target.value.trim();
                if (!value) {
                  onChange({ page: undefined });
                  return;
                }
                const page = Number(value);
                if (Number.isFinite(page) && page >= 1) onChange({ page });
              }}
            />
          ) : null}
        </div>
        <p className="text-[10px] leading-4 text-muted">
          Pinning routes this field to a target page number, not its reference
          page. Clear the number to apply it to every page of this type.
        </p>
      </div>

      <div>
        <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Box (PDF points)
        </div>
        <div className="grid grid-cols-4 gap-1.5">
          {["x0", "y0", "x1", "y1"].map((label, position) => (
            <label key={label} className="flex flex-col gap-0.5">
              <span className="text-[9px] text-muted">{label}</span>
              <Input
                type="number"
                step="0.1"
                value={Number(box[position] ?? 0)}
                onChange={(event) => updateBox(position, event.target.value)}
              />
            </label>
          ))}
        </div>
      </div>

      <div className="rounded-md border border-line bg-slate-50/60 p-2.5">
        <div className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Generator options
        </div>
        <div className="grid gap-2">
          <Field
            label="Entity key"
            hint="Fields sharing an entity key keep names, email, phone, address and dates consistent. Leave blank to generate independently."
          >
            <Input
              list={entityListId}
              value={String(generator.key ?? "")}
              onChange={(event) => updateGenerator({ key: event.target.value || undefined })}
              placeholder="optional, e.g. employee"
              spellCheck={false}
            />
            <datalist id={entityListId}>
              {entityKeys.map((key) => (
                <option key={key} value={key} />
              ))}
            </datalist>
          </Field>

          {type === "template" ? (
            <Field
              label="Template"
              hint="Use entity attributes such as {first} {last}, {full_name}, {email} or {date:%m/%d/%Y}."
            >
              <Input
                value={String(generator.template ?? "")}
                onChange={(event) =>
                  updateGenerator({ template: event.target.value || undefined })
                }
                placeholder="{first} {last}"
                spellCheck={false}
              />
            </Field>
          ) : null}

          {type === "digits" ? (
            <div className="grid grid-cols-2 gap-2">
              <Field label="Separator">
                <Input
                  value={String(generator.separator ?? "")}
                  onChange={(event) => updateGenerator({ separator: event.target.value })}
                  placeholder="auto"
                />
              </Field>
              <Field label="Groups">
                <Input
                  value={(generator.groups ?? []).join(" ")}
                  onChange={(event) => updateGenerator({ groups: parseGroups(event.target.value) })}
                  placeholder="4 4 4"
                />
              </Field>
            </div>
          ) : null}

          {type === "date" ? (
            <div className="grid gap-2">
              <Field label="Format">
                <Input
                  value={String(generator.format ?? "")}
                  onChange={(event) => updateGenerator({ format: event.target.value })}
                  placeholder="%m/%d/%Y"
                />
              </Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Min age">
                  <Input
                    type="number"
                    value={Number(generator.min_age ?? 18)}
                    onChange={(event) => updateGenerator({ min_age: Number(event.target.value) })}
                  />
                </Field>
                <Field label="Max age">
                  <Input
                    type="number"
                    value={Number(generator.max_age ?? 90)}
                    onChange={(event) => updateGenerator({ max_age: Number(event.target.value) })}
                  />
                </Field>
              </div>
            </div>
          ) : null}

          {type === "pick" ? (
            <Field label="Choices">
              <Input
                value={(generator.choices ?? []).join(", ")}
                onChange={(event) => updateGenerator({ choices: parseChoices(event.target.value) })}
                placeholder="one, two, three"
              />
            </Field>
          ) : null}

          {type === "constant" ? (
            <Field label="Value">
              <Input
                value={String(generator.value ?? "")}
                onChange={(event) => updateGenerator({ value: event.target.value })}
              />
            </Field>
          ) : null}

          {type === "overlay_image" || field.kind === "overlay_image" ? (
            <Field label="Image path">
              <Input
                value={String(generator.image ?? "")}
                onChange={(event) => updateGenerator({ image: event.target.value })}
                placeholder="assets/signature.png"
                spellCheck={false}
              />
            </Field>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <Field label="Font size (pt)">
          <Input
            type="number"
            step="0.5"
            value={field.font_size_pt == null ? "" : Number(field.font_size_pt)}
            onChange={(event) => {
              const value = event.target.value.trim();
              onChange({ font_size_pt: value === "" ? undefined : Number(value) });
            }}
            placeholder="auto"
          />
        </Field>
        {field.kind === "region" ? (
          <Field label="Erase graphics">
            <Select
              value={String(field.erase_graphics ?? "bands")}
              onChange={(event) => onChange({ erase_graphics: event.target.value })}
            >
              <option value="bands">bands</option>
              <option value="touched">touched</option>
              <option value="none">none</option>
            </Select>
          </Field>
        ) : null}
      </div>

      <Checkbox
        label="Verify old value removed"
        checked={field.verify !== false}
        onChange={(checked) => onChange({ verify: checked })}
      />

      {field.anchor ? (
        <div className="rounded-md border border-line px-2.5 py-2 text-[11px] leading-5">
          <div className="flex items-center gap-1.5 font-medium">
            <span className="text-muted">Anchor</span>
            <span className="truncate font-mono text-slate-600">{field.anchor.patch}</span>
          </div>
          {Array.isArray(field.anchor.search) ? (
            <div className="font-mono text-[10px] text-slate-500">
              search: {field.anchor.search.join(", ")}
            </div>
          ) : null}
        </div>
      ) : (
        <p className="text-[11px] leading-4 text-muted">
          No anchor patch. The box resolves through registration; run{" "}
          <code className="rounded bg-slate-100 px-1 font-mono">formmask anchors --auto</code>{" "}
          to add one.
        </p>
      )}
    </div>
  );
}
