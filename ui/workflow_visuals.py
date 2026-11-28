"""Compact workflow dashboard: an honest progress ring, current task and short steps."""
from html import escape
from core.workflow_progress import safe_text,safe_url
from services.workflow_status import STATUS_NAMES,JOB_NAMES,obj,local_time

STEPS={
    "gsc_ga4_sync":("data","Dữ liệu"),
    "sitemap_crawl":("website","Website"),
    "technical_audit":("audit","Kỹ thuật"),
    "competitor_audit":("competitor","Đối thủ"),
    "opportunity_scoring":("score","Ưu tiên"),
    "content_optimization_proposals":("article","Bài viết"),
}
ICONS={
    "data":"M4 6c0-2 16-2 16 0s-16 2-16 0Zm0 0v12c0 3 16 3 16 0V6M4 12c0 3 16 3 16 0",
    "website":"M3 5h18v14H3zM3 9h18M7 7h.01M10 7h.01M7 13h4M7 16h8",
    "audit":"m8 12 3 3 6-7M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z",
    "competitor":"M4 19v-7h4v7M10 19V5h4v14M16 19V9h4v10",
    "score":"m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.8 1-6.1-4.4-4.3 6.1-.9z",
    "article":"M6 3h9l4 4v14H6zM14 3v5h5M9 12h7M9 16h7",
    "check":"m5 12 4 4L19 6",
    "clock":"M12 8v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    "warning":"M12 8v5M12 17h.01M3 20h18L12 3z",
    "lock":"M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3",
    "pause":"M8 5v14M16 5v14",
    "refresh":"M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-1l2 6M4 12l2 6a7 7 0 0 0 12-1",
}

STYLE="""<style>
.htd-flow{--wf-bg:#fff;--wf-ink:#18243b;--wf-muted:#7a869b;--wf-line:#e9edf4;--wf-soft:#f7f8fc;--wf-accent:#5851d8;--wf-green:#249d7c;--wf-amber:#c48728;--wf-red:#cf5e63;color:var(--wf-ink);font-family:Inter,"Segoe UI",sans-serif;box-sizing:border-box;background:var(--wf-bg);border:1px solid var(--wf-line);border-radius:22px;padding:24px 28px;margin:8px 0 16px;box-shadow:0 8px 32px #24355604}
.htd-flow[data-dark="true"]{--wf-bg:#172234;--wf-ink:#e9eef9;--wf-muted:#a6b0c4;--wf-line:#304056;--wf-soft:#1e2d42;--wf-accent:#a3a0ff;--wf-green:#54c6a7;--wf-amber:#e6b56d}
.htd-flow *{box-sizing:border-box}.htd-flow h2,.htd-flow h3,.htd-flow p,.htd-flow ol{margin:0;padding:0}.htd-flow svg.wf-icon{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.65;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}
.htd-flow .wf-top{display:flex;justify-content:space-between;align-items:center;gap:16px}.htd-flow h2{font-size:16px!important;font-weight:700!important;letter-spacing:-.25px;color:var(--wf-ink)}.htd-flow .wf-live{display:inline-flex;gap:7px;align-items:center;font-size:11px;color:var(--wf-muted);white-space:nowrap}.htd-flow .wf-dot{width:6px;height:6px;border-radius:50%;background:#bbc2d1}.htd-flow .wf-dot.wait{background:var(--wf-amber)}
.htd-flow .wf-overview{display:grid;grid-template-columns:166px minmax(0,1fr) 182px;align-items:center;gap:24px;margin:20px 0 26px}.htd-flow .wf-ring{width:156px;height:156px;display:block}.htd-flow .wf-ring-value{font-size:31px;font-weight:750;fill:var(--wf-ink);letter-spacing:-1px}.htd-flow .wf-ring-total{font-size:17px;font-weight:500;fill:var(--wf-muted)}.htd-flow .wf-ring-label{font-size:10px;fill:var(--wf-muted)}
.htd-flow .wf-focus{min-width:0;background:var(--wf-soft);border-radius:16px;padding:20px 22px;min-height:144px;display:flex;flex-direction:column;justify-content:center}.htd-flow .wf-focus-head{display:flex;align-items:center;gap:9px;color:var(--wf-accent);margin-bottom:8px}.htd-flow .wf-focus.warning .wf-focus-head{color:var(--wf-amber)}.htd-flow .wf-focus-icon{display:inline-flex;align-items:center;justify-content:center}.htd-flow .wf-focus-tag{font-size:10px;font-weight:650;letter-spacing:.55px}.htd-flow .wf-focus h3{font-size:23px!important;font-weight:700!important;letter-spacing:-.5px;line-height:1.3;color:var(--wf-ink);margin-bottom:7px}.htd-flow .wf-focus p{font-size:13px;line-height:1.6;color:var(--wf-muted);overflow-wrap:anywhere}.htd-flow .wf-focus a{display:inline-flex;align-self:flex-start;margin-top:12px;font-size:12px;font-weight:650;text-decoration:none;color:var(--wf-accent)}.htd-flow .wf-focus .wf-url{font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}.htd-flow .wf-stats{display:grid;gap:13px}.htd-flow .wf-stat{display:flex;align-items:center;gap:13px}.htd-flow .wf-stat-icon{width:34px;height:34px;border-radius:10px;display:grid;place-items:center;background:var(--wf-soft);color:var(--wf-muted)}.htd-flow .wf-stat-icon.attention{color:var(--wf-amber)}.htd-flow .wf-stat-icon.approval{color:var(--wf-accent)}.htd-flow .wf-stat strong{font-size:23px;font-weight:700;line-height:1.15;letter-spacing:-.4px;color:var(--wf-ink)}.htd-flow .wf-stat p{font-size:11px;color:var(--wf-muted);margin-top:2px}
.htd-flow .wf-steps{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;list-style:none;border-top:1px solid var(--wf-line);padding-top:20px}.htd-flow .wf-step{min-width:0;text-align:center;padding:8px 5px}.htd-flow .wf-node{display:inline-grid;place-items:center;position:relative;width:36px;height:36px;margin-bottom:8px;border-radius:12px;background:var(--wf-soft);color:#9aa4b5}.htd-flow .done .wf-node{background:#e8f6f0;color:var(--wf-green)}.htd-flow .working .wf-node{background:#efeeff;color:var(--wf-accent)}.htd-flow .attention .wf-node{background:#fff3df;color:var(--wf-amber)}.htd-flow .failed .wf-node{background:#fcebec;color:var(--wf-red)}.htd-flow .wf-node-mark{position:absolute;right:-4px;bottom:-3px;width:15px;height:15px;border-radius:50%;background:var(--wf-green);border:2px solid var(--wf-bg);display:grid;place-items:center;color:#fff}.htd-flow .wf-node-mark .wf-icon{width:9px;height:9px;stroke-width:2.5}.htd-flow .wf-step h3{font-size:13px!important;font-weight:650!important;color:var(--wf-ink);line-height:1.5}.htd-flow .wf-badge{display:block;font-size:10px;color:var(--wf-muted);line-height:1.5;margin-top:2px}.htd-flow .done .wf-badge{color:var(--wf-green)}.htd-flow .attention .wf-badge{color:var(--wf-amber)}.htd-flow .failed .wf-badge{color:var(--wf-red)}.htd-flow .working .wf-badge{color:var(--wf-accent)}.htd-flow .wf-footer{display:flex;align-items:center;justify-content:space-between;gap:12px;border-top:1px solid var(--wf-line);padding-top:14px;margin-top:12px;font-size:10px;color:var(--wf-muted)}.htd-flow .wf-sources{display:flex;gap:13px;align-items:center}.htd-flow .wf-source{display:inline-flex;align-items:center;gap:4px}.htd-flow .wf-source .wf-icon{width:13px;height:13px;color:var(--wf-green)}.htd-flow .wf-updated{display:inline-flex;align-items:center;gap:5px}.htd-flow .wf-updated .wf-icon{width:12px;height:12px}.htd-flow progress{display:block;width:100%;height:5px;border:0;accent-color:var(--wf-accent);margin:10px 0 4px}.htd-flow .wf-known-count{font-size:10px;color:var(--wf-muted)}
.htd-flow .wf-spinner{display:inline-block;width:17px;height:17px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;vertical-align:middle;animation:wf-spin .85s linear infinite;flex-shrink:0}.htd-flow .wf-live .wf-spinner{width:11px;height:11px;color:var(--wf-accent)}.htd-flow .wf-node .wf-spinner{width:19px;height:19px}.htd-flow.wf-timeline{border:0;box-shadow:none;background:transparent;padding:0 8px;margin:0}.htd-flow .wf-event{display:grid;grid-template-columns:64px 1fr;gap:13px;padding:0 0 15px;font-size:12px}.htd-flow .wf-event time{font-size:10px;color:var(--wf-muted);padding-top:2px}.htd-flow .wf-event-body{border-left:1px solid var(--wf-line);padding-left:15px;position:relative;min-width:0}.htd-flow .wf-event-body:before{content:"";position:absolute;left:-3px;top:6px;width:5px;height:5px;border-radius:50%;background:var(--wf-accent)}.htd-flow .wf-event-label{font-size:10px;color:var(--wf-muted);margin-bottom:3px}.htd-flow .wf-event-message{font-size:12px;color:var(--wf-ink);line-height:1.5;overflow-wrap:anywhere}.htd-flow .wf-empty{font-size:12px;color:var(--wf-muted)}
.htd-flow h2 span,.htd-flow h3 span{font-size:inherit!important;font-weight:inherit!important;line-height:inherit!important;color:inherit!important}
@keyframes wf-spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.htd-flow .wf-spinner{animation:none}}@media(max-width:1100px){.htd-flow .wf-overview{grid-template-columns:136px minmax(0,1fr);gap:18px}.htd-flow .wf-ring{width:130px;height:130px}.htd-flow .wf-stats{grid-column:1/-1;grid-template-columns:repeat(3,1fr);border-top:1px solid var(--wf-line);padding-top:16px}.htd-flow .wf-stat{justify-content:center}}@media(max-width:640px){.htd-flow{padding:18px;border-radius:17px}.htd-flow .wf-overview{grid-template-columns:1fr;margin-top:14px;gap:14px}.htd-flow .wf-ring{width:126px;height:126px;margin:0 auto}.htd-flow .wf-focus{min-height:128px;padding:16px}.htd-flow .wf-focus h3{font-size:20px!important}.htd-flow .wf-stats{gap:6px}.htd-flow .wf-stat{gap:7px}.htd-flow .wf-stat-icon{display:none}.htd-flow .wf-stat strong{font-size:20px}.htd-flow .wf-stat p{font-size:10px}.htd-flow .wf-steps{grid-template-columns:repeat(3,1fr);gap:8px}.htd-flow .wf-footer{font-size:9px;flex-wrap:wrap}}
</style>"""

SPINNER='<span class="wf-spinner" aria-hidden="true"></span>'

def e(value):return escape(safe_text(value,4000),quote=True)

def icon(name):
    path=ICONS.get(name,ICONS["clock"])
    return f'<svg class="wf-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="{path}"/></svg>'

def short(value,limit=110):
    value=safe_text(value,2000).strip()
    return value if len(value)<=limit else value[:limit].rsplit(" ",1)[0]+"…"

def clock(value):
    tail=str(value or "").rsplit(" ",1)[-1]
    return tail if tail.count(":")==2 else "—"

def status_style(status):
    if status=="COMPLETED":return "done","check"
    if status=="RUNNING":return "working","refresh"
    if status=="FAILED":return "failed","warning"
    if status in ("BLOCKED","NOT_VERIFIED","PARTIAL"):return "attention","warning"
    if status=="APPROVAL_PENDING":return "working","check"
    return "waiting","clock"

def ring(stages):
    total=len(stages);done=sum(s["status"]=="COMPLETED" for s in stages)
    colors={"done":"var(--wf-green)","working":"var(--wf-accent)","attention":"var(--wf-amber)","failed":"var(--wf-red)","waiting":"var(--wf-line)"}
    arcs=[]
    for i,stage in enumerate(stages):
        cls,_=status_style(stage["status"])
        arcs.append(f'<circle cx="70" cy="70" r="55" fill="none" pathLength="100" stroke="{colors[cls]}" stroke-width="7" stroke-linecap="round" stroke-dasharray="{max(1,100/max(1,total)-4):.2f} 100" stroke-dashoffset="{-i*100/max(1,total):.2f}" transform="rotate(-90 70 70)"/>')
    return f'<svg class="wf-ring" viewBox="0 0 140 140" role="img" aria-label="{done}/{total} công đoạn hoàn tất">{"".join(arcs)}<text x="70" y="69" text-anchor="middle" class="wf-ring-value">{done}<tspan class="wf-ring-total">/{total}</tspan></text><text x="70" y="87" text-anchor="middle" class="wf-ring-label">bước hoàn tất</text></svg>'

FOCUS_TITLES={"SOURCE_CONNECTION":"Kiểm tra kết nối","SOURCE_SYNC":"Tải dữ liệu Google","SITEMAP":"Đọc sitemap","KEYWORD_MATCHING":"Đối chiếu từ khóa","WORDPRESS_READ":"Đọc nội dung WordPress","COMPETITOR_DISCOVERY":"Tìm đối thủ","COMPETITOR_AUDIT":"Kiểm tra đối thủ","AUDIT_URL":"Kiểm tra trang","SEO_SCORING":"Chọn cơ hội SEO","PLAN_CACHE":"Chuẩn bị kế hoạch","AI_PLANNING":"AI đang lập kế hoạch","CONTENT_WRITING":"AI đang viết bài","QA_REPAIR":"AI đang sửa bài","QA_01_14":"Kiểm tra chất lượng","QA14_REVIEW":"Phúc khảo độc lập"}
ISSUE_COPY={
    "GEMINI_FREE_TIER_UNAVAILABLE":("Cần cấu hình Gemini","Project chưa có quyền dùng miễn phí."),
    "GEMINI_PERMISSION_DENIED":("Gemini chưa được cấp quyền","Kiểm tra quyền API của project."),
    "GEMINI_INVALID_CREDENTIAL":("Cần kiểm tra khóa Gemini","Khóa API chưa được chấp nhận."),
    "GEMINI_RATE_LIMITED":("AI đang bị giới hạn","Kiểm tra quota và hạn mức của project."),
    "GEMINI_TIMEOUT":("AI phản hồi quá chậm","Chưa nhận kết quả trong thời gian cho phép."),
    "OLLAMA_NOT_RUNNING":("Cần mở Ollama","Chưa kết nối được model trên máy."),
    "OLLAMA_TIMEOUT":("Ollama chưa hoàn tất","Chưa có bài được xác minh trong lượt này."),
    "OLLAMA_MODEL_NOT_INSTALLED":("Chưa có model local","Kiểm tra model tại Connections."),
    "OLLAMA_CONTEXT_LIMIT":("Bằng chứng quá dài","Cần tăng ngữ cảnh trong giới hạn RAM; dữ liệu chưa bị cắt."),
}

def build_workflow_board(view,dark=False):
    running=view["running"];stages=view["stages"];mode=view["mode"];issue=view.get("provider_issue") or {}
    stale_ids={j["job_id"] for j in view["stale"]}
    active=[j for j in running if j["job_id"] not in stale_ids] if mode=="RUNNING" else []
    active_kinds={j.get('display_kind',j["job_type"]) for j in active}
    title="Sẵn sàng cho lượt mới";description="Bấm START ALL để bắt đầu.";tone="neutral";symbol="clock"
    label="Đang chờ";focus_icon=icon(symbol);url="";meter=""
    if active:
        p=obj(active[0].get("result_json")).get("live_progress") or {}
        title=FOCUS_TITLES.get(p.get("stage"),"Đang xử lý công việc")
        description=short(p.get("message") or "Hệ thống sẽ cập nhật khi có kết quả.",100)
        focus_icon=SPINNER;label="Đang chạy";tone="";url=safe_url(p.get("target"))
        done,total=p.get("completed"),p.get("total")
        if type(done) is int and type(total) is int and 0<=done<=total and total>0:
            meter=f'<progress value="{done}" max="{total}" aria-label="Số mục đã xử lý"></progress><span class="wf-known-count">{done}/{total} mục đã xử lý, gồm cả mục lỗi</span>'
    elif view.get("approval_count"):
        title="Bài đã sẵn sàng để duyệt";description="Xem nội dung và chọn bài gửi nháp.";focus_icon=icon("article");label="Chờ bạn duyệt"
    elif view["severity"]=="warning":
        title="AI cần được kiểm tra";description="Chưa nhận được kế hoạch hợp lệ.";focus_icon=icon("warning");tone="warning";label="Cần xử lý"
    if mode=="PAUSED":title="Đang tạm dừng";description="Bấm Tiếp tục để chạy tiếp.";focus_icon=icon("pause");label="Tạm dừng"
    elif mode=="STOPPED":title="Đã dừng an toàn";description="Chạy lại khi bạn sẵn sàng.";focus_icon=icon("pause");label="Đã dừng"
    elif view["stale"] and not active:title="Đang chờ xác nhận worker";description="Heartbeat đã hết hạn. Đang chờ phục hồi.";focus_icon=icon("warning");label="Chờ xác nhận";tone="warning"
    action=""
    recovery=view.get('gemini_recovery','')
    if not active and mode=='RUNNING' and recovery=='CONFIG_CHANGED':
        title='Cấu hình Gemini đã đổi';description='Xác minh quyền tạo nội dung để tiếp tục.';focus_icon=icon('lock');tone='warning';label='Chờ xác minh'
        action='<a href="/Connections" target="_self">Xác minh Gemini ↗</a>'
    elif not active and mode=='RUNNING' and recovery=='VERIFIED':
        title='Gemini đã sẵn sàng';description='Bấm START ALL để chạy lại kế hoạch.';focus_icon=icon('check');tone='neutral';label='Sẵn sàng'
    elif not active and mode=='RUNNING' and recovery=='LOCAL_SELECTED':
        title='Đã chọn Ollama local';description='Bấm START ALL để chạy bằng AI trên máy.';focus_icon=icon('clock');tone='neutral';label='Chờ lượt mới'
    waiting=(view.get('qa_waiting') or {}) if stages[-1]['status'] in ('NOT_VERIFIED','PARTIAL','BLOCKED','FAILED') else {}
    if waiting and not active and not issue and mode=='RUNNING':
        title='Bản thảo đang chờ QA';description=f"Đã lưu {waiting['drafts_saved']} bài; {waiting['pending']} bài chưa được xác minh."
        focus_icon=icon('warning');tone='warning';label='Chờ QA'
        action='<a href="/QA_Center" target="_self">Xem kết quả QA ↗</a>'
    if issue:
        provider='Ollama' if issue.get('source')=='LOCAL_OLLAMA' else 'Gemini'
        title,description=ISSUE_COPY.get(issue["code"],("Cần kiểm tra "+provider,short(issue["message"],100)))
        focus_icon=icon("lock");tone="warning"
        if not active:label="Cần xử lý"
        action='<a href="/Connections" target="_self">Cấu hình '+provider+' <span aria-hidden="true">↗</span></a>'
    live_icon=SPINNER if active else '<i class="wf-dot'+(' wait' if tone=="warning" else '')+'"></i>'
    cards=[]
    badges={"COMPLETED":"Xong","RUNNING":"Đang chạy","FAILED":"Lỗi","NOT_VERIFIED":"Cần kiểm tra","BLOCKED":"Bị chặn","PARTIAL":"Một phần","APPROVAL_PENDING":"Chờ duyệt","PAUSED":"Tạm dừng","CANCELLED":"Đã hủy","SKIPPED":"Bỏ qua","PENDING":"Đang chờ","QUEUED":"Đang chờ"}
    for stage in stages:
        kind,name=STEPS.get(stage["kind"],("clock",stage["name"]))
        cls,_=status_style(stage["status"])
        node=SPINNER if stage["status"]=="RUNNING" and stage["kind"] in active_kinds else icon(kind)
        mark='<span class="wf-node-mark">'+icon("check")+'</span>' if cls=="done" else ""
        badge="Cần cấu hình" if issue and stage["kind"]=="content_optimization_proposals" else badges.get(stage["status"],"Chưa chạy")
        if stage['kind']=='content_optimization_proposals' and recovery:badge='Chờ chạy lại' if recovery=='VERIFIED' else 'Chờ xác minh'
        if stage['kind']=='content_optimization_proposals' and waiting and not issue:badge='Chờ QA'
        cards.append(f'<li class="wf-step {cls}" title="{e(stage["detail"])}" aria-label="{e(name+": "+badge)}"><span class="wf-node">{node}{mark}</span><h3>{e(name)}</h3><span class="wf-badge">{e(badge)}</span></li>')
    attention=sum(s["status"] in ("FAILED","BLOCKED","NOT_VERIFIED","PARTIAL") for s in stages)
    stats="".join(f'<div class="wf-stat"><span class="wf-stat-icon {cls}">{icon(kind)}</span><div><strong>{int(count)}</strong><p>{name}</p></div></div>' for kind,cls,count,name in (("clock","",len(active),"Đang chạy"),("warning","attention",attention,"Cần xử lý"),("article","approval",view.get("approval_count",0),"Chờ duyệt")))
    sources={}
    for source in view["sources"]:sources.setdefault(source["source"],source)
    chips=[]
    for name in ("GSC","GA4"):
        source=sources.get(name)
        hint=f'{source["range_start"]} → {source["through_date"]} · {local_time(source["last_success_at"])} (UTC+7)' if source else "Chưa có đồng bộ LIVE"
        chips.append(f'<span class="wf-source" title="{e(hint)}">{icon("check") if source else icon("clock")}{name}</span>')
    target='<p class="wf-url" title="'+e(url)+'">'+e(url)+'</p>' if url else ""
    return STYLE+f'<section class="htd-flow" data-dark="{str(dark).lower()}" aria-label="Tiến độ SEO trực tiếp"><header class="wf-top"><h2>Tiến độ</h2><span class="wf-live">{live_icon}{e(label)}</span></header><div class="wf-overview">{ring(stages)}<div class="wf-focus {tone}" role="status"><div class="wf-focus-head"><span class="wf-focus-icon">{focus_icon}</span><span class="wf-focus-tag">{e(label)}</span></div><h3>{e(title)}</h3><p>{e(description)}</p>{target}{meter}{action}</div><div class="wf-stats">{stats}</div></div><ol class="wf-steps">{"".join(cards)}</ol><footer class="wf-footer"><div class="wf-sources">{"".join(chips)}</div><span class="wf-updated" title="{e(view["refreshed"])} (UTC+7)">{icon("refresh")} {e(clock(view["refreshed"]))} · cập nhật 3s</span></footer></section>'


def build_activity_timeline(view,dark=False):
    events=[]
    labels={JOB_NAMES[k]:name for k,(_,name) in STEPS.items()}
    for event in view["events"][:5]:
        message=event["Hoạt động"];stage=event.get("stage","")
        if stage=="STARTED":message="Bắt đầu xử lý"
        elif stage=="FINISHED":
            code=message.rsplit(":",1)[-1].strip()
            message="Kết thúc: "+STATUS_NAMES.get("COMPLETED" if code=="SUCCESS" else code,code)
        events.append(f'<article class="wf-event"><time>{e(clock(event["Thời gian (UTC+7)"]))}</time><div class="wf-event-body"><p class="wf-event-label">{e(labels.get(event["Công đoạn"],event["Công đoạn"]))}</p><p class="wf-event-message">{e(short(message,140))}</p></div></article>')
    content="".join(events) or '<p class="wf-empty">Chưa có hoạt động mới.</p>'
    return f'<section class="htd-flow wf-timeline" data-dark="{str(dark).lower()}" aria-label="Dòng thời gian hoạt động">{content}</section>'
