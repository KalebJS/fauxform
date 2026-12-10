"""CLI entry point for formmask."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import cv2
import pymupdf
import yaml

from formmask_core import Config, build_config_scaffold
from formmask_core.config import AnchorConfig, load_config
from formmask_core.manifest import write_manifest
from formmask_core.render import page_to_numpy, pt_to_px
from formmask_pages import recognize_document
from formmask_pipeline import (
    STAGES,
    PipelineContext,
    accept_candidates,
    aggregate_manifests,
    aggregate_stage_reports,
    build_layout_scorer,
    generate_review,
    observe_page,
    open_reference,
    page_templates,
    prepare_page,
    reference_page_for_field,
    resolve_inputs,
    run_batch,
    run_stage,
)


def _parse_page_map(values: list[str] | None) -> dict[int, str]:
    page_map: dict[int, str] = {}
    for value in values or []:
        for part in value.split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                raise ValueError(f"page map entries must be PAGE=TYPE, got {part!r}")
            page_text, page_type = part.split("=", 1)
            page = int(page_text)
            page_type = page_type.strip()
            if page < 1:
                raise ValueError(f"page map pages must be >= 1, got {page}")
            if not page_type:
                raise ValueError(f"page map entry for page {page} has no page type")
            page_map[page] = page_type
    return page_map


def _apply_page_map(config: Config, values: list[str] | None) -> Config:
    page_map = _parse_page_map(values)
    unknown = sorted(
        {page_type for page_type in page_map.values() if config.page_template(page_type) is None}
    )
    if unknown:
        raise ValueError(
            "unknown page type(s) in --page-map: "
            + ", ".join(unknown)
            + "; configured types are "
            + ", ".join(sorted(template.page_type for template in config.page_templates))
        )
    if not page_map:
        return config
    return dataclass_replace(
        config,
        recognition=dataclass_replace(
            config.recognition,
            page_map={**config.recognition.page_map, **page_map},
        ),
    )


def _parse_page_type_flags(
    values: list[str] | None,
    default_page: int,
) -> dict[str, int]:
    if not values:
        return {"page_1": default_page}
    pages: dict[str, int] = {}
    for value in values:
        name, separator, raw_page = value.partition("=")
        name = name.strip()
        if not separator or not name:
            raise ValueError(f"page type must be NAME=PAGE, got {value!r}")
        try:
            page = int(raw_page)
        except ValueError as exc:
            raise ValueError(f"page type {name!r} needs an integer page") from exc
        if page < 1:
            raise ValueError(f"page type {name!r} page must be >= 1, got {page}")
        if name in pages:
            raise ValueError(f"duplicate page type {name!r}")
        pages[name] = page
    return pages


def cmd_init(args: argparse.Namespace) -> int:
    if args.page < 1:
        print(f"error: page must be >= 1, got {args.page}", file=sys.stderr)
        return 2
    if args.dpi < 1:
        print(f"error: dpi must be >= 1, got {args.dpi}", file=sys.stderr)
        return 2
    try:
        pages = _parse_page_type_flags(args.page_type, args.page)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    pdf = Path(args.pdf)
    raw = build_config_scaffold(
        name=pdf.stem,
        pdf=str(pdf),
        page=args.page,
        dpi=args.dpi,
        page_types=pages,
    )
    out_path = Path(args.out)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(raw, f, default_flow_style=False, sort_keys=False)
    except OSError as exc:
        print(f"error: cannot write {out_path}: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {out_path}")
    return 0


def cmd_anchors(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    config_dir = Path(args.config).parent
    config_dir_resolved = config_dir.resolve()
    configured_dirs: set[Path] = set()
    for field in config.fields:
        if field.anchor is None or not field.anchor.patch:
            continue
        patch = Path(field.anchor.patch)
        if patch.is_absolute():
            try:
                patch = patch.resolve().relative_to(config_dir_resolved)
            except ValueError:
                # Do not copy an anchor outside the config tree into the
                # generated relative patch paths.
                continue
        configured_dirs.add(patch.parent)
    # New --auto patches follow an existing configured directory when there is
    # exactly one; otherwise keep the historical anchors/ default.
    auto_dir = next(iter(configured_dirs)) if len(configured_dirs) == 1 else Path("anchors")

    if args.auto:
        # Assign missing anchors before cropping so --auto also produces the
        # patch files it references.  Mutate the parsed raw mapping instead of
        # rebuilding it, which preserves optional keys such as erase_graphics.
        raw_fields = config.raw.setdefault("fields", [])
        raw_by_name = {
            fd["name"]: fd
            for fd in raw_fields
            if isinstance(fd, dict) and "name" in fd
        }
        changed = False
        for field in config.fields:
            if field.anchor is not None:
                continue
            patch = (auto_dir / f"{field.name}_label.png").as_posix()
            field.anchor = AnchorConfig(patch=patch, search=None)
            entry = raw_by_name.get(field.name)
            if entry is None:
                entry = {
                    "name": field.name,
                    "page_type": field.page_type,
                    "kind": field.kind,
                    "box": field.box,
                    "generator": field.generator,
                    "verify": field.verify,
                }
                if field.page_explicit:
                    entry["page"] = field.page
                if field.source != "manual":
                    entry["source"] = field.source
                if field.pii_type is not None:
                    entry["pii_type"] = field.pii_type
                if field.confidence is not None:
                    entry["confidence"] = field.confidence
                if field.font_size_pt is not None:
                    entry["font_size_pt"] = field.font_size_pt
                if field.erase_graphics != "bands":
                    entry["erase_graphics"] = field.erase_graphics
                raw_fields.append(entry)
            entry["anchor"] = {"patch": patch}
            changed = True
        if changed:
            with open(args.config, "w", encoding="utf-8") as f:
                yaml.safe_dump(config.raw, f, default_flow_style=False, sort_keys=False)
            print(f"updated {args.config}")

    doc, page_index = open_reference(config)
    try:
        images: dict[int, Any] = {}

        cropped = 0
        for field in config.fields:
            if field.anchor is None:
                continue
            reference_page = reference_page_for_field(config, field)
            if reference_page < 1 or reference_page > doc.page_count:
                print(
                    f"skip {field.name}: reference page {reference_page} "
                    f"outside 1..{doc.page_count}"
                )
                continue
            img = images.get(reference_page)
            if img is None:
                img = page_to_numpy(doc[reference_page - 1], dpi=config.reference_dpi)
                images[reference_page] = img

            patch_path = config_dir / field.anchor.patch
            patch_path.parent.mkdir(parents=True, exist_ok=True)
            if field.anchor.search is not None:
                # Interpret search as [x, y, w, h] in reference points.
                sx, sy, sw, sh = field.anchor.search
                x0 = int(max(0, pt_to_px(sx, config.reference_dpi)))
                y0 = int(max(0, pt_to_px(sy, config.reference_dpi)))
                x1 = int(min(img.shape[1], pt_to_px(sx + sw, config.reference_dpi)))
                y1 = int(min(img.shape[0], pt_to_px(sy + sh, config.reference_dpi)))
            else:
                x0 = int(max(0, pt_to_px(field.box[0], config.reference_dpi)))
                y0 = int(max(0, pt_to_px(field.box[1], config.reference_dpi)))
                x1 = int(min(img.shape[1], pt_to_px(field.box[2], config.reference_dpi)))
                y1 = int(min(img.shape[0], pt_to_px(field.box[3], config.reference_dpi)))
            if x1 <= x0 or y1 <= y0:
                print(f"skip {field.name}: degenerate crop")
                continue
            crop = img[y0:y1, x0:x1]
            cv2.imwrite(str(patch_path), cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
            cropped += 1
            print(f"cropped {field.name} -> {patch_path}")

        print(f"cropped {cropped} anchor(s)")
    finally:
        doc.close()
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if args.limit is not None and args.limit < 1:
        print(f"error: limit must be >= 1, got {args.limit}", file=sys.stderr)
        return 2
    config = load_config(args.config)
    try:
        config = _apply_page_map(config, getattr(args, "page_map", None))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    config_dir = Path(args.config).parent
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    inputs = resolve_inputs(args.input)
    if not inputs:
        print(f"no PDFs found for {args.input}")
        return 1

    if args.limit is not None:
        inputs = inputs[: args.limit]

    if args.dry_run:
        for input_path in inputs:
            output_path = out_dir / f"{input_path.stem}.masked.pdf"
            print(f"dry-run: would write {output_path} for {input_path}")
        return 0

    records = run_batch(
        config,
        config_dir,
        inputs,
        out_dir,
        args.seed,
        config_path=Path(args.config),
        allow_unrecognized=args.allow_unrecognized,
        require_registration=args.require_registration,
        require_page_types=args.require_page_types,
    )
    for record in records:
        print(f"masked {record['input']} -> {record['output']}")
        for warn in record.get("warnings", []):
            print(f"  warning: {warn}")

    manifest_path = write_manifest(records, out_dir)
    print(f"wrote {manifest_path}")
    if args.review:
        review_path = generate_review(out_dir, input_dir=inputs[0].parent if inputs else None)
        print(f"wrote {review_path}")

    failed = []
    for record in records:
        verify = record.get("verify") or {}
        record_ok = record.get("status") != "error" and bool(
            verify.get("ok", verify.get("old_removed", True))
        )
        if not record_ok:
            failed.append(record.get("input") or "unknown input")
    if failed:
        print(f"verification failed for: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def cmd_stage(args: argparse.Namespace) -> int:
    config_path = Path(args.config) if args.config else None
    config = load_config(config_path) if config_path is not None else None
    if config is not None:
        try:
            config = _apply_page_map(config, getattr(args, "page_map", None))
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    out_dir = Path(args.out) if args.out else Path("out") / "stages" / args.stage
    context = PipelineContext(
        input_path=Path(args.input),
        out_dir=out_dir,
        config=config,
        config_dir=config_path.parent if config_path is not None else None,
        seed=args.seed,
        debug_dir=out_dir,
        page=args.page,
    )
    result = run_stage(
        args.stage,
        context,
        page_type=args.page_type,
        output=args.output,
        detector=getattr(args, "detector", None),
        language=getattr(args, "language", None),
        model=getattr(args, "model", None),
        min_confidence=getattr(args, "min_confidence", None),
        scan_source=getattr(args, "scan_source", None),
    )
    print(json.dumps(result.to_dict(), indent=2, default=str))
    return 0 if result.ok else 1


def cmd_eval(args: argparse.Namespace) -> int:
    report_paths: list[Path] = []
    manifest_paths: list[Path] = []
    for raw in args.paths:
        candidate = Path(raw)
        if not candidate.exists():
            print(f"error: path not found: {candidate}", file=sys.stderr)
            return 2
        if candidate.is_dir():
            report_paths.extend(sorted(candidate.rglob("*_report.json")))
            manifest_paths.extend(sorted(candidate.rglob("manifest.jsonl")))
        elif candidate.name == "manifest.jsonl":
            manifest_paths.append(candidate)
        elif candidate.suffix == ".jsonl":
            print(
                f"error: expected manifest.jsonl, got {candidate.name}",
                file=sys.stderr,
            )
            return 2
        else:
            report_paths.append(candidate)
    reports = sorted({path.resolve() for path in report_paths})
    manifests = sorted({path.resolve() for path in manifest_paths})
    if not reports and not manifests:
        print("error: no *_report.json or manifest.jsonl files found", file=sys.stderr)
        return 2

    try:
        summary: dict[str, Any] = (
            aggregate_stage_reports(reports) if reports else {"reports": 0, "stages": {}}
        )
        if manifests:
            summary["manifests"] = aggregate_manifests(manifests)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    text = json.dumps(summary, indent=2, default=str)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(out)
    else:
        print(text)
    if args.require_ok:
        failed = any(
            stage["ok"] < stage["count"] for stage in summary["stages"].values()
        )
        runs = summary.get("manifests") or {}
        if (
            runs.get("documents_with_errors")
            or runs.get("documents_cancelled")
            or (runs.get("verify") or {}).get("failed")
        ):
            failed = True
        if failed:
            return 1
    return 0


def _parse_accept(value: str, count: int) -> list[int]:
    if value.strip().lower() == "all":
        return list(range(count))
    indices: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        index = int(part) - 1
        if index < 0 or index >= count:
            raise ValueError(f"candidate {part} is outside 1..{count}")
        if index not in indices:
            indices.append(index)
    return indices


def cmd_pii(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    config = load_config(config_path)
    try:
        config = _apply_page_map(config, getattr(args, "page_map", None))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = None
    warnings: list[str] = []
    entities: list[dict[str, Any]] = []
    queue_path: Path | None = None
    if args.queue:
        queue_path = Path(args.queue)
        if not queue_path.exists():
            print(f"error: queue not found: {queue_path}", file=sys.stderr)
            return 2
        candidates: list[dict[str, Any]] = []
        try:
            for line in queue_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("queue rows must be JSON objects")
                if args.page is not None and int(row.get("page", 0)) != args.page:
                    continue
                candidates.append(row)
        except (OSError, ValueError) as exc:
            print(f"error: invalid PII queue: {exc}", file=sys.stderr)
            return 2
    else:
        if not args.input:
            print("error: --input is required unless --queue is given", file=sys.stderr)
            return 2
        context = PipelineContext(
            input_path=Path(args.input),
            out_dir=Path("out") / "pii",
            config=config,
            config_dir=config_path.parent,
            seed=args.seed,
            page=args.page,
        )
        result = run_stage(
            "pii",
            context,
            detector=args.detector,
            page_type=args.page_type,
            language=args.language,
            model=args.model,
            min_confidence=args.min_confidence,
            scan_source=args.scan_source,
        )
        if not result.ok:
            print(f"error: {result.error}", file=sys.stderr)
            for warning in result.warnings:
                print(f"  warning: {warning}", file=sys.stderr)
            return 1
        candidates = list(result.data.get("candidates", []))
        entities = list(result.data.get("entities", []))
        warnings = list(result.warnings)

    accepted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if args.accept:
        try:
            indices = _parse_accept(args.accept, len(candidates))
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if not indices:
            print("error: no candidates selected", file=sys.stderr)
            return 2
        selected = [candidates[index] for index in indices]
        try:
            accepted, skipped = accept_candidates(config_path, selected)
        except Exception as exc:  # noqa: BLE001 - surface YAML/dependency errors
            print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1

    if args.json:
        payload: dict[str, Any] = {
            "candidates": candidates,
            "entities": entities,
            "accepted_fields": accepted,
            "skipped_fields": skipped,
        }
        if result is not None:
            payload = {**result.to_dict(), **payload}
        else:
            payload = {
                "stage": "pii",
                "ok": True,
                "source": str(queue_path),
                "data": {"candidates": candidates, "entities": []},
                **payload,
            }
        print(json.dumps(payload, indent=2, default=str))
        return 0

    if queue_path is not None:
        print(f"queue {queue_path}: {len(candidates)} candidate(s)")
    else:
        page = result.data.get("page", args.page or 1) if result is not None else 1
        detector_label = (
            result.data.get("detector", args.detector) if result is not None else None
        )
        print(f"page {page}: {len(candidates)} candidate(s) [{detector_label}]")
    for entity in entities:
        members = ", ".join(str(member.get("text", "")) for member in entity.get("members", [])[:4])
        print(
            f"  entity {entity.get('key')} ({entity.get('kind')}, "
            f"{float(entity.get('confidence', 0.0)):.2f}): {members}"
        )
    for index, candidate in enumerate(candidates, start=1):
        mapped = "ref" if candidate.get("box_ref") else "no-ref"
        entity = candidate.get("entity_key")
        entity_note = f" entity={entity}" if entity else ""
        print(
            f"  [{index}] {candidate['pii_type']} "
            f"{candidate['confidence']:.2f} {candidate['text']!r} ({mapped}){entity_note}"
        )
    for warning in warnings:
        print(f"  warning: {warning}")
    if accepted:
        print(
            f"accepted {len(accepted)} field(s) -> {config_path}: "
            + ", ".join(field["name"] for field in accepted)
        )
    for row in skipped:
        print(f"  skipped duplicate: {row['name']}")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    try:
        generate_review(out_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {out_dir / 'review.html'}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from formmask_api import create_app

    app = create_app(Path(args.config) if args.config else None)
    uvicorn.run(app, host="127.0.0.1", port=args.port)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    if args.page is not None and args.page < 1:
        print(f"error: page must be >= 1, got {args.page}", file=sys.stderr)
        return 2
    config = load_config(args.config)
    try:
        config = _apply_page_map(config, getattr(args, "page_map", None))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    config_dir = Path(args.config).parent
    ref_doc = pymupdf.open(str(config.reference_pdf.resolve()))
    try:
        tgt_doc = pymupdf.open(args.input)
        try:
            observed_pages = [
                observe_page(config, tgt_doc[index], index + 1)
                for index in range(tgt_doc.page_count)
            ]
            observed_by_page = {observed.page: observed for observed in observed_pages}
            recognition = recognize_document(
                [observed.recognition_observation() for observed in observed_pages],
                page_templates(config),
                config.recognition,
                layout_scorer=build_layout_scorer(
                    config,
                    ref_doc,
                    tgt_doc,
                    observed_pages,
                ),
            )
            page_numbers = (
                [args.page]
                if args.page is not None
                else list(range(1, tgt_doc.page_count + 1))
            )
            for page_number in page_numbers:
                if page_number < 1 or page_number > tgt_doc.page_count:
                    print(f"page {page_number}: outside 1..{tgt_doc.page_count}")
                    continue
                prepared = prepare_page(
                    config,
                    ref_doc,
                    tgt_doc[page_number - 1],
                    page_number,
                    config_dir,
                    observed=observed_by_page[page_number],
                    match=recognition.matches[page_number],
                )
                match = prepared.match
                print(
                    f"page {page_number}: page_type={match.page_type} "
                    f"method={match.method} confidence={match.confidence:.3f} "
                    f"status={prepared.status} text_source={match.text_source}"
                )
                transform = prepared.transform
                print(
                    f"  preprocess: rotation={transform.rotation_deg} "
                    f"crop={transform.crop_box} deskew={transform.deskew_deg:.2f} "
                    f"size={transform.normalized_width:.1f}x{transform.normalized_height:.1f}"
                )
                if prepared.registration is not None:
                    reg = prepared.registration
                    print(
                        f"  registration: method={reg.method} inliers={reg.inliers} "
                        f"ratio={reg.inlier_ratio:.3f} scale={reg.scale:.4f} "
                        f"angle={reg.angle_deg:.2f}"
                    )
                for warning in prepared.warnings:
                    print(f"  warning: {warning}")
                for resolved in prepared.fields:
                    field = resolved.field
                    score = resolved.anchor_score
                    score_text = "n/a" if score is None else f"{score:.3f}"
                    print(
                        f"  {field.name}: anchor_score={score_text} "
                        f"box_target={resolved.box}"
                    )
        finally:
            tgt_doc.close()
    finally:
        ref_doc.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="formmask", description="PDF form anonymiser")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create a template config")
    p_init.add_argument("--pdf", required=True)
    p_init.add_argument("--page", type=int, default=1)
    p_init.add_argument(
        "--page-type",
        action="append",
        metavar="NAME=PAGE",
        help="page type and reference page (repeatable; defaults to page_1=PAGE)",
    )
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--dpi", type=int, default=150)
    p_init.set_defaults(func=cmd_init)

    p_anchors = sub.add_parser("anchors", help="crop anchor patches from the reference")
    p_anchors.add_argument("--config", required=True)
    p_anchors.add_argument("--auto", action="store_true")
    p_anchors.set_defaults(func=cmd_anchors)

    p_run = sub.add_parser("run", help="batch process PDFs")
    p_run.add_argument("--config", required=True)
    p_run.add_argument("--input", required=True)
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--seed", type=int, default=1)
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--review", action="store_true")
    p_run.add_argument(
        "--page-map",
        action="append",
        metavar="PAGE=TYPE",
        help="force a page type (repeatable, comma-separated)",
    )
    p_run.add_argument(
        "--allow-unrecognized",
        action="store_true",
        help="accept unrecognized pages instead of failing verification",
    )
    p_run.add_argument(
        "--require-registration",
        action="store_true",
        help="fail verification when field pages fall back to identity registration",
    )
    p_run.add_argument(
        "--require-page-types",
        action="store_true",
        help=(
            "fail verification when configured page types are absent, instead "
            "of leaving their unpinned fields unmasked with a warning"
        ),
    )
    p_run.set_defaults(func=cmd_run)

    p_stage = sub.add_parser("stage", help="run one pipeline stage for inspection")
    p_stage.add_argument("stage", choices=sorted(STAGES))
    p_stage.add_argument("--config")
    p_stage.add_argument("--input", required=True)
    p_stage.add_argument("--page", type=int, default=None)
    p_stage.add_argument("--page-type")
    p_stage.add_argument(
        "--page-map",
        action="append",
        metavar="PAGE=TYPE",
        help="force a page type for this run (repeatable, comma-separated)",
    )
    p_stage.add_argument("--out")
    p_stage.add_argument("--output", help="masked PDF for stage verify")
    p_stage.add_argument(
        "--detector",
        default=None,
        choices=("regex", "forms", "presidio"),
        help="PII detector for stage pii (default: config pii.detector)",
    )
    p_stage.add_argument("--language", help="OCR language code (for example eng, deu)")
    p_stage.add_argument("--model", help="Presidio spaCy model name")
    p_stage.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help="Minimum PII confidence",
    )
    p_stage.add_argument(
        "--scan-source",
        choices=("reference", "target"),
        default=None,
        help="PII frame for stage pii (default: target)",
    )
    p_stage.add_argument("--seed", type=int, default=1)
    p_stage.set_defaults(func=cmd_stage)

    p_pii = sub.add_parser(
        "pii",
        help="detect PII candidates and optionally accept them as fields",
    )
    p_pii.add_argument("--config", required=True)
    p_pii.add_argument("--input", help="PDF to scan (omit with --queue)")
    p_pii.add_argument(
        "--queue",
        metavar="FILE",
        help="read candidates from a run's pii_queue.jsonl instead of scanning",
    )
    p_pii.add_argument("--page", type=int, default=None)
    p_pii.add_argument("--page-type")
    p_pii.add_argument(
        "--detector",
        default=None,
        choices=("regex", "forms", "presidio"),
        help="PII detector (default: config pii.detector)",
    )
    p_pii.add_argument("--language", help="Presidio/OCR language code")
    p_pii.add_argument("--model", help="Presidio spaCy model name")
    p_pii.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help="Minimum PII confidence",
    )
    p_pii.add_argument(
        "--scan-source",
        choices=("reference", "target"),
        default=None,
        help="scan frame for --input (default: target)",
    )
    p_pii.add_argument(
        "--accept",
        metavar="N[,N]|all",
        help="accept candidate numbers (as printed) into the config",
    )
    p_pii.add_argument("--json", action="store_true")
    p_pii.add_argument("--seed", type=int, default=1)
    p_pii.add_argument(
        "--page-map",
        action="append",
        metavar="PAGE=TYPE",
        help="force a page type for this run (repeatable, comma-separated)",
    )
    p_pii.set_defaults(func=cmd_pii)

    p_review = sub.add_parser("review", help="write review.html")
    p_review.add_argument("--out", required=True)
    p_review.set_defaults(func=cmd_review)

    p_eval = sub.add_parser(
        "eval",
        help="aggregate stage reports and run manifests",
    )
    p_eval.add_argument(
        "paths",
        nargs="+",
        metavar="PATH",
        help="stage report files, manifest.jsonl files or directories to scan",
    )
    p_eval.add_argument("--out", help="write the JSON summary to this file")
    p_eval.add_argument(
        "--require-ok",
        action="store_true",
        help=(
            "exit non-zero on failed stages, document errors or failed verification"
        ),
    )
    p_eval.set_defaults(func=cmd_eval)

    p_serve = sub.add_parser("serve", help="run the local API server")
    p_serve.add_argument("--config")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.set_defaults(func=cmd_serve)

    p_doctor = sub.add_parser("doctor", help="print page routing, registration + anchor scores")
    p_doctor.add_argument("--config", required=True)
    p_doctor.add_argument("--input", required=True)
    p_doctor.add_argument("--page", type=int, default=None)
    p_doctor.add_argument(
        "--page-map",
        action="append",
        metavar="PAGE=TYPE",
        help="force a page type (repeatable, comma-separated)",
    )
    p_doctor.set_defaults(func=cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
