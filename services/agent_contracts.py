"""Read-only capability checks and server-owned descriptions for Agent plans."""
import json

from core.config import settings
from core.db import utc_now_iso
from core.normalization import normalize_url, slugify_vi

VERSION = 'seo-agent-v5-grounded-methods'
STATES = {
    'HOLD': 'Đang HOLD; cần bổ sung bằng chứng, không tự viết bài.',
    'MERGE_REVIEW': 'Cần rà soát gộp nội dung, không tạo bài mới.',
    'NOT_PLANNED': 'Chưa có kế hoạch nội dung đã xác minh.',
    'NO_RECENT_SIGNAL': 'Chưa có tín hiệu mới hoặc vấn đề đủ điều kiện tối ưu.',
    'PLAN_OUTDATED': 'Kế hoạch không còn khớp hành động hoặc URL hiện tại.',
    'TASK_NOT_AVAILABLE': 'Tác vụ đã hoàn tất, chờ duyệt hoặc đang bị chặn.',
    'WAITING_QA': 'Đã có bản thảo cần QA; không viết trùng.',
    'URL_NOT_VERIFIED': 'Chưa đủ bằng chứng URL/Post ID để viết hoặc tối ưu.',
    'DAILY_LIMIT': 'Đã hết lượt tạo bài hôm nay.',
    'CONFIGURATION': 'Writer/reviewer chưa đủ cấu hình Ollama và Groq Free.',
    'READY': 'Đã đủ điều kiện chọn viết/tối ưu tại thời điểm kiểm tra.',
}


def inventory(db, topics):
    from services.autonomous_planner import AutonomousPlanner
    # candidates() only reads SQLite; the sentinel prevents constructing a provider.
    reader = AutonomousPlanner(db, llm=object())
    ids = [r['stt'] for r in topics]
    candidates = {r['stt']: r for r in reader.candidates(selected_stts=ids)} if ids else {}
    facts = bool(db.fetch_one('SELECT 1 FROM product_facts LIMIT 1'))
    today = utc_now_iso()[:10]
    created = db.fetch_one("SELECT COUNT(*) AS n FROM content_optimization_runs WHERE SUBSTR(created_at,1,10)=? AND status IN ('GENERATED','QA_PENDING','APPROVAL_PENDING','DRAFT_DELIVERED','LOCAL_APPROVED')", (today,))['n']
    capacity = max(0, settings.autonomous_daily_article_limit - created)
    configured = settings.writer_provider == 'ollama' and settings.qa_reviewer_provider == 'groq' and settings.groq_free_review_mode and bool(settings.qa_reviewer_api_key or settings.groq_api_key)
    output = []
    for topic in topics:
        identity = topic['stt']
        match = db.fetch_one('SELECT recommended_action,primary_matched_url FROM keyword_url_matches WHERE stt=? ORDER BY id DESC LIMIT 1', (identity,)) or {}
        action = match.get('recommended_action') or 'HOLD'
        raw_url = match.get('primary_matched_url') or ('/' + slugify_vi(topic['primary_keyword']) + '/' if action == 'NEW' else '')
        url = normalize_url(raw_url) if raw_url else ''
        planned = db.fetch_one('SELECT p.*,r.status AS plan_status,t.kanban_status FROM autonomous_plan_items p JOIN autonomous_plan_runs r ON r.plan_key=p.plan_key JOIN seo_tasks t ON t.id=p.task_id WHERE p.stt=? ORDER BY p.updated_at DESC LIMIT 1', (identity,)) or {}
        planning = facts and identity in candidates and action in ('UPDATE', 'NEW') and candidates[identity]['recommended_action'] == action
        state = action if action in ('HOLD', 'MERGE_REVIEW') else 'NOT_PLANNED'
        if action in ('UPDATE', 'NEW'):
            if not planned or planned.get('plan_status') != 'VERIFIED': state = 'NOT_PLANNED'
            elif planned['action'] != action or planned['target_url'] != url: state = 'PLAN_OUTDATED'
            elif planned['due_date'] > today: state = 'SCHEDULED_LATER'
            elif planned['kanban_status'] in ('Done', 'Review', 'Blocked', 'Rejected'): state = 'TASK_NOT_AVAILABLE'
            elif not planning: state = 'NO_RECENT_SIGNAL'
            elif db.fetch_one("SELECT 1 FROM content_optimization_runs WHERE task_id=? AND draft_id IS NOT NULL AND status IN ('GENERATED','QA_PENDING','APPROVAL_PENDING')", (planned['task_id'],)): state = 'WAITING_QA'
            else:
                page = db.fetch_one('SELECT http_status FROM crawled_pages WHERE normalized_url IN (?,?) ORDER BY id DESC LIMIT 1', (url, url.rstrip('/'))) or {}
                post = db.fetch_one('SELECT wp_post_id FROM wordpress_posts WHERE url IN (?,?) AND is_mock=0', (url, url.rstrip('/')))
                good_url = (page.get('http_status') == 200 and bool(post)) if action == 'UPDATE' else (page.get('http_status') == 404 and not post)
                state = 'URL_NOT_VERIFIED' if not good_url else 'DAILY_LIMIT' if not capacity else 'CONFIGURATION' if not configured else 'READY'
        output.append(dict(topic, action=action, target_url=url, due_date=planned.get('due_date', ''), state=state, planning_eligible=bool(planning)))
    return output, capacity


def explain(topic):
    if topic['state'] == 'SCHEDULED_LATER': return 'Chưa đến lịch: ' + topic['due_date'] + '.'
    return STATES.get(topic['state'], 'Chưa đủ điều kiện.')


def check(plan, context):
    if context.get('version') != VERSION: raise ValueError('AGENT_PLAN_REANALYSIS_REQUIRED')
    topics = {r['stt']: r for r in context['topics']}
    writes, ready_writes = [], []
    campaign_audits = {n for n, s in enumerate(plan['steps'], 1) if s['tool'] == 'audit_campaign'}
    if campaign_audits and not context.get('campaign'): raise ValueError('AGENT_CAMPAIGN_NOT_BOUND')
    def ancestors(number):
        result = set()
        for dep in plan['steps'][number-1]['depends_on']:
            result.add(dep); result.update(ancestors(dep))
        return result
    for number, step in enumerate(plan['steps'], 1):
        tool = step['tool']
        if context.get('campaign') and tool in ('plan_content', 'generate_content'):
            if not (campaign_audits & ancestors(number)): raise ValueError('AGENT_PRIMARY_LANDING_AUDIT_REQUIRED')
        if tool == 'generate_content':
            deferred = deferred_topics(plan, number)
            if any(topics[i].get('state') != 'READY' and not (i in deferred and topics[i].get('planning_eligible')) for i in step['args']['ids']): raise ValueError('AGENT_TOPIC_NOT_READY')
            writes.extend(step['args']['ids'])
            ready_writes.extend(i for i in step['args']['ids'] if i not in deferred)
        if tool == 'plan_content' and any(not topics[i].get('planning_eligible') for i in step['args']['ids']):
            raise ValueError('AGENT_TOPIC_NOT_ELIGIBLE_FOR_PLANNING')
    if len(writes) != len(set(writes)): raise ValueError('AGENT_DUPLICATE_CONTENT_TASK')
    if len(ready_writes) > context.get('content_capacity', 0) or len(writes) > context.get('content_daily_limit', context.get('content_capacity', 0)): raise ValueError('AGENT_DAILY_CAPACITY_EXCEEDED')


def deferred_topics(plan, number):
    """Only an explicit ancestor scheduling the same topic can defer readiness."""
    seen, planned = set(), set()
    def visit(index):
        if index in seen: return
        seen.add(index)
        parent = plan['steps'][index-1]
        if parent['tool'] == 'plan_content': planned.update(parent['args']['ids'])
        for dependency in parent['depends_on']: visit(dependency)
    for index in plan['steps'][number-1]['depends_on']: visit(index)
    return planned


def canonicalize(plan, context, tools):
    """Bind visible promises to the actual tool and targets before human consent."""
    from services.agent_grounding import ground_read_methods
    plan = ground_read_methods(plan, context, tools)
    topics = {r['stt']: r['primary_keyword'] for r in context['topics']}
    pages = {r['id']: r['url'] for r in context['pages']}
    kept, aliases, content_seen, read_seen = [], {}, {}, {}
    for number, step in enumerate(plan['steps'], 1):
        tool, args = step['tool'], step['args']
        deps = sorted({aliases[d] for d in step['depends_on']})
        if tool in ('audit_pages', 'competitor_audit', 'sync_google', 'sync_sitemap'):
            key = json.dumps([tool, args], sort_keys=True)
            previous = read_seen.get(key)
            if previous:
                barriers = {previous}
                def visit(index):
                    for dependency in kept[index-1]['depends_on']:
                        if dependency not in barriers:
                            barriers.add(dependency); visit(dependency)
                visit(previous)
                # Repeat reads with the same known barriers add no new task.
                # Preserve a requested read after a genuinely new dependency.
                if set(deps) <= barriers:
                    aliases[number] = previous
                    continue
            read_seen[key] = len(kept) + 1
        if tool in ('generate_content', 'plan_content'):
            remaining = [i for i in args['ids'] if (tool, i) not in content_seen]
            if not remaining:
                # Collapsing a repeated write must not discard a later barrier.
                previous = {content_seen[(tool, i)] for i in args['ids']}
                if len(previous) != 1 or any(d not in previous and d >= min(previous) for d in deps):
                    raise ValueError('AGENT_DUPLICATE_CONTENT_TASK')
                for index in previous:
                    kept[index-1]['depends_on'] = sorted(set(kept[index-1]['depends_on']) | {d for d in deps if d < index})
                aliases[number] = max(content_seen[(tool, i)] for i in args['ids'])
                continue
            args['ids'] = remaining
            for identity in remaining: content_seen[(tool, identity)] = len(kept) + 1
        targets = ([context['campaign']['primary_url']] if tool == 'audit_campaign' else
                   [pages[i] for i in args.get('ids', [])] if tool == 'audit_pages' else [topics[i] for i in args.get('ids', [])])
        title = tools[tool][0] + (': ' + '; '.join(targets) if targets else '')
        step.update(title=title[:160], reason=tools[tool][1], depends_on=deps)
        aliases[number] = len(kept) + 1
        kept.append(step)
    plan['steps'] = kept
    return plan


def live_issues(db, step, context=None):
    if step['tool'] not in ('generate_content', 'plan_content'): return []
    ids = step['args']['ids']
    rows = [db.fetch_one('SELECT stt,primary_keyword FROM content_master WHERE stt=?', (i,)) for i in ids]
    if any(r is None for r in rows): return ['Đề tài đã thay đổi; cần phân tích lại.']
    topics, capacity = inventory(db, rows)
    if context:
        expected = {r['stt']: r for r in context['topics']}
        if any(any(r.get(key) != expected.get(r['stt'], {}).get(key) for key in ('primary_keyword', 'action', 'target_url')) for r in topics):
            return ['Đề tài, hành động hoặc URL đã thay đổi; cần phân tích lại trước khi thực hiện.']
    if step['tool'] == 'generate_content':
        if len(ids) > capacity: return ['Không đủ lượt tạo bài hôm nay cho toàn bộ đề tài đã chọn.']
        return [r['primary_keyword'] + ': ' + explain(r) for r in topics if r['state'] != 'READY']
    return [r['primary_keyword'] + ': chưa đủ điều kiện lập lịch (hành động/bằng chứng/tín hiệu).' for r in topics if not r['planning_eligible']]
