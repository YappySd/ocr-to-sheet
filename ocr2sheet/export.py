"""Таблиці результату та вивантаження в Excel, CSV і Google Таблиці."""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .config import Config
from .parse import Cell, Document
from .pipeline import FileResult

FLAG_FILL = PatternFill("solid", fgColor="FFE699")
HEAD_FILL = PatternFill("solid", fgColor="1F3A4D")
REVIEW_FILL = PatternFill("solid", fgColor="FCE4D6")


@dataclass
class TCell:
    value: object = None
    flag: str | None = None      # чому клітинку треба перевірити
    link: str | None = None      # шлях до фрагмента зображення


@dataclass
class Sheet:
    name: str
    headers: list[str]
    rows: list[list[TCell]] = field(default_factory=list)
    widths: dict[int, int] = field(default_factory=dict)


def _plain(v):
    if isinstance(v, Decimal):
        return float(v)
    return v


def _from_cell(c: Cell | None) -> TCell:
    if c is None:
        return TCell()
    value = c.value if c.value is not None else c.raw
    return TCell(_plain(value), c.problem)


def _rel(path: str, base: Path) -> str:
    try:
        return os.path.relpath(path, base)
    except ValueError:
        return path


def build_sheets(results: list[FileResult], docs: list[Document], config: Config,
                 base: Path) -> list[Sheet]:
    sheets: list[Sheet] = []

    for t in config.templates:
        tdocs = [d for d in docs if d.template is t]
        sh = Sheet(t.title[:31], ["Файл", "Стор.", *[f.label for f in t.fields],
                                  "Впевненість, %", "Перевірити", "Що не так"])
        for d in tdocs:
            row = [TCell(Path(d.source).name), TCell(d.page_label)]
            row += [_from_cell(d.fields.get(f.name)) for f in t.fields]
            reasons = "; ".join(f"{i.where}: {i.reason}" for i in d.issues)
            row += [TCell(round(d.mean_conf, 1)),
                    TCell("так" if d.needs_review else "ні"),
                    TCell(reasons)]
            sh.rows.append(row)
        sheets.append(sh)

        if t.items:
            own_no = any(c.label == "№" for c in t.items.columns)
            ish = Sheet(t.items.title[:31],
                        ["Файл", "Документ", *([] if own_no else ["№"]),
                         *[c.label for c in t.items.columns]])
            number_field = t.fields[0].name if t.fields else None
            for d in tdocs:
                ref = d.fields.get(number_field) if number_field else None
                ref_txt = str(ref.value if ref and ref.value is not None else d.doc_id)
                for n, item in enumerate(d.items, start=1):
                    ish.rows.append([TCell(Path(d.source).name), TCell(ref_txt)]
                                    + ([] if own_no else [TCell(n)])
                                    + [_from_cell(item.get(c.name)) for c in t.items.columns])
            sheets.append(ish)

    rev = Sheet("На перевірку", ["Файл", "Стор.", "Тип", "Поле", "Прочитано", "Причина",
                                 "Впевненість, %", "Фрагмент"])
    for d in docs:
        for i in d.issues:
            rev.rows.append([
                TCell(Path(d.source).name), TCell(i.page), TCell(d.template.title if d.template else "—"),
                TCell(i.where), TCell(i.value), TCell(i.reason),
                TCell(round(i.conf, 1) if i.conf is not None else None),
                TCell("відкрити" if i.crop else None, link=_rel(i.crop, base) if i.crop else None),
            ])
    for r in results:
        if r.error:
            rev.rows.append([TCell(r.path.name), TCell(None), TCell("—"), TCell("Файл"),
                             TCell(""), TCell(f"не вдалося прочитати: {r.error}"), TCell(None), TCell()])
    sheets.append(rev)

    files = Sheet("Файли", ["Файл", "Сторінок", "Спосіб", "Документи", "Впевненість, %",
                            "Поворот, °", "Статус"])
    for r in results:
        fdocs = [d for d in docs if d.source == str(r.path)]
        kinds = ", ".join(sorted({d.template.title for d in fdocs if d.template})) or "—"
        methods = {d.method for d in fdocs}
        conf = [d.mean_conf for d in fdocs if d.pages and d.pages[0].words]
        angle = max((abs(p.angle) for p in r.pages), default=0.0)
        if r.error:
            status = "помилка"
        elif any(d.needs_review for d in fdocs):
            status = "є що перевірити"
        else:
            status = "готово"
        files.rows.append([
            TCell(r.path.name), TCell(len(r.pages)),
            TCell(", ".join(sorted(methods)) or "—"), TCell(f"{len(fdocs)}: {kinds}"),
            TCell(round(sum(conf) / len(conf), 1) if conf else None),
            TCell(round(angle, 1)), TCell(status + (" (з кешу)" if r.cached else "")),
        ])
    sheets.append(files)
    return sheets


def write_excel(sheets: list[Sheet], path: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    for sh in sheets:
        ws = wb.create_sheet(sh.name)
        ws.append(sh.headers)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = HEAD_FILL
            c.alignment = Alignment(vertical="center", wrap_text=True)
        review_col = sh.headers.index("Перевірити") + 1 if "Перевірити" in sh.headers else None
        for r_idx, row in enumerate(sh.rows, start=2):
            for c_idx, tc in enumerate(row, start=1):
                cell = ws.cell(r_idx, c_idx, tc.value)
                if isinstance(tc.value, date):
                    cell.number_format = "DD.MM.YYYY"
                elif isinstance(tc.value, time):
                    cell.number_format = "HH:MM:SS"
                elif isinstance(tc.value, float) and _is_money(sh.headers[c_idx - 1]):
                    cell.number_format = "#,##0.00"   # решта чисел — формат «Загальний»
                if tc.flag:
                    cell.fill = FLAG_FILL
                    cell.comment = Comment(tc.flag, "ocr2sheet")
                if tc.link:
                    cell.hyperlink = tc.link  # шлях відносно файлу Excel
                    cell.font = Font(color="0563C1", underline="single")
            if review_col and row[review_col - 1].value == "так":
                ws.cell(r_idx, review_col).fill = REVIEW_FILL
        for c_idx, header in enumerate(sh.headers, start=1):
            longest = max([len(str(header))] + [len(_shown(r[c_idx - 1].value)) for r in sh.rows])
            ws.column_dimensions[get_column_letter(c_idx)].width = min(max(8, longest + 2), 60)
        ws.freeze_panes = "C2" if sh.headers[:2] == ["Файл", "Стор."] else "B2"
        if sh.rows:
            ws.auto_filter.ref = ws.dimensions
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


_MONEY_WORDS = ("сума", "ціна", "всього", "разом", "пдв", "оплачено", "до сплати")


def _is_money(header: str) -> bool:
    return any(w in header.lower() for w in _MONEY_WORDS)


def _shown(v) -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return "00.00.0000"
    return str(v)


def _csv_value(v, header: str = "") -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, time):
        return v.strftime("%H:%M:%S")
    if isinstance(v, float):
        if _is_money(header) or v != int(v):
            return f"{v:.2f}".replace(".", ",") if _is_money(header) else str(v).replace(".", ",")
        return str(int(v))
    return str(v)


def write_csv(sheets: list[Sheet], folder: Path) -> list[Path]:
    """Один CSV на аркуш; роздільник «;» і BOM, щоб Excel відкрив кирилицю."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for sh in sheets:
        p = folder / f"{sh.name}.csv"
        with p.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(sh.headers)
            for row in sh.rows:
                w.writerow([_csv_value(c.value, h) for c, h in zip(row, sh.headers)])
        paths.append(p)
    return paths


def _gs_value(v):
    if v is None:
        return ""
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, time):
        return v.strftime("%H:%M:%S")
    return v


def write_gsheet(sheets: list[Sheet], spreadsheet_id: str, *, credentials: str | None = None,
                 client=None) -> str:
    """Записує кожен аркуш у Google Таблицю (сервісний акаунт) і жовтим позначає сумнівне."""
    if client is None:
        import gspread
        client = gspread.service_account(filename=credentials) if credentials else gspread.service_account()
    book = client.open_by_key(spreadsheet_id)
    existing = {ws.title: ws for ws in book.worksheets()}
    for sh in sheets:
        values = [sh.headers] + [[_gs_value(c.value) for c in row] for row in sh.rows]
        ws = existing.get(sh.name)
        if ws is None:
            ws = book.add_worksheet(sh.name, rows=max(len(values) + 10, 50), cols=len(sh.headers) + 2)
        else:
            ws.clear()
        ws.update(values, "A1", value_input_option="USER_ENTERED")
        ws.format(f"A1:{get_column_letter(len(sh.headers))}1",
                  {"textFormat": {"bold": True},
                   "backgroundColor": {"red": 0.85, "green": 0.9, "blue": 0.95}})
        flagged = [
            {"range": f"{get_column_letter(c + 1)}{r + 2}",
             "format": {"backgroundColor": {"red": 1, "green": 0.9, "blue": 0.6}}}
            for r, row in enumerate(sh.rows) for c, cell in enumerate(row) if cell.flag
        ]
        if flagged:
            ws.batch_format(flagged)
    return book.url
