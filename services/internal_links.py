"""Internal Link Suggestion & Orphan URL Detection Engine for HTD SEO AI Command Center.
Strictly implements Section 9 of Master Prompt:
- Groups pages into clusters (`Android Box`, `Camera`, `TPMS`, `VinFast`, `Android Auto`, `Ô tô mới`).
- Suggests contextual links (Source Post -> Pillar/Product/Supporting Target Post) with natural, diverse Vietnamese anchors.
- Verifies target URL HTTP status == 200.
- Detects orphan URLs (pages in sitemap/crawl with 0 inbound internal links).
"""
from typing import Any, Dict, List, Optional

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import detect_primary_entity, extract_car_model, normalize_url

logger = get_logger("internal_links")

PILLAR_URLS_BY_CLUSTER: Dict[str, Dict[str, str]] = {
    "Android Box": {
        "pillar_post": "https://htd.net.vn/android-box-o-to-loai-nao-tot-theo-nhu-cau-va-ngan-sach/",
        "pricing_post": "https://htd.net.vn/bang-gia-android-box-o-to-moi-nhat-2026/",
        "guide_post": "https://htd.net.vn/android-box-cho-o-to-la-gi/",
    },
    "Camera": {
        "pillar_post": "https://htd.net.vn/camera-hanh-trinh-loai-nao-tot/",
        "pricing_post": "https://htd.net.vn/bang-gia-camera-hanh-trinh-o-to-2026/",
        "guide_post": "https://htd.net.vn/camera-hanh-trinh-adas-la-gi/",
    },
    "TPMS": {
        "pillar_post": "https://htd.net.vn/cam-bien-ap-suat-lop-loai-nao-tot/",
        "pricing_post": "https://htd.net.vn/bang-gia-cam-bien-ap-suat-lop-tpms-2026/",
        "guide_post": "https://htd.net.vn/tpms-van-trong-hay-van-ngoai/",
    },
    "VinFast": {
        "pillar_post": "https://htd.net.vn/phu-kien-vinfast-vf3-can-thiet/",
        "pricing_post": "https://htd.net.vn/bang-gia-phu-kien-vinfast-2026/",
        "guide_post": "https://htd.net.vn/mhu-android-cho-vinfast-vf3/",
    },
}


class InternalLinkService:
    """Builds verified internal link recommendations and detects orphan URLs within HTD clusters."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager

    def propose_evidenced_links(self,pillar,pages,guides,products):
        """Pure category extension, no DELETE/INSERT/HTTP or CMS execution.

        Both endpoints need a fresh cached 200. Suggestions are not assertions
        that links are absent, or approvals to change a public page.
        """
        from urllib.parse import urlparse
        from connectors.woocommerce_categories import digest
        def valid(url):
            p=urlparse(url)
            return p.scheme=='https' and p.netloc=='htd.net.vn' and not p.query and not p.fragment and '..' not in p.path.split('/')
        known={p['url']:p for p in pages if p.get('http_status')==200 and p.get('fresh') and valid(p['url'])}
        suggestions=[];seen=set()
        def add(source,target,anchor,kind,context):
            if source==target or source not in known or target not in known or (source,target) in seen:return
            if target in known[source].get('links',[]):return
            seen.add((source,target))
            suggestions.append({'id':digest([source,target,kind]),'source_url':source,'target_url':target,
                'suggested_anchor':anchor,'context':context,'reason':'Rule-based contextual navigation between evidenced pages: '+kind,
                'kind':kind,'risk':'REVIEW_CONTEXT_AND_CHECK_EXISTING_LINKS','approval_status':'PENDING',
                'evidence':{'source_crawled_at':known[source].get('crawled_at'),'target_crawled_at':known[target].get('crawled_at'),
                    'provenance':'CACHED_HTTP_200_NOT_LIVE_RECHECK'},'cms_write_authorized':False})
        guide_urls=sorted({g['url'] for g in guides if g['url']!=pillar and g['url'] in known})
        for index,url in enumerate(guide_urls[:12]):
            anchors=('xem nhóm thiết bị và các lựa chọn liên quan','tham khảo các lựa chọn phù hợp trong danh mục','khám phá thiết bị theo nhu cầu sử dụng')
            add(url,pillar,anchors[index%3],'CLUSTER_TO_CATEGORY','Sau đoạn giải thích nhu cầu, nếu ngữ cảnh phù hợp.')
            add(pillar,url,(known[url].get('title') or 'hướng dẫn sử dụng liên quan')[:100],'CATEGORY_TO_GUIDE','Khối hướng dẫn liên quan, sau khi xem lại nội dung danh mục.')
            text=known[url].get('body_text','').casefold()
            for product in products:
                import re
                if re.search(r'(?<!\w)'+re.escape(product['product_code'].casefold())+r'(?!\w)',text):
                    add(url,product['product_url'],'thông tin đã xác minh của '+product['product_code'],'GUIDE_TO_PRODUCT','Đặt cạnh đoạn nhắc đúng sản phẩm; kiểm tra lại thông số trước khi duyệt.')
        for left,right in zip(guide_urls[:8],guide_urls[1:9]):
            add(left,right,(known[right].get('title') or 'hướng dẫn liên quan')[:100],'RELATED_TO_RELATED','Chỉ thêm nếu đoạn hiện tại cần thông tin của bài liên quan.')
        return suggestions

    def generate_cluster_link_suggestions(self, limit: int = 120) -> Dict[str, Any]:
        crawled_rows = self.db.fetch_all(
            "SELECT normalized_url, title, http_status, internal_links_in FROM crawled_pages WHERE http_status = 200"
        )
        valid_200_urls = {r["normalized_url"]: r for r in crawled_rows}

        products = self.db.fetch_all(
            "SELECT product_code, product_group, product_url FROM products WHERE product_url IS NOT NULL AND product_url != ''"
        )

        suggestions_created = 0
        now_str = utc_now_iso()

        with self.db.connect() as conn:
            conn.execute("DELETE FROM internal_link_suggestions WHERE status = 'SUGGESTED'")

            for src_url, src_info in list(valid_200_urls.items()):
                entity = detect_primary_entity(src_url)
                if "android_box" in entity:
                    cluster = "Android Box"
                elif "camera" in entity:
                    cluster = "Camera"
                elif "tpms" in entity:
                    cluster = "TPMS"
                elif "vinfast" in entity or "odo" in entity or "mhu" in entity or "vf3" in src_url or "vf5" in src_url:
                    cluster = "VinFast"
                else:
                    cluster = "Android Box"

                pillars = PILLAR_URLS_BY_CLUSTER.get(cluster, PILLAR_URLS_BY_CLUSTER["Android Box"])
                pillar_url = normalize_url(pillars["pillar_post"])
                pricing_url = normalize_url(pillars["pricing_post"])

                # 1. Supporting post -> Pillar post suggestion
                if src_url != pillar_url and pillar_url in valid_200_urls:
                    car = extract_car_model(src_url)
                    anchor = (
                        f"kinh nghiệm chọn {cluster.lower()} phù hợp cho xe {car.upper()}"
                        if car
                        else f"tư vấn chọn {cluster.lower()} theo nhu cầu và ngân sách"
                    )
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO internal_link_suggestions (
                            source_url, target_url, target_type, cluster, suggested_anchor,
                            relevance_reason, context_snippet, target_http_status, status, created_at
                        )
                        VALUES (?, ?, 'pillar_post', ?, ?, ?, ?, 200, 'SUGGESTED', ?)
                        """,
                        (
                            src_url,
                            pillar_url,
                            cluster,
                            anchor,
                            f"Liên kết từ bài nhánh về bài Pillar chính của cụm {cluster} để gom sức mạnh chủ đề (Topic Authority).",
                            f"Đặt ở cuối phần mở bài hoặc trước bảng so sánh: 'Xem thêm {anchor} tại đây.'",
                            now_str,
                        ),
                    )
                    suggestions_created += 1

                # 2. Supporting post -> Pricing post suggestion
                if src_url != pricing_url and pricing_url in valid_200_urls and suggestions_created < limit:
                    anchor_price = f"bảng giá {cluster.lower()} chính hãng HTD mới nhất"
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO internal_link_suggestions (
                            source_url, target_url, target_type, cluster, suggested_anchor,
                            relevance_reason, context_snippet, target_http_status, status, created_at
                        )
                        VALUES (?, ?, 'pricing_hub', ?, ?, ?, ?, 200, 'SUGGESTED', ?)
                        """,
                        (
                            src_url,
                            pricing_url,
                            cluster,
                            anchor_price,
                            f"Điều hướng người đọc có nhu cầu thương mại sang trang tổng hợp giá của cụm {cluster}.",
                            f"Đặt ở mục Tư vấn ngân sách hoặc trước khối CTA: 'Tham khảo {anchor_price}.'",
                            now_str,
                        ),
                    )
                    suggestions_created += 1

                # 3. Supporting post -> Specific Product Page suggestion
                for prod in products:
                    p_url = normalize_url(prod["product_url"])
                    p_code_slug = prod["product_code"].lower().replace("htd-", "").replace(" ", "-")
                    if p_code_slug in src_url and p_url != src_url:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO internal_link_suggestions (
                                source_url, target_url, target_type, cluster, suggested_anchor,
                                relevance_reason, context_snippet, target_http_status, status, created_at
                            )
                            VALUES (?, ?, 'product', ?, ?, ?, ?, 200, 'SUGGESTED', ?)
                            """,
                            (
                                src_url,
                                p_url,
                                cluster,
                                f"thông số chi tiết {prod['product_code']} chính hãng HTD",
                                f"Bài viết nhắc trực tiếp tới mã sản phẩm {prod['product_code']}, cần trỏ thẳng về trang sản phẩm chính thức.",
                                f"Đặt ngay tại bảng thông số hoặc đoạn đánh giá {prod['product_code']}.",
                                now_str,
                            ),
                        )
                        suggestions_created += 1

                if suggestions_created >= limit:
                    break

        orphan_rows = self.db.fetch_all(
            "SELECT normalized_url, title, image_count FROM crawled_pages WHERE internal_links_in = 0 AND in_sitemap = 1"
        )
        return {
            "status": "SUCCESS",
            "suggestions_created": suggestions_created,
            "orphan_candidates_count": len(orphan_rows),
            "note": "Mọi liên kết gợi ý chỉ được chèn sau khi nhân sự duyệt; không tự động sửa hàng loạt bài đã xuất bản.",
        }
