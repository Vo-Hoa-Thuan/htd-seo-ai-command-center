"""Read exports from Search Console offline; do not mix periods or invent metrics."""
from __future__ import annotations

import csv
import io
from typing import Dict, List, Any
from urllib.parse import urlparse


def _norm_page(page: str) -> str:
    p = urlparse((page or "").strip())
    if p.scheme not in {"https", "http"} or not p.hostname:
        return ""
    return f"{p.hostname.lower()}{p.path.rstrip('/') or '/'}"


def _num(v: str, *, percent: bool = False) -> float:
    s = str(v or "").strip().replace("\xa0", "").replace(" ", "").replace("%", "")
    if not s:
        return 0.0
    # Common GSC decimals: 12.3; 12,3; 1,234 or 1.234 (ambiguous).
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(",") == 1:
        s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    value = float(s)
    return value / 100 if percent else value


def read_gsc_pages_csv(contents: bytes) -> Dict[str, Dict[str, float]]:
    """Accept page-level GSC exports only. Query exports are rejected."""
    if len(contents) > 4_000_000:
        raise ValueError("CSV quá lớn (>4MB)")
    raw = contents.decode("utf-8-sig")
    if not raw.strip():
        raise ValueError("CSV trống")
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        raise ValueError("CSV không có header")
    normalized_headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    def col(names):
        for n in names:
            if n in normalized_headers:
                return normalized_headers[n]
        return None
    page_c = col(["top pages", "pages", "page", "trang", "url", "landing page"])
    click_c = col(["clicks", "lượt nhấp", "số lượt nhấp"])
    impr_c = col(["impressions", "lượt hiển thị", "số lượt hiển thị"])
    pos_c = col(["position", "vị trí", "average position"])
    if not (page_c and click_c and impr_c):
        raise ValueError("Cần file GSC dạng Pages có cột URL, Clicks và Impressions (không dùng Queries)")
    parsed: Dict[str, Dict[str, float]] = {}
    for row in reader:
        key = _norm_page(row.get(page_c, ""))
        if not key:
            continue
        try:
            clicks = _num(row.get(click_c, ""))
            impressions = _num(row.get(impr_c, ""))
            position = _num(row.get(pos_c, "")) if pos_c else 0.0
        except (TypeError, ValueError) as exc:
            raise ValueError(f"CSV chứa số liệu không hợp lệ tại URL {key}") from exc
        if clicks < 0 or impressions < 0 or position < 0:
            raise ValueError("Giá trị GSC không được âm")
        old = parsed.setdefault(key, {"clicks": 0.0, "impressions": 0.0, "position_weighted": 0.0, "has_position": 0.0})
        old["clicks"] += clicks
        old["impressions"] += impressions
        if pos_c and position:
            old["position_weighted"] += position * impressions
            old["has_position"] += impressions
    result = {}
    for key, values in parsed.items():
        imp = values["impressions"]
        result[key] = {
            "clicks": round(values["clicks"], 2), "impressions": round(imp, 2),
            "ctr": round(values["clicks"] / imp, 4) if imp else 0.0,
            "position": round(values["position_weighted"] / values["has_position"], 2) if values["has_position"] else 0.0,
        }
    return result


def compare_gsc_periods(previous: bytes, current: bytes, *, target_url: str) -> Dict[str, Any]:
    """Compare equal duration exports selected by the user, not inferred dates."""
    key = _norm_page(target_url)
    if not key:
        raise ValueError("URL cần so sánh không hợp lệ")
    before = read_gsc_pages_csv(previous).get(key)
    after = read_gsc_pages_csv(current).get(key)
    if before is None or after is None:
        return {"status": "NO_MATCH", "message": "Không tìm thấy đúng URL ở cả hai file; không suy luận trang có 0 traffic", "url": target_url}
    if before["impressions"] == 0 and after["impressions"] == 0:
        suggestion = "Không có impressions trong hai kỳ; kiểm tra nguồn CSV và trạng thái index."
    elif after["impressions"] > 100 and after["position"] > 0 and after["position"] <= 10 and after["ctr"] < before["ctr"]:
        suggestion = "CTR giảm: kiểm tra intent, title, đoạn mô tả và loại truy vấn; chưa kết luận nguyên nhân."
    elif before["clicks"] >= 10 and after["clicks"] / before["clicks"] < 0.75:
        suggestion = "Clicks giảm đáng kể: kiểm tra nhu cầu tìm kiếm, thứ hạng, thay đổi SERP, mùa vụ và chất lượng bài."
    elif after["impressions"] > before["impressions"] and after["clicks"] >= before["clicks"]:
        suggestion = "Tín hiệu tăng: ưu tiên giữ phần hiệu quả và chỉ sửa chỗ có bằng chứng cần cập nhật."
    else:
        suggestion = "Xem truy vấn, thiết bị, quốc gia và khoảng thời gian trước khi quyết định UPDATE."
    return {
        "status": "COMPARISON", "url": target_url,
        "previous": before, "current": after,
        "click_change": after["clicks"] - before["clicks"],
        "impression_change": after["impressions"] - before["impressions"],
        "ctr_change_pp": round((after["ctr"] - before["ctr"]) * 100, 2),
        "suggestion": suggestion,
        "scope": "Hai file Pages của GSC do người vận hành tự chọn; cần chọn hai khoảng thời gian bằng nhau, không chồng lấn và cùng bộ lọc",
    }
