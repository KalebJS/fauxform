import { useEffect, useState } from "react";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { FolderOpen, ListChecks, RefreshCw, ScanEye, ShieldCheck } from "lucide-react";
import { toast } from "sonner";

import { useManifest, usePiiQueue } from "@/api/queries";
import { ReviewFields } from "@/components/ReviewFields";
import { ReviewPages } from "@/components/ReviewPages";
import { ReviewPiiQueue } from "@/components/ReviewPiiQueue";
import { ReviewSummary } from "@/components/ReviewSummary";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  Spinner,
} from "@/components/ui";
import { fieldEntityKeys } from "@/lib/config";
import { manifestRecords } from "@/lib/manifest";
import { getLastOut, recentOuts, rememberOut } from "@/lib/storage";
import { useConfig } from "@/state/config";

export function ReviewStep() {
  const search = useSearch({ from: "/review" });
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const config = useConfig();
  const effectiveOut = search.out || getLastOut();
  const [outInput, setOutInput] = useState(effectiveOut);
  const [recent, setRecent] = useState<string[]>([]);

  useEffect(() => {
    setOutInput(effectiveOut);
  }, [effectiveOut]);

  useEffect(() => {
    setRecent(recentOuts());
  }, [effectiveOut]);

  const manifest = useManifest(effectiveOut || undefined);
  const piiQueue = usePiiQueue(effectiveOut || undefined);
  const records = manifestRecords(manifest.data);
  const activeEntityKeys = fieldEntityKeys(config.fields);
  const mode = search.mode ?? "fields";
  const docIndex = Math.max(0, Math.min(search.doc ?? 0, Math.max(0, records.length - 1)));

  const load = () => {
    const value = outInput.trim();
    if (!value) {
      toast.error("Enter an output directory");
      return;
    }
    rememberOut(value);
    void navigate({
      to: "/review",
      search: { ...search, out: value, doc: 0 },
    });
  };

  const setMode = (next: "fields" | "pages" | "pii") => {
    void navigate({
      to: "/review",
      search: { ...search, mode: next },
      replace: true,
    });
  };

  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-3">
      <Card>
        <CardHeader
          title="Review output"
          description="Load a run directory containing manifest.jsonl and masked PDFs."
          actions={
            <>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => void manifest.refetch()}
                disabled={!effectiveOut}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh
              </Button>
              <Button size="sm" variant="primary" onClick={load}>
                <FolderOpen className="h-3.5 w-3.5" />
                Load
              </Button>
            </>
          }
        />
        <div className="flex flex-wrap items-end gap-2 p-4">
          <label className="flex min-w-[280px] flex-1 flex-col gap-1">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Output directory
            </span>
            <Input
              aria-label="Output directory"
              value={outInput}
              onChange={(event) => setOutInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") load();
              }}
              placeholder="./out"
              spellCheck={false}
            />
          </label>
          {recent.length ? (
            <label className="flex flex-col gap-1">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                Recent
              </span>
              <select
                className="h-8 rounded-md border border-line bg-panel px-2 text-xs"
                value=""
                onChange={(event) => {
                  if (event.target.value) setOutInput(event.target.value);
                }}
              >
                <option value="">choose…</option>
                {recent.map((out) => (
                  <option key={out} value={out}>
                    {out}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <div className="flex flex-wrap items-center gap-1.5 pb-0.5">
            {manifest.isFetching ? (
              <Badge tone="info">
                <Spinner className="mr-1 h-3 w-3" /> loading
              </Badge>
            ) : (
              <Badge tone={records.length ? "ok" : "warn"}>
                {records.length} document(s)
              </Badge>
            )}
            <Badge>{effectiveOut}</Badge>
          </div>
        </div>
      </Card>

      {manifest.error ? (
        <div className="rounded-lg border border-bad/20 bg-bad-soft px-3 py-2 text-xs text-bad">
          {manifest.error instanceof Error ? manifest.error.message : String(manifest.error)}
        </div>
      ) : null}

      {manifest.isLoading ? (
        <div className="flex items-center gap-2 px-1 text-xs text-muted">
          <Spinner /> Loading manifest…
        </div>
      ) : !records.length ? (
        <EmptyState
          icon={<ListChecks className="h-7 w-7" />}
          title="No manifest records"
          description={`No manifest.jsonl records found in ${effectiveOut}. Run a batch first, or choose another output directory.`}
          action={
            <Link
              to="/run"
              search={search}
              className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3 text-sm font-medium text-white hover:bg-blue-700"
            >
              Go to Run
            </Link>
          }
        />
      ) : (
        <>
          <ReviewSummary records={records} />
          <div className="flex items-center gap-1 border-b border-line">
            <button
              type="button"
              onClick={() => setMode("fields")}
              className={`inline-flex h-9 items-center gap-1.5 border-b-2 px-3 text-xs font-medium transition ${
                mode === "fields"
                  ? "border-accent text-accent"
                  : "border-transparent text-muted hover:text-ink"
              }`}
            >
              <ListChecks className="h-3.5 w-3.5" />
              Field crops
            </button>
            <button
              type="button"
              onClick={() => setMode("pages")}
              className={`inline-flex h-9 items-center gap-1.5 border-b-2 px-3 text-xs font-medium transition ${
                mode === "pages"
                  ? "border-accent text-accent"
                  : "border-transparent text-muted hover:text-ink"
              }`}
            >
              <ScanEye className="h-3.5 w-3.5" />
              Page inspector
            </button>
            <button
              type="button"
              onClick={() => setMode("pii")}
              className={`inline-flex h-9 items-center gap-1.5 border-b-2 px-3 text-xs font-medium transition ${
                mode === "pii"
                  ? "border-accent text-accent"
                  : "border-transparent text-muted hover:text-ink"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              PII queue
              {piiQueue.data?.length ? (
                <Badge tone="warn">{piiQueue.data.length}</Badge>
              ) : null}
            </button>
          </div>

          {mode === "fields" ? (
            <ReviewFields records={records} out={effectiveOut} />
          ) : mode === "pii" ? (
            <ReviewPiiQueue
              records={records}
              out={effectiveOut}
              rows={piiQueue.data ?? []}
              loading={piiQueue.isLoading}
              error={
                piiQueue.error
                  ? piiQueue.error instanceof Error
                    ? piiQueue.error.message
                    : String(piiQueue.error)
                  : null
              }
              activeConfigPath={config.configPath}
              activeEntityKeys={activeEntityKeys}
              dirty={config.dirty}
              onAccepted={async () => {
                await Promise.all([
                  manifest.refetch(),
                  piiQueue.refetch(),
                  queryClient.invalidateQueries({ queryKey: ["manifest"] }),
                  queryClient.invalidateQueries({
                    queryKey: ["config-entity-keys"],
                  }),
                  // Accepted candidates were written to the config on disk.
                  // Reload so a later Save cannot overwrite them with stale
                  // in-memory fields. A dirty config is blocked earlier when
                  // the target is the active config, and an unrelated target
                  // leaves these unsaved edits alone.
                  ...(config.dirty ? [] : [config.reload()]),
                ]);
              }}
            />
          ) : (
            <ReviewPages
              records={records}
              out={effectiveOut}
              docIndex={docIndex}
              onDocChange={(index) =>
                void navigate({
                  to: "/review",
                  search: { ...search, doc: index },
                  replace: true,
                })
              }
            />
          )}
        </>
      )}
    </div>
  );
}
