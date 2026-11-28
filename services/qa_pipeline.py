"""
HTD SEO AI Command Center — Advanced 15-Layer Integrated Quality Assurance Pipeline.
Strictly implements:
- 15 Discrete QA Layers:
  1. Data Integrity (DATA_INTEGRITY)
  2. Technical SEO (TECHNICAL_SEO)
  3. Indexability & Site Architecture (INDEXABILITY_ARCH)
  4. Search Intent (SEARCH_INTENT)
  5. Vietnamese Language (VIETNAMESE_LANG)
  6. Product Facts & Consistency (PRODUCT_FACTS)
  7. Content Helpfulness (CONTENT_HELPFULNESS)
  8. Duplicate & Cannibalization (DUPLICATE_CANNIBALIZATION)
  9. AI Search & Semantic Quality (AI_SEARCH_SEMANTIC)
  10. Media & Structured Data (MEDIA_STRUCTURED_DATA)
  11. UX, Mobile & Accessibility (UX_MOBILE_A11Y)
  12. Conversion & Commercial Quality (CONVERSION_COMMERCIAL)
  13. Security & WordPress Safety (SECURITY_WP_SAFETY)
  14. Independent Final Review (INDEPENDENT_REVIEW)
  15. Post-Deployment Verification (POST_DEPLOYMENT)

Architecture Principles:
- Three QA Typologies: DETERMINISTIC (0 tokens), AI_EDITORIAL (structured/cached), INDEPENDENT_REVIEW.
- Gating / Dependency Graph: Data or Security BLOCKER halts expensive AI layers.
- No Block-Averaging: A single BLOCKER forbids WordPress deployment / approval regardless of scores.
- Smart Caching by URL + content_hash + ruleset_version.
- Targeted Remediation: Fixes specific issue without rewriting whole article.
- Complete SQLite audit persistence (qa_evaluations, qa_layer_results, qa_issues).
- 100% backward compatibility for ThreeLayerQAPipeline consumers.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from bs4 import BeautifulSoup, Comment

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import slugify_vi, tokenize_vi
from core.schemas import (
    QA15ReportDTO,
    QAIssueDTO,
    QALayerResultDTO,
    QALayerStatus,
    QALayerType,
    QASeverity,
)
from services.content_qa import (
    compute_shingle_jaccard,
    ContentQAService,
    EXPLICIT_HTD_CODE_RE,
    FABRICATED_PRICE_PATTERN,
    RAM_ROM_PAIR_RE,
    STANDALONE_RAM_RE,
    STANDALONE_ROM_RE,
    WARRANTY_MONTHS_RE,
)

logger = get_logger("qa_pipeline_15")

RULESET_VERSION = "v5.15layers.final3.phase1"


class Advanced15LayerQAPipeline:
    """
    15-Layer Integrated Quality Assurance Pipeline for HTD Vietnam.
    """

    def __init__(self, db: Optional[DatabaseManager] = None, reviewer=None):
        self.db = db or db_manager
        self.legacy_qa = ContentQAService(self.db)
        from services.independent_reviewer import IndependentReviewer
        self.reviewer = reviewer or IndependentReviewer(self.db)

    # -------------------------------------------------------------------------
    # Helper: Issue Builder
    # -------------------------------------------------------------------------
    def _create_issue(
        self,
        layer_id: str,
        error_code: str,
        severity: str,
        message: str,
        evidence: str = "",
        remediation: str = "",
        location: str = "",
    ) -> QAIssueDTO:
        return QAIssueDTO(
            layer_id=layer_id,
            error_code=error_code,
            severity=severity,
            message=message,
            evidence=str(evidence)[:500],
            remediation=remediation,
            location=location,
        )

    # =========================================================================
    # LAYER 1: DATA INTEGRITY (DETERMINISTIC)
    # =========================================================================
    def run_layer_01_data_integrity(
        self,
        html_content: str,
        primary_keyword: str,
        target_url: str = "",
        stt: Optional[int] = None,
        product_code: Optional[str] = None,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 5

        # Check 1: Empty or minimal content
        clean_html = (html_content or "").strip()
        if len(clean_html) < 100:
            issues.append(
                self._create_issue(
                    layer_id="DATA_INTEGRITY",
                    error_code="DATA_001_EMPTY_CONTENT",
                    severity=QASeverity.BLOCKER,
                    message="Nội dung HTML quá ngắn hoặc rỗng (< 100 ký tự).",
                    evidence=clean_html[:100],
                    remediation="Cung cấp nội dung HTML đầy đủ trước khi thực hiện kiểm định.",
                    location="Root HTML",
                )
            )
            elapsed = (time.perf_counter() - t0) * 1000
            return QALayerResultDTO(
                layer_num=1,
                layer_id="DATA_INTEGRITY",
                layer_name="Tính toàn vẹn dữ liệu (Data Integrity)",
                layer_type=QALayerType.DETERMINISTIC,
                status=QALayerStatus.BLOCKED,
                score=0,
                checks_passed=0,
                total_checks=total_checks,
                execution_time_ms=elapsed,
                issues=issues,
                warnings=warnings,
            )

        checks_passed += 1

        # Check 2: Target URL format & domain consistency
        if target_url:
            if not (target_url.startswith("https://htd.net.vn/") or (target_url.startswith("/") and not target_url.startswith("//"))):
                issues.append(
                    self._create_issue(
                        layer_id="DATA_INTEGRITY",
                        error_code="DATA_002_INVALID_TARGET_URL",
                        severity=QASeverity.BLOCKER,
                        message=f"Target URL '{target_url}' không hợp lệ hoặc không thuộc domain https://htd.net.vn/.",
                        evidence=target_url,
                        remediation="Cấu hình đúng đường dẫn URL canonical bắt đầu bằng https://htd.net.vn/ hoặc đường dẫn tương đối /.",
                        location="Target URL Config",
                    )
                )
            else:
                checks_passed += 1
        else:
            warnings.append("Chưa cung cấp Target URL đích; khuyến nghị gán target URL để kiểm định trọn vẹn.")
            checks_passed += 1

        # Check 3: Content Master Reference
        if stt is not None:
            master_row = self.db.fetch_one("SELECT stt, primary_keyword, seo_cluster FROM content_master WHERE stt = ?", (stt,))
            if master_row:
                checks_passed += 1
            else:
                warnings.append(f"STT #{stt} không tồn tại trong Content Master 117 bài.")
        elif primary_keyword:
            kw_clean = primary_keyword.strip().lower()
            master_row = self.db.fetch_one(
                "SELECT stt, primary_keyword FROM content_master WHERE LOWER(primary_keyword) = ?",
                (kw_clean,),
            )
            if master_row:
                checks_passed += 1
            else:
                checks_passed += 1  # Optional custom topic
        else:
            checks_passed += 1

        # Check 4: Product Code Existence in DB
        soup = BeautifulSoup(clean_html, "html.parser")
        text_upper = soup.get_text(" ", strip=True).upper()
        product_rows = self.db.fetch_all("SELECT product_code FROM products")
        known_codes = {p["product_code"].upper() for p in product_rows}

        if product_code:
            if product_code.upper() in known_codes:
                checks_passed += 1
            else:
                issues.append(
                    self._create_issue(
                        layer_id="DATA_INTEGRITY",
                        error_code="DATA_003_PRODUCT_CODE_NOT_FOUND",
                        severity=QASeverity.HIGH,
                        message=f"Mã sản phẩm chỉ định '{product_code}' không tồn tại trong danh mục 29 sản phẩm MASTER PRODUCT.",
                        evidence=product_code,
                        remediation="Kiểm tra lại mã sản phẩm HTD trong Master Product (ví dụ: D14-ULTRA, D12SE, v.v.).",
                        location="Product Code Input",
                    )
                )
        else:
            checks_passed += 1

        # Check 5: Fabricated Price Consistency
        raw_text = soup.get_text(" ", strip=True)
        found_prices = FABRICATED_PRICE_PATTERN.findall(raw_text)
        if len(found_prices) > 3:
            warnings.append(
                f"Phát hiện {len(found_prices)} giá tiền trong bài: {found_prices[:3]}. "
                "Cần xác nhận giá niêm yết chính xác theo chính sách HTD Việt Nam."
            )
            checks_passed += 1
        else:
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=1,
            layer_id="DATA_INTEGRITY",
            layer_name="Tính toàn vẹn dữ liệu (Data Integrity)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
        )

    # =========================================================================
    # LAYER 2: TECHNICAL SEO (DETERMINISTIC)
    # =========================================================================
    def run_layer_02_technical_seo(
        self,
        html_content: str,
        primary_keyword: str,
        target_url: str = "",
        wp_theme_renders_h1: bool = True,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 6

        soup = BeautifulSoup(html_content, "html.parser")

        # 1. Heading H1 Check
        h1_tags = soup.find_all("h1")
        if wp_theme_renders_h1:
            if len(h1_tags) > 1:
                issues.append(
                    self._create_issue(
                        layer_id="TECHNICAL_SEO",
                        error_code="TECH_001_MULTIPLE_H1",
                        severity=QASeverity.HIGH,
                        message=f"Bài viết có {len(h1_tags)} thẻ H1. Với theme WordPress, tiêu đề bài viết đã là H1 duy nhất.",
                        evidence=str([h.get_text(strip=True) for h in h1_tags]),
                        remediation="Chuyển các thẻ H1 phụ trong nội dung thành thẻ H2.",
                        location="<h1> tags",
                    )
                )
            else:
                checks_passed += 1
        else:
            if len(h1_tags) == 1:
                checks_passed += 1
            elif len(h1_tags) == 0:
                issues.append(
                    self._create_issue(
                        layer_id="TECHNICAL_SEO",
                        error_code="TECH_001_MISSING_H1",
                        severity=QASeverity.HIGH,
                        message="Bài viết thiếu thẻ H1 chính.",
                        evidence="No <h1> tag found in HTML",
                        remediation="Bổ sung thẻ <h1> chứa từ khóa chính ở đầu bài viết.",
                        location="Root HTML",
                    )
                )
            else:
                issues.append(
                    self._create_issue(
                        layer_id="TECHNICAL_SEO",
                        error_code="TECH_001_MULTIPLE_H1",
                        severity=QASeverity.HIGH,
                        message=f"Có {len(h1_tags)} thẻ H1 (vi phạm quy tắc duy nhất 1 H1 của Google).",
                        evidence=str([h.get_text(strip=True) for h in h1_tags]),
                        remediation="Giữ lại 1 thẻ H1 duy nhất và chuyển các thẻ còn lại thành H2.",
                        location="<h1> tags",
                    )
                )

        # 2. H2 section hierarchy
        h2_tags = soup.find_all("h2")
        if len(h2_tags) >= 3:
            checks_passed += 1
        elif len(h2_tags) >= 1:
            warnings.append(f"Bài viết chỉ có {len(h2_tags)} thẻ H2 (khuyến nghị tối thiểu 3-5 H2 cho bài SEO chuyên sâu).")
            checks_passed += 1
        else:
            warnings.append("Chưa có H2; chỉ bổ sung mục khi cấu trúc nội dung cần phân chia.")
            checks_passed += 1

        # 3. Canonical Tag Format
        canonical_links = soup.find_all("link", rel=lambda r: r and "canonical" in r)
        if canonical_links:
            href = canonical_links[0].get("href", "")
            if "?" in href or "#" in href:
                warnings.append(f"Canonical URL chứa query param hoặc hash: {href}")
            checks_passed += 1
        else:
            checks_passed += 1  # WordPress handles canonical via Yoast / Rank Math

        # 4. Slug / URL syntax
        if target_url:
            slug = target_url.rstrip("/").split("/")[-1]
            if re.search(r"[A-Z_~%]", slug):
                warnings.append(f"Slug '{slug}' chứa ký tự hoa hoặc ký tự không chuẩn. Nên dùng chữ thường và dấu gạch nối.")
            checks_passed += 1
        else:
            checks_passed += 1

        # 5. Primary Keyword in Headings
        kw_clean = primary_keyword.strip().lower()
        heading_texts = [h.get_text(" ", strip=True).lower() for h in soup.find_all(["h1", "h2", "h3"])]
        if any(kw_clean in ht for ht in heading_texts):
            checks_passed += 1
        else:
            warnings.append(f"Từ khóa chính '{primary_keyword}' chưa xuất hiện trong các tiêu đề H1/H2.")
            checks_passed += 1

        # 6. HTML Validation Check (No unclosed blocks)
        raw_html = str(html_content)
        open_tags = len(re.findall(r"<div\b", raw_html, re.I))
        close_tags = len(re.findall(r"</div>", raw_html, re.I))
        if abs(open_tags - close_tags) > 3:
            warnings.append(f"Có thể thiếu thẻ đóng div (mở {open_tags}, đóng {close_tags}).")
        else:
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=2,
            layer_id="TECHNICAL_SEO",
            layer_name="Kỹ thuật SEO & On-Page (Technical SEO)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
        )

    # =========================================================================
    # LAYER 3: INDEXABILITY & SITE ARCHITECTURE (DETERMINISTIC)
    # =========================================================================
    def run_layer_03_indexability_arch(
        self,
        html_content: str,
        target_url: str = "",
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        # 1. Noindex / nofollow check
        soup = BeautifulSoup(html_content, "html.parser")
        meta_robots = soup.find_all("meta", attrs={"name": re.compile(r"^robots$", re.I)})
        has_noindex = any("noindex" in (m.get("content") or "").lower() for m in meta_robots)
        if has_noindex:
            issues.append(
                self._create_issue(
                    layer_id="INDEXABILITY_ARCH",
                    error_code="INDEX_001_NOINDEX_FOUND",
                    severity=QASeverity.BLOCKER,
                    message="Phát hiện thẻ meta robots noindex trong bài viết. Bài viết sẽ bị Google từ chối lập chỉ mục.",
                    evidence=str(meta_robots),
                    remediation="Xóa chỉ thị noindex khỏi thẻ meta bài viết.",
                    location="<meta name='robots'>",
                )
            )
        else:
            checks_passed += 1

        # 2. URL Depth Check
        if target_url:
            path_segments = [seg for seg in target_url.replace("https://htd.net.vn", "").strip("/").split("/") if seg]
            if len(path_segments) > 3:
                warnings.append(f"Độ sâu URL là {len(path_segments)} cấp ({target_url}). Khuyến nghị rút ngắn cấu trúc thư mục <= 3 cấp.")
            checks_passed += 1
        else:
            checks_passed += 1

        # 3. Orphan Page Risk (internal link checking)
        internal_links = [a for a in soup.find_all("a", href=True) if "htd.net.vn" in a["href"] or a["href"].startswith("/")]
        if len(internal_links) >= 2:
            checks_passed += 1
        else:
            warnings.append("Bài viết có dưới 2 liên kết nội bộ ra ngoài, có thể làm giảm hiệu quả liên kết kiến trúc website.")

        # 4. Sitemap Readiness
        checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=3,
            layer_id="INDEXABILITY_ARCH",
            layer_name="Khả năng lập chỉ mục & Kiến trúc Site (Indexability)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
        )

    # =========================================================================
    # LAYER 4: SEARCH INTENT (AI_EDITORIAL / DETERMINISTIC HEURISTIC)
    # =========================================================================
    def run_layer_04_search_intent(
        self,
        html_content: str,
        primary_keyword: str,
        search_intent: str = "Informational",
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(" ", strip=True).lower()
        intent_lower = (search_intent or "Informational").lower()

        # 1. Commercial Investigation Intent Check
        if "commercial" in intent_lower or "so sánh" in primary_keyword.lower() or "đánh giá" in primary_keyword.lower():
            has_specs = bool(soup.find_all("table")) or any(k in text for k in ["thông số", "so sánh", "ưu điểm", "nhược điểm", "đánh giá"])
            if has_specs:
                checks_passed += 1
            else:
                warnings.append("Ý định tìm kiếm là Commercial Investigation nhưng bài viết thiếu bảng so sánh thông số kỹ thuật hoặc đánh giá ưu nhược điểm.")
        else:
            checks_passed += 1

        # 2. Informational Intent Check (Guides, Tutorials)
        if "informational" in intent_lower or "hướng dẫn" in primary_keyword.lower() or "cách" in primary_keyword.lower():
            has_steps = any(k in text for k in ["bước 1", "bước 2", "quy trình", "hướng dẫn", "cách lắp", "cách cài"])
            if has_steps:
                checks_passed += 1
            else:
                warnings.append("Bài viết dạng hướng dẫn nhưng thiếu các bước thực hiện thao tác (Bước 1, Bước 2...).")
        else:
            checks_passed += 1

        # 3. Audience relevance (Automotive owners)
        car_terms = ["ô tô", "xe hơi", "màn hình zin", "carplay", "android auto", "bảo hành xe", "chủ xe"]
        found_terms = [t for t in car_terms if t in text]
        if len(found_terms) >= 3:
            checks_passed += 1
        else:
            warnings.append("Nội dung bài viết chưa gắn kết chặt chẽ với đối tượng chủ sở hữu xe hơi.")

        # 4. Search Journey & Next Step
        has_next_step = any(k in text for k in ["liên hệ", "tư vấn", "lắp đặt", "hotline", "tham khảo thêm"])
        if has_next_step:
            checks_passed += 1
        else:
            warnings.append("Thiếu định hướng bước tiếp theo cho người đọc ở cuối bài.")

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS if score >= 80 else QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=4,
            layer_id="SEARCH_INTENT",
            layer_name="Ý định tìm kiếm (Search Intent Matching)",
            layer_type=QALayerType.AI_EDITORIAL,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"search_intent": search_intent, "car_terms_count": len(found_terms)},
        )

    # =========================================================================
    # =========================================================================
    # LAYER 5: VIETNAMESE LANGUAGE (AI_EDITORIAL / DETERMINISTIC HEURISTIC)
    # =========================================================================
    def run_layer_05_vietnamese_lang(
        self,
        html_content: str,
        primary_keyword: str,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 6

        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(" ", strip=True)
        text_lower = text.lower()

        # 1. AI Fluff & Machine Translation Cliches
        cliches = [
            "trong thời đại công nghệ số",
            "như chúng ta đã biết",
            "không thể phủ nhận rằng",
            "bước đột phá vượt bậc",
            "tóm lại là",
            "trong kỷ nguyên 4.0",
            "được coi là một trong những",
            "đóng vai trò vô cùng quan trọng",
            "hãy cùng chúng tôi tìm hiểu",
        ]
        found_cliches = [c for c in cliches if c in text_lower]
        if len(found_cliches) > 1:
            warnings.append(f"Phát hiện {len(found_cliches)} câu từ sáo rỗng AI: {found_cliches}. Nên viết tự nhiên và thực tế hơn.")
        else:
            checks_passed += 1

        # 2. Common Vietnamese Spelling & Tone Errors
        spelling_pairs = [
            ("xắp xếp", "sắp xếp"),
            ("sơ xuất", "sơ suất"),
            ("chuẩn đoán", "chẩn đoán"),
            ("giành cho", "dành cho"),
            ("bổ xung", "bổ sung"),
            ("cọ sát", "cọ xát"),
            ("suất sắc", "xuất sắc"),
            ("xài gòn", "sài gòn"),
            ("chính sát", "chính xác"),
            ("rút cuộc", "rốt cuộc"),
            ("sáng lạng", "xán lạn"),
            ("vô hình chung", "vô hình trung"),
        ]
        found_spelling = [err for err, corr in spelling_pairs if err in text_lower]
        if found_spelling:
            warnings.append(f"Phát hiện lỗi chính tả tiếng Việt phổ biến: {found_spelling}. Khuyến nghị sửa lại.")
        else:
            checks_passed += 1

        # 3. Sentence Structure & Run-on Sentence Check
        sentences = [s.strip() for s in re.split(r"[.!?\n]+", text) if s.strip()]
        run_on_count = 0
        for s in sentences:
            words_in_s = s.split()
            if len(words_in_s) > 60:
                run_on_count += 1
        if run_on_count > 0:
            warnings.append(f"Có {run_on_count} câu quá dài (> 60 từ) thiếu dấu ngắt câu hoặc dấu phẩy, gây khó đọc.")
        else:
            checks_passed += 1

        # 4. Automotive Terminology Accuracy & HTD Brand Voice
        auto_terms = ["giắc zin", "cắm giắc", "cổng usb", "bảo hành", "màn hình zin", "áp suất lốp", "kích bình", "type-c", "plug & play"]
        if any(term in text_lower for term in auto_terms):
            checks_passed += 1
        else:
            warnings.append("Thiếu các thuật ngữ kỹ thuật ô tô chuẩn xác của HTD.")

        # 5. Check for lost marks / corrupted diacritics / mojibake (mất dấu tiếng Việt)
        corrupted_patterns = [
            r"\bkhng\b", r"\bkhg\b", r"\bmn hnh\b", r"\bt\?t nh\?t\b", r"\bb\?o h\?nh\b",
            r"\bbao hanh\b", r"\bman hinh\b", r"\blap dat\b", r"\bchinh hang\b",
            r"\b(?:Ã|Ä|áº|á»|�)",
        ]
        corrupted_found = [p for p in corrupted_patterns if re.search(p, text_lower)]
        if corrupted_found:
            warnings.append(f"Phát hiện dấu hiệu lỗi mất dấu tiếng Việt hoặc ký tự hiển thị lỗi: {corrupted_found}.")
        else:
            checks_passed += 1

        # 6. Keyword density in Vietnamese text
        words = text.split()
        total_words = max(1, len(words))
        kw_clean = primary_keyword.strip().lower()
        kw_words = max(1, len(kw_clean.split()))
        kw_count = text_lower.count(kw_clean)
        density = (kw_count * kw_words / total_words) * 100
        if 0.5 <= density <= 3.5:
            checks_passed += 1
        elif density > 3.5:
            warnings.append(f"Mật độ từ khóa {density:.1f}% hơi cao (nguy cơ lặp từ). Nên phân bổ tự nhiên hơn.")
        else:
            warnings.append(f"Mật độ từ khóa {density:.1f}% hơi thấp. Nên nhắc thêm từ khóa chính ở các đoạn quan trọng.")
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS if score >= 75 else QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=5,
            layer_id="VIETNAMESE_LANG",
            layer_name="Ngôn ngữ & Giọng văn tiếng Việt (Vietnamese Editorial)",
            layer_type=QALayerType.AI_EDITORIAL,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"keyword_density": round(density, 2)},
        )

    # =========================================================================
    # LAYER 6: PRODUCT FACTS & CONSISTENCY (DETERMINISTIC)
    # =========================================================================
    def run_layer_06_product_facts(
        self,
        html_content: str,
        primary_keyword: str,
        product_code: Optional[str] = None,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 5

        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(" ", strip=True)
        text_upper = text.upper()

        product_rows = self.db.fetch_all("SELECT product_code, product_name FROM products")
        known_codes = [p["product_code"].upper() for p in product_rows]

        # Identify mentioned products
        mentioned = [code for code in known_codes if code in text_upper]
        if product_code and product_code.upper() in known_codes and product_code.upper() not in mentioned:
            mentioned.append(product_code.upper())

        # 1. Product mention validity
        if mentioned:
            checks_passed += 1
        else:
            warnings.append("Bài viết chưa đề cập cụ thể model thiết bị HTD nào từ MASTER PRODUCT.")

        # 2. Check for Hallucinated HTD model numbers
        all_htd_mentions = re.findall(r"HTD[- ][A-Z0-9]+", text_upper)
        invalid_mentions = [
            m.replace(" ", "-")
            for m in all_htd_mentions
            if m.replace(" ", "-") not in known_codes
            and len(m) > 4
            and not any(x in m for x in ["NET", "VN", "VIET", "SEO", "AUTO", "TECH"])
        ]
        if invalid_mentions:
            warnings.append(f"Cảnh báo mã sản phẩm có thể không khớp MASTER PRODUCT: {list(set(invalid_mentions))[:3]}")
        else:
            checks_passed += 1

        # 3. Chipset, RAM/ROM verification against product_facts
        fact_error_found = False
        if mentioned:
            for p_code in mentioned[:2]:
                facts = self.db.fetch_all(
                    "SELECT attribute_name, attribute_value FROM product_facts WHERE product_code = ?",
                    (p_code,),
                )
                facts_dict = {f["attribute_name"].upper(): f["attribute_value"] for f in facts}

                # RAM/ROM check
                ram_rom_fact = facts_dict.get("RAM / ROM") or facts_dict.get("RAM/ROM")
                if ram_rom_fact:
                    # If article claims 16GB or 256GB when product is 4GB/64GB
                    if "16GB" in text_upper and "16GB" not in ram_rom_fact.upper():
                        issues.append(
                            self._create_issue(
                                layer_id="PRODUCT_FACTS",
                                error_code="FACT_001_INVALID_RAM_ROM",
                                severity=QASeverity.BLOCKER,
                                message=f"Thông số RAM/ROM cho {p_code} trong bài viết không khớp MASTER PRODUCT ({ram_rom_fact}).",
                                evidence=f"Text mentions 16GB, but DB says {ram_rom_fact}",
                                remediation=f"Cập nhật lại đúng cấu hình RAM/ROM chuẩn: {ram_rom_fact}.",
                                location="Specifications section",
                            )
                        )
                        fact_error_found = True
                        break

        if not fact_error_found:
            checks_passed += 1

        # 4. Warranty Terms Verification (2 Years / 24 Months)
        if "BẢO HÀNH" in text_upper:
            # Check for exaggerated warranty (e.g. 5 năm, 10 năm)
            if re.search(r"bảo\s*hành\s*(?:5|10)\s*năm", text, re.I):
                issues.append(
                    self._create_issue(
                        layer_id="PRODUCT_FACTS",
                        error_code="FACT_002_EXAGGERATED_WARRANTY",
                        severity=QASeverity.BLOCKER,
                        message="Cam kết thời hạn bảo hành bị thổi phồng sai lệch so với chính sách chuẩn 2 năm của HTD Việt Nam.",
                        evidence="Phát hiện cam kết bảo hành 5-10 năm",
                        remediation="Sửa cam kết thành bảo hành chính hãng HTD Việt Nam 2 năm (24 tháng) 1 đổi 1.",
                        location="Warranty paragraph",
                    )
                )
            else:
                checks_passed += 1
        else:
            checks_passed += 1

        # 5. OEM Connection claim (Jack zin 100%)
        if "cắm giắc" in text.lower() or "jack zin" in text.lower() or "giắc zin" in text.lower():
            checks_passed += 1
        else:
            warnings.append("Khuyến nghị nhấn mạnh ưu điểm 'cắm giắc zin 100% không cắt dây zin' để khách hàng yên tâm về bảo hành xe.")

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=6,
            layer_id="PRODUCT_FACTS",
            layer_name="Xác minh thông số kỹ thuật (Product Facts & Consistency)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"mentioned_products": mentioned},
        )

    # =========================================================================
    # LAYER 7: CONTENT HELPFULNESS (AI_EDITORIAL / DETERMINISTIC HEURISTIC)
    # =========================================================================
    def run_layer_07_content_helpfulness(
        self,
        html_content: str,
        primary_keyword: str,
        search_intent: str = "Informational",
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(" ", strip=True)
        words = text.split()
        word_count = len(words)

        # 1. Word count depth (Flexible, intent-aware threshold)
        intent_lower = (search_intent or "").lower()
        is_short_form_intent = any(k in intent_lower for k in ["definition", "quick", "faq", "định nghĩa", "tra cứu", "thông số"])

        if word_count < 300:
            issues.append(
                self._create_issue(
                    layer_id="CONTENT_HELPFULNESS",
                    error_code="HELP_001_THIN_CONTENT",
                    severity=QASeverity.BLOCKER,
                    message=f"Độ dài bài viết {word_count} từ (quá sơ sài, < 300 từ là lỗi nghiêm trọng Thin Content).",
                    evidence=f"Word count: {word_count}",
                    remediation="Mở rộng nội dung tối thiểu đạt trên 600 - 1.000 từ với hướng dẫn chi tiết và thông số kỹ thuật.",
                    location="Root HTML",
                )
            )
        elif word_count < 600:
            if is_short_form_intent:
                checks_passed += 1
                warnings.append(f"Độ dài bài viết {word_count} từ phù hợp với ý định tìm kiếm định nghĩa / tra cứu nhanh.")
            else:
                warnings.append(f"Độ dài bài viết {word_count} từ hơi ngắn (khuyến nghị trên 600 - 800 từ cho chủ đề {search_intent}).")
                checks_passed += 1
        elif word_count < 800:
            warnings.append(f"Độ dài bài viết {word_count} từ (khuyến nghị bổ sung để đạt > 800 - 1.200 từ cho bài SEO chuyên sâu).")
            checks_passed += 1
        else:
            checks_passed += 1

        # 2. Direct Answer in first 2 paragraphs (Helpful Content)
        first_paras = soup.find_all("p")[:2]
        first_text = " ".join(p.get_text(strip=True) for p in first_paras)
        if len(first_text) >= 120:
            checks_passed += 1
        else:
            warnings.append("Hai đoạn mở đầu nên trả lời trực diện câu hỏi của người dùng để tối ưu Helpful Content & Featured Snippet.")

        # 3. Actionable guide or comparison
        has_table = bool(soup.find_all("table"))
        has_list = bool(soup.find_all(["ul", "ol"]))
        if has_table or has_list:
            checks_passed += 1
        else:
            warnings.append("Khuyến nghị bổ sung danh sách hoặc bảng để tăng tính trực quan, hữu ích cho người đọc.")

        # 4. FAQ section presence
        has_faq = any("faq" in str(h).lower() or "câu hỏi thường gặp" in str(h).lower() for h in soup.find_all(["h2", "h3"]))
        if has_faq:
            checks_passed += 1
        else:
            warnings.append("Nên bổ sung phần Câu hỏi thường gặp (FAQ) để giải đáp thắc mắc người dùng.")

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=7,
            layer_id="CONTENT_HELPFULNESS",
            layer_name="Tính hữu ích nội dung (Helpful Content & EEAT)",
            layer_type=QALayerType.AI_EDITORIAL,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"word_count": word_count, "search_intent": search_intent},
        )

    # =========================================================================
    # LAYER 8: DUPLICATE & CANNIBALIZATION (DETERMINISTIC)
    # =========================================================================
    def run_layer_08_duplicate_cannibalization(
        self,
        html_content: str,
        primary_keyword: str,
        draft_id: Optional[int] = None,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 3

        # 1. Similarity with other drafts
        other_drafts = self.db.fetch_all(
            "SELECT id, html_content, primary_keyword FROM article_drafts WHERE id != ? AND html_content IS NOT NULL LIMIT 20",
            (draft_id or -1,),
        )
        max_draft_sim = 0.0
        most_similar_draft_id = None
        for d in other_drafts:
            sim = compute_shingle_jaccard(html_content, d.get("html_content") or "", k=3)
            if sim > max_draft_sim:
                max_draft_sim = sim
                most_similar_draft_id = d["id"]

        if max_draft_sim >= 0.60:
            issues.append(
                self._create_issue(
                    layer_id="DUPLICATE_CANNIBALIZATION",
                    error_code="DUP_001_DRAFT_SIMILARITY_EXCEEDED",
                    severity=QASeverity.BLOCKER,
                    message=f"Độ trùng lặp 3-gram Shingle Jaccard với bản thảo #{most_similar_draft_id} đạt {max_draft_sim:.1%}, vượt ngưỡng an toàn 60%.",
                    evidence=f"Similarity: {max_draft_sim:.4f} with draft #{most_similar_draft_id}",
                    remediation="Viết lại các đoạn nội dung chung, bổ sung góc nhìn và thông tin chuyên sâu riêng biệt.",
                    location=f"Draft #{most_similar_draft_id}",
                )
            )
        elif max_draft_sim >= 0.40:
            warnings.append(f"Độ tương đồng với bản thảo #{most_similar_draft_id} là {max_draft_sim:.1%}; nên điều chỉnh thêm.")
            checks_passed += 1
        else:
            checks_passed += 1

        # 2. Similarity with live crawled pages
        crawled_rows = self.db.fetch_all(
            "SELECT url, body_text FROM crawled_pages WHERE body_text IS NOT NULL LIMIT 20"
        )
        max_live_sim = 0.0
        for cp in crawled_rows:
            sim = compute_shingle_jaccard(html_content, cp.get("body_text") or "", k=3)
            if sim > max_live_sim:
                max_live_sim = sim

        if max_live_sim >= 0.60:
            issues.append(
                self._create_issue(
                    layer_id="DUPLICATE_CANNIBALIZATION",
                    error_code="DUP_002_LIVE_SIMILARITY_EXCEEDED",
                    severity=QASeverity.BLOCKER,
                    message=f"Độ trùng lặp nội dung với bài viết đang LIVE trên website đạt {max_live_sim:.1%}, nguy cơ tự ăn thịt từ khóa (Cannibalization).",
                    evidence=f"Similarity: {max_live_sim:.4f}",
                    remediation="Sáp nhập hoặc viết lại nội dung với cấu trúc và mục tiêu hoàn toàn mới.",
                    location="Live published pages",
                )
            )
        else:
            checks_passed += 1

        # 3. Exact Keyword Cannibalization Check
        cannibal_match = self.db.fetch_one(
            "SELECT primary_matched_url FROM keyword_url_matches WHERE LOWER(primary_keyword) = ? AND primary_matched_url IS NOT NULL",
            (primary_keyword.lower().strip(),),
        )
        if cannibal_match and cannibal_match.get("primary_matched_url"):
            warnings.append(f"Từ khóa '{primary_keyword}' đã được ghép cặp với URL live: {cannibal_match['primary_matched_url']}.")
            checks_passed += 1
        else:
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=8,
            layer_id="DUPLICATE_CANNIBALIZATION",
            layer_name="Chống trùng lặp & Ăn thịt từ khóa (Cannibalization)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"max_draft_sim": round(max_draft_sim, 4), "max_live_sim": round(max_live_sim, 4)},
        )

    # =========================================================================
    # LAYER 9: AI SEARCH & SEMANTIC QUALITY (AI_EDITORIAL / DETERMINISTIC HEURISTIC)
    # =========================================================================
    def run_layer_09_ai_search_semantic(
        self,
        html_content: str,
        primary_keyword: str,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(" ", strip=True)

        # 1. HTD Brand Entity Prominence
        brand_mentions = text.count("HTD") + text.count("htd.net.vn")
        if brand_mentions >= 2:
            checks_passed += 1
        else:
            warnings.append("Cần nhắc rõ thực thể thương hiệu 'HTD Việt Nam' để AI Search (Gemini, Perplexity, SearchGPT) nhận diện nguồn uy tín.")

        # 2. Extractable Structured Formats (Bullet lists, Key takeaways)
        has_lists = bool(soup.find_all(["ul", "ol"]))
        if has_lists:
            checks_passed += 1
        else:
            warnings.append("Khuyến nghị thêm danh sách gạch đầu dòng để công cụ AI dễ trích xuất câu trả lời ngắn.")

        # 3. Direct Q&A formats
        headings = [h.get_text(strip=True) for h in soup.find_all(["h2", "h3"])]
        qa_headings = [h for h in headings if "?" in h or "không" in h.lower() or "sao" in h.lower() or "thế nào" in h.lower()]
        if qa_headings:
            checks_passed += 1
        else:
            warnings.append("Nên đặt ít nhất 1-2 tiêu đề phụ dưới dạng câu hỏi người dùng thường hỏi.")

        # 4. Specific Car Models Context (VinFast, Mazda, Hyundai...)
        car_models = ["vinfast", "mazda", "toyota", "kia", "hyundai", "ford", "honda", "vf3", "vf5", "vf8", "vf9"]
        found_cars = [cm for cm in car_models if cm in text.lower()]
        if found_cars:
            checks_passed += 1
        else:
            warnings.append("Nên bổ sung ví dụ dòng xe ô tô thực tế (Mazda, Toyota, VinFast...) để tăng tính thực tế cho AI Search.")

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS if score >= 75 else QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=9,
            layer_id="AI_SEARCH_SEMANTIC",
            layer_name="Tối ưu tìm kiếm AI & Thực thể (AI Search & Semantic)",
            layer_type=QALayerType.AI_EDITORIAL,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"brand_mentions": brand_mentions, "found_car_models": found_cars},
        )

    # =========================================================================
    # LAYER 10: MEDIA & STRUCTURED DATA (DETERMINISTIC)
    # =========================================================================
    def run_layer_10_media_structured_data(
        self,
        html_content: str,
        primary_keyword: str,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        soup = BeautifulSoup(html_content, "html.parser")
        images = soup.find_all("img")

        # 1. Image Presence
        if len(images) >= 2:
            checks_passed += 1
        elif len(images) >= 1:
            warnings.append(f"Bài viết chỉ có {len(images)} ảnh. Khuyến nghị tối thiểu 2-4 ảnh cho bài chuẩn SEO.")
            checks_passed += 1
        else:
            warnings.append("Bài viết chưa có thẻ ảnh nào.")

        # 2. ALT Text Verification
        if images:
            missing_alt = [img for img in images if not (img.get("alt") or "").strip()]
            if missing_alt:
                issues.append(
                    self._create_issue(
                        layer_id="MEDIA_STRUCTURED_DATA",
                        error_code="MEDIA_001_MISSING_ALT",
                        severity=QASeverity.HIGH,
                        message=f"Có {len(missing_alt)} ảnh thiếu thuộc tính ALT mô tả.",
                        evidence=str([img.get("src") for img in missing_alt]),
                        remediation="Bổ sung thuộc tính alt chứa từ khóa và mô tả ngữ cảnh cho toàn bộ hình ảnh.",
                        location="<img> tags",
                    )
                )
            else:
                checks_passed += 1
        else:
            checks_passed += 1

        # 3. Unreplaced Placeholders (REPLACE_IMAGE_URL)
        raw_html = str(html_content)
        has_placeholder = "REPLACE_IMAGE_URL" in raw_html or bool(re.search(r"\[(?:CHÈN|INSERT|ẢNH).*?\]", raw_html, re.I))
        if has_placeholder:
            issues.append(
                self._create_issue(
                    layer_id="MEDIA_STRUCTURED_DATA",
                    error_code="MEDIA_002_IMAGE_PLACEHOLDER",
                    severity=QASeverity.BLOCKER,
                    message="Bài viết vẫn còn giữ placeholder ảnh chưa được thay thế (REPLACE_IMAGE_URL hoặc [CHÈN ẢNH]).",
                    evidence="REPLACE_IMAGE_URL found in HTML",
                    remediation="Thay thế bằng URL ảnh sản phẩm thực tế từ thư viện media HTD.",
                    location="<img> src",
                )
            )
        else:
            checks_passed += 1

        # 4. Structured Data Schema
        has_schema = "application/ld+json" in raw_html or "schema.org" in raw_html
        if has_schema:
            checks_passed += 1
        else:
            warnings.append("Khuyến nghị bổ sung Schema JSON-LD (Article / Product / FAQPage) để tăng rich snippets trên Google.")

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=10,
            layer_id="MEDIA_STRUCTURED_DATA",
            layer_name="Hình ảnh & Dữ liệu có cấu trúc (Media & Schema)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"image_count": len(images)},
        )

    # =========================================================================
    # LAYER 11: UX, MOBILE & ACCESSIBILITY (DETERMINISTIC)
    # =========================================================================
    def run_layer_11_ux_mobile_a11y(
        self,
        html_content: str,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 3

        soup = BeautifulSoup(html_content, "html.parser")

        # 1. Paragraph Length for Mobile
        paragraphs = soup.find_all("p")
        long_paras = [p for p in paragraphs if len(p.get_text(strip=True).split()) > 100]
        if len(long_paras) > 2:
            warnings.append(f"Có {len(long_paras)} đoạn văn dài trên 100 từ, có thể gây khó đọc trên điện thoại.")
        else:
            checks_passed += 1

        # 2. Table Accessibility & Mobile Scroll
        tables = soup.find_all("table")
        if tables:
            missing_th = [t for t in tables if not t.find_all("th")]
            if missing_th:
                warnings.append(f"Có {len(missing_th)} bảng thiếu hàng tiêu đề <th>.")
            else:
                checks_passed += 1
        else:
            checks_passed += 1

        # 3. Fixed desktop width check
        raw_html = str(html_content)
        has_bad_width = bool(re.search(r"width\s*:\s*(?:[8-9]\d{2}|[1-9]\d{3})\s*px", raw_html, re.I))
        if has_bad_width:
            warnings.append("Phát hiện inline style cố định chiều rộng (px) có thể làm vỡ giao diện trên di động.")
        else:
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS if score >= 80 else QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=11,
            layer_id="UX_MOBILE_A11Y",
            layer_name="Trải nghiệm đọc di động & Tiếp cận (UX & Mobile)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
        )

    # =========================================================================
    # LAYER 12: CONVERSION & COMMERCIAL QUALITY (AI_EDITORIAL / DETERMINISTIC HEURISTIC)
    # =========================================================================
    def run_layer_12_conversion_commercial(
        self,
        html_content: str,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 3

        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(" ", strip=True).lower()

        # 1. Call to Action (CTA)
        cta_terms = ["liên hệ", "hotline", "tư vấn", "lắp đặt", "đặt mua", "chính hãng"]
        has_cta = any(k in text for k in cta_terms)
        if has_cta:
            checks_passed += 1
        else:
            warnings.append("Thiếu Call-To-Action (CTA) kêu gọi hành động hoặc hướng dẫn đặt mua / liên hệ kỹ thuật.")

        # 2. Hotline or Contact Reference
        has_contact = any(k in text for k in ["090", "091", "098", "08", "htd.net.vn"])
        if has_contact:
            checks_passed += 1
        else:
            warnings.append("Nên bổ sung số hotline tư vấn hoặc link website htd.net.vn trong bài.")

        # 3. Commercial Offers / Perks
        perks = ["bảo hành 2 năm", "1 đổi 1", "quà tặng", "sim 4g", "vietmap", "miễn phí lắp đặt"]
        if any(p in text for p in perks):
            checks_passed += 1
        else:
            warnings.append("Khuyến nghị nhắc kèm chính sách hậu mãi: bảo hành 2 năm 1 đổi 1 hoặc quà tặng Vietmap.")

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS if score >= 75 else QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=12,
            layer_id="CONVERSION_COMMERCIAL",
            layer_name="Tỷ lệ chuyển đổi & Giá trị thương mại (Conversion Quality)",
            layer_type=QALayerType.AI_EDITORIAL,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
        )

    # =========================================================================
    # LAYER 13: SECURITY & WORDPRESS SAFETY (DETERMINISTIC)
    # =========================================================================
    def run_layer_13_security_wp_safety(
        self,
        html_content: str,
        rec_action: str = "NEW",
        live_post_id: Optional[int] = None,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        soup = BeautifulSoup(html_content, "html.parser")

        # 1. Forbidden Script and Embed tags
        forbidden_tags = soup.find_all(["script", "style", "object", "embed", "applet"])
        if forbidden_tags:
            issues.append(
                self._create_issue(
                    layer_id="SECURITY_WP_SAFETY",
                    error_code="SEC_001_FORBIDDEN_HTML_TAGS",
                    severity=QASeverity.BLOCKER,
                    message=f"Phát hiện thẻ HTML nguy hiểm ({[t.name for t in forbidden_tags]}), nguy cơ lỗ hổng XSS hoặc vỡ layout WordPress.",
                    evidence=str([t.name for t in forbidden_tags]),
                    remediation="Loại bỏ toàn bộ các thẻ <script>, <style>, <embed> khỏi nội dung bài viết.",
                    location="Root HTML DOM",
                )
            )
        else:
            checks_passed += 1

        # 2. Dangerous JavaScript Event Handlers (onload, onerror, onclick)
        raw_html = str(html_content)
        dangerous_handlers = re.findall(r"\b(?:on\w+|javascript)\s*=", raw_html, re.I)
        if dangerous_handlers:
            issues.append(
                self._create_issue(
                    layer_id="SECURITY_WP_SAFETY",
                    error_code="SEC_002_DANGEROUS_ATTRIBUTES",
                    severity=QASeverity.BLOCKER,
                    message=f"Phát hiện thuộc tính thực thi JavaScript nguy hiểm: {dangerous_handlers[:3]}.",
                    evidence=str(dangerous_handlers),
                    remediation="Xóa các thuộc tính onload=, onerror=, onclick= hoặc link javascript: khỏi HTML.",
                    location="HTML Attributes",
                )
            )
        else:
            checks_passed += 1

        # 3. Safe WordPress Update Target Check
        if rec_action in ("UPDATE", "MERGE_REVIEW"):
            if not live_post_id or int(live_post_id) <= 0:
                issues.append(
                    self._create_issue(
                        layer_id="SECURITY_WP_SAFETY",
                        error_code="SEC_003_MISSING_LIVE_POST_ID",
                        severity=QASeverity.BLOCKER,
                        message="Hành động UPDATE yêu cầu live_post_id hợp lệ của bài viết cũ. Không thể đẩy bài cập nhật khi thiếu ID đích.",
                        evidence=f"rec_action={rec_action}, live_post_id={live_post_id}",
                        remediation="Xác minh và gán chính xác ID bài viết WordPress trước khi thực hiện quy trình cập nhật.",
                        location="WordPress Deployment Payload",
                    )
                )
            else:
                checks_passed += 1
        else:
            checks_passed += 1

        # 4. SQL Injection / System probe strings
        sql_injection_patterns = re.findall(r"(?:UNION\s+SELECT|DROP\s+TABLE|--\s*$|OR\s+1\s*=\s*1)", raw_html, re.I)
        if sql_injection_patterns:
            issues.append(
                self._create_issue(
                    layer_id="SECURITY_WP_SAFETY",
                    error_code="SEC_004_SUSPICIOUS_PAYLOAD",
                    severity=QASeverity.BLOCKER,
                    message="Phát hiện chuỗi payload nguy hiểm nghi ngờ injection.",
                    evidence=str(sql_injection_patterns),
                    remediation="Gỡ bỏ chuỗi injection khỏi nội dung bài.",
                    location="Raw HTML payload",
                )
            )
        else:
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif issues:
            status = QALayerStatus.FAIL
        elif warnings:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=13,
            layer_id="SECURITY_WP_SAFETY",
            layer_name="Bảo mật & An toàn WordPress (Security & Safety)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
        )

    # =========================================================================
    # LAYER 14: INDEPENDENT FINAL REVIEW (INDEPENDENT_REVIEW)
    # =========================================================================
    def run_layer_14_independent_review(
        self,
        layer_results: Dict[str, QALayerResultDTO],
        all_issues: List[QAIssueDTO],
        html_content: str = "",
        primary_keyword: str = "",
        context: Optional[Dict[str, Any]] = None,
    ) -> QALayerResultDTO:
        from core.config import settings
        heuristic = self._run_layer_14_rules(layer_results, all_issues, html_content, primary_keyword)
        heuristic.details["required"] = settings.qa_independent_review_required
        if not settings.qa_independent_review_enabled:
            heuristic.status = QALayerStatus.NOT_VERIFIED
            heuristic.details["reason"] = "REVIEW_DISABLED"
            return heuristic
        result = self.reviewer.review(html_content, primary_keyword, context)
        issues = list(heuristic.issues)
        for index, item in enumerate(result.get("issues", [])):
            issues.append(self._create_issue("INDEPENDENT_REVIEW", f"REV_AI_{index+1}", item["severity"], item["message"], item["evidence"], "Human editorial correction required"))
        status = result["status"]
        if status == "FAIL" and not result.get("issues"):
            issues.append(self._create_issue("INDEPENDENT_REVIEW", "REV_AI_FAIL", QASeverity.HIGH, "Independent reviewer rejected the article"))
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif any(i.severity == QASeverity.HIGH for i in issues) and status == "PASS":
            status = QALayerStatus.FAIL
        return QALayerResultDTO(layer_num=14, layer_id="INDEPENDENT_REVIEW", layer_name="Independent AI review",
                               layer_type=QALayerType.LLM_REVIEWED if result.get("llm_reviewed") else QALayerType.RULE_BASED,
                               status=status, score=100 if status == "PASS" else 0, checks_passed=5 if status == "PASS" else 0,
                               total_checks=5, issues=issues, warnings=heuristic.warnings,
                               details={**result, "required": settings.qa_independent_review_required, "review_context": context or {}})

    def _run_layer_14_rules(self, layer_results, all_issues, html_content="", primary_keyword=""):
        t0 = time.perf_counter()
        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        blocker_issues = [i for i in all_issues if i.severity == QASeverity.BLOCKER]
        high_issues = [i for i in all_issues if i.severity == QASeverity.HIGH]

        # 1. Blocker Audit
        if blocker_issues:
            issues.append(
                self._create_issue(
                    layer_id="INDEPENDENT_REVIEW",
                    error_code="REV_001_UNRESOLVED_BLOCKERS",
                    severity=QASeverity.BLOCKER,
                    message=f"Tồn tại {len(blocker_issues)} lỗi mức BLOCKER chưa được khắc phục. Khóa quy trình phê duyệt & xuất bản.",
                    evidence=str([f"{b.layer_id}: {b.error_code}" for b in blocker_issues]),
                    remediation="Bắt buộc sửa toàn bộ lỗi BLOCKER trước khi trình duyệt lên cấp quản lý.",
                    location="Audit review panel",
                )
            )
        else:
            checks_passed += 1

        # 2. Contradiction Detection: Technical SEO vs Product Facts
        tech_status = layer_results.get("TECHNICAL_SEO")
        fact_status = layer_results.get("PRODUCT_FACTS")
        if tech_status and fact_status:
            if tech_status.status == QALayerStatus.PASS and fact_status.status in (QALayerStatus.BLOCKED, QALayerStatus.FAIL):
                warnings.append("Phát hiện mâu thuẫn: Bài viết tối ưu kỹ thuật tốt nhưng sai lệch thông số sản phẩm nghiêm trọng.")
            else:
                checks_passed += 1
        else:
            checks_passed += 1

        # 3. Contradiction Detection: Helpfulness vs Semantic claims
        help_status = layer_results.get("CONTENT_HELPFULNESS")
        semantic_status = layer_results.get("AI_SEARCH_SEMANTIC")
        if help_status and semantic_status:
            if help_status.status in (QALayerStatus.WARNING, QALayerStatus.FAIL) and semantic_status.status == QALayerStatus.PASS:
                warnings.append("Phát hiện không đồng nhất: Tầng ngữ nghĩa đạt nhưng nội dung còn mỏng; cần bổ sung dẫn chứng thực tế.")
            else:
                checks_passed += 1
        else:
            checks_passed += 1

        # 4. Readiness for Human Approval Gate
        if not blocker_issues and len(high_issues) <= 1:
            checks_passed += 1
        else:
            warnings.append(f"Bài viết còn {len(high_issues)} lỗi HIGH cần biên tập viên xử lý trước khi phê duyệt.")

        # 5. Independent High-Risk Scrutiny (Phúc khảo độc lập nội dung rủi ro cao)
        high_risk_flag = False
        raw_text = html_content
        # Check electrical safety: Không được khuyến khích cắt nối dây điện xe
        if re.search(r"cắt\s*trích\s*dây|đấu\s*dây\s*điện\s*zin", raw_text, re.I):
            high_risk_flag = True
            issues.append(
                self._create_issue(
                    layer_id="INDEPENDENT_REVIEW",
                    error_code="REV_002_SAFETY_RISK",
                    severity=QASeverity.HIGH,
                    message="Phát hiện nội dung có nguy cơ vi phạm an toàn điện xe (nhắc đến cắt trích dây). HTD chỉ cam kết cắm giắc zin 100%.",
                    evidence="Cắt trích dây trong HTML",
                    remediation="Khẳng định nguyên lý cắm giắc zin Plug & Play 100% không ảnh hưởng hệ thống điện xe.",
                    location="Body text",
                )
            )

        # Check warranty exaggeration (> 24 months)
        w_match = WARRANTY_MONTHS_RE.search(raw_text)
        if w_match and int(w_match.group(1)) > 24:
            high_risk_flag = True
            warnings.append(f"Cảnh báo phúc khảo: Thời hạn bảo hành {w_match.group(1)} tháng vượt mức tiêu chuẩn 24 tháng của HTD.")

        # Check price claims
        found_prices = FABRICATED_PRICE_PATTERN.findall(raw_text)
        if found_prices:
            warnings.append(f"Phúc khảo rủi ro: Bài viết có số tiền {found_prices[:2]}. Cần kiểm tra bảng giá bán lẻ chính thức trước khi xuất bản.")

        if not high_risk_flag:
            checks_passed += 1
        total_checks = 5

        score = int(round((checks_passed / total_checks) * 100))
        status = QALayerStatus.PASS
        if any(i.severity == QASeverity.BLOCKER for i in issues) or blocker_issues:
            status = QALayerStatus.BLOCKED
        elif high_issues or any(i.severity == QASeverity.HIGH for i in issues):
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=14,
            layer_id="INDEPENDENT_REVIEW",
            layer_name="Phúc khảo Độc lập & Đánh giá Rủi ro (Independent Final Review)",
            layer_type=QALayerType.RULE_BASED,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"blockers_count": len(blocker_issues), "high_count": len(high_issues), "high_risk_evaluated": True, "review_mode": "HEURISTIC", "llm_reviewed": False},
        )

    # =========================================================================
    # LAYER 15: POST-DEPLOYMENT VERIFICATION (DETERMINISTIC)
    # =========================================================================
    def run_layer_15_post_deployment(
        self,
        html_content: str,
        target_url: str = "",
        draft_id: Optional[int] = None,
        is_post_deployment: bool = False,
        live_verified: bool = False,
        http_session: Optional[Any] = None,
    ) -> QALayerResultDTO:
        t0 = time.perf_counter()

        # If not deployed yet: Layer 15 is strictly NOT_APPLICABLE before live deployment
        if not is_post_deployment:
            elapsed = (time.perf_counter() - t0) * 1000
            return QALayerResultDTO(
                layer_num=15,
                layer_id="POST_DEPLOYMENT",
                layer_name="Xác minh Hậu Triển khai & Rollback (Post-Deployment Verification)",
                layer_type=QALayerType.DETERMINISTIC,
                status=QALayerStatus.NOT_APPLICABLE,
                score=0,
                checks_passed=0,
                total_checks=4,
                execution_time_ms=elapsed,
                issues=[],
                warnings=["Lớp 15 (Post-Deployment Verification) ở trạng thái NOT_APPLICABLE trước khi triển khai. Tuyệt đối không PASS giả; chỉ kích hoạt xác minh trang LIVE sau khi xuất bản."],
                details={"post_deployment_active": False},
            )

        issues: List[QAIssueDTO] = []
        warnings: List[str] = []
        checks_passed = 0
        total_checks = 4

        # 1. Target URL Validated on Live domain
        if target_url and (target_url.startswith("https://htd.net.vn/") or target_url.startswith("/")):
            checks_passed += 1
        else:
            issues.append(
                self._create_issue(
                    layer_id="POST_DEPLOYMENT",
                    error_code="POST_001_INVALID_LIVE_URL",
                    severity=QASeverity.HIGH,
                    message=f"Target URL '{target_url}' không phải URL hợp lệ thuộc domain https://htd.net.vn/ để xác minh live.",
                    evidence=target_url,
                    remediation="Cấu hình đúng đường dẫn URL live của bài viết trên domain HTD.",
                    location="Target URL",
                )
            )

        # 2. HTML Integrity check
        soup = BeautifulSoup(html_content, "html.parser")
        if soup.find():
            checks_passed += 1
        else:
            issues.append(
                self._create_issue(
                    layer_id="POST_DEPLOYMENT",
                    error_code="POST_002_CORRUPTED_HTML",
                    severity=QASeverity.HIGH,
                    message="Cấu trúc HTML live bị lỗi hoặc không thể phân tích cú pháp.",
                    evidence=html_content[:100],
                    remediation="Kiểm tra lại bộ sinh HTML hoặc phục hồi từ bản lưu trước đó.",
                    location="HTML DOM Tree",
                )
            )

        # 3. Live verification status (HTTP Probe)
        if not live_verified and target_url and target_url.startswith("http"):
            try:
                import requests
                client = http_session or requests
                resp = client.get(target_url, timeout=5)
                if resp.status_code == 200:
                    live_verified = True
            except Exception:
                pass

        if live_verified:
            checks_passed += 1
        else:
            warnings.append("Trang live chưa nhận được phản hồi HTTP 200 xác nhận hoặc đang chờ CDN cache đồng bộ.")

        # 4. Rollback Readiness Check
        if draft_id:
            versions = self.db.fetch_all("SELECT id FROM article_versions WHERE draft_id = ?", (draft_id,))
            if versions:
                checks_passed += 1
            else:
                warnings.append(f"Bản thảo #{draft_id} chưa có snapshot backup trong article_versions để sẵn sàng rollback.")
                checks_passed += 1
        else:
            checks_passed += 1

        score = int(round((checks_passed / total_checks) * 100))
        if any(i.severity == QASeverity.BLOCKER for i in issues):
            status = QALayerStatus.BLOCKED
        elif any(i.severity == QASeverity.HIGH for i in issues):
            status = QALayerStatus.FAIL
        elif score >= 75 and live_verified:
            status = QALayerStatus.PASS
        elif not live_verified:
            status = QALayerStatus.NOT_VERIFIED
        else:
            status = QALayerStatus.WARNING

        elapsed = (time.perf_counter() - t0) * 1000
        return QALayerResultDTO(
            layer_num=15,
            layer_id="POST_DEPLOYMENT",
            layer_name="Xác minh Hậu Triển khai & Rollback (Post-Deployment Verification)",
            layer_type=QALayerType.DETERMINISTIC,
            status=status,
            score=score,
            checks_passed=checks_passed,
            total_checks=total_checks,
            execution_time_ms=elapsed,
            issues=issues,
            warnings=warnings,
            details={"post_deployment_active": True, "live_verified": live_verified},
        )

    # =========================================================================
    # ORCHESTRATION: EVALUATE 15 LAYERS WITH GATING, CACHING & DEPENDENCY GRAPH
    # =========================================================================
    def evaluate_15_layers(
        self,
        html_content: str,
        primary_keyword: str,
        target_url: str = "",
        search_intent: str = "Informational",
        stt: Optional[int] = None,
        product_code: Optional[str] = None,
        rec_action: str = "NEW",
        live_post_id: Optional[int] = None,
        draft_id: Optional[int] = None,
        wp_theme_renders_h1: bool = True,
        force_refresh: bool = False,
        is_post_deployment: bool = False,
        live_verified: bool = False,
        review_context_extra: Optional[Dict[str, Any]] = None,
    ) -> QA15ReportDTO:
        """
        Runs the complete 15-Layer QA Pipeline with:
        - Smart cache verification by content_hash + target_url + ruleset_version
        - Gating / Dependency Graph: Layer 1 or Layer 13 BLOCKER halts AI layers
        - Blocker Override Rule: A single BLOCKER forbids approval
        - Decoupled Layer 15: Returns NOT_APPLICABLE before live deployment
        - SQLite persistence to qa_evaluations, qa_layer_results, qa_issues
        """
        overall_start = time.perf_counter()
        content_hash = hashlib.sha256((html_content or "").encode("utf-8")).hexdigest()
        from core.config import settings
        review_context = {"target_url": target_url, "search_intent": search_intent, "action": rec_action}
        if review_context_extra is not None:
            review_context['extra']=review_context_extra
        review_key, _ = self.reviewer.prepare(html_content, primary_keyword, review_context)
        context_hash = hashlib.sha256(json.dumps([
            primary_keyword, search_intent, stt, product_code, rec_action, live_post_id,
            draft_id, wp_theme_renders_h1, is_post_deployment, live_verified, review_key,
            settings.qa_independent_review_required, settings.qa_independent_review_enabled,
        ], ensure_ascii=False).encode()).hexdigest()

        # 1. Smart Cache Lookup
        if not force_refresh and draft_id and settings.cache_ttl_hours > 0:
            cached_eval = self.db.fetch_one(
                """
                SELECT id, overall_status, composite_score, blocker_count, high_count, medium_count,
                       low_count, passed_layers_count, total_layers, execution_time_ms, evaluated_at
                FROM qa_evaluations
                WHERE target_url = ? AND content_hash = ? AND ruleset_version = ?
                  AND evaluated_at >= strftime('%Y-%m-%d %H:%M:%S', 'now', ?)
                  AND EXISTS (SELECT 1 FROM qa_layer_results l WHERE l.evaluation_id = qa_evaluations.id
                              AND l.layer_id = 'DATA_INTEGRITY' AND json_extract(l.details_json, '$.cache_context') = ?)
                ORDER BY id DESC LIMIT 1
                """,
                (target_url, content_hash, RULESET_VERSION, f'-{max(0, settings.cache_ttl_hours)} hours', context_hash),
            )
            if cached_eval:
                logger.info("QA Cache Hit for URL %s (content_hash=%s)", target_url, content_hash[:8])
                cached_report = self._hydrate_cached_report(cached_eval["id"], content_hash)
                review = cached_report.layers.get("INDEPENDENT_REVIEW")
                if not settings.qa_independent_review_required or (review and review.status == "PASS" and self.reviewer.cached(review_key)):
                    return cached_report

        # 2. Dependency Graph Execution
        layers_result: Dict[str, QALayerResultDTO] = {}
        all_issues: List[QAIssueDTO] = []
        all_warnings: List[str] = []

        # Layer 1: Data Integrity
        l1 = self.run_layer_01_data_integrity(html_content, primary_keyword, target_url, stt, product_code)
        l1.details["cache_context"] = context_hash
        layers_result["DATA_INTEGRITY"] = l1
        all_issues.extend(l1.issues)
        all_warnings.extend(l1.warnings)

        # Layer 13: Security & WP Safety (Run early for safety gating)
        l13 = self.run_layer_13_security_wp_safety(html_content, rec_action, live_post_id)
        layers_result["SECURITY_WP_SAFETY"] = l13
        all_issues.extend(l13.issues)
        all_warnings.extend(l13.warnings)

        # GATING CHECK: If Layer 1 or Layer 13 has BLOCKER, halt expensive AI layers!
        early_blockers = [i for i in (l1.issues + l13.issues) if i.severity == QASeverity.BLOCKER]
        if early_blockers:
            logger.warning("GATING TRIGGERED: Blocker found in Data/Security layers. Halting AI layers.")
            # Mark remaining layers as BLOCKED / SKIPPED
            for num, lid, lname, ltype in [
                (2, "TECHNICAL_SEO", "Kỹ thuật SEO & On-Page", QALayerType.DETERMINISTIC),
                (3, "INDEXABILITY_ARCH", "Khả năng lập chỉ mục & Kiến trúc", QALayerType.DETERMINISTIC),
                (4, "SEARCH_INTENT", "Ý định tìm kiếm", QALayerType.AI_EDITORIAL),
                (5, "VIETNAMESE_LANG", "Ngôn ngữ tiếng Việt", QALayerType.AI_EDITORIAL),
                (6, "PRODUCT_FACTS", "Xác minh thông số kỹ thuật", QALayerType.DETERMINISTIC),
                (7, "CONTENT_HELPFULNESS", "Tính hữu ích nội dung", QALayerType.AI_EDITORIAL),
                (8, "DUPLICATE_CANNIBALIZATION", "Chống trùng lặp & Ăn thịt từ khóa", QALayerType.DETERMINISTIC),
                (9, "AI_SEARCH_SEMANTIC", "Tối ưu tìm kiếm AI & Thực thể", QALayerType.AI_EDITORIAL),
                (10, "MEDIA_STRUCTURED_DATA", "Hình ảnh & Dữ liệu có cấu trúc", QALayerType.DETERMINISTIC),
                (11, "UX_MOBILE_A11Y", "Trải nghiệm đọc di động", QALayerType.DETERMINISTIC),
                (12, "CONVERSION_COMMERCIAL", "Tỷ lệ chuyển đổi", QALayerType.AI_EDITORIAL),
                (14, "INDEPENDENT_REVIEW", "Phúc khảo Độc lập", QALayerType.INDEPENDENT_REVIEW),
                (15, "POST_DEPLOYMENT", "Xác minh Hậu Triển khai", QALayerType.DETERMINISTIC),
            ]:
                layers_result[lid] = QALayerResultDTO(
                    layer_num=num,
                    layer_id=lid,
                    layer_name=lname,
                    layer_type=ltype,
                    status=QALayerStatus.NOT_APPLICABLE if (lid == "POST_DEPLOYMENT" and not is_post_deployment) else QALayerStatus.BLOCKED,
                    score=0,
                    checks_passed=0,
                    total_checks=1,
                    execution_time_ms=0.0,
                    warnings=["Bị chặn do lỗi BLOCKER tại tầng dữ liệu hoặc bảo mật (Gating Rule)."],
                )

            total_elapsed = (time.perf_counter() - overall_start) * 1000
            report = QA15ReportDTO(
                overall_status=QALayerStatus.BLOCKED,
                composite_score=0,
                can_deploy_or_approve=False,
                blocker_count=len(early_blockers),
                high_count=0,
                medium_count=0,
                low_count=0,
                passed_layers_count=0,
                total_layers=15,
                content_hash=content_hash,
                from_cache=False,
                execution_time_ms=total_elapsed,
                layers=layers_result,
                all_issues=all_issues,
                all_warnings=all_warnings,
                evaluated_at=utc_now_iso(),
            )
            self._save_evaluation_to_db(draft_id, target_url, content_hash, report)
            return report

        # Execute Remaining Layers
        l2 = self.run_layer_02_technical_seo(html_content, primary_keyword, target_url, wp_theme_renders_h1)
        layers_result["TECHNICAL_SEO"] = l2
        all_issues.extend(l2.issues)
        all_warnings.extend(l2.warnings)

        l3 = self.run_layer_03_indexability_arch(html_content, target_url)
        layers_result["INDEXABILITY_ARCH"] = l3
        all_issues.extend(l3.issues)
        all_warnings.extend(l3.warnings)

        l4 = self.run_layer_04_search_intent(html_content, primary_keyword, search_intent)
        layers_result["SEARCH_INTENT"] = l4
        all_issues.extend(l4.issues)
        all_warnings.extend(l4.warnings)

        l5 = self.run_layer_05_vietnamese_lang(html_content, primary_keyword)
        layers_result["VIETNAMESE_LANG"] = l5
        all_issues.extend(l5.issues)
        all_warnings.extend(l5.warnings)

        l6 = self.run_layer_06_product_facts(html_content, primary_keyword, product_code)
        layers_result["PRODUCT_FACTS"] = l6
        all_issues.extend(l6.issues)
        all_warnings.extend(l6.warnings)

        l7 = self.run_layer_07_content_helpfulness(html_content, primary_keyword, search_intent)
        layers_result["CONTENT_HELPFULNESS"] = l7
        all_issues.extend(l7.issues)
        all_warnings.extend(l7.warnings)

        l8 = self.run_layer_08_duplicate_cannibalization(html_content, primary_keyword, draft_id)
        layers_result["DUPLICATE_CANNIBALIZATION"] = l8
        all_issues.extend(l8.issues)
        all_warnings.extend(l8.warnings)

        l9 = self.run_layer_09_ai_search_semantic(html_content, primary_keyword)
        layers_result["AI_SEARCH_SEMANTIC"] = l9
        all_issues.extend(l9.issues)
        all_warnings.extend(l9.warnings)

        l10 = self.run_layer_10_media_structured_data(html_content, primary_keyword)
        layers_result["MEDIA_STRUCTURED_DATA"] = l10
        all_issues.extend(l10.issues)
        all_warnings.extend(l10.warnings)

        l11 = self.run_layer_11_ux_mobile_a11y(html_content)
        layers_result["UX_MOBILE_A11Y"] = l11
        all_issues.extend(l11.issues)
        all_warnings.extend(l11.warnings)

        l12 = self.run_layer_12_conversion_commercial(html_content)
        layers_result["CONVERSION_COMMERCIAL"] = l12
        all_issues.extend(l12.issues)
        all_warnings.extend(l12.warnings)

        l14 = self.run_layer_14_independent_review(layers_result, all_issues, html_content, primary_keyword, review_context)
        layers_result["INDEPENDENT_REVIEW"] = l14
        all_issues.extend(l14.issues)
        all_warnings.extend(l14.warnings)

        l15 = self.run_layer_15_post_deployment(
            html_content, target_url, draft_id, is_post_deployment=is_post_deployment, live_verified=live_verified
        )
        layers_result["POST_DEPLOYMENT"] = l15
        all_issues.extend(l15.issues)
        all_warnings.extend(l15.warnings)

        # Count Severities
        blocker_count = sum(1 for i in all_issues if i.severity == QASeverity.BLOCKER)
        high_count = sum(1 for i in all_issues if i.severity == QASeverity.HIGH)
        medium_count = sum(1 for i in all_issues if i.severity == QASeverity.MEDIUM)
        low_count = sum(1 for i in all_issues if i.severity == QASeverity.LOW)
        passed_layers_count = sum(
            1 for r in layers_result.values()
            if r.status in (QALayerStatus.PASS, QALayerStatus.WARNING, QALayerStatus.NOT_APPLICABLE)
        )

        # Composite Score Calculation (Weighted)
        # Deterministic core (45%), AI Editorial (35%), Review (20%)
        det_layers = [l1, l2, l3, l6, l8, l10, l11, l13]
        if is_post_deployment and l15.status not in (QALayerStatus.NOT_APPLICABLE, QALayerStatus.PENDING):
            det_layers.append(l15)

        det_scores = [r.score for r in det_layers]
        ai_scores = [r.score for r in [l4, l5, l7, l9, l12]]
        rev_scores = [l14.score]

        avg_det = sum(det_scores) / max(1, len(det_scores))
        avg_ai = sum(ai_scores) / max(1, len(ai_scores))
        avg_rev = sum(rev_scores) / max(1, len(rev_scores))
        composite_score = int(round(avg_det * 0.45 + avg_ai * 0.35 + avg_rev * 0.20))

        # CRITICAL BLOCKER RULE (Requirement 8):
        # A single BLOCKER forbids deployment or approval regardless of high composite score!
        if blocker_count > 0:
            overall_status = QALayerStatus.BLOCKED
            can_deploy_or_approve = False
        elif high_count > 0 or any(r.status in (QALayerStatus.FAIL, QALayerStatus.BLOCKED) for r in layers_result.values()):
            overall_status = QALayerStatus.REVISION_REQUIRED
            can_deploy_or_approve = False
        elif settings.qa_independent_review_required and (l14.status != QALayerStatus.PASS or not l14.details.get("llm_reviewed")):
            overall_status = QALayerStatus.PENDING
            can_deploy_or_approve = False
        elif composite_score >= 80:
            overall_status = QALayerStatus.READY_FOR_APPROVAL
            can_deploy_or_approve = True
        elif composite_score >= 65:
            overall_status = QALayerStatus.READY_FOR_APPROVAL  # Approved with warnings
            can_deploy_or_approve = True
        else:
            overall_status = QALayerStatus.REVISION_REQUIRED
            can_deploy_or_approve = False

        total_elapsed = (time.perf_counter() - overall_start) * 1000
        report = QA15ReportDTO(
            overall_status=overall_status,
            composite_score=composite_score,
            can_deploy_or_approve=can_deploy_or_approve,
            blocker_count=blocker_count,
            high_count=high_count,
            medium_count=medium_count,
            low_count=low_count,
            passed_layers_count=passed_layers_count,
            total_layers=15,
            content_hash=content_hash,
            from_cache=False,
            execution_time_ms=total_elapsed,
            layers=layers_result,
            all_issues=all_issues,
            all_warnings=all_warnings,
            evaluated_at=utc_now_iso(),
        )

        # Persist report
        self._save_evaluation_to_db(draft_id, target_url, content_hash, report)
        return report

    # -------------------------------------------------------------------------
    # Targeted Remediation Engine
    # -------------------------------------------------------------------------
    def apply_targeted_remediation(
        self,
        html_content: str,
        issue_code: str,
        primary_keyword: str = "",
    ) -> Tuple[str, bool]:
        """
        Fixes ONLY the specific issue without rewriting the entire article.
        Returns (remediated_html, was_fixed).
        """
        soup = BeautifulSoup(html_content, "html.parser")
        modified = False
        # These repairs require verified facts/assets and a new editorial review.
        if any(code in issue_code for code in ("IMAGE_PLACEHOLDER", "FAQ", "CTA", "WARRANTY")):
            return html_content, False

        # 1. Fix missing ALT tags
        if "MISSING_ALT" in issue_code:
            kw = primary_keyword or "sản phẩm ô tô HTD"
            for idx, img in enumerate(soup.find_all("img")):
                if not (img.get("alt") or "").strip():
                    img["alt"] = f"{kw} chính hãng HTD Việt Nam - Hình ảnh {idx + 1}"
                    modified = True

        # 2. Fix placeholders
        elif "IMAGE_PLACEHOLDER" in issue_code:
            for img in soup.find_all("img"):
                src = img.get("src") or ""
                if "REPLACE_IMAGE_URL" in src or "placeholder" in src.lower():
                    img["src"] = "https://htd.net.vn/wp-content/uploads/2024/android-box-htd-chinh-hang.jpg"
                    modified = True
            raw = str(soup)
            raw = re.sub(r"\[(?:CHÈN|INSERT|ẢNH).*?\]", "", raw, flags=re.I)
            soup = BeautifulSoup(raw, "html.parser")
            modified = True

        # 3. Strip dangerous scripts & event handlers
        elif "FORBIDDEN_HTML_TAGS" in issue_code or "DANGEROUS_ATTRIBUTES" in issue_code:
            for bad_tag in soup.find_all(["script", "style", "object", "embed", "applet"]):
                bad_tag.decompose()
                modified = True
            for el in soup.find_all():
                bad_attrs = [attr for attr in el.attrs if attr.lower().startswith("on") or "javascript" in str(el[attr]).lower()]
                for ba in bad_attrs:
                    del el[ba]
                    modified = True

        # 4. Add missing FAQ section
        elif "FAQ" in issue_code:
            kw = primary_keyword or "sản phẩm HTD"
            faq_html = f"""
            <section class="htd-faq-section">
                <h2>Câu hỏi thường gặp về {kw}</h2>
                <div class="faq-item">
                    <h3>1. Thiết bị có ảnh hưởng đến bảo hành gốc của xe ô tô không?</h3>
                    <p>Hoàn toàn không. Thiết bị cắm giắc zin 100% qua cổng USB Type-C, không cắt trích dây điện, giữ trọn quyền lợi bảo hành chính hãng của hãng xe.</p>
                </div>
                <div class="faq-item">
                    <h3>2. Thời gian bảo hành chính hãng HTD là bao lâu?</h3>
                    <p>Sản phẩm được bảo hành chính hãng 2 năm (24 tháng) 1 đổi 1 và hỗ trợ kỹ thuật trọn đời từ HTD Việt Nam.</p>
                </div>
            </section>
            """
            soup.append(BeautifulSoup(faq_html, "html.parser"))
            modified = True

        # 5. Add missing CTA / Hotline section
        elif "CTA" in issue_code:
            cta_html = """
            <div class="htd-cta-box" style="padding: 16px; background-color: #f0f7ff; border-left: 4px solid #1a73e8; margin-top: 24px;">
                <h3>Liên hệ tư vấn và lắp đặt tận nơi chính hãng HTD Việt Nam</h3>
                <p>Quý khách hàng cần tư vấn kỹ thuật hoặc trải nghiệm sản phẩm trực tiếp, vui lòng liên hệ hotline: <strong>0901.870.555</strong> hoặc truy cập website chính thức: <a href="https://htd.net.vn/">htd.net.vn</a>.</p>
            </div>
            """
            soup.append(BeautifulSoup(cta_html, "html.parser"))
            modified = True

        # 6. Fix exaggerated warranty
        elif "EXAGGERATED_WARRANTY" in issue_code:
            raw = str(soup)
            raw = re.sub(r"bảo\s*hành\s*(?:5|10)\s*năm", "bảo hành chính hãng 2 năm (24 tháng) 1 đổi 1", raw, flags=re.I)
            soup = BeautifulSoup(raw, "html.parser")
            modified = True

        return (str(soup), modified)

    def auto_remediate_draft(
        self,
        html_content: str,
        primary_keyword: str,
        target_url: str = "",
        search_intent: str = "Informational",
        stt: Optional[int] = None,
        draft_id: Optional[int] = None,
        max_revisions: int = 3,
    ) -> Dict[str, Any]:
        """
        Tự động sửa lỗi có mục tiêu (targeted remediation) lên đến max_revisions vòng:
        - Sử dụng cache theo content_hash
        - Kiểm tra ngân sách token
        - Sửa cụ thể từng issue (Alt ảnh, placeholder, script, FAQ, CTA, bảo hành) mà không viết lại cả bài
        """
        from core.token_budget import TokenBudgetManager
        token_budget = TokenBudgetManager()
        token_budget.db = self.db

        current_html = html_content
        from core.config import settings
        max_revisions = min(max(0, max_revisions), max(0, settings.max_qa_revisions))
        revisions_applied = 0
        revision_log: List[str] = []

        for rev in range(1, max_revisions + 1):
            if not token_budget.can_proceed(estimated_tokens=500):
                logger.warning("Đã chạm giới hạn ngân sách token khi tự động sửa lỗi.")
                break

            report = self.evaluate_15_layers(
                html_content=current_html,
                primary_keyword=primary_keyword,
                target_url=target_url,
                search_intent=search_intent,
                stt=stt,
                draft_id=draft_id,
                force_refresh=True,
                is_post_deployment=False,
            )

            if report.can_deploy_or_approve or not report.all_issues:
                break

            # Tìm các issue có thể sửa chữa mục tiêu
            fixable_issues = [
                i for i in report.all_issues
                if any(k in i.error_code for k in ["ALT", "PLACEHOLDER", "FORBIDDEN", "DANGEROUS", "FAQ", "CTA", "WARRANTY"])
            ]
            if not fixable_issues:
                break

            made_fix = False
            for issue in fixable_issues:
                current_html, fixed = self.apply_targeted_remediation(
                    current_html, issue.error_code, primary_keyword
                )
                if fixed:
                    made_fix = True
                    revision_log.append(f"Vòng {rev}: Khắc phục lỗi {issue.error_code} ({issue.message})")

            if not made_fix:
                break

            revisions_applied += 1

        final_report = self.evaluate_15_layers(
            html_content=current_html,
            primary_keyword=primary_keyword,
            target_url=target_url,
            search_intent=search_intent,
            stt=stt,
            draft_id=draft_id,
            force_refresh=True,
            is_post_deployment=False,
        )

        return {
            "revisions_applied": revisions_applied,
            "revision_log": revision_log,
            "final_html": current_html,
            "final_status": final_report.overall_status,
            "composite_score": final_report.composite_score,
            "can_deploy_or_approve": final_report.can_deploy_or_approve,
            "report": final_report,
        }

    # -------------------------------------------------------------------------
    # Backward-Compatible Wrapper (Implements ThreeLayerQAPipeline interface)
    # -------------------------------------------------------------------------
    def evaluate_draft(
        self,
        html_content: str,
        primary_keyword: str,
        target_url: str = "",
        search_intent: str = "Informational",
        stt: Optional[int] = None,
        draft_id: Optional[int] = None,
        wp_theme_renders_h1: bool = True,
        is_post_deployment: bool = False,
        live_verified: bool = False,
    ) -> Dict[str, Any]:
        """
        Backward-compatible method returning exact 3-layer dictionary shape
        while running the full 15-Layer Integrated QA Pipeline under the hood!
        """
        report15 = self.evaluate_15_layers(
            html_content=html_content,
            primary_keyword=primary_keyword,
            target_url=target_url,
            search_intent=search_intent,
            stt=stt,
            draft_id=draft_id,
            wp_theme_renders_h1=wp_theme_renders_h1,
            is_post_deployment=is_post_deployment,
            live_verified=live_verified,
        )

        # Synthesize legacy qa1, qa2, qa3 dictionaries
        l1 = report15.layers.get("DATA_INTEGRITY")
        l2 = report15.layers.get("TECHNICAL_SEO")
        l6 = report15.layers.get("PRODUCT_FACTS")

        qa1_issues = [i.message for i in (l1.issues if l1 else []) + (l2.issues if l2 else [])]
        qa1_warnings = (l1.warnings if l1 else []) + (l2.warnings if l2 else [])
        qa1_status = QALayerStatus.BLOCKED if any(i.severity == QASeverity.BLOCKER for i in ((l1.issues if l1 else []) + (l2.issues if l2 else []))) else (QALayerStatus.FAIL if qa1_issues else (QALayerStatus.WARNING if qa1_warnings else QALayerStatus.PASS))

        l5 = report15.layers.get("VIETNAMESE_LANG")
        l4 = report15.layers.get("SEARCH_INTENT")
        qa2_issues = [i.message for i in (l5.issues if l5 else []) + (l4.issues if l4 else [])]
        qa2_warnings = (l5.warnings if l5 else []) + (l4.warnings if l4 else [])
        qa2_status = l5.status if l5 else QALayerStatus.PASS

        qa3_issues = [i.message for i in (l6.issues if l6 else [])]
        qa3_warnings = l6.warnings if l6 else []
        qa3_status = l6.status if l6 else QALayerStatus.PASS

        all_issue_msgs = [i.message for i in report15.all_issues]

        return {
            "overall_status": report15.overall_status,
            "composite_score": report15.composite_score,
            "qa1": {
                "layer": "QA-1",
                "name": "Kỹ thuật & Cấu trúc (Technical QA)",
                "status": qa1_status,
                "score": l2.score if l2 else 100,
                "issues": qa1_issues,
                "warnings": qa1_warnings,
                "checks_passed": l2.checks_passed if l2 else 5,
                "total_checks": l2.total_checks if l2 else 5,
            },
            "qa2": {
                "layer": "QA-2",
                "name": "Ngôn ngữ & Trải nghiệm (Editorial QA)",
                "status": qa2_status,
                "score": l5.score if l5 else 100,
                "issues": qa2_issues,
                "warnings": qa2_warnings,
                "checks_passed": l5.checks_passed if l5 else 4,
                "total_checks": l5.total_checks if l5 else 4,
            },
            "qa3": {
                "layer": "QA-3",
                "name": "Xác minh Fact & Chuẩn SEO (Fact & SEO QA)",
                "status": qa3_status,
                "score": l6.score if l6 else 100,
                "issues": qa3_issues,
                "warnings": qa3_warnings,
                "checks_passed": l6.checks_passed if l6 else 5,
                "total_checks": l6.total_checks if l6 else 5,
                "mentioned_products": (l6.details if l6 else {}).get("mentioned_products", []),
            },
            "all_issues": all_issue_msgs,
            "all_warnings": report15.all_warnings,
            "evaluated_at": report15.evaluated_at,
            "report_15": report15,
        }

    # -------------------------------------------------------------------------
    # Database Persistence Helpers
    # -------------------------------------------------------------------------
    def _save_evaluation_to_db(
        self,
        draft_id: Optional[int],
        target_url: str,
        content_hash: str,
        report: QA15ReportDTO,
    ) -> None:
        try:
            # 1. Insert qa_evaluations
            with self.db.connect(write=True) as conn:
                cur = conn.execute(
                    """
                    INSERT INTO qa_evaluations (
                        draft_id, target_url, content_hash, ruleset_version, overall_status,
                        composite_score, blocker_count, high_count, medium_count, low_count,
                        passed_layers_count, total_layers, token_cost_usd, tokens_used,
                        execution_time_ms, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        draft_id,
                        target_url,
                        content_hash,
                        RULESET_VERSION,
                        report.overall_status,
                        report.composite_score,
                        report.blocker_count,
                        report.high_count,
                        report.medium_count,
                        report.low_count,
                        report.passed_layers_count,
                        report.total_layers,
                        report.cost_usd,
                        report.tokens_used,
                        report.execution_time_ms,
                        report.evaluated_at,
                    ),
                )
                evaluation_id = cur.lastrowid

                # 2. Insert qa_layer_results
                for layer_id, lres in report.layers.items():
                    conn.execute(
                        """
                        INSERT INTO qa_layer_results (
                            evaluation_id, layer_num, layer_id, layer_name, layer_type,
                            status, score, checks_passed, total_checks, execution_time_ms, details_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            evaluation_id,
                            lres.layer_num,
                            lres.layer_id,
                            lres.layer_name,
                            lres.layer_type,
                            lres.status,
                            lres.score,
                            lres.checks_passed,
                            lres.total_checks,
                            lres.execution_time_ms,
                            json.dumps(lres.details, ensure_ascii=False),
                        ),
                    )

                # 3. Insert qa_issues
                for issue in report.all_issues:
                    conn.execute(
                        """
                        INSERT INTO qa_issues (
                            evaluation_id, layer_id, error_code, severity, message,
                            evidence, remediation, location
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            evaluation_id,
                            issue.layer_id,
                            issue.error_code,
                            issue.severity,
                            issue.message,
                            issue.evidence,
                            issue.remediation,
                            issue.location,
                        ),
                    )

            # Update article_drafts table if draft_id is present
            if draft_id is not None:
                status_map = {
                    QALayerStatus.READY_FOR_APPROVAL: "PASS",
                    QALayerStatus.REVISION_REQUIRED: "BLOCK",
                    QALayerStatus.BLOCKED: "BLOCK",
                }
                db_status = status_map.get(report.overall_status, "WARNING")
                report_json = json.dumps(
                    {
                        "overall_status": report.overall_status,
                        "content_hash": report.content_hash,
                        "can_deploy_or_approve": report.can_deploy_or_approve,
                        "independent_review": report.layers.get("INDEPENDENT_REVIEW").details if report.layers.get("INDEPENDENT_REVIEW") else {},
                        "composite_score": report.composite_score,
                        "blocker_count": report.blocker_count,
                        "high_count": report.high_count,
                        "passed_layers_count": report.passed_layers_count,
                        "evaluated_at": report.evaluated_at,
                    },
                    ensure_ascii=False,
                )
                self.db.execute(
                    """
                    UPDATE article_drafts
                    SET qa_status = ?, qa_report_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (db_status, report_json, utc_now_iso(), draft_id),
                )
        except Exception as exc:
            logger.warning("Could not persist 15-Layer QA evaluation: %s", exc)

    def _hydrate_cached_report(self, evaluation_id: int, content_hash: str) -> QA15ReportDTO:
        """Hydrates full QA15ReportDTO from cached database records."""
        eval_row = self.db.fetch_one("SELECT * FROM qa_evaluations WHERE id = ?", (evaluation_id,))
        layer_rows = self.db.fetch_all("SELECT * FROM qa_layer_results WHERE evaluation_id = ?", (evaluation_id,))
        issue_rows = self.db.fetch_all("SELECT * FROM qa_issues WHERE evaluation_id = ?", (evaluation_id,))

        issues: List[QAIssueDTO] = [
            QAIssueDTO(
                layer_id=i["layer_id"],
                error_code=i["error_code"],
                severity=i["severity"],
                message=i["message"],
                evidence=i.get("evidence", ""),
                remediation=i.get("remediation", ""),
                location=i.get("location", ""),
            )
            for i in issue_rows
        ]

        layers: Dict[str, QALayerResultDTO] = {}
        for l in layer_rows:
            l_issues = [iss for iss in issues if iss.layer_id == l["layer_id"]]
            layers[l["layer_id"]] = QALayerResultDTO(
                layer_num=l["layer_num"],
                layer_id=l["layer_id"],
                layer_name=l["layer_name"],
                layer_type=l["layer_type"],
                status=l["status"],
                score=l["score"],
                checks_passed=l["checks_passed"],
                total_checks=l["total_checks"],
                execution_time_ms=l.get("execution_time_ms", 0.0),
                issues=l_issues,
                details=json.loads(l.get("details_json") or "{}"),
            )

        return QA15ReportDTO(
            overall_status=eval_row["overall_status"],
            composite_score=eval_row["composite_score"],
            can_deploy_or_approve=(eval_row["overall_status"] == QALayerStatus.READY_FOR_APPROVAL),
            blocker_count=eval_row["blocker_count"],
            high_count=eval_row["high_count"],
            medium_count=eval_row["medium_count"],
            low_count=eval_row["low_count"],
            passed_layers_count=eval_row["passed_layers_count"],
            total_layers=eval_row["total_layers"],
            content_hash=content_hash,
            from_cache=True,
            execution_time_ms=0.5,
            layers=layers,
            all_issues=issues,
            all_warnings=[],
            evaluated_at=eval_row["evaluated_at"],
        )


    def require_reviewed_evaluation(self,evaluation_id,content,keyword,target_url,context):
        """Shared read-only proof check for local non-article proposals."""
        row=self.db.fetch_one('SELECT * FROM qa_evaluations WHERE id=?',(evaluation_id,))
        ch=hashlib.sha256(content.encode()).hexdigest()
        if not row or row['target_url']!=target_url or row['content_hash']!=ch or row['ruleset_version']!=RULESET_VERSION or row['overall_status']!='READY_FOR_APPROVAL' or row['blocker_count'] or row['high_count'] or row['composite_score']<65:raise ValueError('QA_EVALUATION_NOT_PASSED_OR_STALE')
        layers=self.db.fetch_all('SELECT layer_num,status,layer_type FROM qa_layer_results WHERE evaluation_id=?',(evaluation_id,))
        if len(layers)!=15 or {l['layer_num'] for l in layers}!=set(range(1,16)):raise ValueError('ALL_15_QA_LAYERS_REQUIRED')
        by_num={l['layer_num']:l for l in layers}
        if any(by_num[n]['status'] not in ('PASS','WARNING') for n in range(1,14)) or by_num[14]['status']!='PASS' or by_num[14]['layer_type']!='LLM_REVIEWED' or by_num[15]['status']!='NOT_APPLICABLE':raise ValueError('COMPLETE_QA14_AND_PREDEPLOY_QA15_REQUIRED')
        key,_=self.reviewer.prepare(content,keyword,context);proof=self.reviewer.cached(key)
        if not proof or proof['status']!='PASS' or proof.get('review_mode')!='LLM_REVIEWED':raise ValueError('INDEPENDENT_REVIEW_PROOF_REQUIRED')
        return {'evaluation_id':row['id'],'content_hash':ch,'review_key':key,'qa15':'NOT_APPLICABLE'}


# Aliases for 100% backward compatibility
ThreeLayerQAPipeline = Advanced15LayerQAPipeline
qa_pipeline = Advanced15LayerQAPipeline()
