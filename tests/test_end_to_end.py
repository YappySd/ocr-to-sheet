"""Справжній прогін Tesseract по вигаданих документах з examples/input."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from ocr2sheet.__main__ import main
from ocr2sheet.export import build_sheets, write_excel
from ocr2sheet.pipeline import run

from .conftest import EXAMPLES, needs_tesseract

pytestmark = needs_tesseract


@pytest.fixture(scope="module")
def result(config, tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    results, docs = run(EXAMPLES, config, cache=out / ".cache", review_dir=out / "review",
                        workers=2)
    return out, results, docs


def _by(docs, name, page=1):
    return next(d for d in docs if Path(d.source).name == name and d.pages[0].page_no == page)


def test_all_files_read(result):
    _, results, docs = result
    assert len(results) == 8 and not any(r.error for r in results)
    kinds = sorted(d.template.id for d in docs)
    assert kinds == ["order"] * 2 + ["receipt"] * 3 + ["waybill"] * 4


def test_text_pdf(result):
    _, _, docs = result
    d = _by(docs, "nakladna_RN-0412.pdf")
    assert d.method == "текст PDF"
    assert d.fields["total"].value == Decimal("14348.40")
    assert len(d.items) == 5 and not d.issues


def test_supplier_mistake_found(result):
    d = _by(result[2], "nakladna_0981.pdf")
    assert {i.where for i in d.issues} == {"Позиція 2: Сума без ПДВ", "Разом без ПДВ"}


def test_scan_split_into_two_waybills(result):
    docs = result[2]
    first = _by(docs, "skan_nakladni_gruden.pdf", 1)
    second = _by(docs, "skan_nakladni_gruden.pdf", 2)
    assert first.fields["number"].value == "РН-0437"
    assert first.fields["date"].value == date(2026, 12, 11)
    assert first.fields["total"].value == Decimal("9948.96")
    assert abs(first.pages[0].angle) > 1          # скан вирівняно
    assert not first.issues
    # На другій сторінці печатка перекриває підсумки — вони йдуть на перевірку з фрагментом.
    assert second.fields["number"].value == "0995"
    assert "Всього з ПДВ" in {i.where for i in second.issues}
    assert all(Path(i.crop).exists() for i in second.issues if i.box)


def test_receipt_photo(result):
    d = _by(result[2], "chek_azk_foto.jpg")
    assert d.fields["total"].value == Decimal("2018.34")
    fuel = d.items[0]
    assert (fuel["qty"].value, fuel["price"].value) == (Decimal("32.15"), Decimal("56.90"))
    assert not d.issues


def test_receipt_screenshot_vat_check(result):
    # Дрібний стиснутий скриншот: OCR впевнено прочитав ПДВ 73,09 замість 73,00 —
    # ловить перевірка «ПДВ = Сума / 6».
    d = _by(result[2], "chek_budmarket_skrin.jpg")
    assert d.fields["payment"].value == "КАРТКА"
    assert any(i.where == "ПДВ" and "73.00" in i.reason for i in d.issues)


def test_dark_chat(result):
    d = _by(result[2], "chat_zamovlennia_andrii.png")
    assert d.fields["phone"].value == "+380930004567"
    assert d.fields["np"].value == 31
    assert len(d.items) == 2


def test_excel_and_cache(result, config):
    out, results, docs = result
    xlsx = out / "result.xlsx"
    write_excel(build_sheets(results, docs, config, out), xlsx)
    wb = load_workbook(xlsx)
    assert wb.sheetnames[:2] == ["Накладні", "Накладні — позиції"]
    review = wb["На перевірку"]
    assert review.max_row - 1 == sum(len(d.issues) for d in docs)

    # Другий прогін бере все з кешу.
    again, _ = run(EXAMPLES, config, cache=out / ".cache", review_dir=None)
    assert all(r.cached for r in again)


def test_cli(tmp_path, capsys):
    root = Path(__file__).resolve().parents[1]
    code = main(["-c", str(root / "config.yaml"), "run", str(EXAMPLES / ".."), "-o",
                 str(tmp_path / "r.xlsx"), "--workers", "1", "--csv"])
    assert code == 0
    printed = capsys.readouterr().out
    assert "Накладні: 4" in printed
    assert (tmp_path / "csv" / "Чеки.csv").exists()
