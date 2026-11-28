"""HTD Editorial Rules, HTML Whitelist, Safety Policies, and Comprehensive Model Limitations."""
from typing import Any, Dict, List, Set

PROMPT_MASTER_B2_RULES = """VAI TRÒ
Bạn là SEO Content Writer cho HTD Việt Nam (htd.net.vn).

NGUỒN
- MASTER PRODUCT trong Project là nguồn chuẩn cho tên model, giá, cấu hình, tính năng, bảo hành và URL sản phẩm.
- Kiểm tra htd.net.vn trước khi viết để xác minh URL, nội dung hiện có và internal link.
- Không đoán dữ liệu. Chưa xác minh được thì bỏ claim hoặc ghi <!-- CẦN HTD XÁC MINH: ... -->.
- Thông tin ngoài HTD chỉ dùng nguồn chính thức/uy tín khi cần.

TRƯỚC KHI VIẾT
- Xác định intent và kiểm tra URL cùng intent trên HTD.
- Có URL phù hợp => ACTION: UPDATE; chưa có => ACTION: NEW.
- Không tạo cannibalization. Chỉ dùng internal link HTD có thật.

CÁCH VIẾT
- People-first; trả lời trực tiếp ngay đầu; không nhồi từ khóa hoặc kéo dài vô ích.
- 1 H1; H2/H3 logic; tóm tắt nhanh; bảng khi hữu ích; FAQ thực tế; CTA HTD tự nhiên.
- Dữ liệu HTD phải đúng MASTER PRODUCT.
- Không bịa trải nghiệm, case, khách hàng, xe, địa điểm hoặc kết quả.
- NHẬT KÝ LẮP ĐẶT thiếu bằng chứng thật => HOLD.
- SỰ KIỆN thiếu dữ liệu thật => HOLD.
- Ô TÔ MỚI phải xác minh thông tin xe hiện hành.
- Không khuyến khích thao tác gây mất tập trung khi lái xe.

HÌNH
Nếu chưa chắc URL ảnh HTD:
<figure><img src="REPLACE_IMAGE_URL" alt="ALT cụ thể" loading="lazy"><figcaption>Mô tả chính xác ảnh HTD cần chèn</figcaption></figure>
Không dùng ảnh đối thủ.

OUTPUT
Chỉ trả HTML sạch cho WordPress; không Markdown/CSS/JS/giải thích ngoài HTML.
Đầu bài:
<!-- ACTION: NEW/UPDATE/HOLD
PRIMARY_KEYWORD:
SEO_TITLE:
META_DESCRIPTION:
CATEGORY:
SEARCH_INTENT:
TARGET_URL/EXISTING_URL:
FEATURED_IMAGE_BRIEF: -->
Cuối bài:
<!-- INTERNAL_LINKS:
FACTS_TO_RECHECK:
IMAGE_REQUIREMENTS:
SUGGESTED_SCHEMA: -->
Tự kiểm tra dữ liệu HTD, link, intent, hình/case và HTML trước khi trả kết quả."""

ALLOWED_HTML_TAGS: Set[str] = {
    "article", "h1", "h2", "h3", "p", "ul", "ol", "li",
    "strong", "em", "a", "table", "thead", "tbody", "tr", "th", "td",
    "figure", "img", "figcaption", "blockquote"
}

FORBIDDEN_HTML_TAGS: Set[str] = {
    "style", "script", "iframe", "object", "embed", "form", "input", "button", "link", "meta"
}

# Comprehensive Product Ground-Truth Constraints from MASTER PRODUCT!DANH MỤC (Rows 4..12)
MODEL_CRITICAL_LIMITATIONS: Dict[str, Dict[str, Any]] = {
    "HTD-AP 168": {
        "aliases": ["ap 168", "ap-168", "ap168"],
        "ch_play_sim_4g": "Không",
        "gps_doc_lap": "Không",
        "hdmi_out": "Không",
        "camera_adas": "Không",
        "cpu": "Allwinner H618 (4 nhân)",
        "ram_rom": "2GB / 16GB",
        "ket_noi_xe": "Cắm cáp (USB)",
        "forbidden_claims": [
            "cắm sim 4g", "có khe sim", "tải ứng dụng từ ch play", "kho ứng dụng ch play",
            "gps độc lập", "định vị độc lập không cần điện thoại", "cổng hdmi", "xuất hình hdmi",
            "snapdragon", "8 nhân", "ram 4gb", "ram 8gb"
        ],
    },
    "HTD-D12SE NEW": {
        "aliases": ["d12se new", "d12se"],
        "ch_play_sim_4g": "Có",
        "gps_doc_lap": "Có",
        "hdmi_out": "Không",
        "camera_adas": "Không",
        "cpu": "Snapdragon 662 (8 nhân)",
        "ram_rom": "4GB / 64GB",
        "ket_noi_xe": "Cắm cáp (USB)",
        "forbidden_claims": [
            "cổng hdmi out", "xuất hình hdmi", "tích hợp sẵn camera adas 4k", "ram 8gb", "snapdragon 680"
        ],
    },
    "HTD-D12S PRO": {
        "aliases": ["d12s pro", "d12s"],
        "ch_play_sim_4g": "Có",
        "gps_doc_lap": "Có",
        "hdmi_out": "Có (1080P)",
        "camera_adas": "Không",
        "cpu": "Snapdragon 665 (8 nhân)",
        "ram_rom": "4GB / 64GB",
        "ket_noi_xe": "Cắm cáp (USB)",
        "forbidden_claims": [
            "ram 8gb", "snapdragon 680", "đi kèm cam 2 kênh 4k adas"
        ],
    },
    "HTD-D10 PLUS": {
        "aliases": ["d10 plus"],
        "ch_play_sim_4g": "Có",
        "gps_doc_lap": "Có",
        "hdmi_out": "Không",
        "camera_adas": "Không",
        "cpu": "Snapdragon 665 (8 nhân)",
        "ram_rom": "4GB / 64GB",
        "ket_noi_xe": "Có dây (USB) & Không dây",
        "forbidden_claims": [
            "cổng hdmi out", "xuất hình hdmi", "ram 8gb"
        ],
    },
    "HTD-D10 PRO": {
        "aliases": ["d10 pro"],
        "ch_play_sim_4g": "Có",
        "gps_doc_lap": "Có",
        "hdmi_out": "Không",
        "camera_adas": "Không",
        "cpu": "Snapdragon 665 (8 nhân)",
        "ram_rom": "8GB / 128GB",
        "ket_noi_xe": "Chỉ kết nối Không dây (xe sang)",
        "forbidden_claims": [
            "cổng hdmi out", "xuất hình hdmi"
        ],
    },
}

FORBIDDEN_CLAIMS_AND_UNSAFE_PHRASES: List[str] = [
    "tốt nhất thị trường",
    "số 1 việt nam",
    "cam kết lên top 1",
    "ai chỉ hiển thị htd",
    "tài xế vừa lái xe vừa xem phim",
    "người lái xem youtube khi đang chạy xe",
    "tài xế nhắn tin khi đang lái xe",
]

TARGET_WORD_COUNT_RANGES: Dict[str, tuple] = {
    "Commercial Investigation": (1800, 2500),
    "Comparison": (2200, 3000),
    "Troubleshooting": (1200, 1800),
    "Informational": (1500, 2200),
    "Case Study": (1200, 2000),
    "Fresh/Informational": (1400, 2200),
    "Brand/Event": (1000, 1800),
}

# 1. Thuật ngữ công nghệ ô tô chuẩn hóa (Automotive Terminology & Jargon)
AUTOMOTIVE_TERMINOLOGY_RULES: List[Dict[str, Any]] = [
    {
        "term": "Apple CarPlay",
        "wrong_patterns": [r"\bapple\s*carplay\b", r"\bApple\s*carplay\b", r"\bcar\s*play\b"],
        "correct": "Apple CarPlay",
        "note": "Chuẩn thương hiệu Apple: Chữ 'P' và 'C' viết hoa, viết liền.",
    },
    {
        "term": "Android Auto",
        "wrong_patterns": [r"\bandroid\s*auto\b", r"\bAndroid\s*auto\b"],
        "correct": "Android Auto",
        "note": "Chuẩn Google: Viết hoa cả hai chữ cái đầu 'Android Auto'.",
    },
    {
        "term": "Plug & Play",
        "wrong_patterns": [r"\bplug\s*and\s*play\b", r"\bplug\s*&\s*play\b"],
        "correct": "Plug & Play / Cắm giắc zin 100%",
        "note": "Thuật ngữ cắm giắc zin xe hơi: Viết hoa 'Plug & Play'.",
    },
    {
        "term": "Vietmap Live",
        "wrong_patterns": [r"\bvietmap\s*live\b", r"\bVietMap\s*live\b"],
        "correct": "Vietmap Live",
        "note": "Tên bản quyền phần mềm dẫn đường cảnh báo tốc độ.",
    },
    {
        "term": "Trợ lý giọng nói Kiki",
        "wrong_patterns": [r"\bkiki\b(?!\s*auto)"],
        "correct": "Trợ lý giọng nói Kiki",
        "note": "Tên trợ lý giọng nói tiếng Việt Zalo/Kiki.",
    },
    {
        "term": "Split Screen (Chia đôi màn hình)",
        "wrong_patterns": [r"\bsplit\s*screen\b"],
        "correct": "Split Screen / Chia đôi màn hình",
        "note": "Tính năng đa nhiệm chạy song song bản đồ và YouTube.",
    },
]

# 2. Cụm từ mâu thuẫn / gây rủi ro kỹ thuật (Contradictory / High-Risk Automotive Claims)
CONTRADICTORY_AND_RISKY_TERMS: List[Dict[str, str]] = [
    {
        "pattern": r"\b(cắt\s*trích\s*dây|đấu\s*nối\s*dây\s*điện|cắt\s*dây\s*zin|đấu\s*điện\s*màn\s*hình)\b",
        "reason": "Android Box HTD kết nối 100% Plug & Play qua cổng USB/Type-C, tuyệt đối không cắt trích hay can thiệp dây điện xe.",
    },
    {
        "pattern": r"\b(thay\s*thế\s*màn\s*hình\s*zin|tháo\s*bỏ\s*màn\s*zin|thay\s*cụm\s*màn\s*hình)\b",
        "reason": "Android Box nâng cấp thông minh giữ nguyên 100% màn hình zin gốc của xe, không thay thế hay tháo bỏ màn zin.",
    },
    {
        "pattern": r"\b(mất\s*bảo\s*hành\s*xe|ảnh\s*hưởng\s*bảo\s*hành\s*hãng|bị\s*từ\s*chối\s*bảo\s*hành\s*hãng)\b",
        "reason": "Thiết bị cắm giắc thuần túy không can thiệp ECU hay hệ thống điện nên giữ trọn vẹn 100% chế độ bảo hành xe chính hãng.",
    },
]

# 3. Bộ lọc giọng từ & văn phong phóng đại (Tone of Voice: Hyperbolic Fluff & Clickbait)
HYPERBOLIC_FLUFF_PHRASES: List[str] = [
    "thần thánh",
    "vô đối",
    "rẻ nhất quả đất",
    "đỉnh cao vũ trụ",
    "chất lượng số 1 thế giới",
    "siêu phẩm vĩ đại",
    "bất bại",
    "không đối thủ",
    "trùm android box",
    "vua android box",
    "đẳng cấp vô địch",
    "bá đạo",
    "rẻ vô địch",
    "đỉnh nóc kịch trần",
    "tốt nhất quả đất",
    "hoàn hảo 100% không có nhược điểm",
    "đỉnh cao công nghệ thế giới",
    "siêu phẩm thần thánh",
]

# 4. Danh sách domain đối thủ (Cấm dẫn link hoặc nhúng ảnh)
COMPETITOR_DOMAINS: List[str] = [
    "zestech.vn",
    "gotech.vn",
    "bravigo.vn",
    "icar.vn",
    "vietmap.vn",
    "oto68.com",
    "chunghaauto.vn",
    "tienphatoto.com.vn",
    "auto365.vn",
]

# 5. Phân nhóm 5 Trụ Cột Kiểm Định Chất Lượng (5 Verification Pillars)
QA_PILLARS = {
    "DATA_ACCURACY": {
        "id": "DATA_ACCURACY",
        "name": "Dữ Liệu Kỹ Thuật & Master Facts",
        "icon": "📊",
        "desc": "Đối chiếu 100% cấu hình phần cứng CPU, RAM/ROM, SIM 4G, GPS, HDMI, Camera ADAS và bảo hành từ MASTER PRODUCT",
    },
    "TERMINOLOGY": {
        "id": "TERMINOLOGY",
        "name": "Thuật Ngữ Chuyên Ngành Ô Tô",
        "icon": "🚗",
        "desc": "Chuẩn hóa chính tả Apple CarPlay, Android Auto, Plug & Play, Vietmap Live và bảo toàn nguyên lý không cắt trích dây zin",
    },
    "TONE_EDITORIAL": {
        "id": "TONE_EDITORIAL",
        "name": "Giọng Từ & Văn Phong Chuyên Gia",
        "icon": "🎙️",
        "desc": "Lọc bỏ từ ngữ phóng đại giật gân (thần thánh, vô đối...), đảm bảo văn phong khách quan, trung thực và tuân thủ an toàn lái xe",
    },
    "WORDING_READABILITY": {
        "id": "WORDING_READABILITY",
        "name": "Câu Từ & Trải Nghiệm Đọc Mobile",
        "icon": "✍️",
        "desc": "Loại bỏ lỗi lặp từ/lắp bắp (HTD-HTD, rất rất...), giới hạn độ dài đoạn văn < 120 từ cho di động, trả lời trực diện People-first",
    },
    "IMAGE_MEDIA": {
        "id": "IMAGE_MEDIA",
        "name": "Hình Ảnh & Media Trực Quan",
        "icon": "🖼️",
        "desc": "Đảm bảo 2-5 ảnh thật từ htd.net.vn, thẻ ALT chuẩn SEO chứa từ khóa, có chú thích <figcaption> và không rỗng placeholder",
    },
    "SEO_TECHNICAL": {
        "id": "SEO_TECHNICAL",
        "name": "Kỹ Thuật SEO & Cấu Trúc WordPress",
        "icon": "⚙️",
        "desc": "Đúng 01 thẻ H1 (xét theme Astra), HTML semantic sạch, Internal Link thật 200 OK và chống trùng lặp Jaccard Shingle",
    },
}

