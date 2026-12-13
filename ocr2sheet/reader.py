"""Читання файлів: текст з PDF напряму, сканів і скриншотів — через Tesseract."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pdfplumber
import pypdfium2 as pdfium
import pytesseract

from .config import OcrSettings
from .preprocess import load_image, prepare, save_image
from .text import Page

log = logging.getLogger(__name__)

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
PDF_EXT = {".pdf"}


def collect_files(folder: Path) -> list[Path]:
    files = [
        p for p in sorted(folder.rglob("*"))
        if p.is_file() and p.suffix.lower() in IMAGE_EXT | PDF_EXT and not p.name.startswith(".")
    ]
    return files


def ocr_image(img: np.ndarray, settings: OcrSettings, source: str, page_no: int,
              image_dir: Path | None) -> Page:
    prep = prepare(img, min_height=settings.min_height, deskew=settings.deskew)
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
    data = pytesseract.image_to_data(
        prep.image,
        lang=settings.lang,
        config=f"--oem 1 --psm {settings.psm}",
        output_type=pytesseract.Output.DICT,
    )
    lines: dict[tuple[int, int, int], list] = {}
    for i, txt in enumerate(data["text"]):
        conf = float(data["conf"][i])
        if conf < 0 or not txt.strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        box = (data["left"][i], data["top"][i], data["width"][i], data["height"][i])
        lines.setdefault(key, []).append((txt, conf, box))

    image_path = None
    if image_dir is not None:
        image_dir.mkdir(parents=True, exist_ok=True)
        image_path = image_dir / f"{Path(source).stem}_p{page_no}.png"
        save_image(image_path, prep.view)
        image_path = str(image_path)
    return Page.from_lines(source, page_no, "ocr", lines.values(),
                           image_path=image_path, angle=round(prep.angle, 2))


def pdf_text_page(page, source: str, page_no: int) -> Page:
    rows = []
    for line in page.extract_text_lines(layout=False, strip=True):
        words = [(w, 100.0, None) for w in line["text"].split()]
        rows.append(words)
    return Page.from_lines(source, page_no, "pdf-text", rows)


def read_file(path: Path, settings: OcrSettings, image_dir: Path | None = None) -> list[Page]:
    source = str(path)
    if path.suffix.lower() in IMAGE_EXT:
        return [ocr_image(load_image(path), settings, source, 1, image_dir)]

    pages: list[Page] = []
    with pdfplumber.open(path) as pdf:
        texts = [(p.extract_text() or "").strip() for p in pdf.pages]
        needs_ocr = [len(t) < settings.min_pdf_chars for t in texts]
        for i, p in enumerate(pdf.pages):
            if not needs_ocr[i]:
                pages.append(pdf_text_page(p, source, i + 1))
    if any(needs_ocr):
        doc = pdfium.PdfDocument(str(path))
        try:
            for i, need in enumerate(needs_ocr):
                if not need:
                    continue
                bitmap = doc[i].render(scale=settings.pdf_dpi / 72)
                rgb = np.asarray(bitmap.to_pil().convert("RGB"))[:, :, ::-1].copy()
                pages.append(ocr_image(rgb, settings, source, i + 1, image_dir))
        finally:
            doc.close()
    pages.sort(key=lambda p: p.page_no)
    log.debug("%s: %d стор.", path.name, len(pages))
    return pages
