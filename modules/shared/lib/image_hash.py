from __future__ import annotations

import base64
import io
from typing import Iterable

from PIL import Image


def average_hash(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a simple average hash for the given image."""

    img = image.convert("L").resize((hash_size, hash_size))
    pixels = list(img.getdata())
    if not pixels:
        return ""
    avg = sum(pixels) / len(pixels)
    bits = ["1" if p >= avg else "0" for p in pixels]
    return _bits_to_hex(bits)


def average_hash_b64(image_b64: str, hash_size: int = 8) -> str:
    """Decode a base64 image string and compute its average hash."""

    raw = image_b64.split(",", 1)[-1]
    data = base64.b64decode(raw)
    with Image.open(io.BytesIO(data)) as img:
        return average_hash(img, hash_size=hash_size)


def hamming_distance(hash1: str, hash2: str) -> int:
    """Compute the Hamming distance between two hex-based hashes."""

    b1 = _hex_to_bits(hash1)
    b2 = _hex_to_bits(hash2)
    if not b1 and not b2:
        return 0
    max_len = max(len(b1), len(b2))
    b1.extend(["0"] * (max_len - len(b1)))
    b2.extend(["0"] * (max_len - len(b2)))
    return sum(1 for x, y in zip(b1, b2) if x != y)


def is_similar(hash1: str, hash2: str, threshold: int = 5) -> bool:
    """Return True if the Hamming distance between two hashes is within threshold."""

    return hamming_distance(hash1, hash2) <= threshold


def _bits_to_hex(bits: Iterable[str]) -> str:
    bitstring = "".join(bits)
    if not bitstring:
        return ""
    return f"{int(bitstring, 2):0{len(bitstring) // 4}x}"


def _hex_to_bits(hex_str: str) -> list[str]:
    if not hex_str:
        return []
    try:
        num_bits = len(hex_str) * 4
        binary = bin(int(hex_str, 16))[2:].zfill(num_bits)
        return list(binary)
    except Exception:
        return []
