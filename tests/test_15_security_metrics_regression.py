"""Offline release regression tests: synthetic database fixtures, zero real API calls."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
import hashlib
import json

from core.db import DatabaseManager
from services.dashboard_metrics import available_gsc_sources, load_gsc_dashboard_metrics
from services.task_planner import TaskPlannerService
from services.image_preserver import get_existing_images_for_url
from connectors.wordpress import WordPressConnector
from scripts.package_zip import release_files



class Test15SecurityMetricsRegression(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        copied_db = Path(self.tmp.name) / 'htd_test.db'
        self.db = DatabaseManager(copied_db)
        self.db.init_db()
        for label, clicks, impressions in [('LIVE', 415, 10412), ('DEMO', 1083, 27250)]:
            self.db.execute("INSERT INTO gsc_queries (date_range_start,date_range_end,query,page_url,canonical_path,clicks,impressions,average_position,data_label) VALUES ('2026-10-06','2026-11-02',?,'https://htd.net.vn/test/','/test/',?,?,12,?)", (label,clicks,impressions,label))
        self.db.execute("INSERT INTO opportunities (id,target_keyword,target_url,recommended_action,opportunity_score) VALUES (1,'test','https://htd.net.vn/test/','UPDATE',80)")
        self.db.execute("INSERT INTO seo_tasks (opportunity_id,phase_week,task_title,task_type,recommended_action,due_date) VALUES (1,'Test','Test','Content Update','UPDATE','2026-11-12')")
        for id, action in [(58,'MERGE_REVIEW'),(59,'NEW'),(78,'UPDATE')]:
            self.db.execute("INSERT INTO article_drafts (id,primary_keyword,recommended_action,seo_title,meta_description,slug,wp_category,search_intent,html_content) VALUES (?,'test',?,'Test','Test','test','test','Definition','<p>Test</p>')", (id,action))

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_demo_are_disjoint_no_double_count(self):
        self.assertIn('LIVE', available_gsc_sources(self.db))
        live = load_gsc_dashboard_metrics(self.db, 'LIVE', 28, as_of=date(2099, 1, 1))
        demo = load_gsc_dashboard_metrics(self.db, 'DEMO', 28, as_of=date(2099, 1, 1))
        self.assertEqual(live['kind'], 'PERIOD_SNAPSHOT')
        self.assertEqual(live['total_clicks'], 415)
        self.assertEqual(live['total_impr'], 10412)
        self.assertEqual(demo['total_clicks'], 1083)
        self.assertEqual(demo['total_impr'], 27250)
        self.assertAlmostEqual(live['avg_ctr'], 415 / 10412)
        self.assertTrue(live['period_start'] and live['period_end'])

    def test_no_fake_7_or_90_day_totals(self):
        for days in (7, 90):
            data = load_gsc_dashboard_metrics(self.db, 'LIVE', days, as_of=date(2099, 1, 1))
            self.assertEqual(data['kind'], 'NONE')
            self.assertIsNone(data['total_clicks'])
            self.assertIsNone(data['total_impr'])

    def test_real_daily_source_calculation_is_date_bounded(self):
        for d, clicks, impressions, position in (
                ('2026-11-01', 2, 20, 4.0), ('2026-11-02', 6, 80, 8.0)):
            self.db.execute('''INSERT INTO gsc_daily_metrics
                (metric_date, page_url, canonical_path, clicks, impressions,
                 average_position, data_label)
                VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (d, 'https://htd.net.vn/test/', '/test/', clicks, impressions, position, 'LIVE'))
        data = load_gsc_dashboard_metrics(self.db, 'LIVE', 7, as_of=date(2026, 11, 3))
        self.assertEqual(data['kind'], 'DAILY')
        self.assertEqual(data['period_end'], '2026-11-02')
        self.assertEqual(data['total_clicks'], 8)
        self.assertEqual(data['total_impr'], 100)
        self.assertAlmostEqual(data['avg_ctr'], 0.08)
        self.assertAlmostEqual(data['avg_pos'], 7.2)
        self.assertEqual(len(data['daily_rows']), 2)

    def test_plan_rerun_preserves_work_status_and_owner(self):
        original_count = self.db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']
        target = self.db.fetch_one('''SELECT id, due_date FROM seo_tasks
            WHERE opportunity_id IS NOT NULL ORDER BY id LIMIT 1''')
        self.db.execute('''UPDATE seo_tasks SET kanban_status='Done', owner='QA operator',
            change_log='Approved', due_date='2026-11-12' WHERE id=?''', (target['id'],))
        service = TaskPlannerService(self.db)
        service.generate_60_day_plan(start_date=date(2026, 11, 3))
        service.generate_60_day_plan(start_date=date(2026, 12, 3), reschedule_backlog=True)
        actual_count = self.db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']
        updated = self.db.fetch_one('''SELECT kanban_status,owner,change_log,due_date
            FROM seo_tasks WHERE id=?''', (target['id'],))
        self.assertEqual(actual_count, original_count)
        self.assertEqual(updated['kanban_status'], 'Done')
        self.assertEqual(updated['owner'], 'QA operator')
        self.assertEqual(updated['change_log'], 'Approved')
        self.assertEqual(updated['due_date'], '2026-11-12')

    def test_wordpress_read_only_update_missing_id_and_stale_qa(self):
        fake_http = MagicMock()
        read_only = WordPressConnector(self.db, username='offline-test',
            app_password='offline-test', http_session=fake_http, read_only_mode=True)
        with self.assertRaises(PermissionError):
            read_only.push_or_update_draft(59, user_confirmed=True, mock_mode=False)
        writable = WordPressConnector(self.db, username='offline-test',
            app_password='offline-test', http_session=fake_http, read_only_mode=False)
        # Draft #78 is UPDATE without a linked target: no new WordPress POST.
        with self.assertRaisesRegex(ValueError, 'UPDATE|CANNIBALIZATION'):
            writable.push_or_update_draft(78, user_confirmed=True, mock_mode=False)
        html = self.db.fetch_one('SELECT html_content FROM article_drafts WHERE id=59')['html_content']
        report = {'overall_status':'PASS', 'content_hash':hashlib.sha256(html.encode()).hexdigest()}
        self.db.execute("UPDATE article_drafts SET qa_status='PASS',qa_report_json=? WHERE id=59", (json.dumps(report),))
        self.db.execute("UPDATE article_drafts SET html_content=html_content || 'changed' WHERE id=59")
        with self.assertRaisesRegex(ValueError, 'stale|unbound'):
            writable.push_or_update_draft(59, user_confirmed=True, mock_mode=False)
        fake_http.get.assert_not_called()
        fake_http.post.assert_not_called()

    def test_merged_topic_cannot_be_written_to_live(self):
        fake_http = MagicMock()
        wp = WordPressConnector(self.db, username='offline-test', app_password='offline-test',
                                http_session=fake_http, read_only_mode=False)
        with self.assertRaisesRegex(ValueError, 'CANNIBALIZATION'):
            wp.push_or_update_draft(58, user_confirmed=True, mock_mode=False)
        fake_http.post.assert_not_called()

    def test_images_do_not_fetch_website_by_default(self):
        with patch.dict('os.environ', {'ALLOW_PUBLIC_MEDIA_FETCH': 'false'}), \
             patch('services.image_preserver.requests.get') as get:
            images = get_existing_images_for_url('https://htd.net.vn/never-imported-qa-test/', db=self.db)
        self.assertEqual(images, [])
        get.assert_not_called()

    def test_packager_never_ships_secret_files(self):
        files_without_data = [str(rel).replace('\\', '/') for _, rel in release_files(False)]
        with self.assertRaises(ValueError):
            list(release_files(True))
        for files in (files_without_data,):
            self.assertTrue(all('/.env' not in '/' + name or name == '.env.example' for name in files))
            self.assertFalse(any('secrets/' in name or 'client_secret' in name for name in files))
            self.assertFalse(any(name.endswith(('.enc', '.zip', '.key', '.log')) for name in files))
        self.assertFalse(any(n.endswith('htd_seo.db') for n in files_without_data))


    def test_seed_script_refuses_to_delete_existing_drafts(self):
        from scripts import seed_real_data
        with patch.object(seed_real_data, 'db_manager', self.db):
            with self.assertRaisesRegex(RuntimeError, 'TỪ CHỐI RESEED'):
                seed_real_data.seed_all()
