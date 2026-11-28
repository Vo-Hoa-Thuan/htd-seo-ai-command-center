"""Offline, opt-in image optimization. Never fetch external images or invent photos."""
from __future__ import annotations

from io import BytesIO
import re
from typing import Dict, Tuple
import unicodedata

MAX_IMAGE_INPUT_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 28_000_000


def safe_media_slug(name: str) -> str:
    name = unicodedata.normalize("NFKD", name or "hinh-anh")
    name = name.replace("đ", "d").replace("Đ", "D")
    name = "".join(c for c in name if not unicodedata.combining(c))
    name = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()[:64]
    return name or "hinh-anh"


def prepare_webp(image_bytes: bytes, *, name: str, alt: str, caption: str = "", max_width: int = 1600) -> Tuple[Dict[str, str], bytes]:
    """Reencode actual staff-provided image; preserve provenance in human note."""
    if not (image_bytes and len(image_bytes) <= MAX_IMAGE_INPUT_BYTES):
        raise ValueError("Ảnh trống hoặc lớn hơn giới hạn 15 MB")
    if not (alt and alt.strip()):
        raise ValueError("Cần ALT mô tả ảnh đúng sản phẩm/sự kiện")
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            if img.width * img.height > MAX_PIXELS:
                raise ValueError("Ảnh có quá nhiều pixel")
            if img.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Chỉ hỗ trợ JPEG, PNG, WebP")
            img = ImageOps.exif_transpose(img)
            if img.width > max_width:
                new_height = max(1, round(img.height * max_width / img.width))
                img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
            img = img.convert("RGB")
            output = BytesIO()
            img.save(output, format="WEBP", quality=82, method=5)
            final_bytes = output.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Không thể đọc/giải mã ảnh đầu vào") from exc
    item = {
        "path": f"media/{safe_media_slug(name)}.webp",
        "alt": alt.strip(), "caption": caption.strip(),
        "original_name": name,
        "bytes_before": str(len(image_bytes)), "bytes_after": str(len(final_bytes)),
    }
    return item, final_bytes
