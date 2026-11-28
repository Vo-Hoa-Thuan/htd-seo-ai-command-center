"""User-owned keyword/landing objective and read-only campaign evidence.

Taxonomy pages are real targets, not invented WordPress post IDs. This module
never writes to a CMS or promises rankings/AI citations.
"""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

from core.db import utc_now_iso

SERVICE = 'priority_seo_campaign'
AUDIT_SERVICE = 'priority_seo_campaign_audit'


def fold(text):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD', text.lower().replace('đ', 'd'))
                           if not unicodedata.combining(c)).split())


def identity(value):
    return hashlib.sha256(json.dumps({k: value[k] for k in ('keywords', 'primary_url', 'primary_kind')},
                                     sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def valid(value):
    if not isinstance(value, dict): return False
    keywords = value.get('keywords')
    if not isinstance(keywords, list) or not 1 <= len(keywords) <= 5: return False
    if any(not isinstance(k, str) or not k.strip() or len(k) > 120 for k in keywords): return False
    if len(set(map(fold, keywords))) != len(keywords): return False
    try:
        p = urlparse(value.get('primary_url', ''))
        return (p.scheme == 'https' and p.hostname == 'htd.net.vn' and not p.username and not p.password
                and p.port in (None, 443) and not p.query and not p.fragment and p.path.startswith('/')
                and value.get('primary_kind') in ('POST', 'PRODUCT_CATEGORY'))
    except (TypeError, ValueError): return False


def save(db, keywords, primary_url, primary_kind, *, actor):
    value = {'keywords': keywords, 'primary_url': primary_url, 'primary_kind': primary_kind}
    if not valid(value): raise ValueError('INVALID_SEO_CAMPAIGN')
    value.update(campaign_id=identity(value), configured_by=actor, configured_at=utc_now_iso())
    with db.connect() as conn:
        conn.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES (?,'ACTIVE','LOCAL',?,?) ON CONFLICT(service_name) DO UPDATE SET status=excluded.status,config_json=excluded.config_json,updated_at=excluded.updated_at",
                     (SERVICE, json.dumps(value, ensure_ascii=False), utc_now_iso()))
    return value


def current(db):
    row = db.fetch_one('SELECT config_json,status FROM integration_settings WHERE service_name=?', (SERVICE,)) or {}
    try: value = json.loads(row.get('config_json') or '{}')
    except (ValueError, TypeError): return {}
    return value if row.get('status') == 'ACTIVE' and valid(value) and value.get('campaign_id') == identity(value) else {}


def for_query(db, query):
    value = current(db)
    if not value: return {}
    query_folded = fold(query)
    explicit_urls = re.findall(r'https://[^\s<>]+', query)
    if explicit_urls and not any(value['primary_url'].rstrip('/') in u for u in explicit_urls): return {}
    ranking_goal = any(word in query_folded for word in ('tu khoa', 'top ', 'google', 'gg ', 'search', 'day nhanh', 'seo'))
    if not (ranking_goal or query_folded in map(fold, value['keywords'])): return {}
    if not any(fold(keyword) in query_folded for keyword in value['keywords']): return {}
    return {k: value[k] for k in ('campaign_id', 'keywords', 'primary_url', 'primary_kind')}


def latest_audit(db, campaign=None):
    campaign = campaign or current(db)
    row = db.fetch_one('SELECT config_json FROM integration_settings WHERE service_name=?', (AUDIT_SERVICE,)) or {}
    try: result = json.loads(row.get('config_json') or '{}')
    except (ValueError, TypeError): return {}
    return result if isinstance(result, dict) and result.get('campaign_id') == campaign.get('campaign_id') else {}


def relevant(campaign, keyword):
    return any(fold(k) in fold(keyword) for k in campaign['keywords'])


def fresh(result):
    try:
        checked = datetime.strptime(result['checked_at'], '%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
        return timedelta(0) <= datetime.now(timezone.utc) - checked < timedelta(hours=24)
    except (KeyError, TypeError, ValueError): return False


def editorial_objective(value):
    return {'goal': 'Ưu tiên ' + '; '.join(value['keywords']) + '. Trang chính: ' + value['primary_url'],
            'method': 'Cải thiện trang chính và nội dung hỗ trợ đúng mục tiêu',
            'clarification': 'Campaign ' + value['campaign_id'] + '. Chỉ lập lịch đề tài liên quan; ưu tiên cải thiện bài cũ và liên kết đến trang chính khi có bằng chứng. Không hứa thứ hạng/AI citation hoặc tự sửa danh mục public.'}


def bind_plan(plan, context):
    """Attach the standing primary-target check to an UNAPPROVED plan preview.

    The final expanded scope is hashed, displayed and separately consented to.
    A narrow local-only or explicit-URL scope never acquires this capability.
    """
    campaign = context.get('campaign')
    if not campaign or 'audit_campaign' not in context['tools']: return plan
    result = json.loads(json.dumps(plan))
    positions = [n for n, s in enumerate(result['steps'], 1) if s['tool'] == 'audit_campaign']
    if len(positions) > 1: raise ValueError('AGENT_DUPLICATE_CAMPAIGN_AUDIT')
    if not positions:
        for step in result['steps']: step['depends_on'] = [n + 1 for n in step['depends_on']]
        result['steps'].insert(0, {'tool': 'audit_campaign', 'args': {}, 'title': 'Primary landing audit',
                                   'reason': 'User keyword objective', 'depends_on': []})
        position = 1
    else: position = positions[0]
    for n, step in enumerate(result['steps'], 1):
        if step['tool'] in ('plan_content', 'generate_content'):
            if n < position: raise ValueError('AGENT_CAMPAIGN_AUDIT_MUST_PRECEDE_CONTENT')
            step['depends_on'] = sorted(set(step['depends_on']) | {position})
    result['analysis'] = ('Mục tiêu ưu tiên: ' + '; '.join(campaign['keywords']) + '. Trang chính: '
                          + campaign['primary_url'] + '. Kiểm tra trang chính trước khi lập lịch nội dung hỗ trợ.\n\n'
                          + result['analysis'])
    return result


def audit(db, expected, *, auditor=None, serp=None, gsc=None, continue_check=None):
    """One landing HTTP audit, one index inspection, max five cached SERP reads.

    GSC metrics stay in the local result, never the model planning snapshot.
    SUCCESS means complete evidence gathering, not healthy SEO or top 3.
    """
    from core.automation_runtime import RuntimeStore
    from services.page_auditor import PageAuditorService
    from services.incremental_sync import active_gsc_rows
    from connectors.serpapi import SerpApiConnector
    from connectors.gsc import GSCConnector
    from core.normalization import normalize_url

    campaign = current(db)
    fields = ('campaign_id', 'keywords', 'primary_url', 'primary_kind')
    if not campaign or not isinstance(expected, dict) or set(expected) != set(fields) or expected != {k: campaign[k] for k in fields}:
        return {'status': 'BLOCKED', 'reason': 'AGENT_CAMPAIGN_CHANGED'}
    def allowed(): return ((RuntimeStore(db).state() or {}).get('mode') == 'RUNNING'
                           and current(db).get('campaign_id') == campaign['campaign_id']
                           and (continue_check is None or continue_check()))
    if not allowed(): return {'status': 'STOPPED'}
    url = campaign['primary_url']
    in_sitemap = bool(db.fetch_one('SELECT 1 FROM sitemap_urls WHERE normalized_url=? AND is_active=1', (normalize_url(url),)))
    page = (auditor or PageAuditorService(db)).crawl_live_url(url, in_sitemap=in_sitemap)
    page_ok = page.get('http_status') == 200 and page.get('final_url') == normalize_url(url) and not page.get('error')
    if not allowed(): return {'status': 'STOPPED'}
    try:
        inspection = (gsc or GSCConnector(db)).inspect_url_index_status(url)
    except Exception as exc: inspection = {'status': 'NOT_VERIFIED', 'reason': type(exc).__name__}
    rows = active_gsc_rows(db, 'LIVE', 28)
    keywords = []
    provider = serp or SerpApiConnector(db)
    try:
        account = provider.test_connection()
        free_plan = account.get('status') == 'SUCCESS' and account.get('quota', {}).get('plan_name') == 'Free Plan'
    except Exception: free_plan = False
    for keyword in campaign['keywords']:
        if not allowed(): return {'status': 'STOPPED'}
        metrics = [r for r in (rows or []) if fold(r['query']) == fold(keyword)]
        impressions = sum(r['impressions'] for r in metrics)
        clicks = sum(r['clicks'] for r in metrics)
        try: search = provider.search(keyword, capture_ai=True) if free_plan else {'verified': False, 'reason': 'FREE_SERP_PLAN_NOT_VERIFIED'}
        except Exception as exc: search = {'verified': False, 'reason': type(exc).__name__}
        is_live = (search.get('verified') is True and search.get('data_label') == 'LIVE'
                   and search.get('provider') == 'serpapi' and bool(search.get('checked_at'))
                   and isinstance(search.get('results'), list) and bool(search['results']))
        returned = search.get('results', []) if is_live else []
        own = [r for r in returned if urlparse(r['url']).hostname in ('htd.net.vn', 'www.htd.net.vn')]
        ai = search.get('ai_overview_evidence', {}) if is_live else {}
        ai_refs = ai.get('references', []) if ai.get('status') == 'VERIFIED_REFERENCES' else []
        own_ai = [r for r in ai_refs if urlparse(r['url']).hostname in ('htd.net.vn', 'www.htd.net.vn')]
        citation = {'status': ('CITED' if own_ai else 'NOT_CITED_IN_OBSERVED_OVERVIEW') if ai.get('status') == 'VERIFIED_REFERENCES' else 'NOT_VERIFIED',
            'overview_status': ai.get('status', 'NOT_VERIFIED'), 'reason': ai.get('reason'), 'checked_at': search.get('checked_at'),
            'htd_references': own_ai, 'primary_references': [r for r in own_ai if normalize_url(r['url']) == normalize_url(url)],
            'scope': 'INCLUDED_AI_OVERVIEW_ONLY_NOT_AI_MODE', 'reference_order_is_rank': False}
        keywords.append({'keyword': keyword, 'gsc': {'basis': 'LIVE_STORED_28D' if rows is not None else 'NOT_VERIFIED',
            'clicks': clicks if rows is not None else None, 'impressions': impressions if rows is not None else None,
            'average_position': sum(r['average_position'] * r['impressions'] for r in metrics) / impressions if impressions else None,
            'landing_urls_observed': sorted({r['page_url'] for r in metrics})},
            'organic_serp': {'status': 'VERIFIED' if is_live else 'NOT_VERIFIED', 'checked_at': search.get('checked_at'),
                'from_cache': search.get('from_cache'), 'returned_rows': len(returned), 'htd_rows': own,
                'primary_rows': [r for r in own if normalize_url(r['url']) == normalize_url(url)],
                'scope': 'PROVIDER_RETURNED_ROWS_ONLY', 'reason': search.get('reason')},
            'ai_search_citation': citation})
    components = [bool(page_ok), inspection.get('data_label') == 'LIVE' and bool(inspection.get('gsc_index_status'))
                  and not inspection['gsc_index_status'].startswith(('UNKNOWN', 'NOT_INSPECTED', 'API_ERROR')),
                  rows is not None, all(k['organic_serp']['status'] == 'VERIFIED' for k in keywords)]
    result = {'status': 'SUCCESS' if all(components) else 'PARTIAL' if any(components) else 'NOT_VERIFIED',
        'campaign_id': campaign['campaign_id'], 'keywords': keywords, 'primary_url': url, 'primary_kind': campaign['primary_kind'],
        'checked_at': utc_now_iso(), 'landing': page, 'index_inspection': inspection, 'wordpress_writes': 0,
        'cms_change_mode': 'LOCAL_PROPOSAL_ONLY' if campaign['primary_kind'] == 'PRODUCT_CATEGORY' else 'QA_GATED_POST_DRAFT',
        'ranking_goal': 'TOP_3_ORGANIC', 'ranking_guaranteed': False, 'ai_visibility_goal': 'VERIFIED_CITATION',
        'measurement_note': 'Organic positions and AI citations are separate. Missing returned rows are not an exhaustive ranking.'}
    if not allowed(): return {'status': 'STOPPED'}
    with db.connect() as conn:
        conn.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES (?,?,'LIVE',?,?) ON CONFLICT(service_name) DO UPDATE SET status=excluded.status,data_mode=excluded.data_mode,config_json=excluded.config_json,updated_at=excluded.updated_at",
                     (AUDIT_SERVICE, result['status'], json.dumps(result, ensure_ascii=False), utc_now_iso()))
    return result
