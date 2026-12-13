from datetime import date
from decimal import Decimal

from ocr2sheet.parse import build_documents, group_pages
from ocr2sheet.text import DocText

from .conftest import make_page

WAYBILL = """
ВИДАТКОВА НАКЛАДНА № РН-0412 від 02.12.2026
Постачальник: ТОВ «Світлотех Опт», ЄДРПОУ 41703524
Покупець: ФОП Мельник Ірина Петрівна
№ Товар Од. К-сть Ціна без ПДВ Сума без ПДВ
1 Лампа LED E27 10W 4000K шт 50 38,50 1 925,00
2 Вимикач одноклавішний білий шт 30 56,40 1 692,00
Разом без ПДВ: 3 617,00
ПДВ 20%: 723,40
Всього з ПДВ: 4 340,40
"""


def _doc(config, text, **kw):
    page = make_page(text, **kw)
    return build_documents({page.source: [page]}, config)[0]


def test_waybill_fields_and_items(config):
    d = _doc(config, WAYBILL)
    assert d.template.id == "waybill"
    f = {k: c.value for k, c in d.fields.items()}
    assert f["number"] == "РН-0412"
    assert f["date"] == date(2026, 12, 2)
    assert f["supplier"] == "ТОВ «Світлотех Опт»"
    assert f["supplier_code"] == "41703524"
    assert f["total"] == Decimal("4340.40")
    assert len(d.items) == 2
    assert d.items[0]["name"].value == "Лампа LED E27 10W 4000K"   # латиниця збережена
    assert d.items[1]["sum"].value == Decimal("1692.00")
    assert not d.issues


def test_latin_lookalikes_in_labels(config):
    # OCR прочитав «ВИДАТКОВА» і «Всього» частково латиницею.
    text = WAYBILL.replace("ВИДАТКОВА", "BИДATKOBA").replace("Всього", "Bсьoгo")
    d = _doc(config, text)
    assert d.template.id == "waybill"
    assert d.fields["total"].value == Decimal("4340.40")


def test_line_math_and_total_mismatch(config):
    d = _doc(config, WAYBILL.replace("1 692,00", "1 629,00"))
    reasons = {i.where: i.reason for i in d.issues}
    assert "Позиція 2: Сума без ПДВ" in reasons
    assert "1692.00" in reasons["Позиція 2: Сума без ПДВ"]


def test_vat_check(config):
    d = _doc(config, WAYBILL.replace("723,40", "732,40").replace("4 340,40", "4 349,40"))
    reasons = {i.where: i.reason for i in d.issues}
    assert "ПДВ" in reasons and "723.40" in reasons["ПДВ"]


def test_low_confidence_is_flagged(config):
    d = _doc(config, WAYBILL, low={"4": 41.0})
    issue = next(i for i in d.issues if i.where == "Всього з ПДВ")
    assert issue.conf == 41.0 and "41%" in issue.reason


def test_bad_edrpou(config):
    d = _doc(config, WAYBILL.replace("41703524", "41703525"))
    assert any("контрольна" in i.reason for i in d.issues)


def test_required_field_missing(config):
    d = _doc(config, WAYBILL.replace("Всього з ПДВ: 4 340,40", ""))
    assert any(i.where == "Всього з ПДВ" and i.reason == "поле не знайдено" for i in d.issues)


def test_check_uses_low_confidence_values(config):
    # «Разом без ПДВ» прочитано з низькою впевненістю, але ПДВ від нього все одно перевіряється.
    d = _doc(config, WAYBILL.replace("723,40", "732,40"), low={"617,00": 50.0})
    assert any(i.where == "ПДВ" and "723.40" in i.reason for i in d.issues)


RECEIPT = """
« Електронний чек
ТОВ "КАВОВИЙ КВАРТАЛ"
ІД 42901170
2.000 x 58.00
Капучино 0,3 116.00 А
Круасан мигдальний 64.00 А
СУМА 180.00
ПДВ А 20% 30.00
БЕЗГОТІВКОВА 180.00
ФН ПРРО 4000198342
Чек № 0000418
13.12.2026 09:41:12
ФТСКАЛЬНИЙ ЧЕК
"""


def test_receipt(config):
    d = _doc(config, RECEIPT)
    assert d.template.id == "receipt"
    assert d.fields["seller"].value == 'ТОВ "КАВОВИЙ КВАРТАЛ"'
    assert d.fields["payment"].value == "БЕЗГОТІВКОВА"
    assert d.fields["check_no"].value == "0000418"
    first, second = d.items
    assert (first["qty"].value, first["price"].value) == (Decimal("2"), Decimal("58.00"))
    assert second["qty"].value == 1 and "price" not in second
    assert not d.issues


ORDER = """
Добрий день! Хочу замовити:
1. Павербанк 20000 mAh — 2 шт
2) Кабель USB-C 1 м - Зшт
Ім'я: Олена Шевчук
Телефон: 067 000 12 34
Місто: Полтава
Нова Пошта: відділення № 12
Оплата: накладений платіж 14:02
"""


def test_payment_choices_fix_ocr_letter(config):
    d = _doc(config, RECEIPT.replace("БЕЗГОТІВКОВА", "ГОТТВКА"))
    assert d.fields["payment"].value == "ГОТІВКА"


def test_seller_code_with_misread_letter(config):
    d = _doc(config, RECEIPT.replace("ІД 42901170", "ТД 42901170"))
    assert d.fields["seller_code"].value == "42901170"


def test_order(config):
    d = _doc(config, ORDER)
    assert d.template.id == "order"
    f = {k: c.value for k, c in d.fields.items()}
    assert f == {"customer": "Олена Шевчук", "phone": "+380670001234", "city": "Полтава",
                 "np": 12, "payment": "накладений платіж"}
    assert [(i["name"].value, i["qty"].value) for i in d.items] == [
        ("Павербанк 20000 mAh", 2), ("Кабель USB-C 1 м", 3)]


def test_unknown_document(config):
    d = _doc(config, "Просто якийсь текст\nбез міток")
    assert d.template is None and d.issues[0].reason == "тип документа не визначено"


def test_continuation_page_joins_previous(config):
    p1 = make_page(WAYBILL.split("Разом")[0], page_no=1)
    p2 = make_page("Разом без ПДВ: 3 617,00\nПДВ 20%: 723,40\nВсього з ПДВ: 4 340,40", page_no=2)
    p3 = make_page(WAYBILL.replace("РН-0412", "РН-0413"), page_no=3)
    groups = group_pages([p1, p2, p3], config.templates)
    assert [[p.page_no for p in g] for _, g in groups] == [[1, 2], [3]]
    docs = build_documents({"doc.png": [p1, p2, p3]}, config)
    assert docs[0].fields["total"].value == Decimal("4340.40")
    assert docs[0].page_label == "1–2"
    assert not docs[0].issues


def test_span_boxes_and_confidence():
    page = make_page("Сума 100,00", low={"100,00": 50.0})
    dt = DocText([page])
    sp = dt.span(5, 11)
    assert sp.raw == "100,00" and sp.conf == 50.0 and sp.box == (0, 0, 10, 10)
