"""Local editorial approval and handoff. Never creates a CMS authorization."""
from hashlib import sha256
from io import BytesIO
import json
from urllib.parse import urlparse
from zipfile import ZipFile, ZIP_DEFLATED

from core.approvals import payload_hash
from core.db import utc_now_iso
from core.normalization import normalize_url
from services.agent_draft_delivery import validate_full_qa


def target_kind(url):
    path = urlparse(url or '').path
    if path.startswith('/danh-muc-san-pham/'):
        return 'PRODUCT_CATEGORY'
    if path.startswith('/san-pham/'):
        return 'PRODUCT'
    return 'ARTICLE'


def _binding(draft):
    return {
        'purpose': 'LOCAL_EXPORT_ONLY',
        'payload_hash': payload_hash(draft),
        'target_url': draft.get('target_existing_url') or '',
        'target_kind': target_kind(draft.get('target_existing_url')),
        'qa_report_hash': sha256((draft.get('qa_report_json') or '').encode()).hexdigest(),
    }


class ManualExportService:
    def __init__(self, db):
        self.db = db

    def _draft(self, draft_id):
        draft = self.db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft_id,))
        if not draft:
            raise ValueError('Không tìm thấy bản thảo.')
        if draft['recommended_action'] not in ('NEW', 'UPDATE'):
            raise ValueError('HOLD/MERGE_REVIEW cần xử lý bằng chứng hoặc trùng nội dung trước khi xuất bài.')
        url = draft.get('target_existing_url') or ''
        if draft['recommended_action'] == 'UPDATE' and not url:
            raise ValueError('Bài UPDATE cần URL hiện hữu; không tạo một bài mới thay thế.')
        if url:
            parsed = urlparse(url)
            if (parsed.scheme != 'https' or parsed.hostname not in ('htd.net.vn', 'www.htd.net.vn')
                    or parsed.username or parsed.password or parsed.port not in (None, 443)
                    or parsed.query or parsed.fragment):
                raise ValueError('URL đích phải là trang HTTPS trên htd.net.vn.')
        validate_full_qa(self.db, draft)
        report = json.loads(draft['qa_report_json'])
        evaluation = self.db.fetch_one('SELECT target_url FROM qa_evaluations WHERE draft_id=? AND content_hash=? ORDER BY id DESC LIMIT 1', (draft_id, report['content_hash']))
        expected_url = url or 'https://htd.net.vn/' + draft['slug'].strip('/') + '/'
        if not evaluation or normalize_url(evaluation['target_url']) != normalize_url(expected_url):
            raise ValueError('QA đang gắn với URL khác. Chạy QA đầy đủ cho đúng URL hiện tại trước khi duyệt.')
        if draft['recommended_action'] == 'NEW' and target_kind(url) != 'ARTICLE':
            raise ValueError('Không dùng luồng bài blog mới để tạo danh mục hoặc sản phẩm.')
        return draft

    def approve(self, draft_id, *, actor, user_confirmed=False):
        if not user_confirmed or not isinstance(actor, str) or not actor.strip():
            raise PermissionError('Cần xác nhận đã đọc bài và nhập tên người duyệt.')
        draft = self._draft(draft_id)
        expected = _binding(draft)
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            current = dict(conn.execute('SELECT * FROM article_drafts WHERE id=?', (draft_id,)).fetchone())
            if _binding(current) != expected:
                raise ValueError('Bản thảo vừa thay đổi. Hãy xem và duyệt lại.')
            conn.execute("UPDATE approval_queue SET status='SUPERSEDED' WHERE draft_id=? AND status IN ('PENDING','APPROVED','LOCAL_APPROVED')", (draft_id,))
            conn.execute("INSERT INTO approval_queue (draft_id,status,requested_by,decided_by,decided_at,notes) VALUES (?,'LOCAL_APPROVED',?,?,?,?)",
                         (draft_id, actor.strip(), actor.strip(), now, json.dumps(expected, ensure_ascii=False, sort_keys=True)))
            conn.execute("UPDATE article_drafts SET approval_status='LOCAL_APPROVED',approved_by=?,approved_at=? WHERE id=?", (actor.strip(), now, draft_id))
            conn.execute("UPDATE content_optimization_runs SET status='LOCAL_APPROVED',updated_at=? WHERE draft_id=? AND status='APPROVAL_PENDING'", (now, draft_id))
            # Completing local preparation must not leave the whole Plan stuck
            # at Approval Pending, and must not mark a public update as deployed.
            conn.execute("UPDATE workflow_jobs SET status='COMPLETED',updated_at=?,finished_at=? WHERE status='APPROVAL_PENDING' AND job_id IN (SELECT job_id FROM approval_queue WHERE draft_id=?) AND NOT EXISTS (SELECT 1 FROM approval_queue q WHERE q.job_id=workflow_jobs.job_id AND q.status IN ('PENDING','APPROVED')) AND NOT EXISTS (SELECT 1 FROM content_optimization_runs r WHERE r.job_id=workflow_jobs.job_id AND r.status IN ('PENDING','GENERATED','QA_PENDING','APPROVAL_PENDING'))", (now, now, draft_id))
            conn.execute("INSERT INTO audit_logs (actor,action_type,entity_type,entity_id,details_json,status,created_at) VALUES (?,'APPROVE_LOCAL_EXPORT','draft',?,?,'SUCCESS',?)",
                         (actor.strip(), str(draft_id), json.dumps(expected, ensure_ascii=False), now))
        return expected

    def package(self, draft_id):
        draft = self._draft(draft_id)
        approval = self.db.fetch_one('SELECT * FROM approval_queue WHERE draft_id=? ORDER BY id DESC LIMIT 1', (draft_id,))
        try:
            approved_binding = json.loads(approval['notes']) if approval else None
        except (TypeError, ValueError):
            approved_binding = None
        if not approval or approval['status'] != 'LOCAL_APPROVED' or approved_binding != _binding(draft):
            raise PermissionError('Bài cần được duyệt tại máy cho đúng nội dung và URL hiện tại.')
        report = json.loads(draft['qa_report_json'])
        metadata = {key: draft.get(key) for key in ('seo_title', 'meta_description', 'slug', 'excerpt', 'primary_keyword', 'wp_category', 'recommended_action', 'target_existing_url')}
        metadata.update(target_kind=target_kind(draft.get('target_existing_url')), approved_by=approval['decided_by'], approved_at=approval['decided_at'], cms_write_authorized=False)
        summary = {key: report.get(key) for key in ('overall_status', 'composite_score', 'blocker_count', 'high_count', 'content_hash')}
        summary['independent_review'] = {key: (report.get('independent_review') or {}).get(key) for key in ('status', 'review_mode', 'review_key')}
        summary['post_deployment_verified'] = False
        is_category = metadata['target_kind'] == 'PRODUCT_CATEGORY'
        destination = 'Sản phẩm → Danh mục; chỉnh đúng danh mục hiện hữu' if is_category else 'đúng bài hiện hữu' if draft['recommended_action'] == 'UPDATE' else 'Bài viết → Thêm bài mới'
        instructions = (
            '# Bàn giao nội dung HTD\n\n'
            f'Đích: {destination}.\nURL hiện hữu: {metadata["target_existing_url"] or "Bài mới, kiểm tra slug và trùng intent trước khi đăng"}.\n\n'
            '1. Sao lưu nội dung đang có trước khi sửa. Bài UPDATE giữ nguyên URL.\n'
            '2. Dán optimized.html vào đúng trình soạn thảo; áp dụng metadata.json vào các trường phù hợp.\n'
            '3. Kiểm tra ảnh thật, đường dẫn ảnh, thông số từng model, internal links và giao diện mobile.\n'
            '4. Xem trước title/H1, canonical, robots và schema của trang được render; sau đó tự quyết định xuất bản.\n'
            '5. Sau khi đăng, kiểm tra URL/HTTP/indexability và đo GSC/GA4 trên cùng phạm vi dữ liệu.\n\n'
            'Gói này là nội dung đã duyệt tại máy. Chưa xác minh trang sau xuất bản, index hoặc thứ hạng. '
            'previous_version.html (nếu có) là phiên bản lưu trong tool, không mặc nhiên là backup trang live.\n'
        )
        files = {
            'optimized.html': draft['html_content'],
            'metadata.json': json.dumps(metadata, ensure_ascii=False, indent=2),
            'qa_summary.json': json.dumps(summary, ensure_ascii=False, indent=2),
            'HUONG_DAN_DANG_BAI.md': instructions,
        }
        if draft.get('staged_update_diff'):
            files['changes.diff'] = draft['staged_update_diff']
        previous = self.db.fetch_one('SELECT html_content FROM article_versions WHERE draft_id=? ORDER BY version_number DESC,id DESC LIMIT 1', (draft_id,))
        if previous:
            files['previous_version.html'] = previous['html_content']
        files['manifest.json'] = json.dumps({name: sha256(value.encode('utf-8')).hexdigest() for name, value in files.items()}, indent=2)
        output = BytesIO()
        with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
            for name, value in files.items():
                archive.writestr(name, value.encode('utf-8'))
        return output.getvalue()
