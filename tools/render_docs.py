"""Картинки для README з настоящого прогону: вхідні файли, аркуші Excel і фрагменти на перевірку.

    python -m ocr2sheet run examples/input -o examples/output/result.xlsx --csv --no-cache
    python tools/render_docs.py

Аркуші малюються з examples/output/result.xlsx: значення, жовті клітинки й примітки
беруться з файлу, нічого не дописується вручну.
"""

from __future__ import annotations

import datetime
from pathlib import Path

import pypdfium2 as pdfium
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "examples" / "input"
OUTPUT = ROOT / "examples" / "output"
DOCS = ROOT / "docs"
FONTS = Path("/usr/share/fonts/truetype")
CELL = ImageFont.truetype(str(FONTS / "crosextra/Carlito-Regular.ttf"), 22)
CELL_B = ImageFont.truetype(str(FONTS / "crosextra/Carlito-Bold.ttf"), 22)
SMALL = ImageFont.truetype(str(FONTS / "crosextra/Carlito-Regular.ttf"), 19)
LABEL = ImageFont.truetype(str(FONTS / "dejavu/DejaVuSans.ttf"), 22)
LABEL_B = ImageFont.truetype(str(FONTS / "dejavu/DejaVuSans-Bold.ttf"), 24)


def first_page(path: Path) -> Image.Image:
    if path.suffix.lower() == ".pdf":
        doc = pdfium.PdfDocument(str(path))
        try:
            return doc[0].render(scale=1.2).to_pil().convert("RGB")
        finally:
            doc.close()
    return Image.open(path).convert("RGB")


def inputs_collage() -> None:
    names = ["nakladna_RN-0412.pdf", "skan_nakladni_gruden.pdf", "chek_kavyarnia.png",
             "chek_azk_foto.jpg", "chat_zamovlennia_olena.png", "chat_zamovlennia_andrii.png"]
    h = 640
    tiles = []
    for n in names:
        img = first_page(INPUT / n)
        if n.endswith(".pdf"):
            img = img.crop((0, 0, img.width, int(img.height * 0.42)))
        img.thumbnail((10_000, h))
        tiles.append((n, img))
    W = sum(t.width for _, t in tiles) + 28 * (len(tiles) + 1)
    out = Image.new("RGB", (W, h + 110), (243, 241, 236))
    d = ImageDraw.Draw(out)
    x = 28
    for name, t in tiles:
        out.paste(t, (x, 28))
        d.rectangle([x - 1, 27, x + t.width, 28 + t.height], outline=(190, 186, 178))
        label = name if d.textlength(name, font=LABEL) < t.width else name[:18] + "…"
        d.text((x, h + 48), label, font=LABEL, fill=(60, 60, 60))
        x += t.width + 28
    out.save(DOCS / "inputs.png", optimize=True)


def _col_letter(i: int) -> str:
    s = ""
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _fit(d: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    if d.textlength(text, font=font) <= width:
        return text
    while text and d.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def _shown(cell) -> str:
    v = cell.value
    if v is None:
        return ""
    if isinstance(v, datetime.time):
        return v.strftime("%H:%M:%S")
    if hasattr(v, "strftime"):
        if cell.number_format.upper().startswith("HH"):
            return v.strftime("%H:%M:%S")
        return v.strftime("%d.%m.%Y")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if cell.number_format.startswith("#,##0.00"):
            return f"{v:,.2f}".replace(",", " ").replace(".", ",")
        if isinstance(v, int) or float(v).is_integer():
            return str(int(v))
        return f"{v:.3f}".rstrip("0").replace(".", ",")
    return str(v)


def sheet_image(sheet_name: str, columns: list[str], widths: dict[str, int], out: Path,
                max_rows: int = 12) -> None:
    wb = load_workbook(OUTPUT / "result.xlsx")
    ws = wb[sheet_name]
    headers = [c.value for c in ws[1]]
    idx = [headers.index(c) for c in columns]
    rows = list(ws.iter_rows(min_row=2, max_row=min(ws.max_row, max_rows + 1)))
    gutter, row_h, head_h = 54, 40, 58
    col_w = [widths.get(c, 140) for c in columns]
    W = gutter + sum(col_w) + 2
    H = 44 + head_h + row_h * len(rows) + 60
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    grid = (212, 212, 212)
    # Строка з літерами колонок.
    d.rectangle([0, 0, W, 34], fill=(240, 240, 240))
    x = gutter
    for i, w in enumerate(col_w, start=1):
        d.line([x, 0, x, 34], fill=grid)
        d.text((x + w / 2, 17), _col_letter(i), font=SMALL, fill=(90, 90, 90), anchor="mm")
        x += w
    y = 34
    # Заголовок таблиці.
    d.rectangle([gutter, y, W, y + head_h], fill=(31, 58, 77))
    d.rectangle([0, y, gutter, y + head_h], fill=(240, 240, 240))
    d.text((gutter / 2, y + head_h / 2), "1", font=SMALL, fill=(90, 90, 90), anchor="mm")
    x = gutter
    for c, w in zip(columns, col_w):
        d.text((x + 8, y + head_h / 2), _fit(d, c, CELL_B, w - 14), font=CELL_B, fill="white",
               anchor="lm")
        x += w
    y += head_h
    for r_no, row in enumerate(rows, start=2):
        d.rectangle([0, y, gutter, y + row_h], fill=(240, 240, 240))
        d.text((gutter / 2, y + row_h / 2), str(r_no), font=SMALL, fill=(90, 90, 90), anchor="mm")
        x = gutter
        for i, w in zip(idx, col_w):
            cell = row[i]
            fill = cell.fill.fgColor.rgb if cell.fill and cell.fill.fill_type == "solid" else None
            if isinstance(fill, str) and fill != "00000000":
                d.rectangle([x, y, x + w, y + row_h], fill="#" + fill[-6:])
            text = _shown(cell)
            right = isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)
            color = (5, 99, 193) if cell.hyperlink else (25, 25, 25)
            t = _fit(d, text, CELL, w - 16)
            if right:
                d.text((x + w - 8, y + row_h / 2), t, font=CELL, fill=color, anchor="rm")
            else:
                d.text((x + 8, y + row_h / 2), t, font=CELL, fill=color, anchor="lm")
            if cell.hyperlink:
                tw = d.textlength(t, font=CELL)
                d.line([x + 8, y + row_h / 2 + 11, x + 8 + tw, y + row_h / 2 + 11], fill=color)
            if cell.comment:
                d.polygon([(x + w - 12, y + 1), (x + w - 1, y + 1), (x + w - 1, y + 12)],
                          fill=(214, 40, 40))
            d.line([x, y, x, y + row_h], fill=grid)
            x += w
        d.line([0, y + row_h, W, y + row_h], fill=grid)
        y += row_h
    # Вкладки аркушів.
    tab_y = H - 46
    d.rectangle([0, tab_y, W, H], fill=(236, 236, 236))
    x = 16
    for name in wb.sheetnames:
        tw = d.textlength(name, font=SMALL) + 30
        active = name == sheet_name
        d.rectangle([x, tab_y, x + tw, H - 8], fill="white" if active else (236, 236, 236),
                    outline=(200, 200, 200))
        d.text((x + 15, tab_y + 19), name, font=SMALL, anchor="lm",
               fill=(33, 115, 70) if active else (80, 80, 80))
        if active:
            d.line([x + 4, H - 10, x + tw - 4, H - 10], fill=(33, 115, 70), width=3)
        x += tw + 4
    img.save(out, optimize=True)


def review_board() -> None:
    wb = load_workbook(OUTPUT / "result.xlsx")
    ws = wb["На перевірку"]
    headers = [c.value for c in ws[1]]
    wanted = [("skan_nakladni_gruden.pdf", "Всього з ПДВ"), ("chek_budmarket_skrin.jpg", "Сума"),
              ("chat_zamovlennia_olena.png", "Позиція 2: Кількість"),
              ("chat_zamovlennia_andrii.png", "Позиція 2: Товар")]
    rows = {(r[headers.index("Файл")].value, r[headers.index("Поле")].value): r
            for r in ws.iter_rows(min_row=2) if r[headers.index("Фрагмент")].hyperlink}
    picks = [rows[k] for k in wanted if k in rows]
    W = 1500
    blocks = []
    for r in picks:
        link = r[headers.index("Фрагмент")].hyperlink.target
        crop = Image.open(OUTPUT / link).convert("RGB")
        crop.thumbnail((W - 80, 170))
        blocks.append((r, crop))
    H = 40 + sum(c.height + 120 for _, c in blocks)
    img = Image.new("RGB", (W, H), (247, 245, 240))
    d = ImageDraw.Draw(img)
    y = 30
    for r, crop in blocks:
        where = r[headers.index("Поле")].value
        read = r[headers.index("Прочитано")].value or ""
        reason = r[headers.index("Причина")].value
        file = r[headers.index("Файл")].value
        d.text((40, y), f"{file} · {where}", font=LABEL_B, fill=(30, 30, 30))
        d.text((40, y + 36), _fit(d, f"Прочитано «{read}» — {reason}", LABEL, W - 80), font=LABEL,
               fill=(160, 60, 30))
        img.paste(ImageOps.expand(crop, 1, (200, 196, 188)), (40, y + 76))
        y += crop.height + 120
    img.save(DOCS / "review.png", optimize=True)


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    inputs_collage()
    sheet_image("Накладні",
                ["Файл", "Стор.", "Номер", "Дата", "Постачальник", "ЄДРПОУ постачальника",
                 "Разом без ПДВ", "ПДВ", "Всього з ПДВ", "Впевненість, %", "Перевірити"],
                {"Файл": 290, "Стор.": 70, "Номер": 110, "Дата": 130, "Постачальник": 280,
                 "ЄДРПОУ постачальника": 255, "Разом без ПДВ": 175, "ПДВ": 130,
                 "Всього з ПДВ": 150, "Впевненість, %": 170, "Перевірити": 140},
                DOCS / "excel-nakladni.png")
    sheet_image("Чеки",
                ["Файл", "Продавець", "ІД продавця", "Дата", "Час", "Сума", "ПДВ", "Оплата",
                 "ФН ПРРО", "Впевненість, %", "Перевірити"],
                {"Файл": 270, "Продавець": 330, "ІД продавця": 160, "Дата": 130, "Час": 110,
                 "Сума": 120, "ПДВ": 110, "Оплата": 170, "ФН ПРРО": 140, "Впевненість, %": 170,
                 "Перевірити": 140},
                DOCS / "excel-cheky.png")
    sheet_image("На перевірку",
                ["Файл", "Стор.", "Поле", "Прочитано", "Причина", "Впевненість, %", "Фрагмент"],
                {"Файл": 290, "Стор.": 70, "Поле": 270, "Прочитано": 230, "Причина": 640,
                 "Впевненість, %": 170, "Фрагмент": 120},
                DOCS / "excel-perevirka.png")
    review_board()
    for p in sorted(DOCS.glob("*.png")):
        print(p.relative_to(ROOT), Image.open(p).size)


if __name__ == "__main__":
    main()
