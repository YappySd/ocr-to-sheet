from openpyxl import load_workbook

from ocr2sheet.export import build_sheets, write_csv, write_excel, write_gsheet
from ocr2sheet.parse import build_documents
from ocr2sheet.pipeline import FileResult

from .conftest import make_page
from .test_parse import WAYBILL


def _sheets(config, tmp_path):
    page = make_page(WAYBILL, low={"4": 40.0}, source=str(tmp_path / "a.png"))
    docs = build_documents({page.source: [page]}, config)
    results = [FileResult(tmp_path / "a.png", [page], cached=False)]
    return build_sheets(results, docs, config, tmp_path)


def test_excel_marks_doubtful_cells(config, tmp_path):
    xlsx = tmp_path / "r.xlsx"
    write_excel(_sheets(config, tmp_path), xlsx)
    ws = load_workbook(xlsx)["Накладні"]
    headers = [c.value for c in ws[1]]
    total = ws.cell(2, headers.index("Всього з ПДВ") + 1)
    assert total.value == 4340.4
    assert total.fill.fgColor.rgb.endswith("FFE699")
    assert "40%" in total.comment.text
    assert ws.cell(2, headers.index("Перевірити") + 1).value == "так"
    assert ws.cell(2, headers.index("Дата") + 1).number_format == "DD.MM.YYYY"


def test_csv(config, tmp_path):
    paths = write_csv(_sheets(config, tmp_path), tmp_path / "csv")
    text = (tmp_path / "csv" / "Накладні — позиції.csv").read_text(encoding="utf-8-sig")
    assert "Лампа LED E27 10W 4000K;шт;50;38,50;1925,00" in text
    assert len(paths) == 8   # по 2 аркуші на шаблон + «На перевірку» + «Файли»


class FakeWorksheet:
    def __init__(self, title):
        self.title, self.values, self.formats = title, None, []

    def clear(self):
        self.values = None

    def update(self, values, start, value_input_option=None):
        self.values = values

    def format(self, rng, fmt):
        self.formats.append(rng)

    def batch_format(self, items):
        self.formats += [i["range"] for i in items]


class FakeBook:
    url = "https://docs.google.com/spreadsheets/d/test"

    def __init__(self):
        self.sheets = {"Накладні": FakeWorksheet("Накладні")}

    def worksheets(self):
        return list(self.sheets.values())

    def add_worksheet(self, title, rows, cols):
        self.sheets[title] = FakeWorksheet(title)
        return self.sheets[title]


class FakeClient:
    def __init__(self):
        self.book = FakeBook()

    def open_by_key(self, key):
        return self.book


def test_gsheet(config, tmp_path):
    client = FakeClient()
    url = write_gsheet(_sheets(config, tmp_path), "id", client=client)
    assert url.endswith("/test")
    ws = client.book.sheets["Накладні"]
    assert ws.values[1][2] == "РН-0412" and ws.values[1][3] == "02.12.2026"
    assert any(r.startswith("J") for r in ws.formats)       # підсвічено «Всього з ПДВ»
    assert "На перевірку" in client.book.sheets
