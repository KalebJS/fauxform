import { useMemo, useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { FilePlus2, RefreshCw } from "lucide-react";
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

/**
 * First-run project creation: choose a representative PDF, then let the API
 * scaffold a v1 config beside it. This mirrors `formmask init`.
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
  const [page, setPage] = useState("1");
  const [dpi, setDpi] = useState("150");
  const [nameTouched, setNameTouched] = useState(false);
  const [pathTouched, setPathTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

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

  const create = async () => {
    const targetPdf = pdf.trim();
    const targetPath = path.trim();
    const parsedPage = Number(page);
    const parsedDpi = Number(dpi);
    if (!targetPdf) {
      setError("Choose a reference PDF first.");
      return;
    }
    if (!Number.isInteger(parsedPage) || parsedPage < 1) {
      setError("Reference page must be an integer >= 1.");
      return;
    }
    if (!Number.isInteger(parsedDpi) || parsedDpi < 1) {
      setError("DPI must be an integer >= 1.");
      return;
    }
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
      page: parsedPage,
      dpi: parsedDpi,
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
        description="Pick one representative PDF. formmask creates a v1 template config beside it; add fields next."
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
            placeholder="samples/form4471c.yaml"
            spellCheck={false}
          />
        </Field>

        <Field
          label="Reference page"
          hint={
            info.data ? `${info.data.page_count} page(s) in the PDF.` : "Defaults to page 1."
          }
        >
          <Input
            aria-label="Reference page"
            type="number"
            min={1}
            value={page}
            onChange={(event) => setPage(event.target.value)}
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
