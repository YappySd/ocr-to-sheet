import shutil
from pathlib import Path

import pytest

from ocr2sheet.config import load_config
from ocr2sheet.text import Page

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "input"
HAS_TESSERACT = shutil.which("tesseract") is not None
needs_tesseract = pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract не встановлено")


@pytest.fixture(scope="session")
def config():
    return load_config(ROOT / "config.yaml")


def make_page(text: str, low: dict[str, float] | None = None, page_no: int = 1,
              source: str = "doc.png", method: str = "ocr") -> Page:
    """Сторінка з тексту; слова з `low` отримують задану впевненість, решта 96%."""
    low = low or {}
    lines = []
    for line in text.strip("\n").splitlines():
        lines.append([(w, low.get(w, 96.0), (0, 0, 10, 10)) for w in line.split()])
    return Page.from_lines(source, page_no, method, lines)
