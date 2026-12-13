"""Розпізнаний текст сторінки: слова з упевненістю й координатами."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Латинські літери, схожі на кириличні. OCR із ukr+rus+eng часто змішує їх у словах.
# Заміна символ-на-символ: довжина тексту не змінюється, тож позиції збігів
# у нормалізованому тексті відповідають позиціям в оригіналі.
_LOOKALIKES = str.maketrans({
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "I": "І", "K": "К", "M": "М",
    "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    "a": "а", "c": "с", "e": "е", "i": "і", "k": "к", "o": "о", "p": "р", "x": "х", "y": "у",
    "—": "-", "–": "-", "’": "'", "ʼ": "'", "`": "'",
    "|": " ",  # рамки таблиць, які OCR прочитав як риску
})


def normalize(text: str) -> str:
    """Текст для пошуку міток шаблону. Значення завжди беруться з оригіналу."""
    return text.translate(_LOOKALIKES)


@dataclass
class Word:
    text: str
    conf: float                      # 0..100
    start: int                       # позиція в Page.text
    end: int
    box: tuple[int, int, int, int] | None = None  # x, y, w, h на зображенні сторінки
    page: int = 1


@dataclass
class Page:
    source: str                      # шлях до файлу
    page_no: int                     # з 1
    method: str                      # "pdf-text" або "ocr"
    text: str = ""
    words: list[Word] = field(default_factory=list)
    image_path: str | None = None    # оброблене зображення (для фрагментів на перевірку)
    angle: float = 0.0               # на скільки градусів вирівняли скан

    @classmethod
    def from_lines(cls, source: str, page_no: int, method: str, lines, **kw) -> Page:
        """lines: список рядків, кожен рядок — список (текст, впевненість, box)."""
        parts: list[str] = []
        words: list[Word] = []
        pos = 0
        for line in lines:
            line_words = [w for w in line if w[0].strip()]
            if not line_words:
                continue
            if parts:
                parts.append("\n")
                pos += 1
            for i, (txt, conf, box) in enumerate(line_words):
                if i:
                    parts.append(" ")
                    pos += 1
                txt = txt.strip()
                words.append(Word(txt, float(conf), pos, pos + len(txt), box, page_no))
                parts.append(txt)
                pos += len(txt)
        return cls(source, page_no, method, "".join(parts), words, **kw)

    @property
    def mean_conf(self) -> float:
        if not self.words:
            return 0.0
        total = sum(len(w.text) for w in self.words)
        return sum(w.conf * len(w.text) for w in self.words) / max(total, 1)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Page:
        data = dict(data)
        data["words"] = [
            Word(**{**w, "box": tuple(w["box"]) if w.get("box") else None}) for w in data["words"]
        ]
        return cls(**data)


@dataclass
class Span:
    """Ділянка тексту документа з упевненістю та місцем на сторінці."""
    raw: str
    conf: float
    page: int | None
    box: tuple[int, int, int, int] | None


class DocText:
    """Текст кількох сторінок одного документа як один рядок."""

    def __init__(self, pages: list[Page]):
        self.pages = pages
        parts, self.words = [], []
        offset = 0
        for i, p in enumerate(pages):
            if i:
                parts.append("\n\n")
                offset += 2
            parts.append(p.text)
            for w in p.words:
                self.words.append(Word(w.text, w.conf, w.start + offset, w.end + offset, w.box, w.page))
            offset += len(p.text)
        self.text = "".join(parts)
        self.norm = normalize(self.text)

    def span(self, start: int, end: int) -> Span:
        raw = self.text[start:end]
        hit = [w for w in self.words if w.start < end and w.end > start]
        if not hit:
            return Span(raw, 100.0, None, None)
        conf = min(w.conf for w in hit)
        page = hit[0].page
        boxes = [w.box for w in hit if w.box and w.page == page]
        box = None
        if boxes:
            x0 = min(b[0] for b in boxes)
            y0 = min(b[1] for b in boxes)
            x1 = max(b[0] + b[2] for b in boxes)
            y1 = max(b[1] + b[3] for b in boxes)
            box = (x0, y0, x1 - x0, y1 - y0)
        return Span(raw, conf, page, box)
