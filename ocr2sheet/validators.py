"""Перетворення рядків з OCR у значення та перевірки (сума, дата, ЄДРПОУ, телефон)."""

from __future__ import annotations

import re
from datetime import date, time
from decimal import Decimal, InvalidOperation

# Символи, які OCR часто плутає з цифрами. Застосовуємо тільки до числових полів.
_DIGIT_FIXES = str.maketrans({
    "O": "0", "О": "0", "o": "0", "о": "0", "D": "0",
    "l": "1", "I": "1", "|": "1", "і": "1", "І": "1",
    "З": "3", "з": "3",
    "S": "5", "s": "5",
    "B": "8", "В": "8",
})


class ParseError(ValueError):
    """Значення не вдалося перетворити у потрібний тип."""


def fix_digits(raw: str) -> str:
    return raw.translate(_DIGIT_FIXES)


def parse_money(raw: str) -> Decimal:
    """'2 250,00' / '2250.00' / '2,250.00' / '1 829.34 грн' -> Decimal."""
    s = fix_digits(raw)
    s = re.sub(r"(грн\.?|uah|₴)", "", s, flags=re.IGNORECASE)
    s = s.replace("\u00a0", " ").replace("'", "").strip()
    s = re.sub(r"([.,])\s+(\d)", r"\1\2", s)          # «1 204, 00»
    if not re.fullmatch(r"-?\d[\d ,.]*", s):
        raise ParseError(f"не схоже на суму: {raw!r}")
    m = re.fullmatch(r"(-?[\d ,.]*?)([.,])(\d{2})", s)
    if m:
        s = re.sub(r"[ .,]", "", m.group(1)) + "." + m.group(3)
    else:
        s = re.sub(r"[ ,.]", "", s)
    try:
        value = Decimal(s)
    except InvalidOperation as exc:
        raise ParseError(f"не схоже на суму: {raw!r}") from exc
    return value.quantize(Decimal("0.01"))


def parse_number(raw: str) -> Decimal:
    """Кількість: '50', '32.150', '1,5'."""
    s = fix_digits(raw).replace(" ", "").replace(",", ".")
    s = re.sub(r"[^\d.\-]", "", s)
    try:
        return Decimal(s).normalize() if s else Decimal("0")
    except InvalidOperation as exc:
        raise ParseError(f"не схоже на число: {raw!r}") from exc


def parse_int(raw: str) -> int:
    s = re.sub(r"\D", "", fix_digits(raw))
    if not s:
        raise ParseError(f"немає цифр: {raw!r}")
    return int(s)


_MONTHS = {
    "січ": 1, "лют": 2, "бер": 3, "кві": 4, "тра": 5, "чер": 6,
    "лип": 7, "сер": 8, "вер": 9, "жов": 10, "лис": 11, "гру": 12,
}


def parse_date(raw: str) -> date:
    """'02.12.2026', '2/12/26', '2 грудня 2026 р.'"""
    s = fix_digits(raw.strip())
    m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", s)
    if m:
        d, mo, y = (int(x) for x in m.groups())
    else:
        m = re.search(r"(\d{1,2})\s+([а-яіїєґ]{3})[а-яіїєґ]*\s+(\d{4})", raw.lower())
        if not m or m.group(2) not in _MONTHS:
            raise ParseError(f"не схоже на дату: {raw!r}")
        d, mo, y = int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return date(y, mo, d)
    except ValueError as exc:
        raise ParseError(f"неіснуюча дата: {raw!r}") from exc


def parse_time(raw: str) -> time:
    m = re.search(r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?", fix_digits(raw))
    if not m:
        raise ParseError(f"не схоже на час: {raw!r}")
    h, mi, sec = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    try:
        return time(h, mi, sec)
    except ValueError as exc:
        raise ParseError(f"неіснуючий час: {raw!r}") from exc


def edrpou_check_digit(first7: str) -> int:
    """Контрольна цифра коду ЄДРПОУ (8 цифр) за алгоритмом Мінфіну."""
    weights = [7, 1, 2, 3, 4, 5, 6] if first7[0] in "345" else [1, 2, 3, 4, 5, 6, 7]
    total = sum(w * int(n) for w, n in zip(weights, first7))
    if total % 11 < 10:
        return total % 11
    total = sum((w + 2) * int(n) for w, n in zip(weights, first7))
    return total % 11 % 10


def parse_edrpou(raw: str) -> str:
    code = re.sub(r"\D", "", fix_digits(raw))
    if len(code) != 8:
        raise ParseError(f"код ЄДРПОУ має 8 цифр, а тут {len(code)}: {raw!r}")
    if edrpou_check_digit(code[:7]) != int(code[7]):
        raise ParseError(f"контрольна цифра ЄДРПОУ не сходиться: {code}")
    return code


def parse_phone(raw: str) -> str:
    """Український мобільний -> +380XXXXXXXXX."""
    digits = re.sub(r"\D", "", fix_digits(raw))
    if digits.startswith("380") and len(digits) == 12:
        pass
    elif digits.startswith("80") and len(digits) == 11:
        digits = "3" + digits
    elif digits.startswith("0") and len(digits) == 10:
        digits = "38" + digits
    else:
        raise ParseError(f"не схоже на український номер: {raw!r}")
    return "+" + digits


def parse_text(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw).strip(" ,;:|")
    if not s:
        raise ParseError("порожнє значення")
    return s


PARSERS = {
    "text": parse_text,
    "money": parse_money,
    "number": parse_number,
    "int": parse_int,
    "date": parse_date,
    "time": parse_time,
    "edrpou": parse_edrpou,
    "phone": parse_phone,
}


def convert(value_type: str, raw: str):
    try:
        parser = PARSERS[value_type]
    except KeyError as exc:
        raise ValueError(f"невідомий тип поля: {value_type}") from exc
    return parser(raw)

