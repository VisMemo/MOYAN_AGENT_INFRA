from __future__ import annotations

import base64
import io

from PIL import Image  # type: ignore

from modules.shared.lib.image_hash import average_hash, average_hash_b64, hamming_distance, is_similar


def _img_b64(
    color: tuple[int, int, int] = (255, 0, 0),
    size: tuple[int, int] = (16, 16),
    neutral_gray: int = 50,
) -> str:
    # 注意：aHash 对“纯色块”天然不可区分（所有像素都等于均值 → 全 1）。
    # 因此测试夹具不能用纯色图，否则 red vs blue 可能得到同一个 hash。
    w, h = size
    img = Image.new("RGB", size, (neutral_gray, neutral_gray, neutral_gray))
    # 左半边填充 color，右半边保持灰度；让红/蓝在灰度强度上产生稳定差异。
    for x in range(0, max(1, w // 2)):
        for y in range(0, h):
            img.putpixel((x, y), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def test_average_hash_and_distance():
    red = _img_b64((255, 0, 0))
    red2 = _img_b64((254, 0, 0))
    blue = _img_b64((0, 0, 255))
    h1 = average_hash_b64(red)
    h2 = average_hash_b64(red2)
    h3 = average_hash_b64(blue)
    assert isinstance(h1, str) and isinstance(h2, str) and isinstance(h3, str)
    # red and near-red should be similar, blue should be far
    assert is_similar(h1, h2, threshold=5)
    assert hamming_distance(h1, h3) > 5
