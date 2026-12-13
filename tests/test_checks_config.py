from decimal import Decimal
from pathlib import Path

import pytest

from ocr2sheet.checks import evaluate, names_in
from ocr2sheet.config import ConfigError, load_config


def test_evaluate():
    assert evaluate("net * 0.2", {"net": Decimal("11957.00")}) == Decimal("2391.40")
    assert evaluate("total / 6", {"total": Decimal("209.00")}) == Decimal("34.83")
    assert names_in("net + vat") == {"net", "vat"}


@pytest.mark.parametrize("expr", ["__import__('os')", "net.real", "net ** 2", "'a'"])
def test_evaluate_rejects_code(expr):
    with pytest.raises(ValueError):
        evaluate(expr, {"net": Decimal(1)})


def _write(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "c.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def test_bad_regex(tmp_path):
    p = _write(tmp_path, "templates:\n  - id: x\n    match: ['(']\n    fields: []\n")
    with pytest.raises(ConfigError, match="регулярн"):
        load_config(p)


def test_unknown_type(tmp_path):
    p = _write(tmp_path, "templates:\n  - id: x\n    match: [a]\n    fields:\n"
                         "      - {name: a, pattern: '(a)', type: colour}\n")
    with pytest.raises(ConfigError, match="невідомий тип"):
        load_config(p)


def test_items_missing_group(tmp_path):
    p = _write(tmp_path, "templates:\n  - id: x\n    match: [a]\n    items:\n"
                         "      pattern: '(?P<name>\\w+)'\n"
                         "      columns: {name: {}, qty: {type: number}}\n")
    with pytest.raises(ConfigError, match="qty"):
        load_config(p)


def test_check_unknown_field(tmp_path):
    p = _write(tmp_path, "templates:\n  - id: x\n    match: [a]\n    fields:\n"
                         "      - {name: a, pattern: '(a)'}\n"
                         "    checks:\n      - {field: a, equals: 'b * 2'}\n")
    with pytest.raises(ConfigError, match="невідомі поля"):
        load_config(p)


def test_default_config_loads(config):
    assert [t.id for t in config.templates] == ["waybill", "receipt", "order"]
