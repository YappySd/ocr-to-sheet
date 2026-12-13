"""Прогін папки: читання файлів (паралельно, з кешем), шаблони, фрагменти на перевірку."""

from __future__ import annotations

import hashlib
import json
import logging
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .config import Config, OcrSettings
from .parse import Document, build_documents
from .preprocess import load_image, save_image
from .reader import collect_files, read_file
from .text import Page

log = logging.getLogger(__name__)


@dataclass
class FileResult:
    path: Path
    pages: list[Page]
    cached: bool
    error: str | None = None


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:20]


def _read_one(args: tuple[str, OcrSettings, str | None, str | None]) -> FileResult:
    path_s, settings, cache_s, images_s = args
    path = Path(path_s)
    cache = Path(cache_s) if cache_s else None
    key = f"{file_hash(path)}-{settings.fingerprint()}"
    if cache:
        cached = cache / f"{key}.json"
        if cached.exists():
            pages = [Page.from_dict(p) for p in json.loads(cached.read_text(encoding="utf-8"))]
            if all(p.image_path is None or Path(p.image_path).exists() for p in pages):
                for p in pages:
                    p.source = str(path)
                return FileResult(path, pages, cached=True)
    try:
        image_dir = Path(images_s) / key if images_s else None
        pages = read_file(path, settings, image_dir)
    except Exception as exc:  # один битий файл не зупиняє всю пачку
        log.warning("%s: %s", path.name, exc)
        return FileResult(path, [], cached=False, error=str(exc))
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / f"{key}.json").write_text(
            json.dumps([p.to_dict() for p in pages], ensure_ascii=False), encoding="utf-8")
    return FileResult(path, pages, cached=False)


def _worker_init() -> None:
    # Tesseract і OpenCV самі запускають потоки; кілька процесів × кілька потоків
    # на 4 ядрах уповільнювали пачку в десятки разів. Один процес — один потік.
    import os

    import cv2

    os.environ["OMP_THREAD_LIMIT"] = "1"
    cv2.setNumThreads(1)


def read_folder(folder: Path, settings: OcrSettings, cache: Path | None,
                workers: int = 1, images: Path | None = None) -> list[FileResult]:
    """images — куди класти оброблені сторінки (для фрагментів на перевірку)."""
    files = collect_files(folder)
    if images is None and cache is not None:
        images = cache / "pages"
    jobs = [(str(f), settings, str(cache) if cache else None, str(images) if images else None)
            for f in files]
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=workers, initializer=_worker_init) as pool:
            return list(pool.map(_read_one, jobs))
    return [_read_one(j) for j in jobs]


def save_crops(docs: list[Document], out_dir: Path) -> None:
    """Вирізає з зображення сторінки фрагмент кожного сумнівного поля."""
    out_dir.mkdir(parents=True, exist_ok=True)
    images: dict[str, object] = {}
    for doc in docs:
        for n, issue in enumerate(doc.issues, start=1):
            img_path = doc.page_image(issue.page)
            if not issue.box or not img_path or not Path(img_path).exists():
                continue
            if img_path not in images:
                images[img_path] = load_image(img_path)
            img = images[img_path]
            x, y, w, h = issue.box
            H, W = img.shape[:2]
            # Беремо ширше за саме значення: так видно мітку поруч і що заважало OCR.
            pad = max(12, h // 2)
            y0, y1 = max(0, y - pad), min(H, y + h + pad)
            x0 = max(0, x - W // 3)
            x1 = min(W, x + w + W // 12)
            crop = img[y0:y1, x0:x1]
            name = out_dir / f"{doc.doc_id}_{n:02d}.png"
            save_image(name, crop)
            issue.crop = str(name)


def run(folder: Path, config: Config, *, cache: Path | None, review_dir: Path | None,
        workers: int = 1) -> tuple[list[FileResult], list[Document]]:
    with tempfile.TemporaryDirectory() as tmp:
        # Без кешу сторінки для фрагментів живуть у тимчасовій папці до кінця прогону.
        images = None if cache else Path(tmp)
        results = read_folder(folder, config.ocr, cache, workers, images)
        pages_by_file = {str(r.path): r.pages for r in results if r.pages}
        docs = build_documents(pages_by_file, config)
        if review_dir and config.save_crops:
            save_crops(docs, review_dir)
    return results, docs
