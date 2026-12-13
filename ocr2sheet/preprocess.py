"""Підготовка зображення до OCR: темна тема, тіні, нахил, шум, масштаб."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


def load_image(path: str | Path) -> np.ndarray:
    """cv2.imread не відкриває шляхи з кирилицею у Windows, тому читаємо байти."""
    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"не вдалося відкрити зображення: {path}")
    return img


def save_image(path: str | Path, img: np.ndarray) -> None:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError(f"не вдалося зберегти {path}")
    buf.tofile(str(path))


@dataclass
class Prepared:
    image: np.ndarray   # чорно-біле зображення, яке пішло в OCR
    view: np.ndarray    # те саме у кольорі (масштаб і поворот ті ж) — для фрагментів на перевірку
    angle: float        # на скільки градусів повернули
    inverted: bool      # була темна тема
    scale: float


def estimate_skew(gray: np.ndarray) -> float:
    """Кут нахилу тексту в градусах за рядками тексту (мінімальний прямокутник)."""
    inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    # Склеюємо літери в рядки, щоб кут рахувався по рядках, а не по окремих символах.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, gray.shape[1] // 40), 3))
    lines = cv2.dilate(inv, kernel, iterations=1)
    contours, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angles, weights = [], []
    for c in contours:
        (_, _), (w, h), a = cv2.minAreaRect(c)
        if w < h:
            w, h = h, w
            a += 90
        if w < gray.shape[1] * 0.15 or h < 5:
            continue
        if a < -45:
            a += 90
        elif a > 45:
            a -= 90
        angles.append(a)
        weights.append(w)
    if not angles:
        return 0.0
    order = np.argsort(angles)
    a = np.array(angles)[order]
    wt = np.array(weights)[order]
    median = a[np.searchsorted(np.cumsum(wt), wt.sum() / 2)]
    return float(median)


def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    border = 255 if img.ndim == 2 else (255, 255, 255)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=border)


def remove_lines(gray: np.ndarray) -> np.ndarray:
    """Прибирає лінії таблиць: інакше Tesseract читає рамки як «|» і «_»."""
    inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    h_len = max(40, gray.shape[1] // 25)
    v_len = max(40, gray.shape[0] // 40)
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1)))
    vert = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len)))
    mask = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))
    out = gray.copy()
    out[mask > 0] = 255
    return out


def prepare(img: np.ndarray, *, min_height: int = 1800, deskew: bool = True,
            max_skew: float = 10.0) -> Prepared:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img.copy()

    # Темна тема месенджера: світлий текст на темному фоні.
    inverted = float(np.median(gray)) < 110
    if inverted:
        gray = 255 - gray

    # Дрібні скриншоти збільшуємо: Tesseract краще читає літери висотою 25–35 px.
    view = img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    scale = 1.0
    if gray.shape[0] < min_height:
        scale = min(3.0, min_height / gray.shape[0])
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        view = cv2.resize(view, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    # Нерівне освітлення й тінь від телефона: ділимо на розмитий фон.
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE,
                          cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)))
    flat = cv2.divide(gray, bg, scale=255)

    # Шум сканера.
    flat = cv2.fastNlMeansDenoising(flat, None, h=12, templateWindowSize=7, searchWindowSize=21)

    angle = 0.0
    if deskew:
        a = estimate_skew(flat)
        if 0.2 <= abs(a) <= max_skew:
            angle = a
            flat = rotate(flat, angle)
            view = rotate(view, angle)

    flat = remove_lines(flat)
    bw = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    return Prepared(bw, view, angle, inverted, scale)
