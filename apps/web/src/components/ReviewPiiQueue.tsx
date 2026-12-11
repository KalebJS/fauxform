import { useMemo, useState } from "react";
import { ListChecks, ScanSearch, ShieldCheck } from "lucide-react";
import { toast } from "sonner";

import { api } from "@/api/client";
import { useConfigEntityKeys } from "@/api/queries";
import type { ManifestRecord, PiiEntitySuggestion, PiiQueueRow } from "@/api/types";
import { EntitySuggestions } from "@/components/EntitySuggestions";
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  Select,
  Spinner,
} from "@/components/ui";
import {
  piiQueueBox,
  piiQueueConfig,
  piiQueueKey,
  piiQueueLabel,
  piiQueuePdf,
  sameConfigPath,
} from "@/lib/pii";
import { cropUrl } from "@/lib/urls";

type ReviewPiiQueueProps = {
  records: ManifestRecord[];
  out: string;
  rows: PiiQueueRow[];
  loading?: boolean;
  error?: string | null;
  activeConfigPath?: string | null;
  activeEntityKeys?: string[];
  dirty?: boolean;
  onAccepted: () => Promise<void> | void;
};

type ReviewEntityGroup = {
  config: string | null;
  pdf: string;
  entity: PiiEntitySuggestion;
  entities: PiiEntitySuggestion[];
};

type ReviewEntitySuggestionProps = {
  group: ReviewEntityGroup;
  activeConfigPath: string | null;
  activeEntityKeys: string[];
  dirty: boolean;
  onAccepted: () => Promise<void> | void;
  onAcceptedEntity: (members: PiiEntitySuggestion["members"]) => void;
};

/**
 * One queued entity group. Keys come from memory when the group belongs to the
 * active config and from the side-effect-free config read otherwise, so a
 * review can span runs with different configs.
 */
function ReviewEntitySuggestion({
  group,
  activeConfigPath,
  activeEntityKeys,
  dirty,
  onAccepted,
  onAcceptedEntity,
}: ReviewEntitySuggestionProps) {
  const isActive = sameConfigPath(group.config, activeConfigPath);
  const fetched = useConfigEntityKeys(isActive ? null : group.config);
  const entityKeys = isActive ? activeEntityKeys : fetched.data ?? [];

  return (
    <EntitySuggestions
      entities={group.entities}
      pdf={group.pdf}
      configPath={group.config}
      entityKeys={entityKeys}
      dirty={dirty}
      heading={false}
      onAccepted={onAccepted}
      onAcceptedEntity={(_entity, members) => onAcceptedEntity(members)}
    />
  );
}

export function ReviewPiiQueue({
  records,
  out,
  rows,
  loading = false,
  error = null,
  activeConfigPath = null,
  activeEntityKeys = [],
  dirty = false,
  onAccepted,
}: ReviewPiiQueueProps) {
  const [docFilter, setDocFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState("all");
  const [maskFilter, setMaskFilter] = useState("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [accepted, setAccepted] = useState<Set<string>>(new Set());
  const [accepting, setAccepting] = useState(false);

  const configFor = (row: PiiQueueRow): string | null =>
    piiQueueConfig(row, records) ?? activeConfigPath ?? null;

  const queue = useMemo(
    () => rows.filter((row) => !accepted.has(piiQueueKey(row, out))),
    [accepted, out, rows],
  );

  const types = useMemo(
    () => [...new Set(queue.map((row) => row.pii_type))].sort(),
    [queue],
  );

  const visible = useMemo(
    () =>
      queue.filter((row) => {
        if (docFilter !== "all" && piiQueueLabel(row) !== docFilter) return false;
        if (typeFilter !== "all" && row.pii_type !== typeFilter) return false;
        if (maskFilter === "masked" && !row.auto_masked) return false;
        if (maskFilter === "advisory" && row.auto_masked) return false;
        return true;
      }),
    [docFilter, maskFilter, queue, typeFilter],
  );

  const entityGroups = useMemo(() => {
    const groups = new Map<string, ReviewEntityGroup>();
    for (const row of visible) {
      if (row.auto_masked) continue;
      const key = String(row.entity_key ?? "").trim();
      if (!key) continue;
      const config =
        piiQueueConfig(row, records) ?? activeConfigPath ?? null;
      const pdf = piiQueuePdf(row, records);
      const groupKey = [
        row.run_id ?? "",
        row.input_path ?? row.input ?? "",
        config ?? "",
        key,
      ].join("|");
      let group = groups.get(groupKey);
      if (!group) {
        const entity: PiiEntitySuggestion = {
          key,
          label: row.entity_label ?? key,
          kind: row.entity_kind ?? "person",
          confidence: 0,
          reasons: row.entity_reasons ?? [],
          members: [],
          pages: [],
        };
        group = { config, pdf, entity, entities: [entity] };
        groups.set(groupKey, group);
      }
      group.entity.members.push(row);
      group.entity.confidence = Math.max(
        group.entity.confidence,
        Number(row.entity_confidence ?? 0),
      );
    }
    for (const group of groups.values()) {
      group.entity.pages = [
        ...new Set(group.entity.members.map((member) => Number(member.page))),
      ].sort((left, right) => left - right);
    }
    return [...groups.values()];
  }, [activeConfigPath, records, visible]);

  const selectable = visible.filter(
    (row) => !row.auto_masked && (row.box_ref?.length ?? 0) === 4,
  );
  const selectedReady = selectable.filter((row) => selected.has(piiQueueKey(row, out)));
  const allSelected =
    selectable.length > 0 &&
    selectable.every((row) => selected.has(piiQueueKey(row, out)));

  const configs = [
    ...new Set(
      rows
        .map((row) => configFor(row))
        .filter((path): path is string => Boolean(path)),
    ),
  ];
  const targetConfig = configs.length === 1 ? configs[0] : null;
  const blockedByDirty =
    dirty &&
    selectedReady.some((row) =>
      sameConfigPath(configFor(row), activeConfigPath),
    );

  const toggle = (row: PiiQueueRow, checked: boolean) => {
    const key = piiQueueKey(row, out);
    setSelected((previous) => {
      const next = new Set(previous);
      if (checked) next.add(key);
      else next.delete(key);
      return next;
    });
  };

  const toggleAll = (checked: boolean) => {
    setSelected((previous) => {
      const next = new Set(previous);
      selectable.forEach((row) => {
        const key = piiQueueKey(row, out);
        if (checked) next.add(key);
        else next.delete(key);
      });
      return next;
    });
  };

  const accept = async () => {
    if (!selectedReady.length) return;
    const groups = new Map<string, PiiQueueRow[]>();
    for (const row of selectedReady) {
      const config = configFor(row);
      if (!config) {
        toast.error(
          "Some candidates have no run config; open the config that produced the run",
        );
        return;
      }
      const group = groups.get(config) ?? [];
      group.push(row);
      groups.set(config, group);
    }
    if (
      dirty &&
      [...groups.keys()].some((config) =>
        sameConfigPath(config, activeConfigPath),
      )
    ) {
      toast.error("Save or discard config changes before accepting PII");
      return;
    }
    setAccepting(true);
    try {
      let written = 0;
      let skipped = 0;
      for (const [config, candidates] of groups) {
        const response = await api.acceptPii({
          config,
          candidates,
        });
        written += response.fields?.length ?? 0;
        skipped += response.skipped?.length ?? 0;
      }
      setAccepted(
        (previous) =>
          new Set([...previous, ...selectedReady.map((row) => piiQueueKey(row, out))]),
      );
      setSelected(new Set());
      toast.success(
        `Accepted ${written} field(s)${skipped ? ` · ${skipped} duplicate(s) skipped` : ""}${
          groups.size > 1 ? ` into ${groups.size} configs` : ""
        }`,
      );
      await onAccepted();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setAccepting(false);
    }
  };

  if (loading && !rows.length) {
    return (
      <div className="flex items-center gap-2 px-1 text-xs text-muted">
        <Spinner /> Loading PII queue…
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-lg border border-bad/20 bg-bad-soft px-3 py-2 text-xs text-bad">
        {error}
      </div>
    );
  }

  if (!rows.length) {
    return (
      <EmptyState
        icon={<ScanSearch className="h-6 w-6" />}
        title="No queued PII candidates"
        description={`No pii_queue.jsonl rows found in ${out}. Run a batch with pii.scan_on_run: true to list detected spans for review.`}
      />
    );
  }

  if (!queue.length) {
    return (
      <EmptyState
        icon={<ShieldCheck className="h-6 w-6" />}
        title="Queue reviewed"
        description={`All ${rows.length} candidate(s) were accepted into ${
          targetConfig ?? (configs.length ? "their run configs" : "the config")
        } this session. Rerun the batch to mask the new fields.`}
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Document
          <Select
            className="w-56"
            value={docFilter}
            onChange={(event) => setDocFilter(event.target.value)}
          >
            <option value="all">All documents</option>
            {[...new Set(queue.map((row) => piiQueueLabel(row)))].map((doc) => (
              <option key={doc} value={doc}>
                {doc}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Type
          <Select
            className="w-44"
            value={typeFilter}
            onChange={(event) => setTypeFilter(event.target.value)}
          >
            <option value="all">All types</option>
            {types.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted">
          State
          <Select
            className="w-40"
            value={maskFilter}
            onChange={(event) => setMaskFilter(event.target.value)}
          >
            <option value="all">All states</option>
            <option value="masked">Auto-masked</option>
            <option value="advisory">Advisory only</option>
          </Select>
        </label>
        <Checkbox
          label="Select all field-ready"
          checked={allSelected}
          onChange={toggleAll}
          className="pb-1.5"
          disabled={!selectable.length}
        />
        <div className="ml-auto flex flex-wrap items-center gap-1.5 pb-0.5">
          <Badge tone={selectedReady.length ? "ok" : "neutral"}>
            {selectedReady.length} selected
          </Badge>
          <Badge tone="warn">
            {queue.length} / {rows.length} pending
          </Badge>
          {targetConfig ? (
            <Badge tone="info">{targetConfig}</Badge>
          ) : configs.length > 1 ? (
            <Badge tone="info">{configs.length} configs</Badge>
          ) : null}
        </div>
      </div>

      {!configs.length ? (
        <p className="rounded-md bg-warn-soft px-2.5 py-2 text-[11px] leading-4 text-warn">
          This manifest has no config path and no config is open. Open the config that
          produced the run before accepting candidates.
        </p>
      ) : blockedByDirty ? (
        <p className="rounded-md bg-warn-soft px-2.5 py-2 text-[11px] leading-4 text-warn">
          Field changes are unsaved. Save or discard them before accepting PII; acceptance
          rewrites the YAML on disk.
        </p>
      ) : null}

      <p className="text-[11px] leading-4 text-muted">
        Candidates were detected during the run. Dynamic parse pages apply them
        automatically (`auto_masked`); accepting those into YAML is usually not
        wanted and is disabled here. Advisory candidates are never applied until
        accepted.
      </p>

      {entityGroups.length ? (
        <div className="flex flex-col gap-2 rounded-lg border border-line bg-panel p-3">
          <div className="flex items-center gap-2 text-[11px] text-muted">
            <Badge tone="info">{entityGroups.length}</Badge>
            <span className="font-semibold uppercase tracking-wide">
              Suggested entities
            </span>
          </div>
          {entityGroups.map((group, index) => (
            <ReviewEntitySuggestion
              key={`${group.entity.key}-${index}`}
              group={group}
              activeConfigPath={activeConfigPath}
              activeEntityKeys={activeEntityKeys}
              dirty={dirty}
              onAccepted={onAccepted}
              onAcceptedEntity={(members) => {
                setAccepted((previous) => {
                  const next = new Set(previous);
                  for (const member of members) {
                    next.add(piiQueueKey(member as PiiQueueRow, out));
                  }
                  return next;
                });
              }}
            />
          ))}
        </div>
      ) : null}

      <div className="overflow-auto rounded-lg border border-line bg-panel">
        <table className="w-full min-w-[920px] border-collapse text-[11px]">
          <thead className="bg-slate-50 text-left text-[10px] uppercase tracking-wide text-muted">
            <tr>
              <th className="px-2 py-2"> </th>
              <th className="px-2 py-2">Document</th>
              <th className="px-2 py-2">Page</th>
              <th className="px-2 py-2">Type</th>
              <th className="px-2 py-2">Score</th>
              <th className="px-2 py-2">Text</th>
              <th className="px-2 py-2">Crop</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => {
              const key = piiQueueKey(row, out);
              const mapped = (row.box_ref?.length ?? 0) === 4;
              const box = piiQueueBox(row);
              const crop = cropUrl(piiQueuePdf(row, records), row.page, box);
              return (
                <tr key={key} className="border-t border-line align-top">
                  <td className="px-2 py-2">
                    <Checkbox
                      label=""
                      ariaLabel={`Select ${row.pii_type} candidate`}
                      checked={selected.has(key)}
                      disabled={!mapped || Boolean(row.auto_masked)}
                      onChange={(checked) => toggle(row, checked)}
                    />
                  </td>
                  <td className="max-w-[180px] px-2 py-2">
                    <div className="truncate font-medium" title={piiQueueLabel(row)}>
                      {piiQueueLabel(row)}
                    </div>
                  </td>
                  <td className="px-2 py-2 tabular-nums">{row.page}</td>
                  <td className="px-2 py-2">
                    <Badge tone="purple">{row.pii_type}</Badge>
                    {row.auto_masked ? (
                      <div className="mt-1">
                        <Badge tone="warn">
                          auto-masked{row.parse_action ? ` · ${row.parse_action}` : ""}
                        </Badge>
                      </div>
                    ) : null}
                    {row.entity_key ? (
                      <div className="mt-1">
                        <Badge tone="info">{row.entity_key}</Badge>
                      </div>
                    ) : null}
                  </td>
                  <td className="px-2 py-2 tabular-nums">
                    {Number(row.confidence).toFixed(2)}
                  </td>
                  <td className="max-w-[220px] px-2 py-2">
                    <div className="truncate" title={row.text}>
                      {row.text}
                    </div>
                    {!mapped ? (
                      <div className="text-[10px] text-warn">no reference box</div>
                    ) : null}
                  </td>
                  <td className="px-2 py-2">
                    {crop ? (
                      <img
                        src={crop}
                        alt={row.text}
                        loading="lazy"
                        className="max-h-10 max-w-28 rounded border border-line bg-white"
                      />
                    ) : (
                      <span className="inline-flex items-center gap-1 text-muted">
                        <ListChecks className="h-3 w-3" /> —
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!visible.length ? (
          <div className="px-4 py-8 text-center text-xs text-muted">
            No queued candidates match the current filters.
          </div>
        ) : null}
      </div>

      <div className="flex items-center justify-between gap-2">
        <div className="text-[11px] text-muted">
          {queue.length} pending · {accepted.size} accepted this session
        </div>
        <Button
          size="sm"
          variant="primary"
          onClick={() => void accept()}
          loading={accepting}
          disabled={
            !selectedReady.length ||
            selectedReady.some((row) => !configFor(row)) ||
            blockedByDirty
          }
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          Accept selected as fields
        </Button>
      </div>
    </div>
  );
}
