"""Налаштування й шаблони документів з config.yaml."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from .validators import PARSERS


class ConfigError(ValueError):
    pass


@dataclass
class OcrSettings:
    lang: str = "ukr+rus+eng"
    psm: int = 6                 # 6 = один блок тексту; рядки таблиць не розриваються
    pdf_dpi: int = 300           # роздільність для сканів у PDF
    min_pdf_chars: int = 40      # менше тексту на сторінці PDF — вважаємо сканом
    min_height: int = 1800       # дрібні скриншоти збільшуємо до цієї висоти
    deskew: bool = True
    tesseract_cmd: str | None = None

    def fingerprint(self) -> str:
        data = {k: v for k, v in asdict(self).items() if k != "tesseract_cmd"}
        return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:10]


@dataclass
class FieldSpec:
    name: str
    label: str
    pattern: re.Pattern
    type: str = "text"
    required: bool = False
    choices: list[str] = field(default_factory=list)   # допустимі значення (OCR виправляється до найближчого)


@dataclass
class ColumnSpec:
    name: str
    label: str
    type: str = "text"
    default: str | None = None


@dataclass
class ItemsSpec:
    title: str
    pattern: re.Pattern
    columns: list[ColumnSpec]
    line_check: tuple[str, str, str] | None = None   # кількість, ціна, сума рядка
    total_column: str | None = None                  # сума цієї колонки...
    total_field: str | None = None                   # ...має дорівнювати цьому полю
    min_rows: int = 0


@dataclass
class CheckSpec:
    field: str          # яке поле перевіряємо
    expr: str           # чому воно має дорівнювати, напр. «net * 0.2»
    tolerance: float = 0.02


@dataclass
class Template:
    id: str
    title: str
    match: list[re.Pattern]
    fields: list[FieldSpec]
    items: ItemsSpec | None = None
    min_score: int = 1
    checks: list[CheckSpec] = field(default_factory=list)


@dataclass
class Config:
    ocr: OcrSettings = field(default_factory=OcrSettings)
    min_confidence: float = 75.0
    save_crops: bool = True
    templates: list[Template] = field(default_factory=list)


_FLAGS = re.IGNORECASE | re.MULTILINE


def _compile(pattern: str, where: str) -> re.Pattern:
    try:
        return re.compile(pattern, _FLAGS)
    except re.error as exc:
        raise ConfigError(f"{where}: помилка у регулярному виразі: {exc}") from exc


def _check_type(t: str, where: str) -> str:
    if t not in PARSERS:
        raise ConfigError(f"{where}: невідомий тип {t!r}, можна: {', '.join(PARSERS)}")
    return t


def _template(raw: dict) -> Template:
    tid = raw.get("id") or raw.get("title")
    if not tid:
        raise ConfigError("у шаблону немає id")
    fields = []
    for f in raw.get("fields", []):
        where = f"{tid}.{f.get('name')}"
        fields.append(FieldSpec(
            name=f["name"],
            label=f.get("label", f["name"]),
            pattern=_compile(f["pattern"], where),
            type=_check_type(f.get("type", "text"), where),
            required=bool(f.get("required", False)),
            choices=[str(c) for c in f.get("choices", [])],
        ))
    items = None
    if raw.get("items"):
        it = raw["items"]
        pattern = _compile(it["pattern"], f"{tid}.items")
        cols = []
        for name, spec in (it.get("columns") or {}).items():
            spec = spec or {}
            cols.append(ColumnSpec(name, spec.get("label", name),
                                   _check_type(spec.get("type", "text"), f"{tid}.items.{name}"),
                                   spec.get("default")))
        missing = {c.name for c in cols} - set(pattern.groupindex) - {
            c.name for c in cols if c.default is not None}
        if missing:
            raise ConfigError(f"{tid}.items: у виразі немає груп {sorted(missing)}")
        total = it.get("total") or {}
        items = ItemsSpec(
            title=it.get("title", f"{raw.get('title', tid)} — позиції"),
            pattern=pattern,
            columns=cols,
            line_check=tuple(it["line_check"]) if it.get("line_check") else None,
            total_column=total.get("column"),
            total_field=total.get("field"),
            min_rows=int(it.get("min_rows", 0)),
        )
    names = {f.name for f in fields}
    checks = []
    for c in raw.get("checks", []):
        where = f"{tid}.checks"
        used = _expr_names(c["equals"], where)
        unknown = (used | {c["field"]}) - names
        if unknown:
            raise ConfigError(f"{where}: невідомі поля {sorted(unknown)}")
        checks.append(CheckSpec(c["field"], c["equals"], float(c.get("tolerance", 0.02))))
    return Template(
        id=tid,
        checks=checks,
        title=raw.get("title", tid),
        match=[_compile(m, f"{tid}.match") for m in raw.get("match", [])],
        fields=fields,
        items=items,
        min_score=int(raw.get("min_score", 1)),
    )


def _expr_names(expr: str, where: str) -> set[str]:
    from .checks import names_in

    try:
        return names_in(expr)
    except ValueError as exc:
        raise ConfigError(f"{where}: {exc}") from exc


def load_config(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"немає файлу налаштувань: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    ocr = OcrSettings(**(raw.get("ocr") or {}))
    review = raw.get("review") or {}
    templates = [_template(t) for t in raw.get("templates", [])]
    if not templates:
        raise ConfigError("у налаштуваннях немає жодного шаблону документа")
    ids = [t.id for t in templates]
    if len(ids) != len(set(ids)):
        raise ConfigError("id шаблонів повторюються")
    return Config(
        ocr=ocr,
        min_confidence=float(review.get("min_confidence", 75)),
        save_crops=bool(review.get("save_crops", True)),
        templates=templates,
    )
