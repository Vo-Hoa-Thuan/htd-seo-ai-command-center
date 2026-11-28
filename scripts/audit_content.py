"""Công cụ dòng lệnh kiểm định chất lượng nội dung 5 Trụ Cột HTD (5-Pillar Content Audit CLI).
Giúp biên tập viên và kỹ thuật viên kiểm tra dữ liệu, thuật ngữ, giọng từ, câu từ và hình ảnh trong 1 giây.
"""
import argparse
import os
import sys

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.db import db_manager
from services.content_qa import ContentQAService



def format_status(status: str) -> str:
    if status == "PASS":
        return "✅ ĐẠT (PASS)"
    elif status == "WARNING":
        return "⚠️ CẢNH BÁO (WARN)"
    elif status == "BLOCK":
        return "🛑 CHẶN (BLOCK)"
    return status


def audit_single_draft(qa_svc: ContentQAService, draft: dict) -> None:
    print("\n" + "=" * 80)
    print(f"📌 BÁO CÁO KIỂM ĐỊNH CHẤT LƯỢNG: Bản thảo #{draft['id']} (STT Master #{draft.get('stt')})")
    print(f"   • Tiêu đề SEO: {draft.get('seo_title')}")
    print(f"   • Từ khóa chính: {draft.get('primary_keyword')}")
    print(f"   • Hành động: {draft.get('recommended_action')} | Chuyên mục: {draft.get('wp_category')}")
    print("=" * 80)

    rep = qa_svc.evaluate_html_draft(
        html_content=draft["html_content"] or "",
        wp_category=draft.get("wp_category") or "HƯỚNG DẪN",
        draft_id=draft["id"],
        stt=draft.get("stt"),
        wp_theme_renders_h1=bool(draft.get("wp_theme_renders_h1")),
        seo_title=draft.get("seo_title"),
        search_intent=draft.get("search_intent"),
    )

    print(f"\n🏆 KẾT QUẢ TỔNG QUAN:")
    print(f"   • Điểm chỉ số chất lượng (CQI): {rep.quality_score} / 100 Điểm")
    print(f"   • Trạng thái xuất bản WordPress: {format_status(rep.overall_status)}")
    print(f"   • Điều kiện xuất bản WP Draft: {'CHO PHÉP' if rep.can_export_wp_draft else 'BỊ CHẶN'}")

    print("\n📊 ĐIỂM SỐ CHI TIẾT 5 TRỤ CỘT KIỂM ĐỊNH:")
    p_names = {
        "DATA_ACCURACY": ("1. Dữ Liệu Kỹ Thuật (Master Facts)", "📊"),
        "TERMINOLOGY": ("2. Thuật Ngữ Ô Tô & Giữ Zin", "🚗"),
        "TONE_EDITORIAL": ("3. Giọng Từ & Anti-Fluff", "🎙️"),
        "WORDING_READABILITY": ("4. Câu Từ & Đọc Mobile", "✍️"),
        "IMAGE_MEDIA": ("5. Hình Ảnh & Media Thật", "🖼️"),
        "SEO_TECHNICAL": ("6. Kỹ Thuật SEO & WordPress", "⚙️"),
    }
    for p_id, (p_label, p_icon) in p_names.items():
        sc = rep.pillar_scores.get(p_id, 100)
        st = rep.pillar_status.get(p_id, "PASS")
        print(f"   {p_icon} {p_label:<35}: {sc:>3}/100 [{format_status(st)}]")

    non_pass = [c for c in rep.checks if c.status != "PASS"]
    if non_pass:
        print(f"\n⚠️ DANH SÁCH CHI TIẾT CÁC ĐIỂM CẦN LƯU Ý ({len(non_pass)} tiêu chí):")
        for idx, c in enumerate(non_pass, start=1):
            print(f"   {idx}. [{c.status}] ({c.pillar}) {c.rule_name}")
            print(f"      👉 Thông báo: {c.message}")
            if c.evidence:
                print(f"      🔎 Bằng chứng: {c.evidence}")
    else:
        print("\n🎉 XUẤT SẮC: Toàn bộ tiêu chí đều đạt chuẩn 100% không có cảnh báo nào!")
    print("=" * 80)


def simulate_error_demo(qa_svc: ContentQAService) -> None:
    print("\n" + "=" * 80)
    print("🧪 CHẠY THỬ NGHIỆM PHÁT HIỆN LỖI GIẢ LẬP (Error Detection Simulation):")
    print("=" * 80)
    bad_html = """
    <!-- PRIMARY_KEYWORD: android box ô tô loại nào tốt -->
    <!-- SEO_TITLE: Test Sai Thông Số & Thuật Ngữ -->
    <!-- WP_THEME_RENDERS_H1: true -->
    <article>
        <p>Trong bối cảnh công nghệ thông tin ngày nay phát triển như vũ bão, chủ xe rất rất cần tìm hiểu.</p>
        <p>Thiết bị HTD-D12S PRO là một sản phẩm thần thánh, vô đối số 1 thế giới được trang bị chip Allwinner H618 4 nhân giá chỉ 12.500.000 vnđ.</p>
        <p>Khi lắp đặt bạn bắt buộc phải cắt trích dây điện màn hình zin để đấu nối. Máy hỗ trợ kết nối apple carplay không dây.</p>
        <figure><img src="https://zestech.vn/images/box.jpg" alt="ảnh"><figcaption></figcaption></figure>
    </article>
    """
    rep = qa_svc.evaluate_html_draft(bad_html, seo_title="Test Sai Thông Số")
    print(f"Kết quả kiểm định bài viết giả lập lỗi: CQI = {rep.quality_score}/100 [{rep.overall_status}]")
    print("\nHệ thống đã tóm gọn các lỗi sau:")
    for idx, c in enumerate([ck for ck in rep.checks if ck.status != "PASS"], start=1):
        print(f"   {idx}. {format_status(c.status)} [{c.pillar}] {c.rule_name}")
        print(f"      👉 {c.message}")
        print(f"      🔎 Bằng chứng: {c.evidence}")
    print("=" * 80)


def main():
    parser = argparse.ArgumentParser(description="Công cụ kiểm định chất lượng nội dung 5 Trụ Cột HTD")
    parser.add_argument("--stt", type=int, help="Kiểm định bản thảo theo STT Master (ví dụ: --stt 3 hoặc --stt 6)")
    parser.add_argument("--id", type=int, help="Kiểm định bản thảo theo Draft ID trong database")
    parser.add_argument("--all", action="store_true", help="Kiểm định và in bảng tổng kết toàn bộ bản thảo")
    parser.add_argument("--test-fail", action="store_true", help="Chạy thử nghiệm bắt lỗi giả lập (chip sai, từ phóng đại, cắt trích dây, ảnh đối thủ)")
    args = parser.parse_args()

    qa_svc = ContentQAService(db_manager)

    if args.test_fail:
        simulate_error_demo(qa_svc)
        return

    if args.stt:
        draft = db_manager.fetch_one("SELECT * FROM article_drafts WHERE stt = ? ORDER BY id DESC LIMIT 1", (args.stt,))
        if not draft:
            print(f"❌ Không tìm thấy bản thảo cho STT #{args.stt}")
            return
        audit_single_draft(qa_svc, draft)
        return

    if args.id:
        draft = db_manager.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (args.id,))
        if not draft:
            print(f"❌ Không tìm thấy bản thảo ID #{args.id}")
            return
        audit_single_draft(qa_svc, draft)
        return

    # Default to --all if no specific target
    drafts = db_manager.fetch_all("SELECT * FROM article_drafts WHERE html_content IS NOT NULL ORDER BY id ASC")
    print("\n" + "=" * 90)
    print("📋 BẢNG TỔNG KẾT ĐIỂM CHẤT LƯỢNG NỘI DUNG 5 TRỤ CỘT (CONTENT QUALITY INDEX - CQI)")
    print("=" * 90)
    print(f"{'Draft':<7} | {'STT':<4} | {'Hành động':<10} | {'Từ khóa':<32} | {'CQI':<7} | {'Trạng thái':<10} | {'WP ID':<8}")
    print("-" * 90)
    for d in drafts:
        rep = qa_svc.evaluate_html_draft(
            html_content=d["html_content"] or "",
            wp_category=d.get("wp_category") or "HƯỚNG DẪN",
            draft_id=d["id"],
            stt=d.get("stt"),
            wp_theme_renders_h1=bool(d.get("wp_theme_renders_h1")),
            seo_title=d.get("seo_title"),
            search_intent=d.get("search_intent"),
        )
        wp_str = f"#{d['wp_post_id']}" if d.get("wp_post_id") else "-"
        print(f"#{d['id']:<6} | {d.get('stt') or 0:<4} | {d.get('recommended_action', 'NEW'):<10} | {d['primary_keyword'][:30]:<32} | {rep.quality_score:>3}/100 | {rep.overall_status:<10} | {wp_str:<8}")
    print("=" * 90)
    print("💡 Mẹo kiểm tra chi tiết: Gõ 'python scripts/audit_content.py --stt 3' hoặc vào tab '08. WordPress Drafts' trên web.")


if __name__ == "__main__":
    main()
