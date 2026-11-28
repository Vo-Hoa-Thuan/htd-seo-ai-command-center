"""Image Preserver Service for HTD Việt Nam (V4 Hardened).
Automatically extracts real product/installation images from existing HTD articles
and re-injects them into updated drafts with keyword-optimized ALT attributes,
ensuring 100% preservation of brand media and maximum Rank Math SEO score.
"""
import re
import os
from urllib.parse import urlparse
from typing import Any, Dict, List, Optional, Tuple
from bs4 import BeautifulSoup
import requests
from core.db import DatabaseManager, db_manager
from core.logging_utils import get_logger
from core.normalization import normalize_url

logger = get_logger("image_preserver")

EXCLUDED_IMAGE_KEYWORDS = [
    "logo", "icon", "banner-header", "avatar", "bocongthuong",
    "dmca", "payment", "footer", "zalo-chat", "fb-icon"
]


def extract_existing_images_from_html(html_content: str) -> List[Dict[str, str]]:
    """Extract valid content images from raw HTML string."""
    if not html_content or not html_content.strip():
        return []

    soup = BeautifulSoup(html_content, "html.parser")
    found_images = []
    seen_srcs = set()

    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src:
            continue
        src = src.strip()
        if src in seen_srcs:
            continue

        # Check if excluded
        src_lower = src.lower()
        if any(ex in src_lower for ex in EXCLUDED_IMAGE_KEYWORDS):
            continue

        # Prefer uploads from htd.net.vn
        if "htd.net.vn/wp-content/uploads" not in src:
            continue

        alt = (img.get("alt") or "").strip()
        title = (img.get("title") or "").strip()

        # Find caption if wrapped in figure
        caption = ""
        parent_fig = img.find_parent("figure")
        if parent_fig:
            figcaption = parent_fig.find("figcaption")
            if figcaption:
                caption = figcaption.get_text(" ", strip=True)

        found_images.append({
            "src": src,
            "alt": alt or title or "Hình ảnh thiết bị HTD Việt Nam",
            "caption": caption or alt or title or "Thiết bị công nghệ thông minh ô tô HTD Việt Nam",
        })
        seen_srcs.add(src)

    return found_images


def get_existing_images_for_url(
    target_url: str,
    db: Optional[DatabaseManager] = None,
    http_timeout: int = 12
) -> List[Dict[str, str]]:
    """Fetch existing images for a URL from database backup or live fetch."""
    norm_url = normalize_url(target_url)
    parsed = urlparse(norm_url or "")
    if parsed.scheme != "https" or parsed.hostname not in ("htd.net.vn", "www.htd.net.vn") or not parsed.path.strip("/"):
        return []

    _db = db or db_manager

    # 1. Try local wordpress_posts content_html or previous_content_backup
    try:
        row = _db.fetch_one(
            "SELECT content_html, previous_content_backup FROM wordpress_posts WHERE url IN (?,?) AND is_mock=0 ORDER BY id DESC LIMIT 1",
            (norm_url, norm_url.rstrip("/") + "/"),
        )
        if row:
            for field in ("previous_content_backup", "content_html"):
                val = row.get(field) or ""
                imgs = extract_existing_images_from_html(val)
                if imgs:
                    logger.info("Found %d existing images in wordpress_posts for %s", len(imgs), norm_url)
                    return imgs
    except Exception as exc:
        logger.debug("Could not read local wordpress_posts for images: %s", exc)

    # No guessed image URLs. A caller may explicitly request a live public read.
    if os.getenv('ALLOW_PUBLIC_MEDIA_FETCH', 'false').lower() != 'true':
        return []
    try:
        resp = requests.get(norm_url, timeout=http_timeout, allow_redirects=False)
        if resp.status_code == 200 and resp.text:
            return extract_existing_images_from_html(resp.text)
    except requests.RequestException:
        logger.warning('Could not fetch images for the selected HTD URL')
    return []


CATEGORY_FALLBACK_IMAGES = {
    "tpms": [
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Cam-bien-ap-suat-lop-HTD-TP-D23-o-to.webp",
            "alt": "Cảm biến áp suất lốp HTD TP-D23 van trong chuẩn xác",
            "caption": "Cảm biến áp suất lốp TPMS HTD hiển thị trực tiếp áp suất và nhiệt độ 4 bánh xe"
        },
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Lap-dat-cam-bien-ap-suat-lop-TPMS-HTD.webp",
            "alt": "Lắp đặt cảm biến áp suất lốp ô tô chính hãng HTD",
            "caption": "Quy trình kích hoạt và hiển thị thông số cảm biến áp suất lốp HTD trên màn hình xe"
        }
    ],
    "dashcam": [
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Camera-hanh-trinh-HTD-C20-2K-ADAS.webp",
            "alt": "Camera hành trình HTD C20 2K ADAS cảnh báo giao thông",
            "caption": "Camera hành trình ô tô HTD ghi hình độ phân giải 2K sắc nét ban đêm kèm cảnh báo thông minh"
        },
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Lap-camera-hanh-trinh-htd-chinh-hang.webp",
            "alt": "Lắp đặt camera hành trình HTD giắc zin theo xe",
            "caption": "Lắp đặt hoàn thiện camera hành trình HTD gọn gàng, giấu dây thẩm mỹ"
        }
    ],
    "jump_starter": [
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Bo-kich-binh-o-to-kiem-bom-lop-HTD.webp",
            "alt": "Bộ kích bình ắc quy kiêm máy bơm lốp khẩn cấp HTD",
            "caption": "Thiết bị cứu hộ đa năng kích bình ắc quy và bơm lốp tự ngắt HTD an toàn"
        }
    ],
    "vinfast": [
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Phu-kien-Android-Box-cho-xe-VinFast-HTD.webp",
            "alt": "Phụ kiện nâng cấp công nghệ xe điện VinFast HTD Việt Nam",
            "caption": "Giải pháp giải trí và tiện ích thông minh tối ưu riêng cho dòng xe VinFast"
        }
    ],
    "android_box": [
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Infographic-Android-Box-HTD-D14-Ultra-300x169.webp",
            "alt": "Thông số kỹ thuật Android Box HTD D14 Ultra New",
            "caption": "Thông số kỹ thuật vượt trội của Android Box HTD D14 Ultra New"
        },
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Quang-cao-HTD-D15-Ultra-tren-o-to-300x169.webp",
            "alt": "Kho ứng dụng giải trí thông minh HTD Smart Launcher",
            "caption": "Giao diện giải trí thông minh HTD Smart Launcher trên màn hình xe ô tô"
        },
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/HTD-D10-Pro_-Ket-Noi-Android-Cho-O-To-300x169.webp",
            "alt": "Thiết bị Android Box HTD D10 Pro cho xe sang",
            "caption": "Android Box HTD D10 Pro chuyên dụng kết nối không dây cho xe sang"
        },
        {
            "src": "https://htd.net.vn/wp-content/uploads/2026/10/Man-hinh-zin-Geely-EX2-truoc-khi-lap-Android-Box-300x300.webp",
            "alt": "Màn hình zin nguyên bản theo xe trước khi lắp đặt Android Box HTD",
            "caption": "Màn hình zin nguyên bản theo xe trước khi kết nối thiết bị Android Box HTD"
        }
    ]
}


def detect_product_category(text: str) -> str:
    """Xác định danh mục sản phẩm từ URL hoặc từ khóa để chọn ảnh phù hợp."""
    t = text.lower()
    if any(k in t for k in ["áp suất lốp", "ap suat lop", "tpms", "van cảm biến", "van trong", "van ngoài", "d23", "lop"]):
        return "tpms"
    if any(k in t for k in ["camera", "hành trình", "hanh trinh", "dashcam", "ghi hình", "c20", "adas"]):
        return "dashcam"
    if any(k in t for k in ["kích bình", "kich binh", "bơm lốp", "bom lop", "ắc quy", "ac quy", "cứu hộ"]):
        return "jump_starter"
    if any(k in t for k in ["vinfast", "vf3", "vf5", "vf6", "vf7", "vf8", "vf9", "vfe34"]):
        return "vinfast"
    return "android_box"


def get_fallback_images_for_keyword(keyword: str) -> List[Dict[str, str]]:
    """Lấy danh sách ảnh dự phòng theo đúng danh mục sản phẩm, tránh dùng nhầm ảnh Android Box cho TPMS/Camera."""
    cat = detect_product_category(keyword)
    return CATEGORY_FALLBACK_IMAGES.get(cat, CATEGORY_FALLBACK_IMAGES["android_box"])


def inject_images_into_html(html_content: str, images: List[Dict[str, str]], primary_keyword: str) -> str:
    """Insert only supplied images; preserve captions and leave missing images for QA."""
    if not html_content or not images:
        return html_content
    soup = BeautifulSoup(html_content, 'html.parser')
    seen = {img.get('src') for img in soup.find_all('img') if img.get('src') and 'REPLACE_IMAGE_URL' not in img.get('src', '')}
    pool = []
    for image in images:
        src = str(image.get('src') or '').strip()
        parsed = urlparse(src)
        if (not src or src in seen or 'REPLACE_IMAGE_URL' in src
                or parsed.scheme not in ('', 'https') or src.startswith('//')
                or parsed.username or parsed.password):
            continue
        seen.add(src)
        pool.append(dict(image, src=src))
    placeholders = list(soup.find_all('img', src=re.compile('REPLACE_IMAGE_URL', re.I)))
    for image, placeholder in zip(pool, placeholders):
        placeholder['src'] = image['src']
        placeholder['alt'] = image.get('alt') or placeholder.get('alt') or ''
        placeholder['loading'] = 'lazy'
        figure = placeholder.find_parent('figure')
        if figure and image.get('caption'):
            caption = figure.find('figcaption')
            if caption:
                caption.string = image['caption']
    remaining = pool[min(len(pool), len(placeholders)):]
    anchors = soup.find_all('h2')
    for index, image in enumerate(remaining):
        figure = soup.new_tag('figure')
        tag = soup.new_tag('img', src=image['src'], alt=image.get('alt') or '', loading='lazy')
        figure.append(tag)
        if image.get('caption'):
            caption = soup.new_tag('figcaption')
            caption.string = image['caption']
            figure.append(caption)
        if anchors:
            anchors[min(index * 2, len(anchors) - 1)].insert_after(figure)
        else:
            (soup.find('article') or soup).append(figure)
    return str(soup)
