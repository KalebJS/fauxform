import { useMemo } from "react";
import { Anchor, AlertTriangle, Sparkles } from "lucide-react";

import type { ConfigRaw, FieldConfig } from "@/api/types";
import { Badge } from "@/components/ui";
import { boxLabel } from "@/lib/coords";
import { generatorLabel, isV2Config } from "@/lib/config";
import { cn } from "@/lib/cn";

type FieldListProps = {
  config: ConfigRaw;
  fields: FieldConfig[];
  selected: number;
  onSelect: (index: number) => void;
};

type Group = {
  key: string;
  label: string;
  page: number | null;
  entries: Array<{ field: FieldConfig; index: number }>;
};

function groupFields(config: ConfigRaw, fields: FieldConfig[]): Group[] {
  if (isV2Config(config)) {
    const order = new Map<string, number>();
    Object.keys(config.reference?.pages ?? {}).forEach((pageType, index) => {
      order.set(pageType, index);
    });
    const groups = new Map<string, Group>();
    fields.forEach((field, index) => {
      const key = field.page_type || "unassigned";
      if (!groups.has(key)) {
        groups.set(key, {
          key,
          label: field.page_type ? `page_type: ${field.page_type}` : "no page_type",
          page: null,
          entries: [],
        });
      }
      groups.get(key)?.entries.push({ field, index });
    });
    return [...groups.values()].sort((a, b) => {
      const aIndex = order.get(a.key) ?? 999;
      const bIndex = order.get(b.key) ?? 999;
      return aIndex - bIndex;
    });
  }

  const groups = new Map<number, Group>();
  fields.forEach((field, index) => {
    const page = Number(field.page ?? 1);
    if (!groups.has(page)) {
      groups.set(page, {
        key: String(page),
        label: `page ${page}`,
        page,
        entries: [],
      });
    }
    groups.get(page)?.entries.push({ field, index });
  });
  return [...groups.values()].sort((a, b) => (a.page ?? 0) - (b.page ?? 0));
}

export function FieldList({ config, fields, selected, onSelect }: FieldListProps) {
  const groups = useMemo(() => groupFields(config, fields), [config, fields]);

  if (!fields.length) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-center text-xs text-muted">
        No fields yet. Draw a box on the page, or use “Add at center”.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 p-2">
      {groups.map((group) => (
        <div key={group.key}>
          <div className="flex items-center justify-between gap-2 px-1 py-1">
            <span className="truncate text-[10px] font-semibold uppercase tracking-wide text-muted">
              {group.label}
            </span>
            <span className="text-[10px] text-muted">{group.entries.length}</span>
          </div>
          <div className="flex flex-col gap-1">
            {group.entries.map(({ field, index }) => {
              const active = index === selected;
              const missingPageType = isV2Config(config) && !field.page_type;
              return (
                <button
                  key={`${field.name}-${index}`}
                  type="button"
                  onClick={() => onSelect(index)}
                  className={cn(
                    "rounded-md border px-2 py-1.5 text-left transition",
                    active
                      ? "border-accent bg-accent-soft"
                      : "border-transparent bg-slate-50 hover:border-line hover:bg-white",
                  )}
                >
                  <div className="flex items-center gap-1.5">
                    <span className="min-w-0 flex-1 truncate text-xs font-semibold">
                      {field.name || "(unnamed)"}
                    </span>
                    <Badge tone={field.kind === "region" ? "purple" : "neutral"}>
                      {field.kind || "text"}
                    </Badge>
                    {field.source === "auto_pii" ? (
                      <Badge tone="info">
                        <Sparkles className="mr-0.5 h-2.5 w-2.5" />
                        PII
                      </Badge>
                    ) : null}
                  </div>
                  <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-muted">
                    <span className="truncate">{generatorLabel(field)}</span>
                    {field.anchor ? (
                      <span className="inline-flex items-center gap-0.5" title={field.anchor.patch}>
                        <Anchor className="h-2.5 w-2.5" />
                        anchor
                      </span>
                    ) : null}
                    {missingPageType ? (
                      <span className="inline-flex items-center gap-0.5 text-warn" title="v2 fields need a page_type">
                        <AlertTriangle className="h-2.5 w-2.5" />
                        no type
                      </span>
                    ) : null}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[10px] text-slate-500">
                    {boxLabel(field.box)}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
