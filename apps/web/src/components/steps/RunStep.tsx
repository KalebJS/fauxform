import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  ArrowRight,
  Ban,
  FolderSearch,
  Play,
  RefreshCw,
  RotateCcw,
  TestTube2,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "@/api/client";
import { useJob, usePdfs } from "@/api/queries";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Checkbox,
  EmptyState,
  Field,
  Input,
  Spinner,
  Stat,
} from "@/components/ui";
import { basename, dirname, formatSeconds, isTerminalJobState, statusTone } from "@/lib/format";
import { getLastOut, rememberOut } from "@/lib/storage";
import { useConfig } from "@/state/config";

export function RunStep() {
  const config = useConfig();
  const search = useSearch({ from: "/run" });
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const referencePath = search.pdf || String(config.raw?.reference?.pdf ?? "");
  const [dir, setDir] = useState(referencePath ? dirname(referencePath) : "");
  const [dirTouched, setDirTouched] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [seed, setSeed] = useState(1);
  const [out, setOut] = useState(search.out || getLastOut());
  const [allowUnrecognized, setAllowUnrecognized] = useState(false);
  const [requireRegistration, setRequireRegistration] = useState(false);
  const [requirePageTypes, setRequirePageTypes] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  const pdfs = usePdfs(dir || undefined, config.configPath ?? undefined);
  const job = useJob(jobId);

  useEffect(() => {
    if (!dirTouched && referencePath) setDir(dirname(referencePath));
  }, [dirTouched, referencePath]);

  useEffect(() => {
    if (!pdfs.data?.length) return;
    setSelected((previous) => {
      const visible = pdfs.data?.some((item) => previous.has(item.path));
      if (visible) return previous;
      const match = pdfs.data?.find(
        (item) => item.path === referencePath || item.name === basename(referencePath),
      );
      return match ? new Set([match.path]) : previous;
    });
  }, [pdfs.data, referencePath]);

  useEffect(() => {
    if (!job.data) return;
    if (isTerminalJobState(job.data.state)) {
      rememberOut(job.data.out);
      void queryClient.invalidateQueries({ queryKey: ["manifest"] });
      void queryClient.invalidateQueries({ queryKey: ["pii-queue"] });
    }
  }, [job.data, queryClient]);

  const inputs = useMemo(
    () => (pdfs.data ?? []).filter((item) => selected.has(item.path)).map((item) => item.path),
    [pdfs.data, selected],
  );

  const start = async (paths: string[]) => {
    if (!config.configPath) {
      toast.error("Open a config first");
      return;
    }
    if (config.dirty) {
      toast.error("Save field changes before running");
      return;
    }
    if (!paths.length) {
      toast.error("Select at least one input PDF");
      return;
    }
    setStarting(true);
    setJobId(null);
    try {
      const response = await api.run({
        config: config.configPath,
        inputs: paths,
        seed,
        out,
        allow_unrecognized: allowUnrecognized,
        require_registration: requireRegistration,
        require_page_types: requirePageTypes,
      });
      setJobId(response.job_id);
      rememberOut(out);
      void navigate({
        to: "/run",
        search: { ...search, out },
        replace: true,
      });
      toast.success(`Started ${paths.length} document(s)`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally {
      setStarting(false);
    }
  };

  const cancel = async () => {
    if (!jobId) return;
    try {
      await api.cancel(jobId);
      toast.info("Cancellation requested");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    }
  };

  const toggle = (path: string, checked: boolean) => {
    setSelected((previous) => {
      const next = new Set(previous);
      if (checked) next.add(path);
      else next.delete(path);
      return next;
    });
  };

  const jobData = job.data;
  const running = jobData?.state === "running" || jobData?.state === "queued";
  const finished = isTerminalJobState(jobData?.state);
  const doneCount =
    jobData?.docs.filter(
      (doc) => doc.status === "done" || doc.status === "verify-failed",
    ).length ?? 0;
  const warningCount =
    jobData?.docs.reduce((total, doc) => total + (doc.warnings?.length ?? 0), 0) ?? 0;
  const parseWarnings =
    jobData?.docs.flatMap((doc) =>
      (doc.warnings ?? [])
        .filter((warning) =>
          /fallback|escalat|dynamic parse|requires review|low ocr|OCR words|median OCR|contains ink|requested OCR engine/i.test(
            warning,
          ),
        )
        .map((warning) => `${doc.input}: ${warning}`),
    ) ?? [];

  if (!config.configPath) {
    return (
      <EmptyState
        icon={<Play className="h-7 w-7" />}
        title="No config loaded"
        description="Create or open a project in Document, then return here to test one input or run a batch."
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

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-3">
      {config.dirty ? (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-xs text-warn">
          <span>Field changes are not saved. The batch runner uses the YAML on disk.</span>
          <Link
            to="/fields"
            search={search}
            className="shrink-0 rounded-md border border-warn/30 bg-panel px-2 py-1 font-medium text-warn hover:bg-warn-soft"
          >
            Save in Fields
          </Link>
        </div>
      ) : null}

      {finished && parseWarnings.length ? (
        <div className="flex flex-col gap-2 rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-[11px] leading-5 text-warn">
          <span className="font-semibold">
            Dynamic parse warnings need review ({parseWarnings.length})
          </span>
          {parseWarnings.slice(0, 4).map((warning, index) => (
            <span key={index} className="break-words">
              • {warning}
            </span>
          ))}
          {parseWarnings.length > 4 ? (
            <span>• … {parseWarnings.length - 4} more in the document warnings</span>
          ) : null}
          <Link
            to="/review"
            search={{ ...search, out: jobData?.run_dir || jobData?.out || out, mode: "pages" }}
            className="inline-flex h-8 w-fit items-center gap-1 rounded-md bg-accent px-2.5 text-xs font-medium text-white hover:bg-blue-700"
          >
            Review pages
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader
            title="Inputs"
            description="PDFs from the scan directory. Masked outputs are excluded."
            actions={
              <>
                <Button
                  size="xs"
                  variant="ghost"
                  onClick={() => setSelected(new Set((pdfs.data ?? []).map((item) => item.path)))}
                >
                  Select all
                </Button>
                <Button size="xs" variant="ghost" onClick={() => setSelected(new Set())}>
                  Clear
                </Button>
              </>
            }
          />
          <div className="flex flex-col gap-3 p-4">
            <Field label="Scan directory" hint="Leave blank to use the config directory and samples/.">
              <div className="flex gap-1.5">
                <Input
                  aria-label="Scan directory"
                  value={dir}
                  onChange={(event) => {
                    setDirTouched(true);
                    setDir(event.target.value);
                  }}
                  placeholder="samples"
                  spellCheck={false}
                />
                <Button size="sm" variant="secondary" onClick={() => void pdfs.refetch()}>
                  <RefreshCw className="h-3.5 w-3.5" />
                  Scan
                </Button>
              </div>
            </Field>

            <div className="max-h-72 overflow-auto rounded-md border border-line">
              {pdfs.isLoading ? (
                <div className="flex items-center gap-2 px-3 py-4 text-xs text-muted">
                  <Spinner /> Scanning PDFs…
                </div>
              ) : pdfs.error ? (
                <div className="px-3 py-4 text-xs text-bad">
                  {pdfs.error instanceof Error ? pdfs.error.message : String(pdfs.error)}
                </div>
              ) : !pdfs.data?.length ? (
                <div className="px-3 py-4 text-xs text-muted">
                  No PDFs found. Generate samples with{" "}
                  <code className="rounded bg-slate-100 px-1 font-mono">
                    python samples/make_samples.py
                  </code>
                  .
                </div>
              ) : (
                pdfs.data.map((item) => {
                  const isReference =
                    item.path === referencePath || item.name === basename(referencePath);
                  return (
                    <label
                      key={item.path}
                      className="flex cursor-pointer items-start gap-2 border-b border-line/60 px-3 py-2 text-xs last:border-0 hover:bg-slate-50"
                    >
                      <input
                        type="checkbox"
                        className="mt-0.5 h-3.5 w-3.5 rounded border-line text-accent focus:ring-accent"
                        checked={selected.has(item.path)}
                        onChange={(event) => toggle(item.path, event.target.checked)}
                      />
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{item.name}</span>
                        <span className="block truncate font-mono text-[10px] text-muted">
                          {item.path}
                        </span>
                      </span>
                      {isReference ? <Badge className="ml-auto">reference</Badge> : null}
                    </label>
                  );
                })
              )}
            </div>
            <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
              <span>{inputs.length} selected</span>
              {pdfs.isFetching ? (
                <span className="inline-flex items-center gap-1">
                  <Spinner className="h-3 w-3" /> refreshing
                </span>
              ) : null}
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title="Run settings" description="The API writes a manifest and masked PDFs." />
          <div className="flex flex-col gap-3 p-4">
            <div className="grid grid-cols-2 gap-2">
              <Field label="Seed">
                <Input
                  aria-label="Seed"
                  type="number"
                  value={seed}
                  onChange={(event) => setSeed(Number(event.target.value) || 1)}
                />
              </Field>
              <Field label="Output directory">
                <Input
                  aria-label="Output directory"
                  value={out}
                  onChange={(event) => setOut(event.target.value)}
                  spellCheck={false}
                />
              </Field>
            </div>

            <div className="flex flex-col gap-1.5 rounded-md border border-line bg-slate-50 px-3 py-2.5">
              <Checkbox
                label="Accept unrecognized pages"
                ariaLabel="Allow unrecognized pages"
                checked={allowUnrecognized}
                onChange={setAllowUnrecognized}
                disabled={running}
              />
              <p className="pl-5 text-[10px] leading-4 text-muted">
                Otherwise an unmatched cover or extra page fails verification.
              </p>
              <Checkbox
                label="Require registration"
                ariaLabel="Require registration"
                checked={requireRegistration}
                onChange={setRequireRegistration}
                disabled={running}
              />
              <p className="pl-5 text-[10px] leading-4 text-muted">
                Fail field pages that fall back to identity registration.
              </p>
              <Checkbox
                label="Require page types"
                ariaLabel="Require page types"
                checked={requirePageTypes}
                onChange={setRequirePageTypes}
                disabled={running}
              />
              <p className="pl-5 text-[10px] leading-4 text-muted">
                Fail when a configured page type is absent, instead of leaving
                those fields unmasked with a warning.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <Button
                variant="secondary"
                onClick={() => void start(inputs)}
                loading={starting}
                disabled={running}
              >
                <Play className="h-4 w-4" />
                Run selected
              </Button>
              <Button
                variant="primary"
                onClick={() =>
                  void start(referencePath ? [referencePath] : inputs.slice(0, 1))
                }
                loading={starting}
                disabled={running || !referencePath}
              >
                <TestTube2 className="h-4 w-4" />
                Test reference
              </Button>
            </div>

            {jobId ? (
              <div className="flex items-center justify-between gap-2 rounded-md border border-line bg-slate-50 px-2.5 py-2 text-[11px]">
                <span className="inline-flex items-center gap-1.5 text-muted">
                  {running ? <Spinner className="h-3 w-3" /> : null}
                  {jobData ? `Job ${jobData.state}` : "Starting job…"}
                </span>
                {running ? (
                  <Button size="xs" variant="ghost" onClick={() => void cancel()}>
                    <Ban className="h-3 w-3" />
                    Cancel
                  </Button>
                ) : (
                  <Button size="xs" variant="ghost" onClick={() => setJobId(null)}>
                    <RotateCcw className="h-3 w-3" />
                    Clear
                  </Button>
                )}
              </div>
            ) : null}

            {finished && jobData ? (
              <div className="flex flex-col gap-2 rounded-md border border-line bg-slate-50 p-2.5 text-[11px]">
                <div className="flex flex-wrap gap-2">
                  <Stat label="Done" value={`${doneCount}/${jobData.docs.length}`} />
                  <Stat label="Warnings" value={warningCount} />
                  <Stat label="Output" value={jobData.run_dir || jobData.out} />
                </div>
                <Link
                  to="/review"
                  search={{ ...search, out: jobData.run_dir || jobData.out, mode: "fields" }}
                  className="inline-flex h-8 items-center justify-center gap-1 rounded-md bg-accent px-2.5 text-xs font-medium text-white hover:bg-blue-700"
                >
                  Review results
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            ) : null}

            {jobData?.error ? (
              <p className="rounded-md bg-bad-soft px-2.5 py-2 text-[11px] leading-4 text-bad">
                {jobData.error}
              </p>
            ) : null}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Progress"
          description="Per-document status from the background batch worker."
          actions={
            jobData ? (
              <Badge tone={statusTone(jobData.state)}>{jobData.state}</Badge>
            ) : (
              <Badge>idle</Badge>
            )
          }
        />
        {job.error ? (
          <div className="border-b border-bad/20 bg-bad-soft px-4 py-2 text-xs text-bad">
            {job.error instanceof Error ? job.error.message : String(job.error)}
          </div>
        ) : null}
        {!jobData ? (
          <div className="flex items-center gap-2 px-4 py-6 text-xs text-muted">
            <FolderSearch className="h-4 w-4" />
            No job yet. Run selected or test the reference PDF.
          </div>
        ) : (
          <div className="overflow-auto">
            <table className="w-full border-collapse text-[11px]">
              <thead className="bg-slate-50 text-left text-[10px] uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-3 py-2">Input</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Fields</th>
                  <th className="px-3 py-2">Warnings</th>
                  <th className="px-3 py-2">Elapsed</th>
                  <th className="px-3 py-2">Error</th>
                </tr>
              </thead>
              <tbody>
                {jobData.docs.map((doc) => (
                  <tr key={doc.input} className="border-t border-line align-top">
                    <td className="px-3 py-2 font-medium">{doc.input}</td>
                    <td className="px-3 py-2">
                      <Badge tone={statusTone(doc.status)}>{doc.status}</Badge>
                    </td>
                    <td className="px-3 py-2 tabular-nums">{doc.fields}</td>
                    <td className="px-3 py-2">
                      {doc.warnings?.length ? (
                        <details>
                          <summary className="cursor-pointer text-warn">
                            {doc.warnings.length}
                          </summary>
                          <ul className="mt-1 list-disc pl-4 text-[10px] text-muted">
                            {doc.warnings.map((warning, index) => (
                              <li key={index}>{warning}</li>
                            ))}
                          </ul>
                        </details>
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 tabular-nums">{formatSeconds(doc.elapsed_s)}</td>
                    <td className="max-w-[320px] px-3 py-2 text-bad">
                      {doc.error ? <span className="break-words">{doc.error}</span> : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
