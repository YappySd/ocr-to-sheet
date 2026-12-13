from datetime import date, time
from decimal import Decimal

import pytest

from ocr2sheet.validators import (
    ParseError,
    edrpou_check_digit,
    parse_date,
    parse_edrpou,
    parse_money,
    parse_number,
    parse_phone,
    parse_time,
)


@pytest.mark.parametrize("raw, expected", [
    ("2 250,00", "2250.00"), ("2250.00", "2250.00"), ("2,250.00", "2250.00"),
    ("1 829.34 грн", "1829.34"), ("1 204, 00", "1204.00"), ("12", "12.00"),
    ("-15,50", "-15.50"), ("1О5,00", "105.00"),  # кирилична «О» замість нуля
])
def test_money(raw, expected):
    assert parse_money(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["1 2 CE", "Зм,", "", "сума"])
def test_money_rejects_garbage(raw):
    with pytest.raises(ParseError):
        parse_money(raw)


def test_number():
    assert parse_number("32.150") == Decimal("32.15")
    assert parse_number("З") == 3


@pytest.mark.parametrize("raw, expected", [
    ("02.12.2026", date(2026, 12, 2)), ("2/12/26", date(2026, 12, 2)),
    ("9 грудня 2026 р.", date(2026, 12, 9)), ("1 березня 2025", date(2025, 3, 1)),
])
def test_date(raw, expected):
    assert parse_date(raw) == expected


def test_date_rejects_impossible():
    with pytest.raises(ParseError):
        parse_date("31.02.2026")


def test_time():
    assert parse_time("09:41:12") == time(9, 41, 12)
    assert parse_time("18.07") == time(18, 7)


def test_edrpou_known_example():
    # Приклад з документації python-stdnum.
    assert parse_edrpou("32855961") == "32855961"
    with pytest.raises(ParseError, match="контрольна"):
        parse_edrpou("32855968")
    with pytest.raises(ParseError, match="8 цифр"):
        parse_edrpou("12345")


def test_edrpou_second_weights():
    # Код, де перша сума дає залишок 10 і рахується з вагами +2.
    for n in range(1_000_000, 1_100_000):
        s = str(n)
        weights = [1, 2, 3, 4, 5, 6, 7]
        if sum(w * int(c) for w, c in zip(weights, s)) % 11 == 10:
            digit = edrpou_check_digit(s)
            assert digit == sum((w + 2) * int(c) for w, c in zip(weights, s)) % 11 % 10
            break
    else:
        pytest.fail("не знайшлося прикладу")


@pytest.mark.parametrize("raw", ["067 000 12 34", "+380 67 000 12 34", "80670001234",
                                 "(067) 000-12-34"])
def test_phone(raw):
    assert parse_phone(raw) == "+380670001234"


def test_phone_rejects_short():
    with pytest.raises(ParseError):
        parse_phone("12 34")
