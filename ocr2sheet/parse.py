"""Розкладання тексту по полях за шаблонами з config.yaml."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .checks import evaluate
from .config import Config, Template
from .text import DocText, Page, normalize
from .validators import ParseError, convert


@dataclass
class Cell:
    value: object
    raw: str
    conf: float
    page: int | None = None
    box: tuple[int, int, int, int] | None = None
    problem: str | None = None
    parsed: bool = True          # значення вдалося перетворити у потрібний тип


@dataclass
class Issue:
    where: str          # поле або «Позиція 3: Ціна»
    value: str          # що прочитано
    reason: str
    conf: float | None
    page: int | None = None
    box: tuple[int, int, int, int] | None = None
    crop: str | None = None


@dataclass
class Document:
    source: str
    pages: list[Page]
    template: Template | None
    fields: dict[str, Cell] = field(default_factory=dict)
    items: list[dict[str, Cell]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def doc_id(self) -> str:
        return f"{Path(self.source).stem}-p{self.pages[0].page_no}"

    @property
    def page_label(self) -> str:
        nums = [p.page_no for p in self.pages]
        return str(nums[0]) if len(nums) == 1 else f"{nums[0]}–{nums[-1]}"

    @property
    def method(self) -> str:
        methods = {p.method for p in self.pages}
        return "текст PDF" if methods == {"pdf-text"} else "OCR" if methods == {"ocr"} else "змішано"

    @property
    def mean_conf(self) -> float:
        words = [w for p in self.pages for w in p.words]
        if not words:
            return 0.0
        total = sum(len(w.text) for w in words)
        return sum(w.conf * len(w.text) for w in words) / max(total, 1)

    @property
    def needs_review(self) -> bool:
        return bool(self.issues)

    def page_image(self, page_no: int | None) -> str | None:
        for p in self.pages:
            if p.page_no == page_no:
                return p.image_path
        return None


def score_template(template: Template, text: str) -> int:
    norm = normalize(text)
    return sum(1 for m in template.match if m.search(norm))


def detect(templates: list[Template], text: str) -> Template | None:
    best, best_score = None, 0
    for t in templates:
        s = score_template(t, text)
        if s >= t.min_score and s > best_score:
            best, best_score = t, s
    return best


def group_pages(pages: list[Page], templates: list[Template]) -> list[tuple[Template | None, list[Page]]]:
    """Розбиває сторінки файлу на документи.

    Сторінка, на якій знайдено заголовок шаблону, починає новий документ;
    сторінка без заголовка вважається продовженням попереднього
    (так один PDF з пачкою сканів розкладається на окремі накладні).
    """
    groups: list[tuple[Template | None, list[Page]]] = []
    for page in pages:
        t = detect(templates, page.text)
        if t is not None or not groups or groups[-1][0] is None:
            groups.append((t, [page]))
        else:
            groups[-1][1].append(page)
    return groups


def _cell(doc: DocText, m, group: int | str, value_type: str, min_conf: float,
          choices: list[str] | None = None) -> Cell:
    start, end = m.span(group)
    sp = doc.span(start, end)
    cell = Cell(None, sp.raw.strip(), sp.conf, sp.page, sp.box)
    try:
        cell.value = convert(value_type, sp.raw)
        if choices:
            cell.value = _closest(str(cell.value), choices)
    except ParseError as exc:
        cell.problem = str(exc)
        cell.parsed = False
        if sp.conf < min_conf:
            cell.problem += f" (впевненість OCR {sp.conf:.0f}%)"
    if cell.problem is None and sp.conf < min_conf:
        cell.problem = f"низька впевненість OCR ({sp.conf:.0f}%)"
    return cell


def _closest(value: str, choices: list[str]) -> str:
    """«ГОТТВКА» -> «ГОТІВКА»: OCR помиляється в літері, а значень небагато."""
    norm = normalize(value).upper()
    by_norm = {normalize(c).upper(): c for c in choices}
    if norm in by_norm:
        return by_norm[norm]
    best = difflib.get_close_matches(norm, list(by_norm), n=1, cutoff=0.7)
    if not best:
        raise ParseError(f"невідоме значення {value!r}, очікується одне з: {', '.join(choices)}")
    return by_norm[best[0]]


def _issue(where: str, cell: Cell) -> Issue:
    return Issue(where, cell.raw, cell.problem or "", cell.conf, cell.page, cell.box)


def extract(source: str, template: Template | None, pages: list[Page], config: Config) -> Document:
    doc = Document(source, pages, template)
    dt = DocText(pages)
    if not dt.text.strip():
        doc.issues.append(Issue("Документ", "", "текст не знайдено", None, pages[0].page_no))
        return doc
    if template is None:
        preview = " ".join(dt.text.split())[:80]
        doc.issues.append(Issue("Документ", preview, "тип документа не визначено", None,
                                pages[0].page_no))
        return doc

    min_conf = config.min_confidence
    for f in template.fields:
        m = f.pattern.search(dt.norm)
        if not m:
            if f.required:
                doc.issues.append(Issue(f.label, "", "поле не знайдено", None, pages[0].page_no))
            continue
        cell = _cell(dt, m, 1 if m.re.groups else 0, f.type, min_conf, f.choices)
        doc.fields[f.name] = cell
        if cell.problem:
            doc.issues.append(_issue(f.label, cell))

    _run_checks(doc, template)
    if template.items:
        _extract_items(doc, dt, template, min_conf)
    return doc


def _run_checks(doc: Document, template: Template) -> None:
    """Перехресні перевірки з шаблону: ПДВ = 20% від суми, разом = сума + ПДВ тощо."""
    labels = {f.name: f.label for f in template.fields}
    for check in template.checks:
        cell = doc.fields.get(check.field)
        if cell is None or cell.problem or cell.value is None:
            continue
        # Поля з низькою впевненістю теж беремо: вони вже на перевірці, а перевірка
        # може зловити впевнену помилку OCR у сусідньому полі (73,09 замість 73,00).
        values = {name: c.value for name, c in doc.fields.items()
                  if c.parsed and isinstance(c.value, (Decimal, int))}
        try:
            expected = evaluate(check.expr, values)
        except (KeyError, ArithmeticError):
            continue
        if abs(expected - Decimal(cell.value)) > Decimal(str(check.tolerance)):
            readable = re.sub(r"[A-Za-z_]\w*",
                              lambda m: f"«{labels.get(m.group(0), m.group(0))}»", check.expr)
            cell.problem = f"має бути {readable} = {expected}"
            doc.issues.append(_issue(labels[check.field], cell))


def _extract_items(doc: Document, dt: DocText, template: Template, min_conf: float) -> None:
    spec = template.items
    labels = {c.name: c.label for c in spec.columns}
    for n, m in enumerate(spec.pattern.finditer(dt.norm), start=1):
        row: dict[str, Cell] = {}
        for col in spec.columns:
            if col.name in spec.pattern.groupindex and m.group(col.name) is not None:
                cell = _cell(dt, m, col.name, col.type, min_conf)
            elif col.default is not None:
                cell = Cell(convert(col.type, col.default), "", 100.0)
            else:
                continue
            row[col.name] = cell
            if cell.problem:
                doc.issues.append(_issue(f"Позиція {n}: {col.label}", cell))
        doc.items.append(row)

    if spec.line_check:
        q, p, s = spec.line_check
        for n, row in enumerate(doc.items, start=1):
            cells = [row.get(k) for k in (q, p, s)]
            if any(c is None or c.problem or c.value is None for c in cells):
                continue
            expected = (Decimal(cells[0].value) * Decimal(cells[1].value)).quantize(Decimal("0.01"))
            if abs(expected - Decimal(cells[2].value)) > Decimal("0.02"):
                cells[2].problem = (f"{labels[q]} × {labels[p]} = {expected}, "
                                    f"а в документі {cells[2].value}")
                doc.issues.append(_issue(f"Позиція {n}: {labels[s]}", cells[2]))

    if len(doc.items) < spec.min_rows:
        doc.issues.append(Issue(spec.title, "", "не знайдено жодної позиції", None,
                                doc.pages[0].page_no))

    if spec.total_column and spec.total_field and doc.items:
        total_cell = doc.fields.get(spec.total_field)
        values = [r[spec.total_column].value for r in doc.items
                  if spec.total_column in r and r[spec.total_column].value is not None]
        if total_cell and total_cell.value is not None and not total_cell.problem:
            items_sum = sum(values, Decimal("0"))
            if items_sum != total_cell.value:
                field_label = next(f.label for f in template.fields if f.name == spec.total_field)
                total_cell.problem = (f"сума позицій {items_sum} не дорівнює "
                                      f"«{field_label}» {total_cell.value}")
                doc.issues.append(_issue(field_label, total_cell))


def build_documents(pages_by_file: dict[str, list[Page]], config: Config) -> list[Document]:
    docs = []
    for source, pages in pages_by_file.items():
        for template, group in group_pages(pages, config.templates):
            docs.append(extract(source, template, group, config))
    return docs
