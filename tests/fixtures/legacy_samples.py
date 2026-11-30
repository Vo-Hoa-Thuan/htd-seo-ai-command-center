"""Build synthetic inputs for legacy importer, matcher, writer and UI tests."""
from pathlib import Path
from shutil import copyfile

from openpyxl import Workbook

MASTER = "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
PRODUCTS = "MASTER_PRODUCT.xlsx"
SITEMAP = "sitemap_snapshot.md"

CATEGORIES = (
    (83, "HƯỚNG DẪN", "02 - HƯỚNG DẪN"),
    (101, "NHẬT KÝ LẮP ĐẶT", "03 - NHẬT KÝ LẮP ĐẶT"),
    (111, "Ô TÔ MỚI", "04 - Ô TÔ MỚI"),
    (117, "SỰ KIỆN", "05 - SỰ KIỆN"),
)

# Hand-authored examples exercise distinct intents, target collisions and missing case evidence.
TOPICS = {
    1: ("android box ô tô loại nào tốt", "Commercial Investigation", "So sánh theo nhu cầu"),
    9: ("android box có xem youtube được không", "Informational",
        "Các điều kiện để xem YouTube an toàn (khi xe đang đỗ)"),
    10: ("android box có xem netflix được không", "Informational", "Tìm hiểu điều kiện phát Netflix"),
    16: ("android box không kết nối CarPlay", "Troubleshooting", "Chẩn đoán kết nối"),
    23: ("cách vệ sinh android box ô tô", "Informational", "Vệ sinh phụ kiện"),
    25: ("android box cho VinFast VF3", "Compatibility", "Kiểm tra tương thích"),
    43: ("so sánh D12SE NEW và D12S PRO", "Comparison", "Đối chiếu thông số"),
    45: ("cách sắp xếp dây android box trên ô tô", "Informational", "Bảo quản dây"),
    49: ("so sánh AP 168 và D12SE NEW", "Comparison", "Đối chiếu thông số"),
    57: ("xem YouTube trên Android Auto", "Informational", "Giải thích điều kiện sử dụng"),
    84: ("lắp android box cho VinFast VF3", "Case Study", "Hồ sơ ca lắp"),
    86: ("lắp camera hành trình cho Toyota Veloz", "Case Study", "Hồ sơ ca lắp"),
    113: ("giới thiệu thiết bị ô tô tại triển lãm", "Event", "Cần tài liệu xác nhận"),
}


def _content(path):
    workbook = Workbook()
    master = workbook.active
    master.title = "01 - MASTER BÀI VIẾT"
    master.append(["STT", "Danh mục WP", "Cụm", "Từ khóa", "Intent", "Góc tiếp cận", "Ưu tiên",
                   "Lệnh ngắn", "Trạng thái", "URL", "Ghi chú"])
    category_sheets = {}
    for _, category, name in CATEGORIES:
        sheet = workbook.create_sheet(name)
        sheet.append(["STT", "Từ khóa", "Chủ đề", "Cụm", "Intent", "Prompt"])
        category_sheets[category] = sheet
    for stt in range(1, 118):
        category = next(name for last, name, _ in CATEGORIES if stt <= last)
        keyword, intent, angle = TOPICS.get(stt, (f"quy trình thiết bị mẫu {stt:03d}",
                                                "Informational", "Hướng dẫn thử nghiệm"))
        cluster = "Camera hành trình" if "camera" in keyword else "Android Box"
        master.append([stt, category, cluster, keyword, intent, angle, "P1", "",
                       "Chưa viết", "", "DỮ LIỆU KIỂM THỬ TỔNG HỢP"])
        category_sheets[category].append([stt, keyword, angle, cluster, intent, "Chỉ dùng facts có nguồn."])
    workbook.create_sheet("06 - PROMPT MASTER")["B2"] = "Tổng hợp thử nghiệm. Không dùng để xuất bản."
    workbook.create_sheet("07 - KIỂM THỬ")["A1"] = "DỮ LIỆU KIỂM THỬ TỔNG HỢP"
    workbook.save(path)
    workbook.close()


def _catalog(path):
    workbook = Workbook()
    matrix = workbook.active
    matrix.title = "DANH MỤC"
    workbook.create_sheet("NOTE R&D")["A1"] = "DỮ LIỆU KIỂM THỬ TỔNG HỢP"
    features = workbook.create_sheet("TÍNH NĂNG ĐẶC BIỆT HTD")
    features["C1"], features["C2"], features["D2"] = (
        "ANDROID BOX", "Kiểm tra tương thích", "Kiểm tra giắc cắm và phiên bản trước khi lắp."
    )
    known = [
        ("HTD-AP 168", "Allwinner H618", "Không", "Không", "Không"),
        ("HTD-D14 ULTRA NEW", "Bộ xử lý mẫu D14", "Có", "Có", "1080P"),
        ("HTD-D12SE NEW", "Bộ xử lý mẫu D12SE", "Có", "Có", "Không"),
        ("HTD-D12S PRO", "Bộ xử lý mẫu D12S", "Có", "Có", "1080P"),
    ]
    for row, (code, cpu, sim, gps, hdmi) in enumerate(known, 4):
        for col, val in enumerate((code, cpu, "4 GB / 64 GB (mẫu)", sim, gps, hdmi, "Không", "USB"), 4):
            matrix.cell(row, col, val)
    matrix["F4"] = "2 GB / 16 GB"
    codes = [row[0] for row in known] + [
        "HTD-C20 2K ADAS", "HTD-MHU MH-V2 PRO", "HTD-D10 PRO", "HTD-D10 PLUS",
        "HTD-D14 ULTRA ADAS", "HTD-D14ULTRA ADAS", "HTD-D15 ULTRA NEW", "HTD-D15 ULTRA ADAS",
    ] + [
        f"FIXTURE-{i:02d}" for i in range(1, 18)
    ]
    for index, code in enumerate(codes, 1):
        sheet = workbook.create_sheet(code)
        sheet["B1"] = "THÔNG TIN KỸ THUẬT"
        for row, field in enumerate((
            "Vật liệu", "Màu", "Cổng tín hiệu", "Dây tín hiệu", "Đầu nối", "Đèn báo",
            "Vị trí lắp", "Nhãn", "Mã lô", "Vỏ bọc", "Tản nhiệt", "Khung giữ", "Bề mặt",
            "Nguồn", "Lưu trữ", "Tài liệu", "Tiêu chuẩn", "Phương thức thử", "Màn hình",
            "Ngàm", "Điều kiện vận hành", "Lắp ráp", "Điều kiện bảo quản", "Bảng điều khiển",
            "Phụ kiện", "Gói đóng hộp",
        ), 2):
            sheet.cell(row, 2, field)
            sheet.cell(row, 3, f"Mẫu thử {index:02d}-{row:02d}")
        if code == "HTD-D12SE NEW":
            sheet["B28"], sheet["C28"] = "LINK SẢN PHẨM", "https://htd.net.vn/san-pham/htd-d12se-new/"
    workbook.save(path)
    workbook.close()


def _sitemap(path):
    from services.internal_links import PILLAR_URLS_BY_CLUSTER

    urls = [
        "https://htd.net.vn/android-box-o-to-loai-nao-tot/",
        "https://htd.net.vn/so-sanh-ap-168-va-d12se-new/",
        "https://htd.net.vn/xem-youtube-tren-android-auto-2024/",
        "https://htd.net.vn/xem-youtube-tren-android-auto-2026/",
        *(url for cluster in PILLAR_URLS_BY_CLUSTER.values() for url in cluster.values()),
    ]
    urls = list(dict.fromkeys(url for url in urls if url.startswith("https://htd.net.vn/")))
    for index in range(1, 183 - len(urls)):
        urls.append(f"https://htd.net.vn/fixture-kiem-tra-co-khi-{index:03d}/")
    lines = ["# Dữ liệu kiểm thử tổng hợp", "| URL | Ảnh | Ngày |", "| --- | --- | --- |"]
    lines.extend(f"| {url} | {i % 4} | 2026-10-01 |" for i, url in enumerate(urls))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_samples(path):
    _content(path / MASTER)
    _catalog(path / PRODUCTS)
    _sitemap(path / SITEMAP)
    for filename in ("demo_gsc_queries.csv", "demo_ga4_landing.csv"):
        copyfile(Path(__file__).with_name(filename), path / filename)
    return path
