import pytest

from modules.memorization_agent.application.services.color_utils import infer_color_from_bbox


def test_infer_color_from_bbox_red():
    Image = pytest.importorskip("PIL.Image")
    img = Image.new("RGB", (10, 10), color=(255, 0, 0))
    color = infer_color_from_bbox(img, [0, 0, 9, 9])
    assert color == "red"


def test_infer_color_from_bbox_gray():
    Image = pytest.importorskip("PIL.Image")
    img = Image.new("RGB", (10, 10), color=(120, 120, 120))
    color = infer_color_from_bbox(img, [0, 0, 9, 9])
    assert color == "gray"
