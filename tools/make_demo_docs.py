"""Генерує вигадані демо-документи в examples/input/.

Накладні (текстовий PDF і скан у PDF), чеки (скриншот, фото з телефона, стиснутий скриншот)
та замовлення з месенджера (світла й темна тема). Усі компанії, люди й номери вигадані.

    pip install -r requirements-dev.txt
    python tools/make_demo_docs.py
"""

from __future__ import annotations

import random
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ocr2sheet.validators import edrpou_check_digit  # noqa: E402

OUT = ROOT / "examples" / "input"
FONTS = Path("/usr/share/fonts/truetype")
SERIF = FONTS / "liberation/LiberationSerif-Regular.ttf"
SERIF_B = FONTS / "liberation/LiberationSerif-Bold.ttf"
MONO = FONTS / "dejavu/DejaVuSansMono.ttf"
MONO_B = FONTS / "dejavu/DejaVuSansMono-Bold.ttf"
SANS = FONTS / "dejavu/DejaVuSans.ttf"
SANS_B = FONTS / "dejavu/DejaVuSans-Bold.ttf"

rnd = random.Random(2026)


def code(first7: str) -> str:
    return first7 + str(edrpou_check_digit(first7))


def money(v: Decimal) -> str:
    s = f"{v:,.2f}".replace(",", " ").replace(".", ",")
    return s


def q2(v) -> Decimal:
    return Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- накладні
WAYBILLS = [
    {
        "file": "nakladna_RN-0412.pdf",
        "number": "РН-0412",
        "date": "02.12.2026",
        "supplier": "ТОВ «Світлотех Опт»",
        "code": code("4170352"),
        "buyer": "ФОП Мельник Ірина Петрівна",
        "items": [
            ("Лампа LED E27 10W 4000K", "шт", 50, "38.50"),
            ("Лампа LED GU10 6W 3000K", "шт", 40, "42.00"),
            ("Стрічка LED 5050 12V 5 м", "шт", 12, "245.00"),
            ("Блок живлення 12V 60W", "шт", 12, "310.00"),
            ("Вимикач одноклавішний білий", "шт", 30, "56.40"),
        ],
    },
    {
        "file": "nakladna_0981.pdf",
        "number": "0981",
        "date": "9 грудня 2026 р.",
        "supplier": "ТОВ «Гаджет Дистрибуція»",
        "code": code("4388219"),
        "buyer": "ФОП Мельник Ірина Петрівна",
        "items": [
            ("Павербанк 20000 mAh чорний", "шт", 10, "689.00"),
            ("Кабель USB-C - USB-C 1 м", "шт", 25, "94.50"),
            ("Зарядний пристрій 65W GaN", "шт", 8, "812.00"),
            ("Чохол для навушників силікон", "шт", 20, "118.00"),
        ],
        # Помилка постачальника: у рядку 2 сума не дорівнює кількість × ціна.
        "typo": {1: "2 326,50"},
    },
    {
        "number": "РН-0437",
        "date": "11.12.2026",
        "supplier": "ТОВ «Світлотех Опт»",
        "code": code("4170352"),
        "buyer": "ФОП Мельник Ірина Петрівна",
        "items": [
            ("Лампа LED E14 7W 4000K", "шт", 60, "36.90"),
            ("Подовжувач 3 гнізда 3 м", "шт", 15, "264.00"),
            ("Розетка подвійна з заземленням", "шт", 24, "88.20"),
        ],
    },
    {
        "number": "0995",
        "date": "12.12.2026",
        "supplier": "ТОВ «Гаджет Дистрибуція»",
        "code": code("4388219"),
        "buyer": "ФОП Мельник Ірина Петрівна",
        "items": [
            ("Кабель Lightning 2 м", "шт", 30, "129.00"),
            ("Тримач для телефона в авто", "шт", 10, "215.00"),
        ],
        "stamp": True,   # печатка «ОПЛАЧЕНО» перекриває підсумок
    },
]


def waybill_rows(w):
    rows, net = [], Decimal(0)
    for i, (name, unit, qty, price) in enumerate(w["items"], start=1):
        s = q2(Decimal(price) * qty)
        net += s
        shown = w.get("typo", {}).get(i - 1, money(s))
        rows.append((str(i), name, unit, str(qty), money(Decimal(price)), shown))
    vat = q2(net * Decimal("0.2"))
    return rows, net, vat, net + vat


def waybill_pdf(w, path: Path):
    rows, net, vat, total = waybill_rows(w)
    pdf = FPDF(format="A4")
    pdf.add_font("S", "", str(SERIF))
    pdf.add_font("S", "B", str(SERIF_B))
    pdf.add_page()
    pdf.set_margins(15, 15, 15)
    pdf.set_font("S", "B", 15)
    pdf.cell(0, 9, f"ВИДАТКОВА НАКЛАДНА № {w['number']} від {w['date']}", align="C",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("S", "", 11)
    for line in (f"Постачальник: {w['supplier']}, ЄДРПОУ {w['code']}",
                 "Адреса: м. Харків, вул. Вигадана, 1",
                 f"Покупець: {w['buyer']}",
                 "Умова продажу: безготівковий розрахунок"):
        pdf.cell(0, 6.5, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    widths = [10, 78, 14, 18, 30, 30]
    heads = ["№", "Товар", "Од.", "К-сть", "Ціна без ПДВ", "Сума без ПДВ"]
    pdf.set_font("S", "B", 10)
    for wd, h in zip(widths, heads):
        pdf.cell(wd, 8, h, border=1, align="C")
    pdf.ln()
    pdf.set_font("S", "", 10.5)
    for row in rows:
        for k, (wd, v) in enumerate(zip(widths, row)):
            pdf.cell(wd, 7.5, v, border=1, align="L" if k == 1 else ("C" if k in (0, 2) else "R"))
        pdf.ln()
    pdf.ln(3)
    pdf.set_font("S", "", 11)
    for label, v in (("Разом без ПДВ:", net), ("ПДВ 20%:", vat), ("Всього з ПДВ:", total)):
        pdf.cell(150, 6.5, label, align="R")
        pdf.cell(30, 6.5, money(v), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.cell(90, 7, "Відвантажив: ______________")
    pdf.cell(90, 7, "Отримав: ______________", new_x="LMARGIN", new_y="NEXT")
    pdf.set_creator("ocr2sheet demo")
    pdf.output(str(path))


def waybill_image(w, dpi=200) -> Image.Image:
    """Та сама накладна як надрукований аркуш (для «скану»)."""
    rows, net, vat, total = waybill_rows(w)
    W, H = int(8.27 * dpi), int(11.69 * dpi)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    mm = dpi / 25.4
    f_title = ImageFont.truetype(str(SERIF_B), int(4.6 * mm))
    f = ImageFont.truetype(str(SERIF), int(3.7 * mm))
    f_b = ImageFont.truetype(str(SERIF_B), int(3.4 * mm))
    x0, y = int(15 * mm), int(18 * mm)
    title = f"ВИДАТКОВА НАКЛАДНА № {w['number']} від {w['date']}"
    tw = d.textlength(title, font=f_title)
    d.text(((W - tw) / 2, y), title, font=f_title, fill=20)
    y += int(14 * mm)
    for line in (f"Постачальник: {w['supplier']}, ЄДРПОУ {w['code']}",
                 "Адреса: м. Харків, вул. Вигадана, 1",
                 f"Покупець: {w['buyer']}",
                 "Умова продажу: безготівковий розрахунок"):
        d.text((x0, y), line, font=f, fill=25)
        y += int(6.5 * mm)
    y += int(4 * mm)
    widths = [int(v * mm) for v in (10, 78, 14, 18, 30, 30)]
    heads = ["№", "Товар", "Од.", "К-сть", "Ціна без ПДВ", "Сума без ПДВ"]
    row_h = int(8 * mm)

    def table_row(vals, font, yy):
        x = x0
        for k, (wd, v) in enumerate(zip(widths, vals)):
            d.rectangle([x, yy, x + wd, yy + row_h], outline=40, width=2)
            tl = d.textlength(v, font=font)
            if k == 1:
                tx = x + 2 * mm
            elif k in (0, 2):
                tx = x + (wd - tl) / 2
            else:
                tx = x + wd - tl - 2 * mm
            d.text((tx, yy + 1.6 * mm), v, font=font, fill=25)
            x += wd

    table_row(heads, f_b, y)
    y += row_h
    for r in rows:
        table_row(r, f, y)
        y += row_h
    y += int(4 * mm)
    right = x0 + sum(widths)
    total_y = None
    for label, v in (("Разом без ПДВ:", net), ("ПДВ 20%:", vat), ("Всього з ПДВ:", total)):
        lt = d.textlength(label, font=f)
        d.text((right - int(32 * mm) - lt, y), label, font=f, fill=25)
        vt = money(v)
        d.text((right - d.textlength(vt, font=f), y), vt, font=f, fill=25)
        total_y = y
        y += int(6.5 * mm)
    y += int(12 * mm)
    d.text((x0, y), "Відвантажив: ______________", font=f, fill=25)
    d.text((x0 + int(95 * mm), y), "Отримав: ______________", font=f, fill=25)

    rgb = img.convert("RGB")
    if w.get("stamp"):
        rgb = add_stamp(rgb, (right - int(4 * mm), total_y + int(1 * mm)), int(15 * mm))
    return rgb


def add_stamp(img: Image.Image, center, r) -> Image.Image:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = center
    color = (40, 70, 170, 120)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=7)
    d.ellipse([cx - r + 16, cy - r + 16, cx + r - 16, cy + r - 16], outline=color, width=3)
    f = ImageFont.truetype(str(SANS_B), int(r * 0.38))
    t = "ОПЛАЧЕНО"
    tw = d.textlength(t, font=f)
    txt = Image.new("RGBA", (int(tw) + 20, int(r * 0.6)), (0, 0, 0, 0))
    ImageDraw.Draw(txt).text((10, 0), t, font=f, fill=color)
    txt = txt.rotate(18, expand=True)
    layer.alpha_composite(txt, (int(cx - txt.width / 2), int(cy - txt.height / 2)))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def scan_effect(img: Image.Image, angle: float, seed: int) -> Image.Image:
    r = np.random.default_rng(seed)
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(255, 255, 255))
    a = np.asarray(img).astype(np.float32)
    # Сірий папір, нерівне освітлення сканера, шум.
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    light = 0.90 + 0.07 * np.sin(xx / w * 3.1) * np.cos(yy / h * 2.3)
    a = a * light[..., None] - 6
    a += r.normal(0, 9, a.shape)
    a = np.clip(a, 0, 255).astype(np.uint8)
    out = Image.fromarray(a).filter(ImageFilter.GaussianBlur(0.7))
    return out


def make_waybills():
    for w in WAYBILLS[:2]:
        waybill_pdf(w, OUT / w["file"])
    pages = [scan_effect(waybill_image(w), ang, i)
             for i, (w, ang) in enumerate(zip(WAYBILLS[2:], (1.6, -1.1)))]
    pages[0].save(OUT / "skan_nakladni_gruden.pdf", save_all=True, append_images=pages[1:],
                  resolution=200)


# ---------------------------------------------------------------- чеки
def receipt_lines(r):
    lines = [r["seller"], r["shop"], r["addr"], f"ІД {r['code']}", "-" * 34]
    total = Decimal(0)
    for name, qty, price in r["items"]:
        s = q2(Decimal(qty) * Decimal(price))
        total += s
        if Decimal(qty) != 1:
            lines.append(f"{qty} x {price}")
        lines.append(f"{name:<24}{s:>8} А")
    vat = q2(total / 6)
    lines += ["-" * 34, f"{'СУМА':<24}{total:>10}", f"{'ПДВ А 20%':<24}{vat:>10}"]
    if r["pay"] == "ГОТІВКА":
        paid = Decimal(r["cash"])
        lines += [f"{'ГОТІВКА':<24}{paid:>10}", f"{'РЕШТА':<24}{paid - total:>10}"]
    else:
        lines += [f"{r['pay']:<20}{total:>14}"]
    lines += ["-" * 34, f"ФН ПРРО {r['fn']}", f"Чек № {r['check']}",
              f"{r['date']} {r['time']}", "ФІСКАЛЬНИЙ ЧЕК"]
    return lines


RECEIPTS = [
    {
        "file": "chek_kavyarnia.png",
        "seller": 'ТОВ "КАВОВИЙ КВАРТАЛ"', "shop": 'Кав\'ярня "Зерно і Ко"',
        "addr": "м. Харків, вул. Вигадана, 12", "code": code("4290117"),
        "items": [("Капучино 0,3", "2.000", "58.00"), ("Круасан мигдальний", "1", "64.00"),
                  ("Вода негазована 0,5", "1", "29.00")],
        "pay": "БЕЗГОТІВКОВА", "fn": "4000198342", "check": "0000418",
        "date": "13.12.2026", "time": "09:41:12",
    },
    {
        "file": "chek_azk_foto.jpg",
        "seller": 'ТОВ "ПАЛИВНА МЕРЕЖА СХІД"', "shop": "АЗК №47",
        "addr": "м. Полтава, просп. Вигаданий, 7", "code": code("4456120"),
        "items": [("А-95 Преміум", "32.150", "56.90"), ("Омивач скла зимовий", "1", "189.00")],
        "pay": "ГОТІВКА", "cash": "2100.00", "fn": "4000560771", "check": "0012907",
        "date": "11.12.2026", "time": "18:07:55",
    },
    {
        "file": "chek_budmarket_skrin.jpg",
        "seller": 'ТОВ "БУДМАРКЕТ ПЛЮС"', "shop": "Магазин №3",
        "addr": "м. Харків, вул. Вигадана, 40", "code": code("4371904"),
        "items": [("Саморіз по дереву 4x40 уп", "3", "86.00"),
                  ("Дюбель 6x40 уп", "2", "54.50"), ("Стрічка малярна 48 мм", "1", "71.00")],
        "pay": "КАРТКА", "fn": "4000874410", "check": "0003310",
        "date": "12.12.2026", "time": "16:22:03",
    },
]


def receipt_image(r, scale=1.0) -> Image.Image:
    lines = receipt_lines(r)
    fs = int(26 * scale)
    f = ImageFont.truetype(str(MONO), fs)
    fb = ImageFont.truetype(str(MONO_B), fs)
    lh = int(fs * 1.45)
    W = int(fs * 0.62 * 36) + int(60 * scale)
    H = lh * len(lines) + int(120 * scale)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    y = int(50 * scale)
    for i, line in enumerate(lines):
        bold = i < 2 or line.startswith(("СУМА", "ФІСКАЛЬНИЙ"))
        font = fb if bold else f
        if i < 4 or line == "ФІСКАЛЬНИЙ ЧЕК":
            x = (W - d.textlength(line, font=font)) / 2
        else:
            x = int(30 * scale)
        d.text((x, y), line, font=font, fill=(25, 25, 25))
        y += lh
    return img


def phone_screenshot(receipt: Image.Image, title: str) -> Image.Image:
    """Чек у застосунку: сірий фон, картка, верхня панель."""
    W = receipt.width + 120
    H = receipt.height + 260
    img = Image.new("RGB", (W, H), (236, 238, 242))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 130], fill=(250, 250, 252))
    f = ImageFont.truetype(str(SANS_B), 34)
    d.text((40, 45), "‹  " + title, font=f, fill=(40, 40, 50))
    d.rounded_rectangle([40, 170, 40 + receipt.width + 40, 170 + receipt.height + 40],
                        radius=24, fill="white")
    img.paste(receipt, (60, 190))
    return img


def photo_effect(img: Image.Image, seed: int) -> Image.Image:
    """Фото термочека на столі: поворот, тінь, вицвілий друк, JPEG."""
    r = np.random.default_rng(seed)
    pad = 160
    canvas = Image.new("RGB", (img.width + pad * 2, img.height + pad * 2), (122, 104, 86))
    a = np.asarray(img).astype(np.float32)
    a = 255 - (255 - a) * 0.72          # вицвілий термодрук
    a = a * np.array([0.98, 0.97, 0.93])  # жовтуватий папір
    canvas.paste(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)), (pad, pad))
    canvas = canvas.rotate(-3.4, resample=Image.BICUBIC, fillcolor=(122, 104, 86))
    c = np.asarray(canvas).astype(np.float32)
    h, w = c.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    shade = 0.72 + 0.28 * np.clip((xx / w) * 1.3 + (yy / h) * 0.4, 0, 1)  # тінь від руки зліва
    c = c * shade[..., None] + r.normal(0, 5, c.shape)
    out = Image.fromarray(np.clip(c, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9))
    return out


def make_receipts():
    r0, r1, r2 = RECEIPTS
    phone_screenshot(receipt_image(r0), "Електронний чек").save(OUT / r0["file"])
    photo_effect(receipt_image(r1, 1.15), 7).save(OUT / r1["file"], quality=82)
    # Стиснутий дрібний скриншот: частину символів OCR прочитає невпевнено.
    small = phone_screenshot(receipt_image(r2, 0.62), "Чек")
    small = small.resize((int(small.width * 0.9), int(small.height * 0.9)), Image.BILINEAR)
    small.save(OUT / r2["file"], quality=38)


# ---------------------------------------------------------------- месенджер
CHATS = [
    {
        "file": "chat_zamovlennia_olena.png", "dark": False, "name": "Олена Шевчук",
        "msg": ["Добрий день! Хочу замовити:",
                "1. Павербанк 20000 mAh — 2 шт",
                "2. Кабель USB-C 1 м — 3 шт",
                "3. Чохол для навушників — 1 шт",
                "Ім'я: Олена Шевчук",
                "Телефон: 067 000 12 34",
                "Місто: Полтава",
                "Нова Пошта: відділення № 12",
                "Оплата: накладений платіж"],
        "time": "14:02", "reply": "Дякуємо! Замовлення прийнято.", "reply_time": "14:05",
    },
    {
        "file": "chat_zamovlennia_andrii.png", "dark": True, "name": "Андрій К.",
        "msg": ["Вітаю, хочу замовити",
                "1) Зарядка 65W GaN — 1 шт",
                "2) Кабель Lightning 2 м — 2 шт",
                "ПІБ: Коваль Андрій",
                "Тел. +380 93 000 45 67",
                "Місто: Львів",
                "НП 31",
                "Оплата: на карту"],
        "time": "21:47", "reply": "Прийняли, реквізити надішлемо зранку", "reply_time": "21:50",
    },
]


def chat_image(c) -> Image.Image:
    dark = c["dark"]
    bg = (24, 26, 32) if dark else (230, 235, 240)
    bar = (34, 37, 45) if dark else (255, 255, 255)
    in_bubble = (44, 48, 58) if dark else (255, 255, 255)
    out_bubble = (52, 84, 120) if dark else (214, 240, 207)
    fg = (232, 234, 238) if dark else (20, 22, 26)
    muted = (140, 146, 158) if dark else (120, 128, 138)
    W, H = 900, 1500
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    fb = ImageFont.truetype(str(SANS_B), 34)
    f = ImageFont.truetype(str(SANS), 31)
    fs = ImageFont.truetype(str(SANS), 22)
    d.rectangle([0, 0, W, 140], fill=bar)
    d.ellipse([110, 30, 190, 110], fill=(208, 120, 90))
    d.text((150, 70), c["name"][0], font=fb, fill="white", anchor="mm")
    d.text((215, 38), c["name"], font=fb, fill=fg)
    d.text((215, 84), "був(ла) нещодавно", font=fs, fill=muted)
    d.text((40, 70), "‹", font=fb, fill=muted, anchor="mm")

    lh = 46
    bw = max(d.textlength(t, font=f) for t in c["msg"]) + 70
    bh = lh * len(c["msg"]) + 70
    x, y = 30, 200
    d.rounded_rectangle([x, y, x + bw, y + bh], radius=26, fill=in_bubble)
    for i, t in enumerate(c["msg"]):
        d.text((x + 30, y + 28 + i * lh), t, font=f, fill=fg)
    d.text((x + bw - 80, y + bh - 36), c["time"], font=fs, fill=muted)

    y += bh + 40
    rw = d.textlength(c["reply"], font=f) + 150
    rx = W - 30 - rw
    d.rounded_rectangle([rx, y, W - 30, y + 100], radius=26, fill=out_bubble)
    d.text((rx + 28, y + 26), c["reply"], font=f, fill=fg)
    d.text((W - 110, y + 64), c["reply_time"], font=fs, fill=muted)

    d.rectangle([0, H - 110, W, H], fill=bar)
    d.rounded_rectangle([30, H - 88, W - 120, H - 22], radius=33,
                        fill=(44, 48, 58) if dark else (240, 242, 245))
    d.text((70, H - 72), "Повідомлення", font=f, fill=muted)
    return img


def make_chats():
    for c in CHATS:
        chat_image(c).save(OUT / c["file"])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    make_waybills()
    make_receipts()
    make_chats()
    for p in sorted(OUT.iterdir()):
        print(f"{p.name:34} {p.stat().st_size // 1024:>5} КБ")


if __name__ == "__main__":
    main()
