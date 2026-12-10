import { useMemo, useRef, useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { FilePlus2, Plus, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { api, ApiError } from "@/api/client";
import { usePdfInfo, usePdfs } from "@/api/queries";
import type { CreateProjectResponse } from "@/api/types";
import {
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Select,
  Spinner,
} from "@/components/ui";
import { defaultProjectName, defaultProjectPath } from "@/lib/config";
import { useConfig } from "@/state/config";

type PageTypeRow = {
  key: number;
  name: string;
  page: string;
};

/**
 * First-run project creation: choose a representative PDF and declare its
 * page types, then let the API scaffold a config beside it. This mirrors
 * `formmask init`. A single-page form is one page type.
 */
export function NewProjectCard({
  onCancel,
  onCreated,
}: {
  onCancel?: () => void;
  onCreated?: () => void;
}) {
  const config = useConfig();
  const navigate = useNavigate();

  const [dir, setDir] = useState("");
  const [pdf, setPdf] = useState("");
  const [name, setName] = useState("");
  const [path, setPath] = useState("");
  const [dpi, setDpi] = useState("150");
  const [pageTypes, setPageTypes] = useState<PageTypeRow[]>([
    { key: 1, name: "page_1", page: "1" },
  ]);
  const [nameTouched, setNameTouched] = useState(false);
  const [pathTouched, setPathTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nextKey = useRef(2);

  const pdfs = usePdfs(dir || undefined);
  // Only query page info once the path looks like a PDF; otherwise every
  // keystroke would hit /api/pdfinfo and fail.
  const infoPdf = pdf.trim().toLowerCase().endsWith(".pdf")
    ? pdf.trim()
    : undefined;
  const info = usePdfInfo(infoPdf);
  const options = useMemo(() => pdfs.data ?? [], [pdfs.data]);

  const setPdfPath = (value: string) => {
    setPdf(value);
    if (!nameTouched) setName(defaultProjectName(value));
    if (!pathTouched) setPath(defaultProjectPath(value));
  };

  const selectPdf = (value: string) => {
    setPdfPath(value);
  };

  const updatePageType = (key: number, patch: Partial<PageTypeRow>) => {
    setPageTypes((rows) =>
      rows.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    );
  };

  const addPageType = () => {
    const usedPages = new Set(
      pageTypes
        .map((row) => Number(row.page))
        .filter((page) => Number.isFinite(page) && page > 0),
    );
    const pageCount = info.data?.page_count ?? 0;
    let nextPage = 1;
    if (pageCount > 0) {
      for (let candidate = 1; candidate <= pageCount; candidate += 1) {
        if (!usedPages.has(candidate)) {
          nextPage = candidate;
          break;
        }
      }
    }
    const key = nextKey.current;
    nextKey.current += 1;
    setPageTypes((rows) => [
      ...rows,
      { key, name: `page_${rows.length + 1}`, page: String(nextPage) },
    ]);
  };

  const removePageType = (key: number) => {
    setPageTypes((rows) => rows.filter((row) => row.key !== key));
  };

  const pages = (): Record<string, number> | null => {
    if (!pageTypes.length) {
      setError("Add at least one page type.");
      return null;
    }
    const result: Record<string, number> = {};
    const pageCount = info.data?.page_count;
    for (const row of pageTypes) {
      const pageType = row.name.trim();
      if (!pageType) {
        setError("Page type names must not be empty.");
        return null;
      }
      if (pageType in result) {
        setError(`Duplicate page type: ${pageType}`);
        return null;
      }
      const page = Number(row.page);
      if (!Number.isInteger(page) || page < 1) {
        setError(`Page type ${pageType} needs an integer page >= 1.`);
        return null;
      }
      if (pageCount != null && page > pageCount) {
        setError(`Page type ${pageType} page ${page} is outside 1..${pageCount}.`);
        return null;
      }
      result[pageType] = page;
    }
    return result;
  };

  const create = async () => {
    const targetPdf = pdf.trim();
    const targetPath = path.trim();
    const parsedDpi = Number(dpi);
    if (!targetPdf) {
      setError("Choose a reference PDF first.");
      return;
    }
    if (!Number.isInteger(parsedDpi) || parsedDpi < 1) {
      setError("DPI must be an integer >= 1.");
      return;
    }
    const parsedPages = pages();
    if (!parsedPages) return;
    if (
      config.dirty &&
      !window.confirm("Discard unsaved changes in the current config?")
    ) {
      return;
    }

    setBusy(true);
    setError(null);
    const body = {
      pdf: targetPdf,
      name: name.trim() || defaultProjectName(targetPdf),
      path: targetPath || undefined,
      dpi: parsedDpi,
      pages: parsedPages,
    };
    try {
      let response: CreateProjectResponse;
      try {
        response = await api.createProject(body);
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          if (!window.confirm(`${err.message}. Replace it?`)) return;
          response = await api.createProject({ ...body, overwrite: true });
        } else {
          throw err;
        }
      }
      toast.success(`Created ${response.path}`);
      onCreated?.();
      void navigate({
        to: "/document",
        search: { config: response.path },
        replace: true,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader
        title="Start a project"
        description="Pick one representative PDF and declare its page types. formmask creates the config beside it; add fields next. More page types can be added later in Template."
      />
      <div className="grid gap-3 p-4 md:grid-cols-2">
        <Field
          label="Reference PDF"
          hint="Paths resolve from the formmask process working directory."
          className="md:col-span-2"
        >
          <Input
            aria-label="Reference PDF path"
            value={pdf}
            onChange={(event) => setPdfPath(event.target.value)}
            placeholder="samples/form4471c.pdf"
            spellCheck={false}
          />
        </Field>

        <Field
          label="Discovered PDFs"
          hint={
            pdfs.isLoading
              ? "Scanning…"
              : `${options.length} PDF(s) found in ${dir || "samples/"}.`
          }
        >
          <Select
            aria-label="Discovered PDFs"
            value={options.some((item) => item.path === pdf) ? pdf : ""}
            onChange={(event) => {
              if (event.target.value) selectPdf(event.target.value);
            }}
            disabled={options.length === 0}
          >
            <option value="">
              {options.length ? "Choose a discovered PDF…" : "No PDFs found"}
            </option>
            {options.map((item) => (
              <option key={item.path} value={item.path}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Scan directory" hint="Leave blank to scan samples/.">
          <div className="flex gap-1.5">
            <Input
              aria-label="Scan directory"
              value={dir}
              onChange={(event) => setDir(event.target.value)}
              placeholder="samples"
              spellCheck={false}
            />
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void pdfs.refetch()}
              disabled={pdfs.isFetching}
            >
              {pdfs.isFetching ? (
                <Spinner className="h-3.5 w-3.5" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              Scan
            </Button>
          </div>
        </Field>

        <Field label="Project name">
          <Input
            aria-label="Project name"
            value={name}
            onChange={(event) => {
              setName(event.target.value);
              setNameTouched(true);
            }}
            placeholder="acct"
            spellCheck={false}
          />
        </Field>

        <Field
          label="Config file"
          hint="The YAML is written here; anchor patches resolve beside it."
        >
          <Input
            aria-label="Config file"
            value={path}
            onChange={(event) => {
              setPath(event.target.value);
              setPathTouched(true);
            }}
            placeholder="examples/form4471c.yaml"
            spellCheck={false}
          />
        </Field>

        <Field label="DPI" hint="Rendering resolution for anchors and registration.">
          <Input
            aria-label="Reference DPI"
            type="number"
            min={1}
            value={dpi}
            onChange={(event) => setDpi(event.target.value)}
          />
        </Field>

        <div className="md:col-span-2">
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
              Page types
            </span>
            <Button size="xs" variant="ghost" onClick={addPageType}>
              <Plus className="h-3 w-3" />
              Add page type
            </Button>
          </div>
          <div className="flex flex-col gap-1.5">
            {pageTypes.map((row, index) => (
              <div key={row.key} className="flex items-center gap-2">
                <Input
                  aria-label={`Page type ${index + 1} name`}
                  value={row.name}
                  onChange={(event) =>
                    updatePageType(row.key, { name: event.target.value })
                  }
                  placeholder="summary"
                  spellCheck={false}
                />
                <span className="text-[11px] text-muted">p</span>
                <Input
                  aria-label={`Page type ${index + 1} reference page`}
                  type="number"
                  min={1}
                  className="w-24"
                  value={row.page}
                  onChange={(event) =>
                    updatePageType(row.key, { page: event.target.value })
                  }
                />
                <Button
                  size="xs"
                  variant="ghost"
                  className="text-bad hover:bg-bad-soft"
                  aria-label={`Remove page type ${index + 1}`}
                  onClick={() => removePageType(row.key)}
                >
                  <Trash2 className="h-3 w-3" />
                </Button>
              </div>
            ))}
            {!pageTypes.length ? (
              <div className="text-[11px] text-bad">
                Add at least one page type.
              </div>
            ) : null}
          </div>
          <p className="mt-1.5 text-[11px] leading-4 text-muted">
            One row per distinct layout. Each page type maps to one reference
            page; fields are drawn on that page.
            {info.data ? ` ${info.data.page_count} page(s) in the PDF.` : ""}
          </p>
        </div>
      </div>

      {error ? (
        <div className="mx-4 mb-3 rounded-md bg-bad-soft px-3 py-2 text-xs text-bad">
          {error}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3">
        <div className="text-[11px] text-muted">
          Opens an existing YAML? Use the Config path above.
        </div>
        <div className="flex items-center gap-2">
          {onCancel ? (
            <Button size="sm" variant="ghost" onClick={onCancel}>
              Cancel
            </Button>
          ) : null}
          <Button
            size="sm"
            variant="primary"
            onClick={() => void create()}
            disabled={busy}
          >
            <FilePlus2 className="h-3.5 w-3.5" />
            {busy ? "Creating…" : "Create project"}
          </Button>
        </div>
      </div>
    </Card>
  );
}
