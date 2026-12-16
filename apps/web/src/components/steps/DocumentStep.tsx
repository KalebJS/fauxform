import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  AlertTriangle,
  ArrowRight,
  FolderOpen,
  Plus,
  RefreshCw,
} from "lucide-react";
import { toast } from "sonner";

import { NewProjectCard } from "@/components/NewProjectCard";
import { usePdfInfo, usePdfs } from "@/api/queries";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Select,
  Spinner,
} from "@/components/ui";
import { basename, dirname } from "@/lib/format";
import { changeReferencePdf, pageTypeFor } from "@/lib/config";
import { defaultSearch } from "@/lib/search";
import { pageUrl } from "@/lib/urls";
import { useConfig } from "@/state/config";

export function DocumentStep() {
  const config = useConfig();
  const search = useSearch({ from: "/document" });
  const navigate = useNavigate();

  const [dir, setDir] = useState(search.pdf ? dirname(search.pdf) : "");
  const [configInput, setConfigInput] = useState(config.configPath ?? "");
  const [showNew, setShowNew] = useState(false);

  useEffect(() => {
    setConfigInput(config.configPath ?? "");
  }, [config.configPath]);

  const pdfs = usePdfs(dir || undefined, config.configPath ?? undefined);
  const reference = search.pdf || String(config.raw?.reference?.pdf ?? "");
  const info = usePdfInfo(reference || undefined);

  const options = useMemo(() => {
    const items = pdfs.data ?? [];
    if (!reference) return items;
    const present = items.some(
      (item) => item.path === reference || item.name === basename(reference),
    );
    if (present) return items;
    return [{ path: reference, name: `${basename(reference)} (current)` }, ...items];
  }, [pdfs.data, reference]);

  const selectValue = useMemo(() => {
    if (!reference) return "";
    const exact = options.find(
      (item) => item.path === reference || item.relative === reference,
    );
    if (exact) return exact.path;
    const byName = options.find((item) => item.name === basename(reference));
    return byName?.path ?? reference;
  }, [options, reference]);

  const setPdf = (path: string) => {
    if (!config.raw) {
      toast.error("Open a config before choosing a reference PDF");
      return;
    }
    const option = options.find((item) => item.path === path);
    // Prefer the cwd-relative path so saving does not turn a portable config
    // into one tied to this machine's absolute layout.
    const configPdf = option?.relative || path;
    if (
      config.raw.reference.pdf === path ||
      config.raw.reference.pdf === configPdf
    ) {
      return;
    }
    config.updateReference(changeReferencePdf(config.raw, configPdf));
    if (config.fields.length) {
      toast.warning(
        "Page-type reference pages were kept; verify each mapping for the new PDF before running.",
      );
    }
    void navigate({
      to: "/document",
      search: { ...search, pdf: configPdf, page: 1 },
      replace: true,
    });
  };

  const loadConfig = async () => {
    const target = configInput.trim();
    if (!target) {
      toast.error("Enter a config path");
      return;
    }
    if (config.configPath === target) {
      await reload();
      return;
    }
    if (config.dirty && !window.confirm("Discard unsaved field changes?")) return;
    void navigate({
      to: "/document",
      search: { ...defaultSearch, config: target },
      replace: true,
    });
  };

  const reload = async () => {
    if (config.dirty && !window.confirm("Discard unsaved field changes?")) return;
    try {
      await config.reload();
      toast.success("Reloaded config");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    }
  };

  const startNew = () => {
    if (config.dirty && !window.confirm("Discard unsaved field changes?")) return;
    setShowNew(true);
  };

  const currentPage =
    search.page ?? config.pageTypes[0]?.[1] ?? 1;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-3">
      <Card>
        <CardHeader
          title="Config"
          description="Open an existing YAML, or start a new project from a reference PDF."
          actions={
            <>
              <Button size="sm" variant="secondary" onClick={startNew}>
                <Plus className="h-3.5 w-3.5" />
                New project
              </Button>
              <Button size="sm" variant="ghost" onClick={() => void reload()} disabled={!config.configPath}>
                <RefreshCw className="h-3.5 w-3.5" />
                Reload
              </Button>
              <Button size="sm" variant="primary" onClick={loadConfig}>
                <FolderOpen className="h-3.5 w-3.5" />
                Load
              </Button>
            </>
          }
        />
        <div className="grid gap-3 p-4 md:grid-cols-[1fr_auto]">
          <Field label="Config path" hint="Relative paths resolve from the fauxform process working directory.">
            <Input
              aria-label="Config path"
              value={configInput}
              onChange={(event) => setConfigInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") loadConfig();
              }}
              placeholder="examples/form4471c.yaml"
              spellCheck={false}
            />
          </Field>
          <div className="flex flex-wrap items-end gap-2 pb-0.5">
            {config.loading ? (
              <Badge tone="info">
                <Spinner className="mr-1 h-3 w-3" /> loading
              </Badge>
            ) : config.configPath ? (
              <>
                <Badge tone="ok">loaded</Badge>
                <Badge>{config.raw?.name || "untitled"}</Badge>
                <Badge>v{config.raw?.version ?? 2}</Badge>
                <Badge>{config.fields.length} fields</Badge>
              </>
            ) : (
              <Badge tone="warn">no config</Badge>
            )}
          </div>
        </div>
        {config.configPath ? (
          <div className="border-t border-line px-4 py-2 text-[11px] text-muted">
            Active path: <span className="font-mono text-slate-600">{config.configPath}</span>
          </div>
        ) : null}
      </Card>

      {!config.raw ? (
        <NewProjectCard />
      ) : (
        <>
          {showNew ? (
            <NewProjectCard
              onCancel={() => setShowNew(false)}
              onCreated={() => setShowNew(false)}
            />
          ) : null}
          <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
            <Card>
              <CardHeader
                title="Reference PDF"
                description="Fields are drawn in this PDF's page points."
              />
              <div className="flex flex-col gap-3 p-4">
                <Field label="PDF">
                  <Select
                    aria-label="Reference PDF"
                    value={selectValue}
                    onChange={(event) => setPdf(event.target.value)}
                    disabled={options.length === 0}
                  >
                    {options.length === 0 ? <option value="">No PDFs found</option> : null}
                    {options.map((item) => (
                      <option key={item.path} value={item.path}>
                        {item.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Scan directory" hint="Leave blank to scan the config directory and samples/.">
                  <div className="flex gap-1.5">
                    <Input
                      aria-label="Scan directory"
                      value={dir}
                      onChange={(event) => setDir(event.target.value)}
                      placeholder="samples"
                      spellCheck={false}
                    />
                    <Button size="sm" variant="secondary" onClick={() => void pdfs.refetch()}>
                      <RefreshCw className="h-3.5 w-3.5" />
                      Scan
                    </Button>
                  </div>
                </Field>
                <div className="rounded-md bg-slate-50 px-3 py-2 text-[11px] leading-5 text-muted">
                  <div className="truncate font-mono text-slate-600" title={reference}>
                    {reference || "No reference PDF selected"}
                  </div>
                  {info.data ? (
                    <div className="mt-1">
                      {info.data.page_count} page(s)
                      {info.data.pages[0]
                        ? ` · ${info.data.pages[0].width_pt} × ${info.data.pages[0].height_pt} pt`
                        : ""}
                      {config.raw.reference.dpi ? ` · ${config.raw.reference.dpi} dpi` : ""}
                    </div>
                  ) : null}
                </div>
              </div>
            </Card>

            <Card>
              <CardHeader
                title="Pages"
                description="Pick a page to inspect. Page labels are page types managed in Template."
                actions={
                  <>
                    <Link
                      to="/template"
                      search={search}
                      className="inline-flex h-8 items-center gap-1 rounded-md border border-line bg-panel px-2.5 text-xs font-medium hover:bg-slate-50"
                    >
                      Page types
                    </Link>
                    <Link
                      to="/fields"
                      search={search}
                      className="inline-flex h-8 items-center gap-1 rounded-md border border-line bg-panel px-2.5 text-xs font-medium hover:bg-slate-50"
                    >
                      Open fields
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </>
                }
              />
              <div className="p-4">
                {info.isLoading ? (
                  <div className="flex items-center gap-2 text-xs text-muted">
                    <Spinner /> Loading pages…
                  </div>
                ) : info.error ? (
                  <div className="flex items-start gap-2 rounded-md bg-bad-soft px-3 py-2 text-xs text-bad">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    {info.error instanceof Error ? info.error.message : String(info.error)}
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4">
                    {(info.data?.pages ?? []).map((page) => {
                      const pageType = config.raw ? pageTypeFor(config.raw, page.page) : null;
                      const active = currentPage === page.page;
                      return (
                        <button
                          key={page.page}
                          type="button"
                          onClick={() =>
                            void navigate({
                              to: "/document",
                              search: {
                                ...search,
                                page: page.page,
                                ...(pageType ? { pageType } : {}),
                              },
                              replace: true,
                            })
                          }
                          className={`group overflow-hidden rounded-md border text-left transition ${
                            active
                              ? "border-accent ring-2 ring-accent/15"
                              : "border-line hover:border-slate-300"
                          }`}
                        >
                          <div className="aspect-[8.5/11] overflow-hidden bg-slate-100">
                            <img
                              src={pageUrl(reference, page.page, 100)}
                              alt={`Page ${page.page}`}
                              loading="lazy"
                              className="h-full w-full object-contain"
                            />
                          </div>
                          <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                            <span className="text-[11px] font-medium">Page {page.page}</span>
                            {pageType ? <Badge>{pageType}</Badge> : <Badge tone="warn">unlabeled</Badge>}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </Card>
          </div>

          <div className="flex items-center justify-end gap-2">
            <Link
              to="/template"
              search={search}
              className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3 text-sm font-medium text-white hover:bg-blue-700"
            >
              Template overview
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </>
      )}
    </div>
  );
}
