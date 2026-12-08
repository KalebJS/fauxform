"""Config parsing and validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml


KINDS = ("text", "blank", "region", "overlay_image")
GENERATORS = (
    "person_name",
    "first_name",
    "last_name",
    "email",
    "phone",
    "digits",
    "date",
    "address",
    "company",
    "pick",
    "constant",
    "blank",
    "signature_scribble",
)


@dataclass
class AnchorConfig:
    patch: str
    search: list[float] | None = None


@dataclass
class FieldConfig:
    name: str
    page: int
    kind: str
    box: list[float]
    anchor: AnchorConfig | None = None
    generator: dict[str, Any] = field(default_factory=dict)
    verify: bool = True
    font_size_pt: float | None = None
    erase_graphics: Literal["bands", "touched", "none"] = "bands"

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"Unknown kind {self.kind!r} for field {self.name}")
        gtype = self.generator.get("type", "blank")
        if gtype not in GENERATORS:
            raise ValueError(f"Unknown generator {gtype!r} for field {self.name}")
        if len(self.box) != 4:
            raise ValueError(f"box must have 4 values, got {self.box!r}")
        if self.erase_graphics not in ("bands", "touched", "none"):
            raise ValueError(
                f"erase_graphics must be bands/touched/none, got {self.erase_graphics!r}"
            )


@dataclass
class Config:
    version: int
    name: str
    reference: dict[str, Any]
    defaults: dict[str, Any]
    fields: list[FieldConfig]
    raw: dict[str, Any]

    @property
    def reference_pdf(self) -> Path:
        return Path(self.reference["pdf"])

    @property
    def reference_page(self) -> int:
        return int(self.reference.get("page", 1))

    @property
    def reference_dpi(self) -> int:
        return int(self.reference.get("dpi", 150))

    def get_default(self, key: str, default: Any = None) -> Any:
        return self.defaults.get(key, default)


def load_config(path: Path | str) -> Config:
    path = Path(path)
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError("config must be a mapping")
    fields = []
    for fd in raw.get("fields", []):
        anchor = None
        if "anchor" in fd:
            a = fd["anchor"]
            search = a.get("search")
            if search is not None:
                search = [float(x) for x in search]
            anchor = AnchorConfig(patch=a["patch"], search=search)
        fields.append(
            FieldConfig(
                name=fd["name"],
                page=int(fd.get("page", 1)),
                kind=fd["kind"],
                box=[float(x) for x in fd["box"]],
                anchor=anchor,
                generator=dict(fd.get("generator", {"type": "blank"})),
                verify=bool(fd.get("verify", True)),
                font_size_pt=float(fd["font_size_pt"]) if fd.get("font_size_pt") is not None else None,
                erase_graphics=fd.get("erase_graphics", "bands"),
            )
        )
    return Config(
        version=int(raw.get("version", 1)),
        name=raw.get("name", "untitled"),
        reference=raw.get("reference", {}),
        defaults=raw.get("defaults", {}),
        fields=fields,
        raw=raw,
    )


def save_config(path: Path | str, raw: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f, default_flow_style=False, sort_keys=False)
