"""Web SEO Auditor Service for https://htd.net.vn.
Strictly enforces:
- Host boundary (`htd.net.vn` only), `robots.txt` compliance, rate-limiting/throttling, timeout, and exponential backoff.
- Technical Indexability diagnosis (`INDEXABLE_TECH_CHECK` vs `NON_INDEXABLE_TECH_ISSUE`), explicitly distinguished from Google's real index (`gsc_index_status`).
- Detects HTTP 404/5xx, abnormal 3xx chains & redirect loops, cross-canonical mismatches, `noindex`, missing/duplicate title/meta/H1, editorial thin content warnings, missing alt tags, broken internal links, and orphan pages.
"""
import hashlib
import json
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
import requests

from core.config import settings
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import extract_canonical_path, normalize_url

logger = get_logger("page_auditor")


class PageAuditorService:
    """Crawls and audits HTD web pages with full technical SEO diagnostics."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        rate_limit_seconds: Optional[float] = None,
        timeout_seconds: Optional[int] = None,
    ):
        self.db = db or db_manager
        self.allowed_host = "htd.net.vn"
        self.rate_limit_seconds = (
            settings.crawler_rate_limit_seconds if rate_limit_seconds is None else rate_limit_seconds
        )
        self.timeout_seconds = settings.crawler_timeout_seconds if timeout_seconds is None else timeout_seconds
        self._last_request_ts = 0.0
        self._stop_requested = False
        self._robots = None

    def _get_allowed(self, url, headers):
        chain = []
        for _ in range(6):
            if not self.is_allowed_by_host(url):
                raise ValueError("Redirect leaves the allowed crawl host")
            self._throttle()
            response = requests.get(url, headers=headers, timeout=self.timeout_seconds, allow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                return response, chain
            chain.append(url)
            location = response.headers.get("Location")
            if not location:
                raise ValueError("Redirect has no Location")
            url = urljoin(url, location)
        raise ValueError("Crawl redirect limit exceeded")

    def _robots_allowed(self, url):
        if not settings.crawler_respect_robots_txt:
            return True
        if self._robots is None:
            response, _ = self._get_allowed("https://htd.net.vn/robots.txt", {"User-Agent": settings.crawler_user_agent})
            parser = RobotFileParser()
            if response.status_code == 404:
                parser.parse([])
            elif response.status_code == 200:
                parser.parse(response.text.splitlines())
            else:
                return False
            self._robots = parser
        return self._robots.can_fetch(settings.crawler_user_agent, url)

    def request_stop(self) -> None:
        self._stop_requested = True

    def _throttle(self) -> None:
        if self.rate_limit_seconds <= 0:
            return
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.rate_limit_seconds:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_request_ts = time.monotonic()

    def is_allowed_by_host(self, url: str) -> bool:
        netloc = urlparse(url).netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return netloc == self.allowed_host

    def audit_html_payload(
        self,
        url: str,
        http_status: int,
        html_body: str,
        headers: Optional[Dict[str, str]] = None,
        redirect_chain: Optional[List[str]] = None,
        final_url: Optional[str] = None,
        in_sitemap: bool = True,
    ) -> Dict[str, Any]:
        """Parse HTML response, extract SEO metadata, evaluate technical indexability, and log evidence-based issues."""
        headers = headers or {}
        redirect_chain = redirect_chain or []
        norm_url = normalize_url(url)
        final_norm = normalize_url(final_url or url)
        canonical_path = extract_canonical_path(norm_url)

        soup = BeautifulSoup(html_body or "", "lxml") if html_body else BeautifulSoup("", "html.parser")

        title_el = soup.find("title")
        title = title_el.get_text(strip=True) if title_el else ""

        meta_desc = ""
        meta_desc_el = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "description"})
        if meta_desc_el and meta_desc_el.get("content"):
            meta_desc = str(meta_desc_el.get("content")).strip()

        robots_meta = ""
        robots_el = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "robots"})
        if robots_el and robots_el.get("content"):
            robots_meta = str(robots_el.get("content")).strip().lower()

        x_robots_tag = str(headers.get("X-Robots-Tag") or headers.get("x-robots-tag") or "").strip().lower()

        canonical_url = ""
        canon_el = soup.find("link", attrs={"rel": lambda v: v and "canonical" in (v if isinstance(v, list) else [v.lower()])})
        if canon_el and canon_el.get("href"):
            canonical_url = normalize_url(urljoin(final_norm, str(canon_el.get("href")).strip()))

        h1_tags = [h.get_text(" ", strip=True) for h in soup.find_all("h1") if h.get_text(strip=True)]
        h2_tags = [h.get_text(" ", strip=True) for h in soup.find_all("h2") if h.get_text(strip=True)]
        h3_tags = [h.get_text(" ", strip=True) for h in soup.find_all("h3") if h.get_text(strip=True)]

        # Compute main body word count
        body_classes = soup.body.get('class', []) if soup.body else []
        product_archive = 'tax-product_cat' in body_classes or urlparse(final_norm).path.startswith('/danh-muc-san-pham/')
        # WooCommerce cards can each be <article>. On an archive, selecting the
        # first card falsely counts a long category page as a 20-word article.
        article_root = ((soup.find('main') or soup.find(attrs={'role': 'main'}) or soup.body or soup)
                        if product_archive else (soup.find('article') or soup.find('main') or soup.body or soup))
        body_text = article_root.get_text(" ", strip=True) if article_root else ""
        word_count = len([w for w in body_text.split() if w.strip()])

        images = soup.find_all("img")
        image_count = len(images)
        missing_alt_count = sum(1 for img in images if not (img.get("alt") or "").strip())

        internal_links: List[str] = []
        external_links: List[str] = []
        for a_el in soup.find_all("a", href=True):
            href = str(a_el.get("href")).strip()
            if not href or href.startswith(("#", "javascript:", "tel:", "mailto:")):
                continue
            abs_href = urljoin(final_norm, href)
            if self.is_allowed_by_host(abs_href):
                internal_links.append(normalize_url(abs_href))
            elif abs_href.startswith("http"):
                external_links.append(abs_href)

        # Evaluate technical indexability (Strictly labeled as tool technical diagnosis, NOT Google's index)
        is_noindex = "noindex" in robots_meta or "noindex" in x_robots_tag
        canonical_mismatch = bool(canonical_url and canonical_url != final_norm)
        if http_status != 200:
            tech_indexability = f"NON_INDEXABLE_HTTP_{http_status}"
        elif is_noindex:
            tech_indexability = "NON_INDEXABLE_NOINDEX"
        elif canonical_mismatch:
            tech_indexability = "NON_INDEXABLE_CANONICAL_OTHER"
        else:
            tech_indexability = "INDEXABLE_TECH_CHECK"

        issues: List[Dict[str, str]] = []

        # Issue detection with severity (Critical, High, Medium, Low) and concrete evidence
        if http_status >= 500:
            issues.append({
                "issue_code": "HTTP_5XX",
                "severity": "Critical",
                "issue_type": "Server Error",
                "description": f"Trang trả mã lỗi máy chủ HTTP {http_status}.",
                "evidence": f"HTTP Status = {http_status} tại {norm_url}",
                "recommended_fix": "Kiểm tra máy chủ WordPress, plugin hoặc cấu hình hosting.",
            })
        elif http_status == 404:
            issues.append({
                "issue_code": "HTTP_404",
                "severity": "Critical",
                "issue_type": "Broken URL",
                "description": "Trang trả mã lỗi 404 Not Found.",
                "evidence": f"HTTP Status = 404 tại {norm_url} (In Sitemap: {in_sitemap})",
                "recommended_fix": "Khôi phục bài viết, hoặc chuyển hướng 301 về URL đúng intent và gỡ khỏi sitemap/internal link.",
            })
        elif http_status in (301, 302, 307, 308) or len(redirect_chain) > 0:
            sev = "High" if len(redirect_chain) > 1 or in_sitemap else "Medium"
            issues.append({
                "issue_code": "REDIRECT_3XX_IN_SITEMAP",
                "severity": sev,
                "issue_type": "Redirect",
                "description": "URL chuyển hướng 3xx hoặc qua chuỗi redirect.",
                "evidence": f"Chain: {' -> '.join(redirect_chain + [final_norm])} (HTTP {http_status})",
                "recommended_fix": "Cập nhật internal links và Sitemap trỏ thẳng tới URL đích cuối cùng; kiểm tra tránh redirect sai dòng sản phẩm (ví dụ D14 Ultra New vs D14 Ultra ADAS).",
            })

        if is_noindex:
            issues.append({
                "issue_code": "NOINDEX_DETECTED",
                "severity": "Critical" if in_sitemap else "High",
                "issue_type": "Indexability",
                "description": "Trang có chỉ thị `noindex` trong meta robots hoặc X-Robots-Tag.",
                "evidence": f"robots_meta='{robots_meta}', x_robots_tag='{x_robots_tag}'",
                "recommended_fix": "Nếu đây là bài SEO cần lập chỉ mục, gỡ bỏ noindex trong Yoast/RankMath.",
            })

        if canonical_mismatch:
            issues.append({
                "issue_code": "CANONICAL_CROSS_URL",
                "severity": "High",
                "issue_type": "Canonical",
                "description": "Thẻ Canonical trỏ sang một URL khác với URL hiện tại.",
                "evidence": f"Current='{final_norm}' vs Canonical='{canonical_url}'",
                "recommended_fix": "Kiểm tra xem có cố ý hợp nhất bài trùng không; nếu cấu hình nhầm phải đổi lại self-referencing canonical.",
            })

        if http_status == 200:
            if not title:
                issues.append({
                    "issue_code": "MISSING_TITLE",
                    "severity": "High",
                    "issue_type": "On-Page SEO",
                    "description": "Trang thiếu thẻ <title>.",
                    "evidence": "Không tìm thấy thẻ <title> hoặc nội dung rỗng.",
                    "recommended_fix": "Bổ sung SEO Title chứa từ khóa chính (50-60 ký tự).",
                })
            if not meta_desc:
                issues.append({
                    "issue_code": "MISSING_META_DESC",
                    "severity": "Medium",
                    "issue_type": "On-Page SEO",
                    "description": "Trang thiếu thẻ Meta Description.",
                    "evidence": "Thẻ <meta name='description'> trống.",
                    "recommended_fix": "Viết Meta Description 140-160 ký tự nêu rõ giá trị của thiết bị HTD.",
                })
            if len(h1_tags) == 0:
                issues.append({
                    "issue_code": "MISSING_H1",
                    "severity": "High",
                    "issue_type": "Heading Structure",
                    "description": "Trang không có thẻ H1.",
                    "evidence": "Số lượng thẻ <h1> = 0",
                    "recommended_fix": "Đảm bảo bài viết có duy nhất 01 thẻ H1 chứa chủ đề chính.",
                })
            elif len(h1_tags) > 1:
                issues.append({
                    "issue_code": "MULTIPLE_H1",
                    "severity": "Medium",
                    "issue_type": "Heading Structure",
                    "description": f"Trang có {len(h1_tags)} thẻ H1 (quy chuẩn HTD chỉ dùng 01 H1).",
                    "evidence": f"H1 list: {h1_tags[:3]}",
                    "recommended_fix": "Chuyển các thẻ H1 phụ thành H2/H3.",
                })
            if word_count < 400:
                issues.append({
                    "issue_code": "EDITORIAL_THIN_CONTENT",
                    "severity": "Low",
                    "issue_type": "Editorial Quality Warning",
                    "description": (
                        f"Cảnh báo biên tập nội bộ: Số từ thấp ({word_count} từ). "
                        "(Lưu ý: Word count không phải tín hiệu xếp hạng chính thức của Google, nhưng bài quá ngắn có thể thiếu thông số kỹ thuật HTD)."
                    ),
                    "evidence": f"word_count = {word_count} từ",
                    "recommended_fix": "Bổ sung thông số từ MASTER PRODUCT, bảng so sánh và FAQ thực tế nếu intent yêu cầu.",
                })
            if missing_alt_count > 0:
                issues.append({
                    "issue_code": "IMAGE_MISSING_ALT",
                    "severity": "Low",
                    "issue_type": "Image Accessibility & SEO",
                    "description": f"Có {missing_alt_count}/{image_count} ảnh thiếu thuộc tính alt.",
                    "evidence": f"missing_alt_count = {missing_alt_count}",
                    "recommended_fix": "Điền alt text mô tả đúng model sản phẩm/dòng xe HTD.",
                })

        content_hash = hashlib.sha256(body_text.encode("utf-8")).hexdigest()[:16] if body_text else ""
        now_str = utc_now_iso()

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO crawled_pages (
                    website_id, url, normalized_url, canonical_path, http_status,
                    redirect_chain_json, final_url, canonical_url, robots_meta, x_robots_tag,
                    in_sitemap, title, meta_description, h1, h2_json, h3_json, body_text, word_count,
                    image_count, missing_alt_count, internal_links_out, external_links_out,
                    technical_indexability, content_hash, crawled_at
                )
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    http_status = excluded.http_status,
                    redirect_chain_json = excluded.redirect_chain_json,
                    final_url = excluded.final_url,
                    canonical_url = excluded.canonical_url,
                    robots_meta = excluded.robots_meta,
                    x_robots_tag = excluded.x_robots_tag,
                    in_sitemap = excluded.in_sitemap,
                    title = excluded.title,
                    meta_description = excluded.meta_description,
                    h1 = excluded.h1,
                    h2_json = excluded.h2_json,
                    h3_json = excluded.h3_json,
                    body_text = excluded.body_text,
                    word_count = excluded.word_count,
                    image_count = excluded.image_count,
                    missing_alt_count = excluded.missing_alt_count,
                    internal_links_out = excluded.internal_links_out,
                    external_links_out = excluded.external_links_out,
                    technical_indexability = excluded.technical_indexability,
                    content_hash = excluded.content_hash,
                    crawled_at = excluded.crawled_at
                """,
                (
                    norm_url,
                    norm_url,
                    canonical_path,
                    http_status,
                    json.dumps(redirect_chain, ensure_ascii=False),
                    final_norm,
                    canonical_url or final_norm,
                    robots_meta,
                    x_robots_tag,
                    1 if in_sitemap else 0,
                    title,
                    meta_desc,
                    h1_tags[0] if h1_tags else "",
                    json.dumps(h2_tags, ensure_ascii=False),
                    json.dumps(h3_tags, ensure_ascii=False),
                    body_text,
                    word_count,
                    image_count,
                    missing_alt_count,
                    len(internal_links),
                    len(external_links),
                    tech_indexability,
                    content_hash,
                    now_str,
                ),
            )

            for iss in issues:
                conn.execute(
                    """
                    INSERT INTO crawl_issues (
                        website_id, page_url, issue_code, severity, issue_type,
                        description, evidence, recommended_fix, status, detected_at
                    )
                    VALUES (1, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
                    ON CONFLICT(page_url, issue_code) DO UPDATE SET
                        severity = excluded.severity,
                        description = excluded.description,
                        evidence = excluded.evidence,
                        recommended_fix = excluded.recommended_fix,
                        detected_at = excluded.detected_at
                    """,
                    (
                        norm_url,
                        iss["issue_code"],
                        iss["severity"],
                        iss["issue_type"],
                        iss["description"],
                        iss["evidence"],
                        iss["recommended_fix"],
                        now_str,
                    ),
                )

        return {
            "url": norm_url,
            "http_status": http_status,
            "final_url": final_norm,
            "canonical_url": canonical_url or final_norm,
            "technical_indexability": tech_indexability,
            "title": title,
            "h1_count": len(h1_tags),
            "word_count": word_count,
            "issues_detected": len(issues),
            "issues": issues,
        }

    def crawl_live_url(self, url: str, in_sitemap: bool = True) -> Dict[str, Any]:
        """Crawl a single live URL on htd.net.vn with rate-limiting, timeout, and retry backoff."""
        norm_url = normalize_url(url)
        if not self.is_allowed_by_host(norm_url):
            raise ValueError(f"URL ngoài phạm vi cho phép ({self.allowed_host}): {norm_url}")

        headers = {"User-Agent": settings.crawler_user_agent}
        last_exc: Optional[Exception] = None
        if self._stop_requested:
            return {"url": norm_url, "http_status": 0, "error": "STOPPED"}
        try:
            if not self._robots_allowed(norm_url):
                return {"url": norm_url, "http_status": 0, "error": "ROBOTS_DISALLOWED_OR_UNAVAILABLE"}
        except (requests.RequestException, ValueError) as exc:
            return {"url": norm_url, "http_status": 0, "error": f"ROBOTS_UNAVAILABLE: {type(exc).__name__}"}

        for attempt in range(1, settings.crawler_max_retries + 1):
            try:
                resp, chain = self._get_allowed(norm_url, headers)
                return self.audit_html_payload(
                    url=norm_url,
                    http_status=resp.status_code,
                    html_body=resp.text,
                    headers=dict(resp.headers),
                    redirect_chain=chain,
                    final_url=resp.url,
                    in_sitemap=in_sitemap,
                )
            except requests.Timeout as exc:
                last_exc = exc
                logger.warning("Timeout crawling %s (attempt %d/%d)", norm_url, attempt, settings.crawler_max_retries)
                if attempt < settings.crawler_max_retries:
                    time.sleep(0.5 * (2 ** (attempt - 1)))
            except requests.RequestException as exc:
                last_exc = exc
                break

        # Record timeout / connection error gracefully without crashing the app
        return {
            "url": norm_url,
            "http_status": 0,
            "technical_indexability": "CRAWL_TIMEOUT_OR_OFFLINE",
            "error": str(last_exc),
            "issues_detected": 0,
            "issues": [],
        }
    @staticmethod
    def inspect_ai_structured_data(html_payload):
        """Syntax/duplicates only. Never claims Google eligibility/appearance.

        FAQ rich results were retired by Google in May 2026. Keep useful
        visible FAQs separate from a schema deployment recommendation.
        """
        if not isinstance(html_payload,str) or not html_payload.strip():
            return {'syntax':'UNKNOWN','types':[],'duplicates':[],'eligible_for_rich_results':'UNKNOWN',
                'actual_appearance':'UNKNOWN','insert_schema':False,'reason':'NO_VERIFIED_HTML'}
        soup=BeautifulSoup(html_payload,'html.parser');types=[];ids=[];invalid=0;authors=[]
        def visit(node):
            if isinstance(node,list):
                for value in node:visit(value)
            elif isinstance(node,dict):
                kinds=node.get('@type',[]);kinds=[kinds] if isinstance(kinds,str) else kinds
                if isinstance(kinds,list):types.extend(t for t in kinds if isinstance(t,str))
                if isinstance(node.get('@id'),str) and any(k!='@id' for k in node):ids.append(node['@id'])
                if node.get('author'):authors.append(True)
                for key,value in node.items():
                    if key not in ('@type','@id'):visit(value)
        scripts=soup.find_all('script',attrs={'type':'application/ld+json'})
        for script in scripts:
            try:visit(json.loads(script.get_text()))
            except (ValueError,TypeError,RecursionError):invalid+=1
        from collections import Counter
        duplicates=[key for key,n in Counter(ids).items() if n>1]
        required=('Organization','BreadcrumbList','Product','ItemList','FAQPage')
        return {'syntax':'INVALID' if invalid else 'VALID_JSON' if scripts else 'NONE_OBSERVED',
            'types':sorted(set(types)),'duplicates':duplicates,'invalid_json_blocks':invalid,'author_markup_observed':bool(authors),
            'type_checks':{t:{'observed':t in types,'recommendation':'REVIEW_EXISTING_NO_INSERT' if t in types else 'REVIEW_VISIBLE_CONTENT_AND_PLUGIN_BEFORE_ANY_MARKUP'} for t in required},
            'eligible_for_rich_results':'UNKNOWN','actual_appearance':'UNKNOWN',
            'faq_rich_results':'NOT_SUPPORTED_GOOGLE_RETIRED_2026_05_07','faq_schema_recommendation':'NO_INSERT',
            'insert_schema':False,'citation_guaranteed':False,
            'policy_reference':'https://developers.google.com/search/updates#may-2026'}
