"""CLI entry point for formmask."""

from __future__ import annotations

import argparse
import glob as stdlib_glob
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import pymupdf
import yaml

from formmask.anchors import load_anchor_patch
from formmask.cache import ensure_cache
from formmask.config import Config, FieldConfig, load_config
from formmask.manifest import write_manifest
from formmask.masking import process_document
from formmask.registration import register_reference_to_target
from formmask.render import page_to_numpy, pt_to_px
from formmask.review import generate_review
from formmask.server import create_app


def _resolve_inputs(pattern: str) -> list[Path]:
    p = Path(pattern)
    if p.is_dir():
        return sorted(p.glob("*.pdf"))
    # Expand glob.
    return sorted(Path(x) for x in stdlib_glob.glob(pattern) if x.lower().endswith(".pdf"))


def _reference_doc(config: Config) -> tuple[pymupdf.Document, int]:
    doc = pymupdf.open(str(config.reference_pdf.resolve()))
    page_index = config.reference_page - 1
    return doc, page_index


def cmd_init(args: argparse.Namespace) -> int:
    pdf = Path(args.pdf)
    raw = {
        "version": 1,
        "name": pdf.stem,
        "reference": {
            "pdf": str(pdf),
            "page": args.page,
            "dpi": args.dpi,
        },
        "defaults": {
            "search_radius": 60,
            "min_anchor_score": 0.72,
            "font_family": "auto",
        },
        "fields": [],
    }
    with open(args.out, "w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f, default_flow_style=False, sort_keys=False)
    print(f"wrote {args.out}")
    return 0


def cmd_anchors(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    config_dir = Path(args.config).parent
    doc, page_index = _reference_doc(config)
    page = doc[page_index]
    cache = ensure_cache(config.name)
    anchors_dir = config_dir / "anchors"
    anchors_dir.mkdir(parents=True, exist_ok=True)

    cropped = 0
    for field in config.fields:
        if field.anchor is None:
            continue
        patch_path = anchors_dir / Path(field.anchor.patch).name
        # Crop from reference page at config dpi.
        img = page_to_numpy(page, dpi=config.reference_dpi)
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

    if args.auto:
        # Update config with anchor entries if missing.
        changed = False
        for field in config.fields:
            if field.anchor is None:
                field.anchor = type(field.anchor)(
                    patch=f"anchors/{field.name}_label.png",
                    search=None,
                )  # type: ignore[call-arg]
                changed = True
        if changed:
            # Rebuild raw dict from dataclasses.
            raw = config.raw
            raw["fields"] = []
            for f in config.fields:
                fd: dict[str, Any] = {
                    "name": f.name,
                    "page": f.page,
                    "kind": f.kind,
                    "box": f.box,
                    "generator": f.generator,
                    "verify": f.verify,
                }
                if f.anchor:
                    fd["anchor"] = {"patch": f.anchor.patch}
                    if f.anchor.search:
                        fd["anchor"]["search"] = f.anchor.search
                raw["fields"].append(fd)
            with open(args.config, "w", encoding="utf-8") as f:
                yaml.safe_dump(raw, f, default_flow_style=False, sort_keys=False)
            print(f"updated {args.config}")

    doc.close()
    print(f"cropped {cropped} anchor(s)")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    config_dir = Path(args.config).parent
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    inputs = _resolve_inputs(args.input)
    if not inputs:
        print(f"no PDFs found for {args.input}")
        return 1

    if args.limit is not None:
        inputs = inputs[: args.limit]

    doc, page_index = _reference_doc(config)
    ref_page = doc[page_index]
    records: list[dict[str, Any]] = []

    for input_path in inputs:
        tgt_doc = pymupdf.open(str(input_path))
        tgt_page = tgt_doc[0]  # registration assumes page 1 for now
        registration = register_reference_to_target(ref_page, tgt_page, config.reference_dpi, config.name)
        tgt_doc.close()

        output_path = out_dir / f"{input_path.stem}.masked.pdf"
        if args.dry_run:
            print(f"dry-run: would write {output_path} for {input_path}")
            continue

        record = process_document(
            input_path,
            output_path,
            config,
            registration,
            config_dir,
            args.seed,
        )
        records.append(record)
        print(f"masked {input_path} -> {output_path}")
        for warn in record.get("warnings", []):
            print(f"  warning: {warn}")

    doc.close()

    if not args.dry_run:
        manifest_path = write_manifest(records, out_dir)
        print(f"wrote {manifest_path}")
        if args.review:
            review_path = generate_review(out_dir, input_dir=inputs[0].parent if inputs else None)
            print(f"wrote {review_path}")

    return 0


def cmd_review(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    generate_review(out_dir)
    print(f"wrote {out_dir / 'review.html'}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    app = create_app(Path(args.config) if args.config else None)
    uvicorn.run(app, host="127.0.0.1", port=args.port)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    config_dir = Path(args.config).parent
    doc, page_index = _reference_doc(config)
    ref_page = doc[page_index]
    tgt_doc = pymupdf.open(args.input)
    tgt_page = tgt_doc[0]
    reg = register_reference_to_target(ref_page, tgt_page, config.reference_dpi, config.name)
    print(f"registration: method={reg.method} inliers={reg.inliers} ratio={reg.inlier_ratio:.3f} scale={reg.scale:.4f} angle={reg.angle_deg:.2f}")
    if reg.warning:
        print(f"warning: {reg.warning}")
    from formmask.anchors import search_anchor

    for field in config.fields:
        if field.anchor is None:
            print(f"{field.name}: absolute box, no anchor")
            continue
        box, score, warn = search_anchor(
            tgt_page,
            field.anchor,
            field.box,
            config.reference_dpi,
            reg,
            config_dir,
            search_radius=int(config.get_default("search_radius", 60)),
            min_anchor_score=float(config.get_default("min_anchor_score", 0.72)),
        )
        print(f"{field.name}: anchor_score={score:.3f} box_target={box} warn={warn}")
    doc.close()
    tgt_doc.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="formmask", description="PDF form anonymiser")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create a template config")
    p_init.add_argument("--pdf", required=True)
    p_init.add_argument("--page", type=int, default=1)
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
    p_run.set_defaults(func=cmd_run)

    p_review = sub.add_parser("review", help="write review.html")
    p_review.add_argument("--out", required=True)
    p_review.set_defaults(func=cmd_review)

    p_serve = sub.add_parser("serve", help="run annotator web UI")
    p_serve.add_argument("--config")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.set_defaults(func=cmd_serve)

    p_doctor = sub.add_parser("doctor", help="print registration + anchor scores")
    p_doctor.add_argument("--config", required=True)
    p_doctor.add_argument("--input", required=True)
    p_doctor.set_defaults(func=cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
