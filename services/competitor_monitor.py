"""
HTD SEO AI Command Center — Competitor & Keyword Intelligence Engine (Phase 4).
Strictly implements Section 6 of Master Prompt:
- Tracks competitors across HTD core product categories:
  1. Android Box ô tô (Zestech, Vietmap, Gotech, Icar, Safeview)
  2. Camera hành trình (Vietmap, 70mai, Xiaomi, Blackvue)
  3. Cảm biến áp suất lốp TPMS (Steelmate, Icar Ellisafe, Michelin)
  4. Phụ kiện & giải pháp VinFast (VF3, VF5, VF6, VF7, VF8, VF9, VFe34)
  5. Bộ kích bình & máy bơm lốp (Xiaomi 70mai, Baseus, Michelin)
- Compares Competitor URL vs HTD URL on intent, technical specs, FAQ, structured data
- Generates Competitor Gap Report:
  Keyword -> HTD URL -> Competitor URL -> Difference -> Evidence -> Proposed Action -> Priority
- Graceful offline fallback: Displays NOT VERIFIED when external connection is absent;
  never fabricates fake ranking data.
"""
from __future__ import annotations

import json
import re
import hashlib
import ipaddress
from urllib.parse import urlparse, urljoin
from typing import Any, Dict, List, Optional
import requests
from bs4 import BeautifulSoup

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.config import settings
from core.logging_utils import get_logger
from core.normalization import normalize_url

logger = get_logger("competitor_monitor")

DEFAULT_COMPETITORS: List[Dict[str, str]] = [
    {"domain": "vietmap.vn", "name": "Vietmap", "category": "Camera hành trình & Android Box"},
    {"domain": "zestech.vn", "name": "Zestech", "category": "Android Box & Màn hình Android"},
    {"domain": "gotech.vn", "name": "Gotech", "category": "Màn hình ô tô thông minh"},
    {"domain": "icar.vn", "name": "Icar", "category": "Cảm biến áp suất lốp TPMS & Android Box"},
    {"domain": "steelmate.com.vn", "name": "Steelmate", "category": "Cảm biến áp suất lốp & Cảnh báo điểm mù"},
]


class CompetitorIntelligenceService:
    """Theo dõi và phân tích đối thủ cạnh tranh cho HTD Việt Nam."""

    def __init__(self, db: Optional[DatabaseManager] = None, http_session: Optional[Any] = None):
        self.db = db or db_manager
        self.http = http_session or requests

    @staticmethod
    def _valid_url(url):
        try:
            parsed = urlparse(str(url))
            host = (parsed.hostname or '').lower()
        except ValueError:
            return False
        if parsed.scheme != "https" or not host or parsed.username or parsed.password:
            return False
        if host == 'localhost' or host.endswith(('.local', '.internal')):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return '.' in host

    def configuration(self):
        row = self.db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='competitor_monitor'")
        try:
            config = json.loads(row['config_json']) if row else {}
            config = config if isinstance(config, dict) else {}
        except (ValueError, TypeError):
            config = {}
        if not config.get('serp_source') and settings.serp_provider=='serpapi':
            config['serp_source']={'provider':'serpapi'}
        return config

    def save_targets(self,targets):
        """Save operator-supplied targets only; secrets remain in .env."""
        if not isinstance(targets,list) or len(targets)>100:
            raise ValueError('Danh sách tối đa 100 URL đối thủ.')
        clean=[];seen=set()
        for item in targets:
            if not isinstance(item,dict):raise ValueError('Mỗi target phải là một dòng cấu hình hợp lệ.')
            keyword=str(item.get('keyword') or '').strip()
            htd=str(item.get('htd_url') or '').strip();competitor=str(item.get('competitor_url') or '').strip()
            if not keyword and not htd and not competitor:continue
            if not keyword or not self._valid_url(htd) or not self._valid_url(competitor) or urlparse(htd).hostname not in ('htd.net.vn','www.htd.net.vn'):
                raise ValueError('Mỗi dòng cần keyword, URL HTD và URL đối thủ HTTPS hợp lệ.')
            if urlparse(competitor).hostname in ('htd.net.vn','www.htd.net.vn'):
                raise ValueError('URL đối thủ phải thuộc website khác HTD.')
            if any(urlparse(u).query or urlparse(u).fragment for u in (htd,competitor)):
                raise ValueError('Nhập URL bài viết không có query/fragment hoặc credential.')
            identity=(keyword,normalize_url(htd),normalize_url(competitor))
            if identity in seen:continue
            seen.add(identity);clean.append({'keyword':keyword,'htd_url':htd,'competitor_url':competitor})
        config=self.configuration()
        config['targets']=clean
        if settings.serp_provider=='serpapi':config['serp_source']={'provider':'serpapi'}
        # Preserve unrelated configuration; never accept credentials from the editor.
        self.db.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES ('competitor_monitor','NOT_VERIFIED','NOT_VERIFIED',?,?) ON CONFLICT(service_name) DO UPDATE SET config_json=excluded.config_json,status=excluded.status,updated_at=excluded.updated_at",(json.dumps(config,ensure_ascii=False),utc_now_iso()))
        return len(clean)

    def get_competitor_clusters(self) -> List[Dict[str, Any]]:
        """Lấy danh sách các nhóm sản phẩm và đối thủ tương ứng."""
        return [
            {
                "cluster": "Android Box ô tô",
                "competitors": ["zestech.vn", "vietmap.vn", "icar.vn", "gotech.vn"],
                "focus_keywords": [
                    "android box cho ô tô",
                    "android box cho xe mazda",
                    "android box cho xe vinfast",
                    "so sánh android box ô tô",
                ],
                "htd_flagship": "HTD D14 Ultra New / D15 Ultra / D10 Pro",
            },
            {
                "cluster": "Cảm biến áp suất lốp TPMS",
                "competitors": ["steelmate.com.vn", "icar.vn", "michelin.vn"],
                "focus_keywords": [
                    "cảm biến áp suất lốp ô tô",
                    "cảm biến áp suất lốp van trong",
                    "cảm biến áp suất lốp cho xe vinfast",
                ],
                "htd_flagship": "HTD TP-D23",
            },
            {
                "cluster": "Camera hành trình",
                "competitors": ["vietmap.vn", "70mai.vn", "blackvue.com.vn"],
                "focus_keywords": [
                    "camera hành trình cảnh báo giao thông",
                    "camera hành trình 2k quay đêm nét",
                    "lắp camera hành trình ô tô",
                ],
                "htd_flagship": "HTD C20 2K ADAS",
            },
            {
                "cluster": "Bộ kích bình & Máy bơm lốp",
                "competitors": ["70mai.vn", "baseus.vn", "michelin.vn"],
                "focus_keywords": [
                    "bộ kích bình ô tô kiêm bơm lốp",
                    "máy bơm lốp ô tô tự ngắt",
                ],
                "htd_flagship": "HTD Smart Jump Starter & Pump",
            },
        ]

    def discover_targets(self,limit=None):
        """Discover real URLs from SERP; never infer a competitor URL from a brand."""
        from connectors.serpapi import SerpApiConnector
        limit=max(0,min(10,settings.autonomous_serp_keywords_per_run if limit is None else limit))
        if settings.serp_provider!='serpapi' or not settings.serpapi_api_key:
            return {'status':'BLOCKED_BY_CONFIGURATION','reason':'SERPAPI_REQUIRED_FOR_DISCOVERY'}
        config=self.configuration();targets=config.get('targets',[])
        if not isinstance(targets,list):targets=[]
        rows=self.db.fetch_all("SELECT m.primary_keyword,k.primary_matched_url,COALESCE(MAX(o.opportunity_score),0) AS score FROM content_master m JOIN keyword_url_matches k ON k.stt=m.stt LEFT JOIN opportunities o ON o.stt=m.stt WHERE k.primary_matched_url IS NOT NULL AND k.recommended_action!='HOLD' AND NOT EXISTS (SELECT 1 FROM competitor_audit_runs a WHERE a.keyword=m.primary_keyword AND a.status LIKE 'DISCOVERY_%' AND a.checked_at>=strftime('%Y-%m-%d %H:%M:%S','now','-7 days')) GROUP BY m.stt ORDER BY score DESC,m.stt LIMIT ?",(limit,))
        found=0;attempted=0
        for row in rows:
            if len(targets)>=100:break
            attempted+=1;proof=SerpApiConnector(self.db,self.http).search(row['primary_keyword'])
            chosen=next((r for r in proof.get('results',[]) if self._valid_url(r['url']) and urlparse(r['url']).hostname not in ('htd.net.vn','www.htd.net.vn','www.youtube.com','youtube.com','www.facebook.com','facebook.com','www.tiktok.com') and not urlparse(r['url']).query and not urlparse(r['url']).fragment),None) if proof.get('verified') else None
            if chosen and not any(t.get('keyword')==row['primary_keyword'] and t.get('competitor_url')==chosen['url'] for t in targets):
                targets.append({'keyword':row['primary_keyword'],'htd_url':row['primary_matched_url'],'competitor_url':chosen['url']});found+=1
            self.db.execute('INSERT INTO competitor_audit_runs (keyword,htd_url,competitor_url,status,checked_at,evidence_json) VALUES (?,?,?,?,?,?)',(row['primary_keyword'],row['primary_matched_url'],chosen['url'] if chosen else '', 'DISCOVERY_SUCCESS' if chosen else 'DISCOVERY_NOT_VERIFIED',utc_now_iso(),json.dumps({k:v for k,v in proof.items() if k!='results'},ensure_ascii=False)))
        if found:self.save_targets(targets)
        return {'status':'SUCCESS' if found else 'SKIPPED' if not attempted else 'NOT_VERIFIED','targets_added':found,'keywords_checked':attempted}

    def audit_competitor_url(
        self,
        url: str,
        timeout: int = 10,
        http_session: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Quét URL đối thủ đã cấu hình với timeout và giới hạn redirect.
        Nếu không có kết nối mạng hoặc lỗi HTTP: trả về NOT_VERIFIED hoặc HTTP_ERROR mà không bịa số liệu.
        """
        if not url or not str(url).strip():
            return {
                "url": "",
                "status": "NO_URL_PROVIDED",
                "verified": False,
                "note": "Không có URL đối thủ được cung cấp.",
            }

        checked_at = utc_now_iso()
        if not self._valid_url(url):
            return {"url": str(url), "status": "NOT_VERIFIED", "verified": False, "checked_at": checked_at, "reason": "INVALID_CONFIGURED_URL"}
        norm = normalize_url(url)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 HTD-SEO-Auditor/1.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

        client = http_session or self.http
        try:
            final_url = str(url).strip()
            for _ in range(6):
                resp = client.get(final_url, headers=headers, timeout=max(1, min(30, timeout)), allow_redirects=False)
                if resp.status_code not in (301, 302, 303, 307, 308):
                    break
                final_url = urljoin(final_url, resp.headers.get('Location') or '')
                if not self._valid_url(final_url):
                    raise ValueError('Invalid redirect destination')
            else:
                raise ValueError('Redirect limit exceeded')
            if resp.status_code != 200:
                return {
                    "url": norm,
                    "status": "HTTP_ERROR",
                    "http_status": resp.status_code,
                    "verified": False,
                    "checked_at": checked_at,
                    "note": f"Phản hồi HTTP {resp.status_code}",
                }

            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup.find_all(['script', 'style', 'noscript']):
                tag.decompose()
            title = soup.title.get_text(strip=True) if soup.title else ""
            meta_desc_el = soup.find("meta", attrs={"name": re.compile(r"description", re.I)})
            meta_desc = meta_desc_el.get("content", "").strip() if meta_desc_el else ""

            h1_el = soup.find("h1")
            h1 = h1_el.get_text(strip=True) if h1_el else ""
            h2_list = [h.get_text(strip=True) for h in soup.find_all("h2")][:8]

            text = soup.get_text(" ", strip=True)
            if not (title or h1) or len(text.strip()) < 10 or re.search(r'just a moment|access denied|captcha|verify you are human', title, re.I):
                return {"url": norm, "final_url": final_url, "status": "NOT_VERIFIED", "verified": False,
                        "checked_at": checked_at, "http_status": 200, "reason": "NO_VERIFIABLE_PAGE_CONTENT"}
            words = [w for w in text.split() if len(w) > 1]

            has_table = bool(soup.find("table"))
            has_faq = bool(soup.find(attrs={"class": re.compile(r"faq|accordion", re.I)}))

            return {
                "url": norm,
                "final_url": final_url,
                "status": "VERIFIED",
                "verified": True,
                "title": title,
                "meta_description": meta_desc,
                "h1": h1,
                "h2_sections": h2_list,
                "word_count": len(words),
                "has_comparison_table": has_table,
                "has_faq": has_faq,
                "analyzed_at": checked_at,
                "checked_at": checked_at,
                "http_status": 200,
                "content_hash": hashlib.sha256(resp.text.encode('utf-8')).hexdigest(),
                "serp_verified": False,
            }

        except Exception as exc:
            logger.info("Competitor HTTP check failed: %s", type(exc).__name__)
            return {
                "url": norm,
                "status": "NOT_VERIFIED",
                "verified": False,
                "error": type(exc).__name__,
                "checked_at": checked_at,
                "note": "NOT VERIFIED: Chưa kết nối được trang đối thủ hoặc đang chạy ở chế độ offline.",
            }

    def generate_gap_report_for_keyword(
        self,
        keyword: str,
        htd_url: str,
        competitor_url: str = "",
        http_session: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        So sánh URL HTD với URL đối thủ và tạo Competitor Gap Report có thể hành động.
        """
        # Fetch HTD page data from local DB or crawl snapshot
        htd_page = self.db.fetch_one(
            "SELECT * FROM crawled_pages WHERE normalized_url = ?",
            (normalize_url(htd_url) if self._valid_url(htd_url) else '',)
        )

        htd_h1 = htd_page.get("h1") or "Chưa audit" if htd_page else "Chưa có snapshot"
        htd_wc = int(htd_page.get("word_count") or 0) if htd_page else 0
        htd_has_table = bool(htd_page.get("has_table") or 0) if htd_page else False

        # If competitor_url provided and online, audit it
        comp_data = self.audit_competitor_url(competitor_url, http_session=http_session) if competitor_url else {
            "status": "NO_URL_PROVIDED", "verified": False
        }

        # Identify actionable gaps
        gaps: List[str] = []
        proposed_action = "KEEP"

        if not htd_page:
            gaps.append("Trang HTD chưa được quét trong cơ sở dữ liệu crawled_pages.")
            proposed_action = "RUN_AUDIT"
        elif comp_data.get('verified') and htd_wc < int(comp_data.get('word_count') or 0):
            gaps.append("Trang đối thủ đã kiểm tra có nhiều nội dung hiển thị hơn; cần biên tập viên đánh giá mức hữu ích.")
            proposed_action = "CONTENT_REVIEW"

        if comp_data.get('verified') and comp_data.get('has_comparison_table') and not htd_has_table:
            gaps.append("Trang HTD chưa có bảng so sánh thông số kỹ thuật chuẩn MASTER PRODUCT.")
            if proposed_action == "KEEP":
                proposed_action = "ADD_SPECS_TABLE"

        return {
            "keyword": keyword,
            "htd_url": htd_url,
            "htd_word_count": htd_wc,
            "htd_h1": htd_h1,
            "competitor_url": competitor_url or "Chưa cấu hình",
            "competitor_status": comp_data.get("status", "NOT_VERIFIED"),
            "verified": bool(comp_data.get('verified')),
            "comparison_status": "VERIFIED" if htd_page and comp_data.get('verified') else "NOT_VERIFIED",
            "evidence": comp_data,
            "checked_at": comp_data.get('checked_at') or utc_now_iso(),
            "gaps": gaps,
            "proposed_action": proposed_action,
            "priority": "P0" if len(gaps) >= 2 else "P1",
            "generated_at": utc_now_iso(),
        }

    def get_all_gap_reports(self, targets=None) -> List[Dict[str, Any]]:
        """Tạo báo cáo tổng hợp khoảng trống đối thủ cho các từ khóa cốt lõi của HTD."""
        reports = []
        targets = self.configuration().get('targets', []) if targets is None else targets
        if not isinstance(targets, list):
            return reports
        for target in targets[:100]:
            if not isinstance(target, dict):
                continue
            keyword, url, competitor = (str(target.get(k) or '') for k in ('keyword', 'htd_url', 'competitor_url'))
            report = self.generate_gap_report_for_keyword(keyword, url, competitor)
            self.db.execute("INSERT INTO competitor_audit_runs (keyword,htd_url,competitor_url,status,checked_at,evidence_json) VALUES (?,?,?,?,?,?)",
                            (keyword,url,competitor,report['competitor_status'],report['checked_at'],json.dumps(report['evidence'],ensure_ascii=False)))
            reports.append(report)
        return reports

    def audit_configured(self, targets=None):
        config = self.configuration()
        configured = config.get('targets', []) if targets is None else targets
        if not isinstance(configured, list) or not configured:
            return {'status': 'BLOCKED_BY_CONFIGURATION', 'reason': 'NO_CONFIGURED_COMPETITOR_URLS', 'reports': [], 'verified_online': 0}
        reports = self.get_all_gap_reports(configured)
        verified = sum(r['verified'] for r in reports)
        source = config.get('serp_source') or {}
        serp_cache = {}
        for report in reports:
            keyword = report['keyword']
            if keyword not in serp_cache:
                serp_cache[keyword] = self._verify_serp(keyword, source)
            serp = serp_cache[keyword]
            match = next((r for r in serp.get('results', []) if report['verified'] and normalize_url(r['url']) == normalize_url(report['competitor_url'])), None)
            report['serp_verified'] = bool(serp.get('verified') and match)
            report['serp_evidence'] = {k:v for k,v in serp.items() if k != 'results'}
            if report['serp_verified']:
                report['serp_evidence']['position'] = match['position']
            combined = 'SUCCESS' if report['verified'] and report['serp_verified'] else 'NOT_VERIFIED'
            self.db.execute("INSERT INTO competitor_audit_runs (keyword,htd_url,competitor_url,status,checked_at,evidence_json) VALUES (?,?,?,?,?,?)",
                            (keyword,report['htd_url'],report['competitor_url'],combined,utc_now_iso(),json.dumps({'page':report['evidence'],'serp':report['serp_evidence']},ensure_ascii=False)))
        complete = bool(reports) and len(reports) == len(configured) and verified == len(reports) and all(r.get('serp_verified') for r in reports)
        labels = {r.get('serp_evidence',{}).get('data_label') for r in reports if r.get('serp_verified')}
        data_label = next(iter(labels)) if len(labels)==1 else 'MIXED' if labels else 'NONE'
        complete = complete and data_label != 'MIXED'
        return {'status': 'SUCCESS' if complete else 'NOT_VERIFIED', 'reason': '' if complete else 'SERP_SOURCE_NOT_VERIFIED' if verified else 'COMPETITOR_PAGES_NOT_VERIFIED',
                'reports': reports, 'verified_online': verified if data_label=='LIVE' else 0, 'verified_pages': verified, 'reports_count': len(reports), 'data_label': data_label,
                'page_status': 'VERIFIED' if reports and verified == len(reports) else 'NOT_VERIFIED',
                'serp_status': 'VERIFIED' if complete else 'NOT_VERIFIED', 'checked_at': utc_now_iso()}

    def _verify_serp(self, keyword, source):
        unavailable = {'verified': False, 'checked_at': utc_now_iso(), 'reason': 'MISSING_SERP_SOURCE'}
        if isinstance(source,dict) and source.get('provider')=='serpapi':
            from connectors.serpapi import SerpApiConnector
            return SerpApiConnector(self.db,self.http).search(keyword)
        if not isinstance(source, dict) or not keyword or not source.get('provider') or not self._valid_url(source.get('endpoint')):
            return unavailable
        try:
            endpoint = source['endpoint']
            response = self.http.get(endpoint, params={'q':keyword}, timeout=10, allow_redirects=False)
            if response.status_code != 200:
                return {**unavailable, 'reason': f'SERP_HTTP_{response.status_code}'}
            body = response.json()
            raw = body.get('organic_results', body.get('results'))
            if not isinstance(raw, list) or not raw or body.get('error'):
                return {**unavailable, 'reason': 'INVALID_SERP_RESPONSE'}
            rows, positions = [], set()
            for item in raw:
                url = item.get('link') or item.get('url')
                position = item.get('position')
                if not self._valid_url(url) or type(position) is not int or position < 1 or position in positions:
                    return {**unavailable, 'reason': 'INVALID_SERP_RESULT'}
                positions.add(position)
                rows.append({'url': url, 'position': position})
            label = body.get('data_label', 'LIVE')
            if label not in ('LIVE', 'MOCK', 'IMPORTED'):
                return {**unavailable, 'reason': 'INVALID_SERP_LABEL'}
            return {'verified': True, 'provider': source['provider'], 'source_url': endpoint, 'keyword': keyword,
                    'checked_at': utc_now_iso(), 'data_label': label, 'results': rows,
                    'response_hash': hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()}
        except Exception as exc:
            return {**unavailable, 'reason': f'SERP_{type(exc).__name__}'}


competitor_monitor = CompetitorIntelligenceService()

