import { useEffect, useRef, useState } from "react";
import { ScanSearch, Sparkles } from "lucide-react";
import { toast } from "sonner";

import { api } from "@/api/client";
import type { PiiCandidate, PiiConfig, PiiEntitySuggestion } from "@/api/types";
import { EntitySuggestions } from "@/components/EntitySuggestions";
import { Badge, Button, Checkbox, EmptyState, Spinner } from "@/components/ui";
import { piiCandidateKey } from "@/lib/pii";
import { cropUrl } from "@/lib/urls";

type PiiPanelProps = {
  configPath: string | null;
  pdf: string;
  page: number;
  pageType?: string;
  pii?: PiiConfig;
  entityKeys?: string[];
  dirty?: boolean;
  onAccepted: () => Promise<void> | void;
};

export function PiiPanel({
  configPath,
  pdf,
  page,
  pageType,
  pii,
  entityKeys = [],
  dirty = false,
  onAccepted,
}: PiiPanelProps) {
  const [candidates, setCandidates] = useState<PiiCandidate[]>([]);
  const [entities, setEntities] = useState<PiiEntitySuggestion[]>([]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [scanning, setScanning] = useState(false);
  const [accepting, setAccepting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scanSequence = useRef(0);

  useEffect(() => {
    // Candidates are page-scoped; never carry them across a different PDF,
    // page, page type or config.  Bump the sequence so an in-flight scan for
    // the previous props cannot publish its result.
    scanSequence.current += 1;
    setCandidates([]);
    setEntities([]);
    setSelected(new Set());
    setError(null);
    setScanning(false);
  }, [configPath, pdf, page, pageType]);

  const scan = async () => {
    if (!pdf) {
      toast.error("No reference PDF selected");
      return;
    }
    const request = ++scanSequence.current;
    setScanning(true);
    setError(null);
    try {
      const result = await api.pii({
        config: configPath ?? undefined,
        pdf,
        page,
        page_type: pageType,
        // Scan with the in-memory policy even when the config is dirty; the
        // API would otherwise read the older settings from disk.
        ...(pii?.detector ? { detector: pii.detector } : {}),
        ...(pii?.language ? { language: pii.language } : {}),
        ...(pii?.model ? { model: pii.model } : {}),
        ...(pii?.min_confidence != null
          ? { min_confidence: pii.min_confidence }
          : {}),
        scan_source: "reference",
      });
      if (request !== scanSequence.current) return;
      const found = result.data.candidates ?? [];
      setCandidates(found);
      setEntities(result.data.entities ?? []);
      setSelected(new Set());
      result.warnings.forEach((warning) => toast.warning(warning));
      if (!found.length) toast.info("No PII candidates found on this page");
    } catch (err) {
      if (request !== scanSequence.current) return;
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      toast.error(message);
    } finally {
      if (request === scanSequence.current) setScanning(false);
    }
  };

  const accept = async () => {
    const chosen = candidates.filter((_, index) => selected.has(index));
    if (!chosen.length) return;
    if (dirty) {
      toast.error("Save or discard field changes before accepting PII");
      return;
    }
    setAccepting(true);
    try {
      const response = await api.acceptPii({
        config: configPath ?? undefined,
        candidates: chosen,
      });
      const accepted = response.fields?.length ?? 0;
      const skipped = response.skipped?.length ?? 0;
      toast.success(
        `Accepted ${accepted} field(s)${skipped ? ` · ${skipped} duplicate(s) skipped` : ""}`,
      );
      setCandidates([]);
      setSelected(new Set());
      await onAccepted();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setAccepting(false);
    }
  };

  const ready = candidates.filter((candidate) => (candidate.box_ref?.length ?? 0) === 4).length;
  const selectedReady = candidates.filter(
    (candidate, index) => selected.has(index) && (candidate.box_ref?.length ?? 0) === 4,
  ).length;

  const toggle = (index: number, checked: boolean) => {
    setSelected((previous) => {
      const next = new Set(previous);
      if (checked) next.add(index);
      else next.delete(index);
      return next;
    });
  };

  return (
    <div className="flex flex-col gap-3 p-3">
      <div>
        <div className="text-sm font-semibold">PII candidates</div>
        <p className="mt-0.5 text-[11px] leading-4 text-muted">
          Scan the reference page, review the crops, then explicitly accept field-ready
          candidates. Nothing is applied automatically.
        </p>
      </div>

      <div className="flex gap-1.5">
        <Button size="sm" variant="primary" onClick={() => void scan()} loading={scanning}>
          <ScanSearch className="h-3.5 w-3.5" />
          Scan
        </Button>
      </div>

      {!configPath ? (
        <p className="rounded-md bg-warn-soft px-2.5 py-2 text-[11px] leading-4 text-warn">
          No config path is active, so candidates cannot be mapped to reference-page boxes.
          Create or open a project in Document first.
        </p>
      ) : null}

      {dirty ? (
        <p className="rounded-md bg-warn-soft px-2.5 py-2 text-[11px] leading-4 text-warn">
          Field changes are unsaved. Save or discard them before accepting PII; acceptance
          rewrites the YAML on disk.
        </p>
      ) : null}

      {error ? (
        <p className="rounded-md bg-bad-soft px-2.5 py-2 text-[11px] leading-4 text-bad">{error}</p>
      ) : null}

      {scanning ? (
        <div className="flex items-center gap-2 text-xs text-muted">
          <Spinner /> Scanning page {page}…
        </div>
      ) : null}

      {!scanning && !candidates.length && !error ? (
        <EmptyState
          icon={<Sparkles className="h-5 w-5" />}
          title="No candidates yet"
          description="Run a scan to list detected spans with reference-page boxes."
          className="px-3 py-6"
        />
      ) : null}

      <EntitySuggestions
        entities={entities}
        pdf={pdf}
        configPath={configPath}
        entityKeys={entityKeys}
        dirty={dirty}
        onAcceptedEntity={(entity, members) => {
          const accepted = new Set(members.map(piiCandidateKey));
          setCandidates((previous) =>
            previous.filter((candidate) => !accepted.has(piiCandidateKey(candidate))),
          );
          setEntities((previous) =>
            previous.filter((candidate) => candidate.key !== entity.key),
          );
          setSelected(new Set());
        }}
        onAccepted={onAccepted}
      />

      {candidates.length ? (
        <>
          <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
            <span>
              {candidates.length} candidate(s) · {ready} field-ready
            </span>
            <Badge tone={ready ? "ok" : "warn"}>{selectedReady} selected</Badge>
          </div>
          <div className="max-h-[360px] overflow-auto rounded-md border border-line">
            <table className="w-full border-collapse text-[11px]">
              <thead className="sticky top-0 bg-slate-50 text-left text-[10px] uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-2 py-1.5"> </th>
                  <th className="px-2 py-1.5">Type</th>
                  <th className="px-2 py-1.5">Score</th>
                  <th className="px-2 py-1.5">Text</th>
                  <th className="px-2 py-1.5">Crop</th>
                </tr>
              </thead>
              <tbody>
                {candidates.map((candidate, index) => {
                  const mapped = (candidate.box_ref?.length ?? 0) === 4;
                  const box =
                    candidate.box_source && candidate.box_source.length === 4
                      ? candidate.box_source
                      : candidate.box;
                  const crop = cropUrl(pdf, candidate.page ?? page, box);
                  return (
                    <tr key={index} className="border-t border-line align-top">
                      <td className="px-2 py-1.5">
                        <Checkbox
                          label=""
                          ariaLabel={`Select ${candidate.pii_type} candidate`}
                          checked={selected.has(index)}
                          disabled={!mapped}
                          onChange={(checked) => toggle(index, checked)}
                        />
                      </td>
                      <td className="px-2 py-1.5">
                        <Badge tone="purple">{candidate.pii_type}</Badge>
                        {candidate.entity_key ? (
                          <div className="mt-1">
                            <Badge tone="info">{candidate.entity_key}</Badge>
                          </div>
                        ) : null}
                      </td>
                      <td className="px-2 py-1.5 tabular-nums">
                        {Number(candidate.confidence).toFixed(2)}
                      </td>
                      <td className="max-w-[140px] px-2 py-1.5">
                        <div className="truncate" title={candidate.text}>
                          {candidate.text}
                        </div>
                        {!mapped ? (
                          <div className="text-[10px] text-warn">no reference box</div>
                        ) : null}
                      </td>
                      <td className="px-2 py-1.5">
                        {crop ? (
                          <img
                            src={crop}
                            alt={candidate.text}
                            loading="lazy"
                            className="max-h-9 max-w-24 rounded border border-line bg-white"
                          />
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Button
            size="sm"
            variant="primary"
            onClick={() => void accept()}
            loading={accepting}
            disabled={!selectedReady}
          >
            Accept selected as fields
          </Button>
        </>
      ) : null}
    </div>
  );
}
