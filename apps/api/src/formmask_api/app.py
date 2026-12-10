"""FastAPI backend for the formmask alpha SPA."""

from __future__ import annotations

import io
import json
import math
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pymupdf
import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from PIL import Image

from formmask_api.jobs import Job
from formmask_core import PipelineContext, __version__, build_config_scaffold
from formmask_core.config import load_config, save_config
from formmask_core.manifest import read_manifest, write_manifest
from formmask_pipeline import (
    accept_candidates,
    run_batch,
    run_stage,
)


def _config_relative(path: Path) -> str:
    """Path as the config sees it: relative to the API process cwd."""
    try:
        return os.path.relpath(path.resolve(), Path.cwd())
    except ValueError:  # different drive on Windows
        return str(path.resolve())


def _pdf_candidates(dir_: str | None, config_pdf: Path | None) -> list[dict[str, str]]:
    candidates: list[Path] = []
    if dir_:
        d = Path(dir_)
        if d.exists() and d.is_dir():
            for p in sorted(d.glob("*.pdf")):
                if not p.name.lower().endswith(".masked.pdf"):
                    candidates.append(p)
    else:
        if config_pdf:
            d = config_pdf.parent
            if d.exists():
                for p in sorted(d.glob("*.pdf")):
                    candidates.append(p)
        samples = Path("samples")
        if samples.exists():
            for p in sorted(samples.rglob("*.pdf")):
                candidates.append(p)
    seen = set()
    out = []
    for p in candidates:
        key = str(p.resolve())
        if key not in seen and not p.name.lower().endswith(".masked.pdf"):
            seen.add(key)
            out.append(
                {
                    "path": key,
                    "name": p.name,
                    "relative": _config_relative(p),
                }
            )
    return out


def _parse_box(box: str) -> list[float]:
    parts = box.split(",")
    if len(parts) != 4:
        raise HTTPException(
            status_code=400,
            detail="box must be x0,y0,x1,y1",
        )
    try:
        values = [float(value) for value in parts]
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="box must contain numeric values x0,y0,x1,y1",
        ) from exc
    if not all(math.isfinite(value) for value in values):
        raise HTTPException(
            status_code=400,
            detail="box coordinates must be finite",
        )
    return values


def _page_in_range(doc: pymupdf.Document, page: int) -> pymupdf.Page:
    """Return a 1-based page or a 400 response for an invalid index."""
    if page < 1 or page > doc.page_count:
        raise HTTPException(
            status_code=400,
            detail=f"page {page} out of range 1..{doc.page_count}",
        )
    return doc[page - 1]


def _positive_int(value: Any, key: str) -> int:
    """Coerce a request value to an integer >= 1 or raise a 400."""
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{key} must be an integer >= 1",
        ) from exc
    if not math.isfinite(numeric) or numeric != int(numeric) or numeric < 1:
        raise HTTPException(
            status_code=400,
            detail=f"{key} must be an integer >= 1",
        )
    return int(numeric)


def _project_page_types(
    value: Any,
    *,
    default_page: int,
    page_count: int,
) -> dict[str, int]:
    """Validate the ``pages`` request mapping or return a single page_1."""
    if value is None:
        return {"page_1": default_page}
    if not isinstance(value, dict):
        raise HTTPException(
            status_code=400,
            detail="pages must be an object mapping page type to reference page",
        )
    if not value:
        raise HTTPException(
            status_code=400,
            detail="pages must declare at least one page type",
        )
    pages: dict[str, int] = {}
    for raw_name, raw_page in value.items():
        name = str(raw_name).strip()
        if not name:
            raise HTTPException(
                status_code=400,
                detail="page type names must not be empty",
            )
        if name in pages:
            raise HTTPException(
                status_code=400,
                detail=f"duplicate page type: {name}",
            )
        page_number = _positive_int(raw_page, f"pages[{name!r}]")
        if page_number < 1 or page_number > page_count:
            raise HTTPException(
                status_code=400,
                detail=f"page {page_number} out of range 1..{page_count}",
            )
        pages[name] = page_number
    return pages


def _open_pdf(pdf: str) -> pymupdf.Document:
    """Open a PDF path or return a 400 for a missing/corrupt file."""
    path = Path(pdf)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=400, detail=f"PDF not found: {pdf}")
    try:
        return pymupdf.open(str(path))
    except Exception as exc:  # noqa: BLE001 - invalid PDFs are client errors
        raise HTTPException(
            status_code=400, detail=f"cannot open PDF {pdf}: {exc}"
        ) from exc


def _load_config_for_app(config_path: Path | None) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "version": 2,
        "name": "untitled",
        "reference": {"pdf": "", "pages": {"page_1": 1}, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
        "fields": [],
    }
    if config_path and config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
        if isinstance(loaded, dict):
            raw.update(loaded)
    return raw


def create_app(config_path: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="formmask API",
        version=__version__,
        description="Local-first PDF masking backend and batch API.",
    )
    app.state.config_path = config_path
    app.state.jobs: dict[str, Job] = {}

    # The alpha React dev server normally runs on Vite's default port, but it
    # falls back to 5174+ when 5173 is taken, so allow any loopback port rather
    # than one fixed origin. The API still binds 127.0.0.1 only.
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    def all_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})

    @app.get("/")
    def index() -> dict[str, Any]:
        """This process is API-only; the UI is the alpha SPA on Vite."""
        return {
            "ok": True,
            "service": "formmask-api",
            "ui": "run `pnpm --dir apps/web run dev` for the alpha SPA",
        }

    @app.get("/api/pdfs")
    def pdfs(
        dir_: str | None = Query(None, alias="dir"),
        config: str | None = Query(None),
    ) -> list[dict[str, str]]:
        config_path = Path(config) if config else app.state.config_path
        config_pdf: Path | None = None
        if config_path and config_path.exists():
            try:
                raw = _load_config_for_app(config_path)
                pdf = str(raw.get("reference", {}).get("pdf", "") or "")
                if pdf:
                    config_pdf = Path(pdf).resolve()
            except Exception:
                config_pdf = None
        return _pdf_candidates(dir_, config_pdf)

    @app.get("/api/page")
    def page(
        pdf: str = Query(...),
        page: int = Query(1),
        dpi: int = Query(150),
    ) -> Response:
        doc = _open_pdf(pdf)
        try:
            p = _page_in_range(doc, page)
            pix = p.get_pixmap(dpi=dpi)
            bio = io.BytesIO()
            Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(bio, format="PNG")
            return Response(content=bio.getvalue(), media_type="image/png")
        finally:
            doc.close()

    @app.get("/api/crop")
    def crop(
        pdf: str = Query(...),
        page: int = Query(1),
        box: str = Query(...),
        dpi: int = Query(200),
        pad: int = Query(4),
    ) -> Response:
        doc = _open_pdf(pdf)
        try:
            p = _page_in_range(doc, page)
            x0, y0, x1, y1 = _parse_box(box)
            rect = pymupdf.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad) & p.rect
            if rect.is_empty:
                rect = p.rect
            pix = p.get_pixmap(dpi=dpi, clip=rect)
            bio = io.BytesIO()
            Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(bio, format="PNG")
            return Response(content=bio.getvalue(), media_type="image/png")
        finally:
            doc.close()

    @app.get("/api/pdfinfo")
    def pdfinfo(pdf: str = Query(...)) -> Response:
        path = Path(pdf)
        if not path.exists() or not path.is_file():
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"PDF not found: {pdf}"},
            )
        try:
            doc = pymupdf.open(str(path))
        except Exception as exc:  # noqa: BLE001 - report unreadable PDFs to the UI
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"Could not open PDF: {exc}"},
            )
        try:
            pages = [
                {
                    "page": index + 1,
                    "width_pt": round(page.rect.width, 2),
                    "height_pt": round(page.rect.height, 2),
                    "rotation": int(page.rotation),
                    "label": page.get_label() or "",
                }
                for index, page in enumerate(doc)
            ]
            return JSONResponse(
                content={
                    "path": str(path.resolve()),
                    "page_count": doc.page_count,
                    "pages": pages,
                }
            )
        finally:
            doc.close()

    @app.get("/api/config")
    def get_config(path: str | None = Query(None)) -> JSONResponse:
        # Reading a config is side-effect free: opening a path in one tab must
        # not repoint the active config for every other caller. Save (POST) is
        # what changes the active path.
        target = Path(path) if path else app.state.config_path
        if target is None:
            # No active project. Do not invent an "untitled" config: both UIs
            # use path=None to show the new-project flow instead.
            return JSONResponse(
                content={"path": None, "valid": True, "validation_error": None}
            )
        if path:
            if not target.exists() or not target.is_file():
                return JSONResponse(
                    status_code=400,
                    content={"ok": False, "error": f"config not found: {path}"},
                )
        try:
            raw = _load_config_for_app(target)
        except Exception as exc:  # noqa: BLE001 - malformed YAML is a client error
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"Could not load config: {exc}"},
            )
        valid = True
        validation_error: str | None = None
        if target is not None:
            try:
                load_config(target)
            except Exception as exc:  # noqa: BLE001 - report config problems to the UI
                valid = False
                validation_error = f"{type(exc).__name__}: {exc}"
        payload: dict[str, Any] = dict(raw)
        payload["path"] = str(target.resolve()) if target else None
        payload["valid"] = valid
        payload["validation_error"] = validation_error
        return JSONResponse(content=payload)

    @app.post("/api/config")
    def post_config(
        raw: dict[str, Any],
        path: str | None = Query(None),
    ) -> JSONResponse:
        target = None
        if path:
            target = Path(path)
        elif app.state.config_path:
            target = app.state.config_path
        else:
            pdf = raw.get("reference", {}).get("pdf", "")
            if pdf:
                target = Path(pdf).parent / "annotated.yaml"
        if target is None:
            return JSONResponse(status_code=400, content={"ok": False, "error": "no config path"})

        target.parent.mkdir(parents=True, exist_ok=True)
        raw_copy = dict(raw)
        for key in ("path", "valid", "validation_error"):
            raw_copy.pop(key, None)
        fields = raw_copy.get("fields", [])
        if not isinstance(fields, list):
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": "fields must be a list"},
            )
        for index, field in enumerate(fields):
            if not isinstance(field, dict):
                return JSONResponse(
                    status_code=400,
                    content={
                        "ok": False,
                        "error": f"fields[{index}] must be an object",
                    },
                )
            gen = field.get("generator")
            if isinstance(gen, str):
                field["generator"] = {"type": gen}

        tmp = target.parent / f".formmask-{target.name}.tmp"
        try:
            save_config(tmp, raw_copy)
            load_config(tmp)
            tmp.replace(target)
        except Exception as exc:
            if tmp.exists():
                tmp.unlink()
            return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

        app.state.config_path = target.resolve()
        return JSONResponse(content={"ok": True, "path": str(target.resolve())})

    @app.post("/api/projects")
    def create_project(body: dict[str, Any]) -> JSONResponse:
        """Create and activate a config for a reference PDF.

        This is the UI counterpart to ``formmask init``: the caller names a
        PDF, its page types and (optionally) where the YAML should live. The
        scaffold comes from formmask-core so the CLI and API cannot drift.
        """
        pdf_value = str(body.get("pdf") or "").strip()
        if not pdf_value:
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": "pdf is required"},
            )
        pdf = Path(pdf_value)
        if not pdf.exists() or not pdf.is_file():
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"PDF not found: {pdf_value}"},
            )
        page = _positive_int(body.get("page", 1), "page")
        dpi = _positive_int(body.get("dpi", 150), "dpi")
        overwrite = body.get("overwrite", False)
        if not isinstance(overwrite, bool):
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": "overwrite must be a boolean"},
            )

        doc = _open_pdf(pdf_value)
        try:
            _page_in_range(doc, page)
            pages = _project_page_types(
                body.get("pages"),
                default_page=page,
                page_count=doc.page_count,
            )
        finally:
            doc.close()

        name = str(body.get("name") or "").strip() or pdf.stem
        path_value = str(body.get("path") or "").strip()
        target = Path(path_value) if path_value else pdf.parent / f"{pdf.stem}.yaml"
        if target.exists() and target.is_dir():
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"config path is a directory: {target}"},
            )
        if target.suffix == "":
            target = target.with_suffix(".yaml")
        if target.exists() and target.is_dir():
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"config path is a directory: {target}"},
            )
        if target.exists() and not overwrite:
            return JSONResponse(
                status_code=409,
                content={
                    "ok": False,
                    "exists": True,
                    "path": str(target.resolve()),
                    "error": f"config already exists: {target}",
                },
            )

        raw = build_config_scaffold(
            name=name,
            pdf=_config_relative(pdf),
            page=page,
            dpi=dpi,
            page_types=pages,
        )
        tmp = target.parent / f".formmask-{target.name}.tmp"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            save_config(tmp, raw)
            load_config(tmp)
            tmp.replace(target)
        except Exception as exc:  # noqa: BLE001 - report write/validation failures
            if tmp.exists():
                tmp.unlink()
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"could not create project: {exc}"},
            )

        app.state.config_path = target.resolve()
        return JSONResponse(content={"ok": True, "path": str(target.resolve())})

    @app.post("/api/pii")
    def pii_scan(body: dict[str, Any]) -> JSONResponse:
        config_path = app.state.config_path
        if body.get("config"):
            config_path = Path(str(body["config"]))
        config = None
        config_dir = None
        if config_path is not None:
            if not config_path.exists():
                return JSONResponse(
                    status_code=400,
                    content={
                        "ok": False,
                        "error": f"config not found: {config_path}",
                    },
                )
            try:
                config = load_config(config_path)
            except Exception as exc:  # noqa: BLE001 - malformed config is a client error
                return JSONResponse(
                    status_code=400,
                    content={
                        "ok": False,
                        "error": f"could not load config {config_path}: {exc}",
                    },
                )
            config_dir = config_path.parent
        pdf = body.get("pdf")
        if not pdf and config is not None:
            pdf = str(config.reference_pdf.resolve())
        if not pdf:
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": "no PDF and no loaded reference"},
            )
        try:
            page_number = int(body.get("page")) if body.get("page") is not None else 1
        except (TypeError, ValueError):
            return JSONResponse(
                status_code=400,
                content={
                    "ok": False,
                    "error": f"page must be an integer, got {body.get('page')!r}",
                },
            )
        context = PipelineContext(
            input_path=Path(str(pdf)),
            out_dir=Path(str(body.get("out") or "./out")),
            config=config,
            config_dir=config_dir,
            seed=body.get("seed", 1),
            page=page_number,
        )
        result = run_stage(
            "pii",
            context,
            detector=body.get("detector"),
            page_type=body.get("page_type"),
            language=body.get("language"),
            model=body.get("model"),
            min_confidence=body.get("min_confidence"),
            scan_source=body.get("scan_source"),
        )
        return JSONResponse(
            status_code=200 if result.ok else 400,
            content=result.to_dict(),
        )

    @app.post("/api/pii/accept")
    def pii_accept(body: dict[str, Any]) -> JSONResponse:
        path = body.get("config") or (
            str(app.state.config_path) if app.state.config_path else None
        )
        if not path:
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": "no config loaded"},
            )
        candidates = body.get("candidates") or []
        resolved = Path(str(path)).resolve()
        try:
            accepted, skipped = accept_candidates(resolved, candidates)
        except Exception as exc:  # noqa: BLE001 - return the write/validation error
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"{type(exc).__name__}: {exc}"},
            )
        # Acceptance is request-scoped: it writes only the named config and
        # must not repoint the active config for other tabs.
        return JSONResponse(
            content={
                "ok": True,
                "path": str(resolved),
                "fields": accepted,
                "skipped": skipped,
            }
        )

    @app.get("/api/pii/queue")
    def pii_queue(out: str = Query(...)) -> JSONResponse:
        out_dir = Path(out)
        path = out_dir / "pii_queue.jsonl"
        rows: list[dict[str, Any]] = []
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for number, line in enumerate(f, start=1):
                        line = line.strip()
                        if not line:
                            continue
                        row = json.loads(line)
                        if not isinstance(row, dict):
                            raise ValueError(
                                f"queue row {number} is not a JSON object"
                            )
                        rows.append(row)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                return JSONResponse(
                    status_code=400,
                    content={"ok": False, "error": f"invalid PII queue: {exc}"},
                )
        else:
            # API jobs write the queue into their own run directory.  When the
            # caller points at the output root, rebuild the rows from the
            # manifest's per-page candidates instead of returning nothing.
            manifest_path = out_dir / "manifest.jsonl"
            if manifest_path.exists():
                seen: set[str] = set()
                try:
                    for record in read_manifest(manifest_path):
                        candidates = record.get("pii_candidates") or []
                        if not isinstance(candidates, list):
                            raise ValueError("manifest pii_candidates must be a list")
                        if not candidates:
                            pages = record.get("pages")
                            if pages is None:
                                pages = []
                            if not isinstance(pages, list):
                                raise ValueError("manifest pages must be a list")
                            for page in pages:
                                if not isinstance(page, dict):
                                    raise ValueError(
                                        "manifest pages entries must be objects"
                                    )
                                page_candidates = page.get("pii_candidates") or []
                                if not isinstance(page_candidates, list):
                                    raise ValueError(
                                        "manifest page pii_candidates must be a list"
                                    )
                                candidates.extend(page_candidates)
                        for candidate in candidates:
                            if not isinstance(candidate, dict):
                                raise ValueError(
                                    "manifest PII candidates must be objects"
                                )
                            row = {
                                "input": record.get("input"),
                                "input_path": record.get("input_path"),
                                "output": record.get("output"),
                                "config": record.get("config"),
                                "run_id": record.get("run_id"),
                                **candidate,
                            }
                            key = json.dumps(row, sort_keys=True, default=str)
                            if key in seen:
                                continue
                            seen.add(key)
                            rows.append(row)
                except (OSError, ValueError) as exc:
                    return JSONResponse(
                        status_code=400,
                        content={
                            "ok": False,
                            "error": f"invalid manifest during PII queue fallback: {exc}",
                        },
                    )
        return JSONResponse(content=rows)

    @app.post("/api/run")
    def run_job(
        body: dict[str, Any],
    ) -> JSONResponse:
        # Prefer the config named by the request so two tabs cannot silently
        # run each other's config; fall back to the server's active config for
        # older clients.
        requested_config = body.get("config")
        config_path = Path(str(requested_config)) if requested_config else app.state.config_path
        if not config_path or not config_path.exists():
            return JSONResponse(status_code=400, content={"ok": False, "error": "no config loaded"})
        try:
            config = load_config(config_path)
        except Exception as exc:  # noqa: BLE001 - malformed config is a client error
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": f"Could not load config: {exc}"},
            )
        if not config.fields and not config.pii.scan_on_run:
            return JSONResponse(
                status_code=400,
                content={
                    "ok": False,
                    "error": (
                        "no fields defined; enable pii.scan_on_run to use the "
                        "run for PII discovery"
                    ),
                },
            )
        inputs = body.get("inputs", [])
        if not isinstance(inputs, list):
            return JSONResponse(
                status_code=400,
                content={"ok": False, "error": "inputs must be a list"},
            )
        if not inputs:
            return JSONResponse(status_code=400, content={"ok": False, "error": "no inputs"})
        if not all(isinstance(value, str) and value.strip() for value in inputs):
            return JSONResponse(
                status_code=400,
                content={
                    "ok": False,
                    "error": "inputs must contain non-empty path strings",
                },
            )
        seed = body.get("seed", 1)
        allow_unrecognized = body.get("allow_unrecognized", False)
        require_registration = body.get("require_registration", False)
        require_page_types = body.get("require_page_types", False)
        if not all(
            isinstance(value, bool)
            for value in (
                allow_unrecognized,
                require_registration,
                require_page_types,
            )
        ):
            return JSONResponse(
                status_code=400,
                content={
                    "ok": False,
                    "error": (
                        "allow_unrecognized, require_registration and "
                        "require_page_types must be booleans"
                    ),
                },
            )
        out = str(body.get("out") or "").strip() or "./out"
        out_root = Path(out)
        input_paths = [Path(p) for p in inputs]

        job_id = str(uuid.uuid4())[:12]
        run_dir = out_root / job_id
        docs = [
            {"input": p.name, "status": "queued", "fields": 0, "warnings": [], "elapsed_s": 0.0}
            for p in input_paths
        ]
        job = Job(
            id=job_id,
            state="running",
            out=out,
            started=time.time(),
            docs=docs,
            config=str(config_path.resolve()),
            run_dir=str(run_dir),
        )
        app.state.jobs[job_id] = job

        def worker() -> None:
            try:
                def started(i: int, inp: Path) -> None:
                    job.docs[i]["status"] = "running"

                def progress(data: dict[str, Any]) -> None:
                    rec = data["record"]
                    i = data["index"]
                    job.docs[i]["status"] = rec.get("status", "done")
                    job.docs[i]["fields"] = len(rec.get("fields", []))
                    job.docs[i]["warnings"] = rec.get("warnings", [])
                    job.docs[i]["error"] = rec.get("error")
                    job.docs[i]["elapsed_s"] = rec.get("elapsed_s", 0.0)

                # Each job writes to its own directory, so same-named inputs
                # never overwrite an earlier run's masked PDFs or manifest.
                records = run_batch(
                    config,
                    config_path.parent,
                    input_paths,
                    run_dir,
                    seed,
                    progress=progress,
                    started=started,
                    is_cancelled=lambda: job.cancel_event.is_set(),
                    config_path=config_path,
                    run_id=job_id,
                    allow_unrecognized=allow_unrecognized,
                    require_registration=require_registration,
                    require_page_types=require_page_types,
                )
                config_label = str(config_path.resolve())
                for index, rec in enumerate(records):
                    # Records are returned in input order; do not key by
                    # basename, which collapses same-named inputs from
                    # different directories onto one path.
                    if index < len(input_paths):
                        rec["input_path"] = str(input_paths[index].resolve())
                    else:
                        rec["input_path"] = str(
                            Path(
                                str(rec.get("input_path") or rec.get("input"))
                            ).resolve()
                        )
                    rec["run_id"] = job_id
                    rec["config"] = config_label
                write_manifest(records, run_dir)

                # Keep a first-run convenience copy in the requested output
                # directory, but never overwrite it: the run directory is the
                # authoritative output and history lives in the manifest.
                history_records: list[dict[str, Any]] = []
                for rec in records:
                    history = dict(rec)
                    output = str(rec.get("output") or "")
                    if output:
                        source = run_dir / output
                        if source.exists():
                            out_root.mkdir(parents=True, exist_ok=True)
                            destination = out_root / source.name
                            if not destination.exists():
                                shutil.copy2(source, destination)
                            history["output"] = f"{job_id}/{source.name}"
                    history_records.append(history)
                write_manifest(history_records, out_root, append=True)

                # Only records that actually stopped early make the job
                # cancelled. A Cancel that lands after the last record has
                # finished must not rewrite a completed job.
                cancelled = any(
                    rec.get("status") == "cancelled" for rec in records
                )
                verify_failed = any(
                    rec.get("status") == "verify-failed" for rec in records
                )
                errored = sum(
                    1 for rec in records if rec.get("status") == "error"
                )
                if cancelled:
                    job.state = "cancelled"
                elif errored == len(records) and records:
                    job.state = "error"
                    job.error = "all inputs failed; inspect the document errors"
                elif errored:
                    job.state = "needs-review"
                    job.error = "some inputs failed; inspect the document errors"
                elif verify_failed:
                    job.state = "verify-failed"
                else:
                    job.state = "done"
            except Exception as exc:
                for doc in job.docs:
                    if doc["status"] in ("queued", "running"):
                        doc["status"] = "error"
                        doc["error"] = f"{type(exc).__name__}: {exc}"
                job.state = "error"
                job.error = f"{type(exc).__name__}: {exc}"

        threading.Thread(target=worker, daemon=True).start()
        return JSONResponse(
            content={
                "job_id": job_id,
                "out": out,
                "run_dir": str(run_dir),
                "config": str(config_path.resolve()),
            }
        )

    @app.get("/api/run/{job_id}")
    def get_job(job_id: str) -> JSONResponse:
        job = app.state.jobs.get(job_id)
        if not job:
            return JSONResponse(status_code=404, content={"ok": False, "error": "job not found"})
        return JSONResponse(
            content={
                "job_id": job.id,
                "state": job.state,
                "out": job.out,
                "run_dir": job.run_dir,
                "config": job.config,
                "started": job.started,
                "docs": job.docs,
                "error": job.error,
            }
        )

    @app.post("/api/job/{job_id}/cancel")
    def cancel_job(job_id: str) -> JSONResponse:
        job = app.state.jobs.get(job_id)
        if not job:
            return JSONResponse(status_code=404, content={"ok": False, "error": "job not found"})
        job.cancel_event.set()
        return JSONResponse(content={"ok": True})

    @app.get("/api/manifest")
    def manifest(out: str = Query(...)) -> JSONResponse:
        out_dir = Path(out)
        path = out_dir / "manifest.jsonl"
        try:
            records = read_manifest(path, missing_ok=True)
        except ValueError as exc:
            return JSONResponse(
                status_code=400,
                content={
                    "ok": False,
                    "error": f"invalid manifest {path}: {exc}",
                },
            )
        return JSONResponse(content=records)

    return app
