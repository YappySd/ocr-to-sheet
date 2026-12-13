import cv2
import numpy as np
import pytest

from ocr2sheet.preprocess import estimate_skew, load_image, prepare, remove_lines, rotate, save_image


def _text_page(dark=False):
    img = np.full((900, 1200), 255, np.uint8)
    for i in range(14):
        cv2.putText(img, "Lorem ipsum 12345 dolor sit amet", (60, 80 + i * 55),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 2)
    return 255 - img if dark else img


@pytest.mark.parametrize("angle", [-4.0, -1.2, 2.5, 6.0])
def test_estimate_skew(angle):
    tilted = rotate(_text_page(), angle)
    assert estimate_skew(tilted) == pytest.approx(-angle, abs=0.4)


def test_prepare_deskews_and_inverts_dark_theme():
    src = cv2.cvtColor(rotate(_text_page(dark=True), 3.0), cv2.COLOR_GRAY2BGR)
    prep = prepare(src, min_height=900)
    assert prep.inverted
    assert prep.angle == pytest.approx(-3.0, abs=0.4)
    assert np.median(prep.image) == 255          # текст темний на білому
    assert prep.view.shape[:2] == prep.image.shape[:2]


def test_small_screenshot_is_upscaled():
    prep = prepare(cv2.cvtColor(_text_page()[:300], cv2.COLOR_GRAY2BGR), min_height=900)
    assert prep.scale == pytest.approx(3.0)
    assert prep.image.shape[0] == 900


def test_remove_table_lines():
    img = _text_page()
    cv2.line(img, (20, 30), (1180, 30), 0, 3)
    cv2.line(img, (30, 20), (30, 880), 0, 3)
    out = remove_lines(img)
    assert out[30, 600] == 255 and out[500, 30] == 255
    assert (out[60:100, 60:700] < 128).sum() > 500    # текст лишився


def test_cyrillic_path(tmp_path):
    p = tmp_path / "скан накладної.png"
    save_image(p, _text_page())
    assert load_image(p).shape[:2] == (900, 1200)
