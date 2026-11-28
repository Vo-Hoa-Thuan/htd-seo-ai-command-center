"""Server-owned evidence statements and read-method contracts before consent."""
import json


READ_METHODS = {'inspect', 'sync_google', 'sync_sitemap', 'analyze_keywords'}


def ground_read_methods(value, context, tools):
    plan = json.loads(json.dumps(value))
    sources = context.get('sources', [])
    available = [s for s in sources if s.get('available')]
    counts = context.get('counts', {})
    if available:
        facts = []
        for source in available:
            quantity = format(source['record_count'], ',').replace(',', '.')
            facts.append(f"{source['source']} ({source['data_label']}): {quantity} dòng, "
                         f"{source['range_start']}–{source['through_date']}")
        summary = 'Dữ liệu đã lưu: ' + '; '.join(facts) + '.'
        summary += (f" Đã quét {counts.get('crawled_pages', 0)} trang; sitemap có {counts.get('sitemap_urls', 0)} URL; "
                    f"Content Master có {counts.get('content_master', 0)} đề tài và {counts.get('product_facts', 0)} thông tin sản phẩm.")
        if any(s['basis'] == 'PERIOD_AGGREGATE' for s in available):
            summary += ' Dữ liệu tổng hợp kỳ đang có không bị mất; cần bổ sung dữ liệu theo ngày gắn đúng property để chạy báo cáo từ khóa.'
        summary += ' Chưa đủ đầu vào thì thu thập bằng chứng trước khi viết bài. Thứ hạng tự nhiên và trích dẫn Google AI cần được đo riêng.'
        if context.get('campaign'):
            summary = ('Mục tiêu: ' + '; '.join(context['campaign']['keywords']) + '. Trang chính: '
                       + context['campaign']['primary_url'] + '. ' + summary)
        plan['analysis'] = summary

    by_label = {details[0]: tool for tool, details in tools.items() if tool in context.get('tools', {})}
    kept, seen = [], set()
    for option in plan['options']:
        tool = by_label.get(option['label'])
        if tool in READ_METHODS:
            if tool in seen:
                continue
            seen.add(tool)
            benefit, limitation = tools[tool][1], 'Kế hoạch chỉ chạy sau khi bạn duyệt; kết quả không phải cam kết thứ hạng.'
            if tool == 'inspect':
                limitation = 'Chỉ chẩn đoán dữ liệu và đầu vào tại máy; chưa lập báo cáo thứ hạng hoặc viết bài.'
            elif tool == 'sync_google':
                benefit = 'Bổ sung dữ liệu Google theo ngày, gắn đúng property HTD, để phân tích từ khóa và trang đích.'
                limitation = 'Cần quyền đọc Google còn hiệu lực. Dữ liệu Google này thuộc HTD, không phải dữ liệu đối thủ.'
            elif tool == 'sync_sitemap':
                limitation = 'Chỉ lưu các URL thực sự đọc được. Nếu không đọc được sitemap thì báo chưa xác minh.'
            elif tool == 'analyze_keywords':
                benefit = 'Trả bảng từ khóa, URL, clicks, lượt hiển thị, vị trí GSC trung bình và hướng xử lý từ dữ liệu đã lưu.'
                limitation = 'Cần GSC LIVE theo ngày đúng property; Plan bổ sung một lần đồng bộ nếu thiếu. Không lập lịch hoặc viết bài.'
            option = dict(label=option['label'], benefit=benefit, limitations=limitation)
        kept.append(option)
    plan['options'] = kept

    # These read methods have fixed, reviewed contracts. A small model cannot
    # substitute scheduling, repeat API calls, or omit the promised report.
    # Custom methods/clarifications retain their separately validated AI graph.
    methods = [by_label.get(o['label']) for o in kept]
    if (methods and all(t in READ_METHODS for t in methods) and not context.get('clarification')
            and not context.get('campaign')
            and (context.get('phase') != 'EXECUTION_PLAN' or len(methods) == 1)):
        steps, positions = [], {}

        def add(tool, args=None, dependencies=None):
            if tool in positions:
                return positions[tool]
            steps.append({'tool': tool, 'args': args or {}, 'depends_on': dependencies or [],
                          'title': tools[tool][0], 'reason': tools[tool][1]})
            positions[tool] = len(steps)
            return len(steps)

        daily = next((s for s in sources if s.get('source') == 'GSC'), {})
        for tool in methods:
            if tool == 'analyze_keywords':
                if not context.get('keyword_scope'):
                    continue
                deps = []
                if daily.get('basis') != 'SCOPED_DAILY' or daily.get('data_label') != 'LIVE':
                    if 'sync_google' not in context['tools']:
                        continue
                    deps = [add('sync_google', {'days': 28})]
                add(tool, dependencies=deps)
            else:
                add(tool, {'days': 28} if tool == 'sync_google' else {})
        if steps:
            plan['steps'] = steps
            # Method selection and the Run button collect consent. No target
            # choice is needed for the fixed read contracts above.
            plan['questions'] = []
    return plan
