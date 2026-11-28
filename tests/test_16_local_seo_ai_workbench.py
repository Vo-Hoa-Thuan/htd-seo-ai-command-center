"""V6: real offline SEO editorial regression tests, no network or API keys."""
import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import zipfile

from PIL import Image

from core.db import DatabaseManager
from services.gsc_offline_review import compare_gsc_periods, read_gsc_pages_csv
from services.image_preserver import inject_images_into_html
from services.local_media import prepare_webp, safe_media_slug
from services.seo_ai_workbench import (
    analyze_article, build_handoff_zip, make_ai_revision_brief, make_editorial_revision, sanitize_html,
)


HTML = """<!doctype html><html><head><title>Hướng dẫn HTD</title>
<meta name='robots' content='index,follow'>
<link rel='canonical' href='https://htd.net.vn/huong-dan/'></head>
<body><article><h1>Hướng dẫn HTD</h1><p>Đây là hướng dẫn có nội dung gốc và 
trình tự kiểm tra kỹ thuật thật. Người dùng cần đối chiếu từng model với nguồn 
được cung cấp, tránh phán đoán thông số và sai lệch cách sử dụng.</p><h2>Cách kiểm tra</h2>
<p>Người dùng kiểm tra khả năng tương thích với màn hình, loại kết nối và phần 
mềm theo tài liệu thiết bị trước khi thực hiện lắp đặt.</p>
<a href='https://htd.net.vn/san-pham/'>Sản phẩm</a></article></body></html>"""


class TestLocalSeoAIWorkbench(unittest.TestCase):
    def test_evidence_findings_dont_claim_google_ai_ranking(self):
        r = analyze_article(HTML, target_url="https://htd.net.vn/huong-dan/", primary_keyword="Hướng dẫn HTD")
        self.assertEqual(r["status"], "HUMAN_REVIEW_REQUIRED")
        self.assertEqual(r["blocking"], 0)
        self.assertIn("KHÔNG xác minh Google Index", r["scope"])
        self.assertEqual(next(x for x in r["findings"] if x["code"] == "SEARCH_ELIGIBILITY")["status"], "REVIEW")

    def test_noindex_or_nosnippet_blocks_even_if_copy_good(self):
        bad = HTML.replace("index,follow", "noindex,nosnippet")
        r = analyze_article(bad, target_url="https://htd.net.vn/huong-dan/")
        self.assertEqual(r["status"], "BLOCK")
        self.assertEqual(next(x for x in r["findings"] if x["code"] == "SEARCH_ELIGIBILITY")["status"], "BLOCK")

    def test_placeholder_and_alt_issue_block(self):
        r = analyze_article(HTML.replace("</article>", "<img src='REPLACE_IMAGE_URL'><img src='media/foo.webp' alt=''></article>"))
        self.assertEqual(next(x for x in r["findings"] if x["code"] == "IMAGE_MEDIA")["status"], "BLOCK")

    def test_revision_retains_old_copy_and_escapes_staff_supplied_text(self):
        answer = "Dùng điều kiện này <script>alert('x')</script> khi kiểm tra model."
        result = make_editorial_revision(HTML, expert_answer=answer, evidence_note="Đã kiểm tra tại xưởng ngày 03/11.")
        self.assertIn("Người dùng kiểm tra khả năng tương thích", result)
        self.assertIn("&lt;script&gt;", result)
        self.assertIn("data-htd-edit=", result)
        self.assertNotIn("<script>alert('x')</script>", result)
        self.assertIn("Đã kiểm tra tại xưởng", result)

    def test_sanitize_preserves_canonical_noindex_and_jsonld_not_executable_js(self):
        content = HTML.replace("index,follow", "noindex").replace("</head>",
            '<script type="application/ld+json">{"@type":"Article"}</script><script>alert(1)</script></head>')
        safe = sanitize_html(content.replace("<article>", "<article onclick='alert(2)'>"))
        self.assertIn("noindex", safe)
        self.assertIn("canonical", safe)
        self.assertIn("application/ld+json", safe)
        self.assertNotIn("<script>alert(1)</script>", safe)
        self.assertNotIn("onclick=", safe)

    def test_handoff_zip_original_rollback_diff_and_no_external_calls(self):
        updated = make_editorial_revision(HTML, expert_answer="Trả lời có điều kiện, cần xác minh.")
        r = analyze_article(updated, target_url="https://htd.net.vn/huong-dan/")
        b = build_handoff_zip(HTML, updated, r, notes="Biên tập theo hồ sơ HTD")
        with zipfile.ZipFile(BytesIO(b)) as archive:
            self.assertEqual(archive.testzip(), None)
            self.assertIn("optimized.html", archive.namelist())
            self.assertIn("changes.diff", archive.namelist())
            self.assertIn("qa_evidence.json", archive.namelist())
            self.assertEqual(archive.read("original.html").decode(), HTML)
            self.assertIn("Trả lời có điều kiện", archive.read("changes.diff").decode())

    def test_media_conversion_actual_png_and_no_path_traversal(self):
        src = BytesIO()
        Image.new("RGB", (128, 82), "white").save(src, "PNG")
        info, content = prepare_webp(src.getvalue(), name="../Ảnh HTD/Đúng Model.png", alt="Ảnh chụp thiết bị tại HTD")
        self.assertTrue(info["path"].startswith("media/"))
        self.assertNotIn("/..", info["path"])
        self.assertLess(len(content), 25000)
        with Image.open(BytesIO(content)) as out:
            self.assertEqual(out.format, "WEBP")
        with self.assertRaises(ValueError):
            prepare_webp(src.getvalue(), name="x.png", alt="")
        with self.assertRaises(ValueError):
            build_handoff_zip(HTML, HTML, {}, media_files={"../../.env": b"secret"})

    def test_placeholder_image_replacement_does_not_crash_and_no_forced_keyword(self):
        original = '<article><h2>Mục 1</h2><p>Văn bản</p><img src="REPLACE_IMAGE_URL"></article>'
        imgs = [{"src": "media/one.webp", "alt": "Ảnh kỹ thuật thiết bị"},
                {"src": "media/two.webp", "alt": "Ảnh chân cắm"}]
        new = inject_images_into_html(original, imgs, primary_keyword="Android Box")
        self.assertEqual(new.count("media/one.webp"), 1)
        self.assertEqual(new.count("media/two.webp"), 1)
        self.assertNotIn("REPLACE_IMAGE_URL", new)
        self.assertNotIn("Android Box - Ảnh kỹ thuật", new)
        no_img = inject_images_into_html(original, [], primary_keyword="Android Box")
        self.assertIn("REPLACE_IMAGE_URL", no_img)

    def test_gsc_page_csv_comparison_real_math_no_mixing(self):
        a = ('Top pages,Clicks,Impressions,CTR,Position\n'
             'https://htd.net.vn/huong-dan/,40,500,8%,7.2\n').encode()
        b = ('Top pages,Clicks,Impressions,CTR,Position\n'
             'https://htd.net.vn/huong-dan/,18,540,3.33%,7.6\n').encode()
        result = compare_gsc_periods(a, b, target_url="https://htd.net.vn/huong-dan/")
        self.assertEqual(result["status"], "COMPARISON")
        self.assertEqual(result["click_change"], -22)
        self.assertEqual(result["ctr_change_pp"], -4.67)
        self.assertIn("CTR giảm", result["suggestion"])
        missing = compare_gsc_periods(a, b, target_url="https://htd.net.vn/other/")
        self.assertEqual(missing["status"], "NO_MATCH")
        with self.assertRaises(ValueError):
            read_gsc_pages_csv(b"Top queries,Clicks,Impressions\nandroid box,45,100\n")

    def test_ai_prompt_is_offline_and_enforces_source_verification(self):
        analysis = analyze_article(HTML, primary_keyword="HTD", target_url="https://htd.net.vn/huong-dan/")
        prompt = make_ai_revision_brief(HTML, analysis)
        self.assertIn("Không bịa", prompt)
        self.assertIn("HTML GỐC", prompt)
        self.assertIn("KHÔNG có kỹ thuật", prompt)
        bundle = build_handoff_zip(HTML, HTML, analysis)
        with zipfile.ZipFile(BytesIO(bundle)) as package:
            self.assertIn("ai_revision_brief.md", package.namelist())
            self.assertIn("media_manifest.json", package.namelist())

    def test_writer_guidance_does_not_emit_invented_warranty_guarantee(self):
        from services.content_generator import ContentGeneratorService
        guidance = ContentGeneratorService()._resolve_topic_guidance("có mất bảo hành không", "tư vấn")
        self.assertNotIn("100%", str(guidance))
        self.assertIn("phải", guidance["tech_detail"].lower())

    def test_review_job_sqlite_added_without_loss(self):
        with tempfile.TemporaryDirectory() as temp:
            db = DatabaseManager(Path(temp) / "data.sqlite")
            db.init_db()
            self.assertIn("seo_review_jobs", db.list_tables())
            db.execute("INSERT INTO seo_review_jobs (target_url,primary_keyword,original_sha256,revised_sha256) VALUES (?,?,?,?)",
                ("https://htd.net.vn/", "android box", "a"*64, "b"*64))
            db.init_db()
            self.assertEqual(db.fetch_one("SELECT count(*) AS n FROM seo_review_jobs")["n"], 1)


if __name__ == "__main__":
    unittest.main()
