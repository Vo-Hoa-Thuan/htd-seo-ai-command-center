"""Vietnamese text, slug, URL, rolling date range, car model, and product entity normalization for HTD SEO."""
from datetime import date, datetime, timedelta, timezone
import re
from typing import Dict, List, Optional, Set, Tuple
import unicodedata
from urllib.parse import urlparse, urlunparse

SUPPORTED_DATE_WINDOWS = (7, 28, 90)

VIETNAMESE_STOPWORDS: Set[str] = {
    "la", "gi", "co", "khong", "nen", "cho", "tren", "cua", "va", "hay",
    "nhu", "the", "nao", "bao", "nhieu", "loai", "tot", "nhat", "cach",
    "huong", "dan", "khi", "bi", "tai", "nam", "moi", "hien", "nay", "o", "to", "xe"
}

CAR_MODEL_SYNONYMS: Dict[str, List[str]] = {
    "vinfast vf3": ["vf3", "vinfast vf 3", "vf 3"],
    "vinfast vf5": ["vf5", "vinfast vf 5", "vf 5"],
    "mazda cx5": ["mazda cx-5", "cx5", "cx-5"],
    "mazda 3": ["mazda3", "mazda-3"],
    "honda city": ["honda city rs", "city rs", "honda-city"],
    "honda cr-v": ["honda crv", "cr-v", "crv", "honda cr-v l"],
    "mitsubishi xforce": ["xforce", "mitsubishi xforce glx", "mitsubishi xforce ultimate", "xforce glx", "xforce ultimate"],
    "toyota corolla cross": ["corolla cross", "toyota cross"],
    "toyota veloz": ["veloz", "toyota veloz cross", "veloz cross", "veloz cross top", "veloz cross cvt"],
    "toyota innova cross": ["innova cross", "innova-cross"],
    "hyundai accent": ["accent", "hyundai-accent"],
    "hyundai tucson": ["tucson", "hyundai-tucson"],
    "hyundai santa fe": ["santafe", "santa fe", "santa-fe"],
    "kia seltos": ["seltos", "kia seltos 1 5 turbo luxury", "kia-seltos"],
    "kia carnival": ["carnival", "kia-carnival"],
    "ford territory": ["territory", "ford-territory"],
    "ford everest": ["everest", "ford-everest"],
    "ford ranger": ["ranger", "ford-ranger"],
}

PRODUCT_MODEL_TOKENS: List[str] = [
    "d15 ultra adas", "d15 ultra new", "d14 ultra adas", "d14 ultra new",
    "d12s pro", "d12se new", "d10 pro", "d10 plus", "ap 168", "ap-168", "ap168",
    "c20 2k adas", "c23 4k dual adas", "c23 4k adas", "c25 4g dual", "c25 4g",
    "c26 plus", "c26 3m", "mh-v5 pro", "mh-v2 pro", "mh-v2 plus", "mh-v2 base",
    "odo 01-vf3 plus", "odo 01-vf3 base", "g1-vf3", "tp d22", "tp d23", "tp d24", "tp d26g",
    "p25", "pk026"
]


def get_rolling_date_range(
    days: int = 28,
    end_lag_days: int = 2,
    reference_date: Optional[date] = None,
) -> Tuple[str, str]:
    """Compute a dynamic rolling date window (e.g., 7, 28, or 90 days) ending `end_lag_days` ago.
    Returns (start_date_iso, end_date_iso) formatted as 'YYYY-MM-DD'.
    """
    if days <= 0:
        raise ValueError("Số ngày (days) phải lớn hơn 0 (hỗ trợ chuẩn 7, 28, 90 ngày).")
    ref = reference_date or datetime.now(timezone.utc).date()
    end_dt = ref - timedelta(days=max(0, end_lag_days))
    start_dt = end_dt - timedelta(days=days - 1)
    return start_dt.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d")


def remove_vietnamese_accents(text: str) -> str:
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def slugify_vi(text: str) -> str:
    ascii_text = remove_vietnamese_accents(text).lower()
    ascii_text = re.sub(r"[^a-z0-9]+", "-", ascii_text)
    return ascii_text.strip("-")


def tokenize_vi(text: str, remove_stopwords: bool = False) -> List[str]:
    slug = slugify_vi(text)
    tokens = [t for t in slug.split("-") if t]
    if remove_stopwords:
        tokens = [t for t in tokens if t not in VIETNAMESE_STOPWORDS]
    return tokens


def normalize_url(url: str, base_domain: str = "https://htd.net.vn") -> str:
    """Normalize HTD URLs: force https, lowercase host, preserve canonical trailing slash for posts."""
    if not url:
        return ""
    url = url.strip()
    if url.startswith("/"):
        url = base_domain.rstrip("/") + url
    parsed = urlparse(url)
    scheme = "https"
    netloc = (parsed.netloc or "htd.net.vn").lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = re.sub(r"/+", "/", parsed.path or "/")
    if path != "/" and not path.endswith(".xml") and not path.endswith(".jpg") and not path.endswith(".png"):
        if not path.endswith("/"):
            path = path + "/"
    return urlunparse((scheme, netloc, path, "", "", ""))


def extract_canonical_path(url_or_path: str) -> str:
    """Extract normalized path (without query string) to join GSC full URLs with GA4 landing page paths."""
    if not url_or_path:
        return "/"
    parsed = urlparse(url_or_path.strip())
    path = parsed.path or "/"
    path = re.sub(r"/+", "/", path)
    if path != "/" and not path.endswith("/"):
        path += "/"
    return path.lower()


def extract_car_model(text: str) -> Optional[str]:
    norm = slugify_vi(text).replace("-", " ")
    for canonical_car, aliases in CAR_MODEL_SYNONYMS.items():
        if canonical_car in norm:
            return canonical_car
        for alias in aliases:
            alias_norm = slugify_vi(alias).replace("-", " ")
            if re.search(rf"\b{re.escape(alias_norm)}\b", norm):
                return canonical_car
    return None


def extract_product_models(text: str) -> List[str]:
    norm = slugify_vi(text).replace("-", " ")
    found = []
    for model in PRODUCT_MODEL_TOKENS:
        model_norm = slugify_vi(model).replace("-", " ")
        if model_norm in norm:
            canonical = model.upper().replace("AP 168", "HTD-AP 168").replace("AP-168", "HTD-AP 168").replace("AP168", "HTD-AP 168")
            if not canonical.startswith("HTD"):
                canonical = f"HTD-{canonical}"
            if canonical not in found:
                found.append(canonical)
    return found


def detect_primary_entity(text: str) -> str:
    """Distinguish strictly between Android Box, Android Auto, Apple CarPlay, Camera, TPMS, MHU/ODO VinFast."""
    norm = slugify_vi(text).replace("-", " ")
    has_box = "android box" in norm or "minibox" in norm or any(m in norm for m in ["d12", "d14", "d15", "d10", "ap 168", "ap168"])
    has_auto = "android auto" in norm
    has_carplay = "carplay" in norm
    if has_box and has_auto:
        return "android_box_vs_auto"
    if has_box and has_carplay and "khac nhau" in norm:
        return "android_box_vs_carplay"
    if has_box:
        return "android_box"
    if has_auto:
        return "android_auto"
    if has_carplay:
        return "carplay"
    if "tpms" in norm or "ap suat lop" in norm:
        return "tpms"
    if "camera 360" in norm:
        return "camera_360"
    if "camera hanh trinh" in norm or any(c in norm for c in ["c20", "c23", "c25", "c26"]):
        return "camera_hanh_trinh"
    if "odo" in norm:
        return "man_hinh_odo"
    if "mhu" in norm or "bo chuyen doi man hinh android vf" in norm:
        return "mhu_vinfast"
    if "guong dien" in norm or "g1 vf3" in norm:
        return "guong_dien"
    return "general"
