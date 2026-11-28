"""Seed real HTD data from the two Excel files and Sitemap Markdown snapshot,
plus run initial Keyword Matching, Opportunity Scoring, Internal Link suggestions,
60-Day SEO Plan, and sample SEO Brief + HTML Draft + QA check.
"""
import importlib.util
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

_sc_path = ROOT_DIR / "sitecustomize.py"
if _sc_path.exists():
    _spec = importlib.util.spec_from_file_location("sitecustomize", str(_sc_path))
    if _spec and _spec.loader:
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)

from connectors.ga4 import GA4Connector
from connectors.gsc import GSCConnector
from core.config import settings
from core.db import db_manager
from services.content_generator import ContentGeneratorService
from services.content_matcher import ContentMatcherService
from services.content_qa import ContentQAService
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter
from services.internal_links import InternalLinkService
from services.opportunity_scorer import OpportunityScorerService
from services.task_planner import TaskPlannerService


def seed_all(include_demo_gsc_ga4: bool = True) -> dict:
    # Seeding is for a fresh installation only; never erase existing work.
    with db_manager.connect(write=False) as conn:
        present = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ('content_master', 'products', 'article_drafts', 'article_versions', 'ai_briefs'):
            if table in present and conn.execute('SELECT 1 FROM ' + table + ' LIMIT 1').fetchone():
                raise RuntimeError('TỪ CHỐI RESEED: database đã có dữ liệu. Dùng luồng import/cập nhật, không nạp lại dữ liệu mẫu.')
    db_manager.init_db()
    excel_svc = ExcelImportService(db_manager)
    sitemap_svc = SitemapMarkdownImporter(db_manager)
    matcher_svc = ContentMatcherService(db_manager)
    scorer_svc = OpportunityScorerService(db_manager)
    links_svc = InternalLinkService(db_manager)
    planner_svc = TaskPlannerService(db_manager)
    writer_svc = ContentGeneratorService(db_manager)
    qa_svc = ContentQAService(db_manager)

    master_excel = settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
    product_excel = settings.sample_data_dir / "MASTER_PRODUCT.xlsx"
    sitemap_md = settings.sample_data_dir / "sitemap_snapshot.md"

    res_master = excel_svc.import_content_master_workbook(master_excel)
    res_product = excel_svc.import_product_master_workbook(product_excel)
    res_sitemap = sitemap_svc.import_markdown_snapshot(sitemap_md)

    if include_demo_gsc_ga4:
        gsc = GSCConnector(db_manager)
        ga4 = GA4Connector(db_manager)
        gsc.import_from_csv(settings.sample_data_dir / "demo_gsc_queries.csv", data_label="DEMO")
        ga4.import_from_csv(settings.sample_data_dir / "demo_ga4_landing.csv", data_label="DEMO")

    res_match = matcher_svc.match_all_master_keywords()
    res_opp = scorer_svc.build_all_opportunities()
    res_links = links_svc.generate_cluster_link_suggestions()
    res_plan = planner_svc.generate_60_day_plan()

    # Clear previous sample drafts before seeding fresh diverse samples

    # Generate sample SEO Brief & HTML Draft across distinct archetypes:
    # STT #1 (Commercial Guide), STT #9 (Technical Explainer), STT #16 (Troubleshooting), STT #43 (Comparison), STT #84 (HOLD Case Study)
    draft_1 = writer_svc.generate_html_draft(stt=1)
    qa_1 = qa_svc.evaluate_html_draft(draft_1["html_content"], wp_category="HƯỚNG DẪN", draft_id=draft_1["draft_id"], stt=1)

    draft_9 = writer_svc.generate_html_draft(stt=9)
    qa_9 = qa_svc.evaluate_html_draft(draft_9["html_content"], wp_category="HƯỚNG DẪN", draft_id=draft_9["draft_id"], stt=9)

    draft_43 = writer_svc.generate_html_draft(stt=43)
    qa_43 = qa_svc.evaluate_html_draft(draft_43["html_content"], wp_category="HƯỚNG DẪN", draft_id=draft_43["draft_id"], stt=43)

    draft_84 = writer_svc.generate_html_draft(stt=84)
    qa_84 = qa_svc.evaluate_html_draft(draft_84["html_content"], wp_category="NHẬT KÝ LẮP ĐẶT", draft_id=draft_84["draft_id"], stt=84)

    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    (settings.exports_dir / "stt_001_android_box_o_to_loai_nao_tot.html").write_text(
        draft_1["html_content"], encoding="utf-8"
    )
    (settings.exports_dir / "stt_009_android_box_co_xem_youtube_duoc_khong.html").write_text(
        draft_9["html_content"], encoding="utf-8"
    )
    (settings.exports_dir / "stt_043_so_sanh_d12se_new_va_d12s_pro.html").write_text(
        draft_43["html_content"], encoding="utf-8"
    )

    summary = {
        "master_import": res_master,
        "product_import": res_product,
        "sitemap_import": res_sitemap,
        "keyword_matching": res_match,
        "opportunity_scoring": res_opp,
        "internal_links": res_links,
        "plan_60_days": res_plan,
        "sample_draft_stt_1_qa": qa_1.overall_status,
        "sample_draft_stt_9_qa": qa_9.overall_status,
        "sample_draft_stt_43_qa": qa_43.overall_status,
        "sample_hold_stt_84_qa": qa_84.overall_status,
    }
    return summary


if __name__ == "__main__":
    out = seed_all(include_demo_gsc_ga4=True)
    print("=== KẾT QUẢ NẠP DỮ LIỆU THỰC TẾ HTD VIỆT NAM ===")
    print(f"- Content Master: {out['master_import']['total_master_rows']} đề tài | Phân bổ: {out['master_import']['category_breakdown']}")
    print(f"- Master Product: {out['product_import']['sheet_count']} sheets | {out['product_import']['products_imported']} mã SP | {out['product_import']['facts_extracted']} facts có nguồn ô Excel")
    print(f"- Sitemap Snapshot: {out['sitemap_import']['unique_urls_imported']} URL bài viết duy nhất")
    print(f"- Keyword Matching: {out['keyword_matching']['action_counts']}")
    print(f"- Cơ hội SEO đã chấm điểm: {out['opportunity_scoring']['opportunities_scored']}")
    print(f"- Gợi ý Internal Links: {out['internal_links']['suggestions_created']}")
    print(f"- Kế hoạch 60 ngày: {out['plan_60_days']['tasks_created']} tác vụ ({out['plan_60_days']['hold_topics_protected']} đề tài HOLD được bảo vệ)")
    print(
        f"- QA Bản thảo mẫu STT #1: {out['sample_draft_stt_1_qa']} | STT #9: {out['sample_draft_stt_9_qa']} | "
        f"STT #43: {out['sample_draft_stt_43_qa']} | STT #84 (HOLD): {out['sample_hold_stt_84_qa']}"
    )
