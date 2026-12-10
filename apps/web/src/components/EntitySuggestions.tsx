import { useEffect, useState } from "react";
import { Boxes, ShieldCheck } from "lucide-react";
import { toast } from "sonner";

import { api } from "@/api/client";
import type { PiiEntitySuggestion } from "@/api/types";
import { EntityKeyPicker } from "@/components/EntityKeyPicker";
import { Badge, Button, Checkbox } from "@/components/ui";
import { cropUrl } from "@/lib/urls";

type EntitySuggestionsProps = {
  entities: PiiEntitySuggestion[];
  pdf: string;
  configPath: string | null;
  entityKeys?: string[];
  dirty?: boolean;
  heading?: boolean;
  onAccepted: () => Promise<void> | void;
  onAcceptedEntity?: (
    entity: PiiEntitySuggestion,
    members: PiiEntitySuggestion["members"],
  ) => void;
};

function memberBox(member: PiiEntitySuggestion["members"][number]): number[] | null {
  for (const candidate of [
    member.box_source,
    member.box,
    member.box_target,
    member.box_ref,
  ]) {
    if (Array.isArray(candidate) && candidate.length === 4) return candidate;
  }
  return null;
}

export function EntitySuggestions({
  entities,
  pdf,
  configPath,
  entityKeys = [],
  dirty = false,
  heading = true,
  onAccepted,
  onAcceptedEntity,
}: EntitySuggestionsProps) {
  const [keys, setKeys] = useState<Record<number, string>>({});
  const [selected, setSelected] = useState<Record<number, Set<number>>>({});
  const [accepting, setAccepting] = useState<number | null>(null);

  useEffect(() => {
    setKeys({});
    setSelected({});
  }, [entities]);

  if (!entities.length) return null;

  const accept = async (index: number) => {
    const entity = entities[index];
    if (!configPath) {
      toast.error("Open a config before accepting an entity");
      return;
    }
    if (dirty) {
      toast.error("Save or discard field changes before accepting an entity");
      return;
    }
    const key = (keys[index] ?? entity.key).trim();
    if (!key) {
      toast.error("Entity key must not be empty");
      return;
    }
    const readyIndices = entity.members
      .map((member, memberIndex) =>
        (member.box_ref?.length ?? 0) === 4 ? memberIndex : -1,
      )
      .filter((memberIndex) => memberIndex >= 0);
    const chosen = selected[index] ?? new Set(readyIndices);
    const candidates = entity.members
      .filter(
        (member, memberIndex) =>
          (member.box_ref?.length ?? 0) === 4 && chosen.has(memberIndex),
      )
      .map((member) => ({ ...member, entity_key: key }));
    if (!candidates.length) {
      toast.error("Select at least one field-ready member");
      return;
    }
    setAccepting(index);
    try {
      const response = await api.acceptPii({ config: configPath, candidates });
      const accepted = response.fields?.length ?? 0;
      const skipped = response.skipped?.length ?? 0;
      toast.success(
        `Accepted ${accepted} field(s) for ${key}${skipped ? ` · ${skipped} duplicate(s) skipped` : ""}`,
      );
      onAcceptedEntity?.(entity, candidates);
      await onAccepted();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setAccepting(null);
    }
  };

  return (
    <div className="flex flex-col gap-2">
      {heading ? (
        <div className="flex items-center gap-2 text-[11px] text-muted">
          <Boxes className="h-3.5 w-3.5" />
          <span className="font-semibold uppercase tracking-wide">Suggested entities</span>
        </div>
      ) : null}
      {entities.map((entity, index) => {
        const readyIndices = entity.members
          .map((member, memberIndex) =>
            (member.box_ref?.length ?? 0) === 4 ? memberIndex : -1,
          )
          .filter((memberIndex) => memberIndex >= 0);
        const ready = readyIndices.length;
        const chosen = selected[index] ?? new Set(readyIndices);
        const key = keys[index] ?? entity.key;
        return (
          <div
            key={`${entity.key}-${index}`}
            className="rounded-md border border-line bg-panel p-2.5"
          >
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="info">{entity.label}</Badge>
              <Badge tone="purple">{entity.kind}</Badge>
              <Badge tone={entity.confidence >= 0.8 ? "ok" : "warn"}>
                {Number(entity.confidence).toFixed(2)}
              </Badge>
              <span className="text-[10px] text-muted">
                pages {entity.pages.join(", ") || "—"} · {chosen.size}/{ready} selected ·{" "}
                {entity.members.length} member(s)
              </span>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                Entity key
              </span>
              <EntityKeyPicker
                ariaLabel={`Entity key for ${entity.label}`}
                newAriaLabel={`New entity key for ${entity.label}`}
                value={key}
                existingKeys={entityKeys}
                selectClassName="h-7 w-40"
                inputClassName="h-7 w-40"
                placeholder="new entity key"
                onChange={(next) =>
                  setKeys((previous) => ({ ...previous, [index]: next }))
                }
              />
              <Button
                size="xs"
                variant="primary"
                loading={accepting === index}
                disabled={!configPath || dirty || chosen.size === 0}
                onClick={() => void accept(index)}
              >
                <ShieldCheck className="h-3 w-3" />
                Accept entity
              </Button>
            </div>
            {entityKeys.length ? (
              <p className="mt-1 text-[10px] leading-4 text-muted">
                Pick an accepted key to merge these candidates into that entity.
              </p>
            ) : null}
            <ul className="mt-2 grid gap-1">
              {entity.members.map((member, memberIndex) => {
                const box = memberBox(member);
                const crop = box ? cropUrl(pdf, member.page, box) : null;
                return (
                  <li
                    key={`${member.page}-${member.pii_type}-${memberIndex}`}
                    className="flex items-center gap-2 text-[11px]"
                  >
                    <Checkbox
                      label=""
                      ariaLabel={`Select ${member.entity_role || member.pii_type} for ${entity.label}`}
                      checked={chosen.has(memberIndex)}
                      disabled={(member.box_ref?.length ?? 0) !== 4}
                      onChange={(checked) =>
                        setSelected((previous) => {
                          const next = new Set(previous[index] ?? readyIndices);
                          if (checked) next.add(memberIndex);
                          else next.delete(memberIndex);
                          return { ...previous, [index]: next };
                        })
                      }
                    />
                    <span className="w-24 shrink-0 font-mono text-[10px] text-muted">
                      {member.entity_role || member.pii_type}
                    </span>
                    <span className="min-w-0 flex-1 truncate" title={member.text}>
                      {member.text}
                    </span>
                    <span className="shrink-0 text-[10px] text-muted">p.{member.page}</span>
                    {crop ? (
                      <img
                        src={crop}
                        alt={member.text}
                        loading="lazy"
                        className="max-h-6 max-w-16 rounded border border-line bg-white"
                      />
                    ) : (
                      <span className="text-[10px] text-warn">no box</span>
                    )}
                  </li>
                );
              })}
            </ul>
            {entity.reasons.length ? (
              <p className="mt-1.5 text-[10px] leading-4 text-muted">
                {entity.reasons.join(" · ")}
              </p>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
