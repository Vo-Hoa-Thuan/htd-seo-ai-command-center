"""WordPress REST API Connector for https://htd.net.vn (V4 Hardened).
Strictly enforces V3 & V4 Safety and Anti-Cannibalization Requirements:
1. NEVER overwrites or reverts an already-published WordPress post (`status == 'publish'`) in Draft-only workflow.
   If checking the target post's remote status via `GET /wp-json/wp/v2/posts/{id}?context=edit` fails (non-200 or network error),
   the operation STOPS immediately (`RuntimeError`).
2. Strictly separates `mock_post_id` (`LOCAL_MOCK`) from `wp_post_id` (`LIVE` WordPress Post ID).
   After saving a draft in `LOCAL_MOCK`, the first `LIVE` push for an `ACTION: NEW` draft sees `wp_post_id is None`
   and creates a brand-new post via `POST /wp-json/wp/v2/posts` instead of attempting to update the fake mock ID.
3. Requires the draft to have completed QA with `qa_status` in `('PASS', 'WARNING')`.
   Strictly blocks `PENDING`, `BLOCK`, or unverified drafts (`ValueError`).
4. V4 Requirement 2 (Anti-Cannibalization Guardrail for `ACTION: UPDATE` and `MERGE_REVIEW`):
   - Never automatically creates a new standalone WordPress Draft (`POST /wp-json/wp/v2/posts`) for `ACTION: UPDATE`
     or `MERGE_REVIEW` when no existing draft `target_wp_post_id` is linked, preventing duplicate topics against published URLs.
   - Provides `stage_existing_post_update_review()` to prepare an audited update package with `target_existing_url`,
     `previous_content_backup`, unified `diff_preview`, and manual operator approval without creating a duplicate post
     or overwriting a live published post.
"""
import base64
import difflib
import json
import re
import requests
from typing import Any, Dict, List, Optional, Set, Tuple

from core.config import settings
from core.approvals import require_approval, binding
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import normalize_url

logger = get_logger("wordpress_connector")

ALLOWED_REMOTE_DRAFT_STATUSES = {"draft", "pending", "auto-draft"}
ALLOWED_QA_STATUSES_FOR_WP = {"PASS", "WARNING"}


class WordPressUpdateError(ValueError):
    """Ném ra khi hành động UPDATE bị gọi mà không có WordPress Post ID đích hợp lệ."""
    pass


class WordPressConnector:
    """Safe, idempotent WordPress REST API Client for HTD SEO AI Command Center V4."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        base_url: Optional[str] = None,
        username: Optional[str] = None,
        app_password: Optional[str] = None,
        allow_direct_publish: bool = False,
        read_only_mode: Optional[bool] = None,
        http_session: Optional[requests.Session] = None,
    ):
        self.db = db or db_manager
        self.base_url = (base_url or settings.wp_base_url).rstrip("/")
        self.username = username if username is not None else settings.wp_username
        self.app_password = app_password if app_password is not None else settings.wp_app_password
        self.allow_direct_publish = allow_direct_publish and settings.wp_allow_direct_publish
        self.read_only_mode = settings.manual_review_only or (settings.wp_read_only_mode if read_only_mode is None else read_only_mode)
        self.http = http_session or requests

    def _auth_headers(self) -> Dict[str, str]:
        headers = {
            "User-Agent": settings.crawler_user_agent,
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
        }
        if self.username and self.app_password:
            clean_pw = self.app_password.replace(" ", "")
            creds = f"{self.username}:{clean_pw}".encode("utf-8")
            b64 = base64.b64encode(creds).decode("ascii")
            headers["Authorization"] = f"Basic {b64}"
        return headers

    def category_request(self, method, path, *, params=None, payload=None, etag=None, authorized=False):
        """Central taxonomy transport. Public writes remain MOCK ONLY in this phase.

        The adapter verifies REST discovery/schema. Even an approved category
        proposal cannot enable live writes or override the existing WP flags.
        """
        from urllib.parse import urlparse
        from unittest.mock import Mock
        from core.automation_runtime import RuntimeStore
        site=urlparse(self.base_url)
        if site.scheme!='https' or site.netloc!='htd.net.vn':raise PermissionError('CATEGORY_SITE_NOT_ALLOWED')
        if (not isinstance(path,str) or not path.startswith('/') or path.startswith('//')
                or any(x in path for x in ('..','?','#','\\',':'))):raise ValueError('INVALID_CATEGORY_ROUTE')
        if method not in ('GET','OPTIONS','POST'):raise PermissionError('CATEGORY_METHOD_NOT_ALLOWED')
        headers=self._auth_headers()
        if method=='POST':
            if not isinstance(self.http,Mock) or self.http._mock_wraps is not None:raise PermissionError('LIVE_CATEGORY_WRITES_DISABLED')
            if not authorized or not etag:raise PermissionError('CATEGORY_APPROVAL_OR_CONCURRENCY_MISSING')
            if RuntimeStore(self.db).emergency_active():raise PermissionError('EMERGENCY_STOP_ACTIVE')
            if not isinstance(payload,dict) or not payload or set(payload)-{'description','meta'}:raise ValueError('CATEGORY_PAYLOAD_SCOPE_INVALID')
            headers['If-Match']=etag
            return self.http.post(self.base_url+path,headers=headers,json=payload,timeout=(5,30),allow_redirects=False)
        return getattr(self.http,method.lower())(self.base_url+path,headers=headers,params=params,
                                                timeout=(5,20),allow_redirects=False)

    def test_connection(self) -> Tuple[bool, str]:
        """Actively test WordPress REST API authentication via `GET /wp-json/wp/v2/users/me`."""
        if not self.base_url.startswith("https://"):
            return False, "WordPress REST API bắt buộc sử dụng HTTPS để bảo vệ Application Password."
        if not self.username or not self.app_password:
            return (
                False,
                "Chưa cấu hình `WP_USERNAME` và `WP_APP_PASSWORD` trong `.env`. "
                "Hiện chỉ có thể dùng nút lưu thử nghiệm `LOCAL_MOCK`, chưa kết nối WordPress LIVE.",
            )
        try:
            resp = self.http.get(
                f"{self.base_url}/wp-json/wp/v2/users/me",
                headers=self._auth_headers(),
                timeout=12,
            )
            if resp.status_code == 200:
                data = resp.json()
                return (
                    True,
                    f"[LIVE] Kết nối WordPress REST API thật thành công (User: {data.get('name', self.username)}, ID: {data.get('id')}).",
                )
            return False, f"WordPress REST API trả mã lỗi HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return False, f"Không thể kết nối tới WordPress REST API thật: {exc}"

    def compute_html_diff(
        self,
        old_html: str,
        new_html: str,
        fromfile: str = "before_update.html",
        tofile: str = "after_update.html",
    ) -> str:
        diff_lines = list(
            difflib.unified_diff(
                (old_html or "").splitlines(),
                (new_html or "").splitlines(),
                fromfile=fromfile,
                tofile=tofile,
                lineterm="",
            )
        )
        return "\n".join(diff_lines)

    def _load_existing_content_for_url(
        self,
        target_url: str,
        existing_html_override: Optional[str] = None,
    ) -> str:
        """Load baseline content for an existing URL from override, `wordpress_posts`, or `crawled_pages`."""
        if existing_html_override and existing_html_override.strip():
            return existing_html_override.strip()

        norm_target = normalize_url(target_url)
        wp_row = self.db.fetch_one(
            "SELECT content_html, title FROM wordpress_posts WHERE url = ? ORDER BY is_mock ASC, last_synced_at DESC LIMIT 1",
            (norm_target,),
        )
        if wp_row and (wp_row.get("content_html") or "").strip():
            return str(wp_row["content_html"]).strip()

        crawled_row = self.db.fetch_one(
            "SELECT title, meta_description, h1, h2_json, body_text FROM crawled_pages WHERE normalized_url = ?",
            (norm_target,),
        )
        if crawled_row:
            h1_val = crawled_row.get("h1") or crawled_row.get("title") or ""
            body_txt = (crawled_row.get("body_text") or "").strip()
            h2s = []
            try:
                h2s = json.loads(crawled_row.get("h2_json") or "[]")
            except Exception:
                h2s = []
            h2_block = "\n".join(f"<h2>{h}</h2>" for h in h2s)
            return (
                f"<!-- SNAPSHOT TRANG ĐANG PUBLISH TRÊN HTD.NET.VN: {norm_target} -->\n"
                f"<article>\n<h1>{h1_val}</h1>\n"
                f"{h2_block}\n"
                f"<p>{body_txt or crawled_row.get('meta_description') or 'Nội dung trang hiện hữu trên htd.net.vn'}</p>\n"
                f"</article>"
            )

        return (
            f"<!-- BASELINE URL ĐÍCH TRÊN HTD.NET.VN: {norm_target} -->\n"
            f"<article>\n<p>Nội dung gốc tại {norm_target} trước khi cập nhật.</p>\n</article>"
        )

    def stage_existing_post_update_review(
        self,
        draft_id: int,
        actor: str = "SEO_Operator",
        user_confirmed: bool = False,
        target_existing_url: Optional[str] = None,
        existing_html_override: Optional[str] = None,
        target_wp_post_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """V4 Requirement 2: Safe Update Workflow for `ACTION: UPDATE` or resolved `MERGE_REVIEW`.
        - Does NOT create a new standalone WordPress Draft (`POST /wp-json/wp/v2/posts`) that could cannibalize
          the already-published post on `htd.net.vn`.
        - Does NOT overwrite or demote the live published post via REST API.
        - Verifies `target_existing_url`, backs up the current content (`previous_content_backup`),
          generates a unified HTML `diff_preview`, and records manual approval (`APPROVED_UPDATE_REVISION_STAGED`)
          so the editor can review the diff or apply the update to a linked draft revision safely.
        """
        if not user_confirmed:
            raise PermissionError(
                "Bắt buộc phải có xác nhận duyệt thủ công (`user_confirmed=True`) trước khi đóng gói bản cập nhật URL hiện hữu."
            )

        draft = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
        if not draft:
            raise ValueError(f"Không tìm thấy bản thảo #{draft_id} trong cơ sở dữ liệu.")

        rec_action = str(draft.get("recommended_action") or "").strip().upper()
        if rec_action == "HOLD" or "<!-- HOLD:" in (draft.get("html_content") or ""):
            raise ValueError("Bản thảo đang ở trạng thái HOLD, không được phép chuẩn bị cập nhật.")

        if rec_action not in ("UPDATE", "MERGE_REVIEW"):
            raise ValueError(
                f"Hàm `stage_existing_post_update_review` chỉ áp dụng cho bài `UPDATE` hoặc `MERGE_REVIEW` "
                f"(Bản thảo #{draft_id} đang là `{rec_action}`)."
            )

        if rec_action == "MERGE_REVIEW":
            match_row = self.db.fetch_one("SELECT human_approved FROM keyword_url_matches WHERE stt = ?", (draft.get("stt"),))
            if not match_row or int(match_row.get("human_approved") or 0) != 1:
                raise ValueError(
                    "CHẶN AN TOÀN CANNIBALIZATION: Đề tài đang ở trạng thái `MERGE_REVIEW` (nhiều URL cạnh tranh cùng từ khóa). "
                    "Nhân sự SEO phải xác nhận URL chính (`human_approved=1`) trước khi chuẩn bị bản cập nhật."
                )

        qa_status = str(draft.get("qa_status") or "PENDING").strip().upper()
        qa_report_raw = str(draft.get("qa_report_json") or "").strip()
        if qa_status not in ALLOWED_QA_STATUSES_FOR_WP or not qa_report_raw or qa_report_raw == "{}":
            raise ValueError(
                f"CHẶN AN TOÀN QA: Bản thảo #{draft_id} có trạng thái QA là '{qa_status}'. "
                "Bắt buộc phải chạy kiểm duyệt QA đạt PASS hoặc WARNING trước khi chuẩn bị bản cập nhật."
            )

        resolved_url = normalize_url(target_existing_url or draft.get("target_existing_url") or "")
        if not resolved_url or not resolved_url.startswith("https://htd.net.vn/") or resolved_url.rstrip("/") == "https://htd.net.vn":
            raise ValueError(
                "Bắt buộc phải có URL đích hiện hữu hợp lệ trên `https://htd.net.vn/...` (`target_existing_url`) cho luồng UPDATE."
            )

        previous_backup = self._load_existing_content_for_url(
            resolved_url, existing_html_override=existing_html_override
        )
        diff_preview = self.compute_html_diff(
            previous_backup,
            draft["html_content"],
            fromfile=f"existing:{resolved_url}",
            tofile=f"update_draft_{draft_id}.html",
        )
        if not diff_preview.strip():
            raise ValueError("Nội dung cập nhật giống hệt bản hiện hữu (diff rỗng).")

        now_str = utc_now_iso()
        approval_label = "APPROVED_UPDATE_REVISION_STAGED"

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE article_drafts
                SET target_existing_url = ?,
                    staged_update_diff = ?,
                    approval_status = ?,
                    approved_by = ?,
                    approved_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (resolved_url, diff_preview, approval_label, actor, now_str, now_str, draft_id),
            )
            ver_row = conn.execute(
                "SELECT COALESCE(MAX(version_number), 1) AS max_v FROM article_versions WHERE draft_id = ?",
                (draft_id,),
            ).fetchone()
            next_v = int(ver_row["max_v"] if ver_row else 1) + 1
            conn.execute(
                """
                INSERT INTO article_versions (
                    draft_id, version_number, change_reason, seo_title,
                    meta_description, html_content, qa_status, created_by, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    draft_id,
                    next_v,
                    f"Backup & Staged Update cho URL hiện hữu {resolved_url} (Backup length={len(previous_backup)} chars)",
                    draft["seo_title"],
                    draft["meta_description"],
                    draft["html_content"],
                    qa_status,
                    actor,
                    now_str,
                ),
            )

            conn.execute(
                """
                UPDATE wordpress_posts
                SET previous_content_backup = ?
                WHERE url = ?
                """,
                (previous_backup, resolved_url),
            )

        self.db.log_audit(
            actor=actor,
            action_type="WP_STAGE_EXISTING_UPDATE_REVIEW",
            entity_type="article_drafts",
            entity_id=str(draft_id),
            details={
                "draft_id": draft_id,
                "recommended_action": rec_action,
                "target_existing_url": resolved_url,
                "target_wp_post_id": target_wp_post_id,
                "backup_length": len(previous_backup),
                "diff_lines": len(diff_preview.splitlines()),
                "created_new_wp_post": False,
            },
            status="SUCCESS",
        )

        return {
            "status": "SUCCESS",
            "mode": "STAGED_UPDATE_REVISION",
            "draft_id": draft_id,
            "recommended_action": rec_action,
            "target_existing_url": resolved_url,
            "target_wp_post_id": target_wp_post_id,
            "created_new_wp_post": False,
            "previous_backup_saved": bool(previous_backup),
            "previous_content_backup": previous_backup,
            "diff_preview": diff_preview,
            "approval_status": approval_label,
            "approved_by": actor,
            "approved_at": now_str,
        }

    def push_or_update_draft(
        self,
        draft_id: int,
        actor: str = "SEO_Operator",
        user_confirmed: bool = False,
        requested_status: str = "draft",
        target_wp_post_id: Optional[int] = None,
        mock_mode: bool = False,
        sync_rankmath: bool = False,
    ) -> Dict[str, Any]:
        """Create or update a WordPress Draft safely and idempotently (V4 Hardened)."""
        draft = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
        if not draft:
            raise ValueError(f"Không tìm thấy bản thảo #{draft_id} trong cơ sở dữ liệu.")

        rec_action = str(draft.get("recommended_action") or "NEW").strip().upper()
        if rec_action == "HOLD" or "<!-- HOLD:" in (draft.get("html_content") or ""):
            raise ValueError(
                "Bản thảo đang ở trạng thái HOLD (thiếu bằng chứng thực tế), không được phép đẩy lên WordPress."
            )

        if rec_action == "MERGE_REVIEW":
            raise ValueError(
                f"CHẶN AN TOÀN CANNIBALIZATION: Bản thảo #{draft_id} đang ở trạng thái `MERGE_REVIEW` "
                f"(nguy cơ trùng chủ đề với bài đang publish tại `{draft.get('target_existing_url')}`). "
                "Không được tự tạo một WordPress Draft mới gây cạnh tranh từ khóa. "
                "Vui lòng xử lý gộp URL và dùng luồng `stage_existing_post_update_review()` có diff, backup và duyệt thủ công."
            )

        # Chặn cứng UPDATE khi không có draft ID đích liên kết để tránh tạo bài nháp mới trùng đề tài
        if rec_action == "UPDATE" and not (target_wp_post_id or draft.get("wp_post_id")):
            raise WordPressUpdateError(
                f"CHẶN AN TOÀN CANNIBALIZATION: Bản thảo #{draft_id} đang ở trạng thái `UPDATE` "
                f"(khớp với URL đã xuất bản `{draft.get('target_existing_url')}`). "
                "Không được tự tạo một WordPress Draft mới (`POST /posts`) gây trùng lặp đề tài. "
                "Vui lòng chỉ định `target_wp_post_id` đích hoặc dùng luồng `stage_existing_post_update_review()`."
            )

        if self.read_only_mode and not mock_mode:
            raise PermissionError("Hệ thống đang bật chế độ Read-Only (`WP_READ_ONLY_MODE=true`).")

        if not user_confirmed:
            raise PermissionError(
                "Bắt buộc phải có xác nhận duyệt của người vận hành trước khi tạo/cập nhật WordPress Draft."
            )

        if requested_status.lower() == "publish" and not self.allow_direct_publish:
            raise PermissionError(
                "CHẶN AN TOÀN: Chức năng tự động Publish trực tiếp bị tắt mặc định (`WP_ALLOW_DIRECT_PUBLISH=false`). "
                "Chỉ được phép đẩy bài ở trạng thái `draft` hoặc `pending`."
            )

        safe_status = "draft" if requested_status.lower() not in ("draft", "pending") else requested_status.lower()

        qa_status = str(draft.get("qa_status") or "PENDING").strip().upper()
        qa_report_raw = str(draft.get("qa_report_json") or "").strip()
        if qa_status not in ALLOWED_QA_STATUSES_FOR_WP or not qa_report_raw or qa_report_raw == "{}":
            raise ValueError(
                f"CHẶN AN TOÀN QA: Bản thảo #{draft_id} có trạng thái QA là '{qa_status}'. "
                "Bắt buộc phải chạy kiểm duyệt QA đạt PASS hoặc WARNING trước khi gửi WordPress (Cấm gửi bài PENDING hoặc BLOCK)."
            )

        previous_backup = ""

        destination = target_wp_post_id or draft.get("mock_post_id" if mock_mode else "wp_post_id")
        require_approval(self.db, draft, post_id=destination, mock_mode=mock_mode, base_url=self.base_url)

        if not mock_mode:
            if not self.base_url.startswith("https://"):
                raise ValueError("WordPress LIVE API bắt buộc dùng HTTPS.")
            if not self.username or not self.app_password:
                raise ConnectionError(
                    "Chưa cấu hình `WP_USERNAME` và `WP_APP_PASSWORD` trong `.env`. "
                    "Không thể đẩy bài lên WordPress LIVE."
                )

            live_post_id = target_wp_post_id if target_wp_post_id is not None else draft.get("wp_post_id")
            if live_post_id is not None:
                mock_check = self.db.fetch_one(
                    "SELECT is_mock FROM wordpress_posts WHERE wp_post_id = ?", (int(live_post_id),)
                )
                if mock_check and int(mock_check.get("is_mock") or 0) == 1 and target_wp_post_id is None:
                    raise WordPressUpdateError("Linked destination is a mock ID; review and select a real WordPress Post ID")
                elif mock_check and int(mock_check.get("is_mock") or 0) == 1 and target_wp_post_id is not None:
                    raise ValueError(
                        f"ID #{live_post_id} là Mock Post ID nội bộ (`LOCAL_MOCK`), không được dùng để cập nhật WordPress LIVE."
                    )

            is_update = live_post_id is not None
            is_staging_update_draft = rec_action in ("UPDATE", "MERGE_REVIEW") and not is_update

            if is_update:
                get_endpoint = f"{self.base_url}/wp-json/wp/v2/posts/{int(live_post_id)}?context=edit"
                try:
                    get_resp = self.http.get(get_endpoint, headers=self._auth_headers(), timeout=15)
                except Exception as exc:
                    raise RuntimeError(
                        f"DỪNG THAO TÁC AN TOÀN: Không thể kết nối để kiểm tra trạng thái bài đích #{live_post_id} "
                        f"trên WordPress ({exc}). Đã hủy thao tác cập nhật để bảo vệ bài viết."
                    ) from exc

                if get_resp.status_code != 200:
                    raise RuntimeError(
                        f"DỪNG THAO TÁC AN TOÀN: Kiểm tra trạng thái bài đích #{live_post_id} trên WordPress thất bại "
                        f"(HTTP {get_resp.status_code}). Hệ thống dừng thao tác, không cập nhật mù."
                    )

                try:
                    remote_post = get_resp.json()
                except Exception as exc:
                    raise RuntimeError(
                        f"DỪNG THAO TÁC AN TOÀN: Phản hồi trạng thái bài đích #{live_post_id} không phải JSON hợp lệ."
                    ) from exc

                if not isinstance(remote_post, dict) or "status" not in remote_post:
                    raise RuntimeError(
                        f"DỪNG THAO TÁC AN TOÀN: Không xác định được trường `status` của bài đích #{live_post_id} trên WordPress."
                    )

                remote_status = str(remote_post.get("status") or "").strip().lower()
                if remote_status not in ALLOWED_REMOTE_DRAFT_STATUSES:
                    raise PermissionError(
                        f"CHẶN AN TOÀN TUYỆT ĐỐI: Bài viết WordPress #{live_post_id} đang ở trạng thái '{remote_status}'. "
                        "Luồng Draft-only nghiêm cấm ghi đè bài đã xuất bản (publish) hoặc chuyển bài đang public về draft."
                    )

                content_obj = remote_post.get("content", {})
                if isinstance(content_obj, dict):
                    previous_backup = content_obj.get("raw") or content_obj.get("rendered") or ""
                if not previous_backup:
                    existing_local = self.db.fetch_one(
                        "SELECT content_html FROM wordpress_posts WHERE wp_post_id = ? AND is_mock = 0",
                        (int(live_post_id),),
                    )
                    if existing_local:
                        previous_backup = existing_local["content_html"] or ""

                endpoint = f"{self.base_url}/wp-json/wp/v2/posts/{int(live_post_id)}"
            else:
                endpoint = f"{self.base_url}/wp-json/wp/v2/posts"

            # Clean post title: remove ugly prefix so user sees clean title in WP editor
            post_title = draft["seo_title"]
            post_slug = (
                f"{draft['slug']}-draft"
                if is_staging_update_draft
                else draft["slug"]
            )

            # Clean content:
            # 1. Strip duplicate H1 inside content body because theme renders post title as H1
            content_to_push = draft["html_content"]
            # Send the reviewed content verbatim; transformations require new QA/approval.

            focus_kw = draft.get("primary_keyword") or ""
            seo_t = draft.get("seo_title") or post_title
            meta_d = draft.get("meta_description") or ""
            target_canonical = draft.get("target_existing_url") or ""

            payload = {
                "title": post_title,
                "slug": post_slug,
                "status": safe_status,
                "content": content_to_push,
                "excerpt": draft.get("excerpt") or draft["meta_description"],
                "meta": {
                    "rank_math_focus_keyword": focus_kw,
                    "rank_math_title": seo_t,
                    "rank_math_description": meta_d,
                    "rank_math_canonical_url": target_canonical,
                },
            }
            if self.read_only_mode:
                raise PermissionError("WordPress READ_ONLY blocks this write")
            current = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
            if binding(current, destination, False, self.base_url) != binding(draft, destination, False, self.base_url):
                raise PermissionError("Draft changed while deployment was being prepared; review again")
            require_approval(self.db, current, post_id=destination, mock_mode=False, base_url=self.base_url)
            if is_update:
                version = self.db.fetch_one("SELECT COALESCE(MAX(version_number), 0) + 1 AS n FROM article_versions WHERE draft_id = ?", (draft_id,))["n"]
                remote_title = remote_post.get("title") or {}
                remote_title = remote_title.get("raw") or remote_title.get("rendered") or "" if isinstance(remote_title, dict) else str(remote_title)
                snapshot = {"post_id": int(live_post_id), "title": remote_title, "content": previous_backup,
                            "excerpt": (remote_post.get("excerpt") or {}).get("raw", ""),
                            "slug": remote_post.get("slug") or "", "meta": remote_post.get("meta") or {}}
                self.db.execute("INSERT INTO article_versions (draft_id,version_number,change_reason,seo_title,meta_description,html_content,created_by) VALUES (?,?,?,?,?,?,'WP_BACKUP')",
                                (draft_id, version, json.dumps(snapshot, ensure_ascii=False), remote_title, draft["meta_description"], previous_backup))
            resp = self.http.post(endpoint, headers=self._auth_headers(), json=payload, timeout=20)
            if resp.status_code not in (200, 201):
                raise RuntimeError(
                    f"WordPress REST API trả lỗi HTTP {resp.status_code} khi đẩy bài: {resp.text[:300]}"
                )
            wp_data = resp.json()
            if not isinstance(wp_data, dict) or "id" not in wp_data:
                raise RuntimeError("Phản hồi từ WordPress REST API không hợp lệ (thiếu trường `id`).")

            final_post_id = int(wp_data["id"])
            post_url = normalize_url(wp_data.get("link") or f"{self.base_url}/?p={final_post_id}")

            # Optionally synchronize dedicated Rank Math endpoints if requested
            if sync_rankmath:
                try:
                    if self.read_only_mode:
                        raise PermissionError("WordPress READ_ONLY blocks metadata write")
                    rm_payload = {
                        "objectID": final_post_id,
                        "objectType": "post",
                        "meta": {
                            "rank_math_focus_keyword": focus_kw,
                            "rank_math_title": seo_t,
                            "rank_math_description": meta_d,
                            "rank_math_canonical_url": target_canonical or post_url,
                        }
                    }
                    rm_resp = self.http.post(
                        f"{self.base_url}/wp-json/rankmath/v1/updateMeta",
                        headers=self._auth_headers(),
                        json=rm_payload,
                        timeout=15,
                    )
                    if rm_resp.status_code not in (200, 201):
                        logger.info("Rank Math updateMeta HTTP %s (plugin có thể chưa bật REST)", rm_resp.status_code)

                except Exception as rm_exc:
                    logger.warning("Rank Math metadata auto-sync error for #%d: %s", final_post_id, rm_exc)

            # Keep database in sync with clean content
            with self.db.connect() as conn:
                conn.execute(
                    "UPDATE article_drafts SET html_content = ?, wp_theme_renders_h1 = 1 WHERE id = ?",
                    (content_to_push, draft_id)
                )

            exec_mode = "LIVE"
            approval_label = "APPROVED_WP_LIVE_DRAFT"
            is_mock_flag = 0
        else:
            mock_id = target_wp_post_id if target_wp_post_id is not None else draft.get("mock_post_id")
            is_update = mock_id is not None
            is_staging_update_draft = rec_action in ("UPDATE", "MERGE_REVIEW") and not is_update

            if is_update:
                existing_mock = self.db.fetch_one(
                    "SELECT * FROM wordpress_posts WHERE wp_post_id = ?", (int(mock_id),)
                )
                if existing_mock:
                    local_st = str(existing_mock.get("status") or "").strip().lower()
                    if local_st not in ALLOWED_REMOTE_DRAFT_STATUSES:
                        raise PermissionError(
                            f"CHẶN AN TOÀN TUYỆT ĐỐI: Bản ghi #{mock_id} đang ở trạng thái '{local_st}'. "
                            "Luồng Draft-only nghiêm cấm ghi đè hoặc chuyển bài đã publish về draft."
                        )
                    previous_backup = existing_mock.get("content_html") or ""

            final_post_id = int(mock_id) if mock_id is not None else (90000 + int(draft_id))
            post_url = normalize_url(f"{self.base_url}/?mock_p={final_post_id}")
            exec_mode = "LOCAL_MOCK"
            approval_label = "LOCAL_MOCK_DRAFT"
            is_mock_flag = 1

        diff_preview = self.compute_html_diff(previous_backup, draft["html_content"]) if previous_backup else ""

        seo_meta_export = {
            "seo_title": draft["seo_title"],
            "meta_description": draft["meta_description"],
            "focus_keyword": draft["primary_keyword"],
            "slug": draft["slug"],
            "execution_mode": exec_mode,
            "note": (
                "Yoast/RankMath REST fields chỉ ghi tự động nếu site đã expose meta field trong REST API; "
                "nếu chưa expose, nhân sự copy bộ metadata này dán vào khung Yoast/RankMath trong WP Draft."
            ),
        }

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO wordpress_posts (
                    wp_post_id, is_mock, post_type, title, slug, url, status, categories_json,
                    excerpt, content_html, previous_content_backup, seo_meta_json, last_synced_at
                )
                VALUES (?, ?, 'post', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(wp_post_id) DO UPDATE SET
                    is_mock = excluded.is_mock,
                    title = excluded.title,
                    slug = excluded.slug,
                    status = excluded.status,
                    excerpt = excluded.excerpt,
                    previous_content_backup = excluded.previous_content_backup,
                    content_html = excluded.content_html,
                    seo_meta_json = excluded.seo_meta_json,
                    last_synced_at = excluded.last_synced_at
                """,
                (
                    final_post_id,
                    is_mock_flag,
                    draft["seo_title"],
                    draft["slug"],
                    post_url,
                    safe_status,
                    json.dumps([draft["wp_category"]], ensure_ascii=False),
                    draft.get("excerpt") or draft["meta_description"],
                    draft["html_content"],
                    previous_backup,
                    json.dumps(seo_meta_export, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

            if not mock_mode:
                conn.execute(
                    """
                    UPDATE article_drafts
                    SET wp_post_id = ?, approval_status = ?,
                        approved_by = ?, approved_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (final_post_id, approval_label, actor, utc_now_iso(), utc_now_iso(), draft_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE article_drafts
                    SET mock_post_id = ?, approval_status = ?,
                        approved_by = ?, approved_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (final_post_id, approval_label, actor, utc_now_iso(), utc_now_iso(), draft_id),
                )

        self.db.log_audit(
            actor=actor,
            action_type="WP_UPDATE_DRAFT" if is_update else "WP_CREATE_DRAFT",
            entity_type="wordpress_posts",
            entity_id=str(final_post_id),
            details={
                "draft_id": draft_id,
                "post_id": final_post_id,
                "is_mock": bool(is_mock_flag),
                "status": safe_status,
                "is_update": is_update,
                "has_backup": bool(previous_backup),
                "mode": exec_mode,
            },
            status="SUCCESS",
        )

        return {
            "status": "SUCCESS",
            "mode": exec_mode,
            "wp_post_id": final_post_id if not mock_mode else None,
            "mock_post_id": final_post_id if mock_mode else draft.get("mock_post_id"),
            "post_id": final_post_id,
            "wp_status": safe_status,
            "is_update": is_update,
            "post_url": post_url,
            "previous_backup_saved": bool(previous_backup),
            "diff_preview": diff_preview,
            "seo_meta_manual_export": seo_meta_export,
        }

    def update_existing_linked_draft(
        self,
        draft_id: int,
        target_wp_post_id: Optional[int] = None,
        actor: str = "SEO_Operator",
        user_confirmed: bool = False,
        mock_mode: bool = False,
    ) -> Dict[str, Any]:
        """Update an existing linked WordPress draft post safely without creating duplicate posts."""
        draft = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
        if not draft:
            raise ValueError(f"Không tìm thấy bản thảo #{draft_id} trong cơ sở dữ liệu.")

        resolved_target_id = target_wp_post_id or draft.get("wp_post_id")
        if not resolved_target_id:
            raise ValueError(
                "Để cập nhật vào bản nháp đích trên WordPress, bạn cần nhập ID bài viết nháp "
                "vào ô 'ID bản nháp WordPress đích (target_wp_post_id)'. "
                "Hoặc nếu đây là bài viết đang hiển thị trên web, hãy bấm nút '📦 Đóng Gói Bản Cập Nhật (Backup + Unified Diff)' để lưu bản so sánh và sao lưu nội dung."
            )

        return self.push_or_update_draft(
            draft_id=draft_id,
            actor=actor,
            user_confirmed=user_confirmed,
            requested_status="draft",
            target_wp_post_id=int(resolved_target_id),
            mock_mode=mock_mode,
        )

    def rollback_draft(
        self,
        draft_id: int,
        actor: str = "Rollback_Operator",
        mock_mode: bool = False,
        user_confirmed: bool = False,
    ) -> Dict[str, Any]:
        """
        Khôi phục nội dung bản thảo và bài viết WordPress về phiên bản snapshot lưu trước đó trong article_versions.
        """
        draft = self.db.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (draft_id,))
        if not draft:
            raise ValueError(f"Không tìm thấy bản thảo #{draft_id} trong cơ sở dữ liệu.")

        post_id = draft.get("mock_post_id" if mock_mode else "wp_post_id")
        if not mock_mode:
            if self.read_only_mode:
                raise PermissionError("WordPress READ_ONLY blocks live rollback")
            if not user_confirmed:
                raise PermissionError("Live rollback requires explicit human confirmation")
            if not self.base_url.startswith("https://") or not self.username or not self.app_password:
                raise PermissionError("Live rollback requires HTTPS and configured credentials")
            require_approval(self.db, draft, post_id=post_id, base_url=self.base_url)
            if not post_id:
                raise ValueError("No live WordPress Post ID to roll back")

        # Lấy bản ghi version gần nhất có backup
        ver = self.db.fetch_one(
            """
            SELECT * FROM article_versions
            WHERE draft_id = ? AND html_content IS NOT NULL AND length(html_content) > 0
              AND (? = 1 OR created_by = 'WP_BACKUP')
            ORDER BY version_number DESC LIMIT 1
            """,
            (draft_id, int(mock_mode)),
        )
        if mock_mode and post_id:
            cached_backup = self.db.fetch_one("SELECT previous_content_backup FROM wordpress_posts WHERE wp_post_id = ? AND is_mock = 1", (post_id,))
            if cached_backup and cached_backup.get("previous_content_backup"):
                ver = None
        if not ver:
            # Fallback sang previous_content_backup trong wordpress_posts
            wp_post = self.db.fetch_one(
                """
                SELECT * FROM wordpress_posts
                WHERE (wp_post_id = ? OR wp_post_id = ?)
                  AND is_mock = ?
                  AND previous_content_backup IS NOT NULL AND length(previous_content_backup) > 0
                """,
                (post_id or 0, post_id or 0, int(mock_mode)),
            )
            if wp_post and wp_post.get("previous_content_backup"):
                restored_html = wp_post["previous_content_backup"]
                restored_title = draft["seo_title"]
                restored_desc = draft["meta_description"]
                ver_num = 0
            else:
                raise ValueError(f"Không tìm thấy bản sao lưu snapshot nào trong article_versions để rollback cho bản thảo #{draft_id}.")
        else:
            restored_html = ver["html_content"]
            restored_title = ver.get("seo_title") or draft["seo_title"]
            restored_desc = ver.get("meta_description") or draft["meta_description"]
            ver_num = ver["version_number"]

        now_str = utc_now_iso()
        if not mock_mode:
            if not ver:
                raise ValueError("A verified remote snapshot is required for live rollback")
            try:
                snapshot = json.loads(ver["change_reason"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Remote rollback snapshot is invalid") from exc
            if snapshot.get("post_id") != int(post_id):
                raise PermissionError("Rollback snapshot belongs to a different Post ID")
            restored_desc = str(snapshot["meta"].get("rank_math_description") or "")
            endpoint = f"{self.base_url}/wp-json/wp/v2/posts/{int(post_id)}"
            remote = self.http.get(endpoint + '?context=edit', headers=self._auth_headers(), timeout=15)
            if remote.status_code != 200:
                raise RuntimeError(f"Rollback preflight HTTP {remote.status_code}")
            remote = remote.json()
            if remote.get("status") not in ALLOWED_REMOTE_DRAFT_STATUSES:
                raise PermissionError("Rollback cannot overwrite a published or unknown remote post")
            cached = self.db.fetch_one("SELECT content_html FROM wordpress_posts WHERE wp_post_id = ? AND is_mock = 0", (post_id,))
            if not cached or (remote.get("content") or {}).get("raw") != cached["content_html"]:
                raise PermissionError("Remote content changed after deployment; review it before rollback")
            if self.read_only_mode:
                raise PermissionError("WordPress READ_ONLY blocks live rollback")
            payload = {key: snapshot[key] for key in ("title", "content", "excerpt", "slug", "meta")}
            payload["status"] = remote["status"]
            response = self.http.post(endpoint, headers=self._auth_headers(), json=payload, timeout=20)
            if response.status_code not in (200, 201):
                raise RuntimeError(f"Rollback write HTTP {response.status_code}")
            data = response.json()
            if data.get("id") != int(post_id) or data.get("status") not in ALLOWED_REMOTE_DRAFT_STATUSES:
                raise RuntimeError("Rollback response does not confirm the expected draft")
        # Cập nhật article_drafts về nội dung restored
        self.db.execute(
            """
            UPDATE article_drafts
            SET html_content = ?, seo_title = ?, meta_description = ?,
                approval_status = 'ROLLED_BACK', qa_status = 'PENDING', qa_report_json = '{}', updated_at = ?
            WHERE id = ?
            """,
            (restored_html, restored_title, restored_desc, now_str, draft_id),
        )

        # Cập nhật wordpress_posts nếu có
        if post_id:
            self.db.execute(
                """
                UPDATE wordpress_posts
                SET content_html = ?, title = ?, last_synced_at = ?
                WHERE wp_post_id = ? AND is_mock = ?
                """,
                (restored_html, restored_title, now_str, post_id, int(mock_mode)),
            )
        self.db.execute("UPDATE approval_queue SET status = 'INVALIDATED' WHERE draft_id = ? AND status = 'APPROVED'", (draft_id,))

        self.db.log_audit(
            actor=actor,
            action_type="WP_DRAFT_ROLLBACK",
            entity_type="article_drafts",
            entity_id=str(draft_id),
            details={
                "draft_id": draft_id,
                "restored_version": ver_num,
                "wp_post_id": post_id,
            },
            status="SUCCESS",
        )

        return {
            "status": "SUCCESS",
            "draft_id": draft_id,
            "mode": "LOCAL_MOCK" if mock_mode else "LIVE",
            "wp_post_id": post_id,
            "restored_version": ver_num,
            "message": f"Đã rollback bản thảo #{draft_id} về phiên bản lưu trước đó.",
        }
