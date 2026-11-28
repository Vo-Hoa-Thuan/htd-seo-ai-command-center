"""
HTD SEO AI Command Center — Batch Content Generator (V5 Production-Hardened).
Strictly complies with Security & Production Readiness:
- push_wp is strictly False by default.
- Never passes user_confirmed=True automatically.
- Submits passing drafts to approval_queue (status='PENDING') for human review.
- WordPress deployment is gated by explicit human approval.
"""
import sys
sys.path.insert(0, '.')
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

import argparse
import time
from core.db import db_manager, utc_now_iso
from services.content_generator import ContentGeneratorService
from services.qa_pipeline import qa_pipeline, QALayerStatus
from connectors.wordpress import WordPressConnector


def run_batch(
    count: int = 5,
    start_stt: int = 1,
    end_stt: int = 117,
    push_wp: bool = False,
    user_confirmed: bool = False,
):
    print("=" * 70)
    print("🚀 HTD COMMAND CENTER — CHƯƠNG TRÌNH TẠO NỘI DUNG HÀNG LOẠT (V5 GATED)")
    print(f"Cấu hình: Tối đa {count} bài | Dải STT: {start_stt} -> {end_stt} | Đẩy WP: {push_wp} | Xác nhận duyệt: {user_confirmed}")
    print("=" * 70)

    gen_svc = ContentGeneratorService(db_manager)
    wp_conn = WordPressConnector(db_manager)

    # Lấy danh sách từ khóa chưa có bản thảo
    query = """
        SELECT m.stt, m.primary_keyword, m.wp_category, m.search_intent, m.content_angle
        FROM content_master m
        LEFT JOIN article_drafts d ON m.stt = d.stt
        WHERE m.stt BETWEEN ? AND ?
          AND d.id IS NULL
        ORDER BY m.stt ASC
        LIMIT ?
    """
    pending = db_manager.fetch_all(query, (start_stt, end_stt, count))

    if not pending:
        print("ℹ️ Không có từ khóa nào cần xử lý trong dải STT này (tất cả đã có bản thảo).")
        return

    print(f"Tìm thấy {len(pending)} từ khóa đủ điều kiện để tạo tự động.\n")

    results = []
    for idx, item in enumerate(pending, start=1):
        stt = item["stt"]
        kw = item["primary_keyword"]
        cat = item["wp_category"] or "HƯỚNG DẪN"
        print(f"[{idx}/{len(pending)}] Đang xử lý STT #{stt:03d}: '{kw}'...")

        try:
            # 1. Sinh Brief & bài viết HTML chuẩn SEO
            draft = gen_svc.generate_html_draft(stt=stt, omit_h1_for_wp_theme=False)
            draft_id = draft["draft_id"]
            words = draft.get("word_count", 0)

            # 2. Thẩm định qua QA Pipeline 15 lớp (pre-deployment: QA 01-14)
            qa_res = qa_pipeline.evaluate_15_layers(
                html_content=draft["html_content"],
                primary_keyword=kw,
                target_url=draft.get("target_existing_url") or f"https://htd.net.vn/{draft.get('slug')}/",
                search_intent=item.get("search_intent") or "Commercial Investigation",
                stt=stt,
                draft_id=draft_id,
                wp_theme_renders_h1=False,
            )
            qa_status = qa_res.overall_status

            # 3. Quản lý cổng phê duyệt (Human Approval Gate)
            rec_action = str(draft.get("recommended_action") or "NEW").upper()
            wp_post_id = None
            edit_url = "N/A"

            # Check if approval exists in database
            approval_record = db_manager.fetch_one(
                "SELECT status FROM approval_queue WHERE draft_id = ? ORDER BY id DESC LIMIT 1",
                (draft_id,),
            )
            is_approved = (
                approval_record and approval_record.get("status") == "APPROVED"
                and user_confirmed
            )

            if push_wp and is_approved and qa_res.can_deploy_or_approve:
                if rec_action == "MERGE_REVIEW":
                    stage_res = wp_conn.stage_existing_post_update_review(
                        draft_id=draft_id,
                        actor="HTD_Auto_Batch",
                        user_confirmed=user_confirmed,
                    )
                    wp_label = f"Đã đóng gói Merge Review & Sao lưu Diff (URL: {stage_res.get('target_existing_url')})"
                else:
                    wp_res = wp_conn.push_or_update_draft(
                        draft_id=draft_id,
                        actor="HTD_Auto_Batch",
                        user_confirmed=user_confirmed,
                        mock_mode=False,
                    )
                    wp_post_id = wp_res.get("wp_post_id")
                    wp_label = f"WP Post ID #{wp_post_id} (status=draft)"
                    if wp_post_id:
                        edit_url = f"https://htd.net.vn/wp-admin/post.php?post={wp_post_id}&action=edit"
            else:
                # Gated: queue into approval queue if QA ready
                if qa_res.can_deploy_or_approve:
                    existing_q = db_manager.fetch_one(
                        "SELECT id FROM approval_queue WHERE draft_id = ? AND status = 'PENDING'",
                        (draft_id,),
                    )
                    if not existing_q:
                        db_manager.execute(
                            """
                            INSERT INTO approval_queue (draft_id, status, requested_by, notes)
                            VALUES (?, 'PENDING', 'batch_runner', ?)
                            """,
                            (draft_id, f"Batch Runner: QA Score {qa_res.composite_score}/100"),
                        )
                    wp_label = "Đã đưa vào Approval Queue chờ duyệt (Gated)"
                else:
                    wp_label = f"QA={qa_status} (Cần chỉnh sửa trước khi duyệt)"

            print(f"    ✅ Thành công: {words} từ | Điểm CQI: {qa_res.composite_score}/100 [{qa_status}] | {wp_label}")

            results.append({
                "stt": stt,
                "keyword": kw,
                "action": rec_action,
                "words": words,
                "qa": qa_status,
                "cqi": qa_res.composite_score,
                "wp_post_id": wp_post_id,
                "edit_url": edit_url,
            })

            time.sleep(0.5)  # Tránh nghẽn tài nguyên
        except Exception as exc:
            print(f"    ❌ Lỗi khi xử lý STT #{stt}: {exc}")

    print("\n" + "=" * 70)
    print("🎉 BÁO CÁO KẾT QUẢ XỬ LÝ HÀNG LOẠT (HUMAN-GATED):")
    print("=" * 70)
    for r in results:
        print(f"STT #{r['stt']:03d} | {r['keyword']} | {r['words']} từ | Điểm: {r.get('cqi', 100)}/100 [{r['qa']}]")
        if r['wp_post_id']:
            print(f"   👉 Link sửa trên WP: {r['edit_url']}")
    print("=" * 70)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy tự động hóa hàng loạt bài viết SEO HTD")
    parser.add_argument("--count", type=int, default=5, help="Số lượng bài viết cần tạo (mặc định 5)")
    parser.add_argument("--start", type=int, default=1, help="STT bắt đầu (mặc định 1)")
    parser.add_argument("--end", type=int, default=117, help="STT kết thúc (mặc định 117)")
    parser.add_argument(
        "--push-wp",
        action="store_true",
        default=False,
        help="Đẩy lên WordPress nếu đã có phê duyệt hợp lệ (mặc định TẮT)",
    )
    parser.add_argument(
        "--confirm-approval",
        action="store_true",
        default=False,
        help="Xác nhận tường minh đã kiểm duyệt để đẩy WordPress",
    )
    args = parser.parse_args()

    run_batch(
        count=args.count,
        start_stt=args.start,
        end_stt=args.end,
        push_wp=args.push_wp,
        user_confirmed=args.confirm_approval,
    )
