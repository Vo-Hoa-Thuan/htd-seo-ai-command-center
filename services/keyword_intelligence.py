"""Evidence orchestration over the existing matcher/scorer/planner/link services.

No discovery API, AI provider, CMS or scheduler is invoked by analysis. Daily
metrics use existing scoped upserts/watermarks; legacy aggregates never mix in.
"""
import json
import re
from datetime import date,datetime,timedelta,timezone

from connectors.woocommerce_categories import digest
from core.db import utc_now_iso
from core.normalization import normalize_url,slugify_vi,tokenize_vi,extract_car_model,extract_product_models
from services.content_matcher import ContentMatcherService
from services.incremental_sync import IncrementalSync,gsc_scope,ga4_scope,LABELS
from services.internal_links import InternalLinkService
from services.opportunity_scorer import OpportunityScorerService
from services.task_planner import TaskPlannerService

RULES='keyword-intelligence-v1'
BASE='https://htd.net.vn/danh-muc-san-pham/'
SCOPES={
 BASE+'camera-hanh-trinh-o-to/':{'name':'Camera hành trình ô tô','roots':['camera hành trình','camera hành trình ô tô','camera hành trình cho ô tô'],
    'patterns':['camera hanh trinh','camera truoc sau','camera cabin'],
    'topics':['cách chọn camera hành trình','camera hành trình 4K','camera hành trình trước sau','camera hành trình 3 mắt','camera cabin IR','camera hành trình ADAS','cách kết nối Wi-Fi camera hành trình','lỗi camera hành trình không ghi hình','nhật ký lắp đặt camera hành trình','so sánh camera hành trình theo nhu cầu']},
 BASE+'android-box-o-to/':{'name':'Android Box ô tô','roots':['android box ô tô','android box cho ô tô'],
    'patterns':['android box'],
    'topics':['android box ô tô là gì','cách chọn android box ô tô','android box tương thích xe nào','android box CarPlay Android Auto','android box SIM 4G','android box GPS','android box Vietmap Live','hướng dẫn cài đặt android box','lỗi android box','so sánh sản phẩm android box']},
 BASE+'cam-bien-ap-suat-lop-tpms/':{'name':'Cảm biến áp suất lốp TPMS','roots':['cảm biến áp suất lốp','tpms'],
    'patterns':['cam bien ap suat lop','tpms'],'topics':[]},
 BASE+'phu-kien-vinfast/':{'name':'Phụ kiện VinFast','roots':['phụ kiện vinfast'],
    'patterns':['phu kien vinfast','phu kien vf3','phu kien vf5'],'topics':[]},
 BASE+'bom-va-kich-binh/':{'name':'Bơm và kích bình','roots':['bơm lốp ô tô','kích bình ô tô'],
    'patterns':['bom lop','kich binh','bom va kich binh'],'topics':[]},
}


def internal(url):
    from urllib.parse import urlparse
    p=urlparse(str(url or ''))
    return p.scheme=='https' and p.netloc=='htd.net.vn' and not p.username and '..' not in p.path.split('/')


def parsed(value):
    if not isinstance(value,str):return None
    try:
        stamp=datetime.fromisoformat(value.replace(' UTC','+00:00').replace('Z','+00:00'))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    except ValueError:return None


def scope_for(keyword):
    folded=' '+ContentMatcherService.normalize_keyword(keyword)+' '
    return next((url for url,spec in SCOPES.items() if any(' '+p+' ' in folded for p in spec['patterns'])),None)


class KeywordIntelligence:
    def __init__(self,db,now=None):
        self.db=db;self.now=now or datetime.now(timezone.utc)
        self.matcher=ContentMatcherService(db)

    def sync_cached_mock(self,source,rows,*,data_label='MOCK',days=28,end_date=None):
        """Explicit offline sync harness; cannot advance LIVE with fixture rows."""
        if data_label not in LABELS-{'LIVE'}:raise PermissionError('LIVE_SYNC_NOT_ALLOWED_IN_LOCAL_HARNESS')
        if source=='GSC':
            from connectors.gsc import GSCConnector
            return GSCConnector(self.db).sync_incremental(days=days,data_label=data_label,mock_rows=rows,end_date=end_date)
        if source=='GA4':
            from connectors.ga4 import GA4Connector
            return GA4Connector(self.db).sync_incremental(days=days,data_label=data_label,mock_rows=rows,end_date=end_date)
        raise ValueError('INVALID_SOURCE')

    def _source(self,source,label):
        from connectors.gsc import GSCConnector
        from core.config import settings
        scope=gsc_scope(GSCConnector(self.db)._resolve_active_site_url()) if source=='GSC' else ga4_scope(settings.ga4_property_id)
        store=IncrementalSync(self.db,source,scope,label);watermark=store.watermark()
        info={'source':source,'scope':scope,'data_label':label,'provenance':'UNKNOWN','status':'EMPTY','rows':[],'previous':None}
        if not watermark:return info
        end=date.fromisoformat(watermark['through_date']);start=max(date.fromisoformat(watermark['range_start']),end-timedelta(days=27))
        if start>end:return dict(info,status='INCOMPLETE_COVERAGE')
        rows=store.rows_for_window(start.isoformat(),end.isoformat())
        if rows is None:return dict(info,status='INCOMPLETE_COVERAGE')
        fresh=timedelta(0)<=self.now.date()-end<=timedelta(days=7)
        info.update(provenance='CACHED',status='CURRENT' if fresh else 'STALE',rows=rows,start=start.isoformat(),end=end.isoformat(),fresh=fresh)
        prior_start=start-timedelta(days=28);prior_end=start-timedelta(days=1)
        if (end-start).days==27:
            info['previous']=store.rows_for_window(prior_start.isoformat(),prior_end.isoformat())
            if info['previous'] is not None:info['previous_window']=[prior_start.isoformat(),prior_end.isoformat()]
        return info

    def _inventory(self):
        pages={}
        for row in self.db.fetch_all('SELECT normalized_url FROM sitemap_urls WHERE is_active=1 ORDER BY normalized_url'):
            if internal(row['normalized_url']):pages[normalize_url(row['normalized_url'])]={'url':normalize_url(row['normalized_url']),'title':'','http_status':None,'fresh':False,'links':[],'provenance':'SITEMAP_ONLY'}
        for row in self.db.fetch_all('SELECT normalized_url,title,body_text,http_status,canonical_url,crawled_at FROM crawled_pages ORDER BY normalized_url'):
            if not internal(row['normalized_url']):continue
            stamp=parsed(row['crawled_at']);fresh=bool(stamp and timedelta(0)<=self.now-stamp<=timedelta(days=7))
            url=normalize_url(row['normalized_url']);pages[url]=dict(row,url=url,fresh=fresh,links=[],provenance='CACHED_HTML_LABEL_UNKNOWN')
        for url in pages:
            if url in SCOPES:pages[url]['scope_keywords']=SCOPES[url]['roots']
        return [pages[u] for u in sorted(pages)]

    def _inputs(self,scope,label,suggestions):
        if scope not in SCOPES or label not in LABELS:raise ValueError('INVALID_KEYWORD_SCOPE_OR_LABEL')
        if not isinstance(suggestions,list) or len(suggestions)>30 or any(not isinstance(s,str) or not s.strip() or len(s)>200 for s in suggestions):raise ValueError('INVALID_AI_SUGGESTIONS')
        gsc=self._source('GSC',label);ga4=self._source('GA4',label);pages=self._inventory()
        facts=self.db.fetch_all("SELECT p.product_code,p.product_name,p.product_group,p.product_url,f.attribute_name,f.attribute_value,f.source_file,f.sheet_name,f.cell_or_range FROM products p JOIN product_facts f ON f.product_code=p.product_code WHERE f.verification_status='VERIFIED' AND coalesce(f.source_file,'')!='' AND coalesce(f.sheet_name,'')!='' AND coalesce(f.cell_or_range,'')!='' ORDER BY p.product_code,f.id")
        facts=[f for f in facts if scope_for(f['product_group']+' '+f['product_name'])==scope]
        serp=[]
        for row in self.db.fetch_all('SELECT cache_key,response_json,checked_at,expires_at FROM serp_search_cache ORDER BY cache_key'):
            try:body=json.loads(row['response_json'])
            except (ValueError,TypeError):continue
            expiry=parsed(row['expires_at']);checked=parsed(row['checked_at'])
            if (isinstance(body,dict) and body.get('verified') is True and body.get('provider')=='serpapi' and body.get('data_label')==label
                and expiry and checked and checked<=self.now<expiry and scope_for(body.get('keyword'))==scope):
                from urllib.parse import urlparse
                results=body.get('results')
                if not isinstance(results,list) or not results or any(not isinstance(r,dict) or not isinstance(r.get('url'),str) or urlparse(r['url']).scheme not in ('http','https') or not urlparse(r['url']).netloc or type(r.get('position')) is not int or r['position']<1 for r in results):continue
                serp.append({'keyword':body['keyword'],'results':results,'checked_at':row['checked_at'],'expires_at':row['expires_at'],'provider':body['provider'],'provenance':'CACHED'})
        return {'scope':scope,'label':label,'as_of':self.now.date().isoformat(),'gsc':gsc,'ga4':ga4,'pages':pages,'facts':facts,'serp':serp,'ai_suggestions':sorted(set(suggestions))}

    @staticmethod
    def _aggregate(rows):
        grouped={}
        for row in rows or []:
            keyword=row['query'];key=ContentMatcherService.normalize_keyword(keyword)
            if not key or not internal(row['page_url']):continue
            item=grouped.setdefault(key,{'keyword':keyword,'variants':set(),'clicks':0,'impressions':0,'position_sum':0,'urls':{}})
            item['variants'].add(keyword);impressions=row['impressions'];clicks=row['clicks']
            item['clicks']+=clicks;item['impressions']+=impressions;item['position_sum']+=row['average_position']*impressions
            url=normalize_url(row['page_url']);entry=item['urls'].setdefault(url,{'clicks':0,'impressions':0,'position_sum':0})
            entry['clicks']+=clicks;entry['impressions']+=impressions;entry['position_sum']+=row['average_position']*impressions
        for item in grouped.values():
            item['ctr']=item['clicks']/item['impressions'] if item['impressions'] else None
            item['position']=item.pop('position_sum')/item['impressions'] if item['impressions'] else None
            item['variants']=sorted(item['variants'])
            for entry in item['urls'].values():entry['position']=entry.pop('position_sum')/entry['impressions'] if entry['impressions'] else None
        return grouped

    def build(self,scope,data_label='LIVE',ai_suggestions=None):
        inputs=self._inputs(scope,data_label,ai_suggestions or []);input_hash=digest(inputs)
        id=digest([RULES,scope,data_label,input_hash])
        old=self.db.fetch_one('SELECT report_json FROM keyword_intelligence_runs WHERE id=?',(id,))
        if old:return dict(json.loads(old['report_json']),from_cache=True)
        spec=SCOPES[scope];cur=self._aggregate(inputs['gsc']['rows']);prior=self._aggregate(inputs['gsc']['previous'])
        candidates={}
        def candidate(keyword,source):
            if scope_for(keyword)!=scope:return
            key=self.matcher.normalize_keyword(keyword)
            c=candidates.setdefault(key,{'keyword':keyword,'sources':[]})
            if source not in c['sources']:c['sources'].append(source)
        for key,m in cur.items():candidate(m['keyword'],'GSC_OBSERVED')
        for s in inputs['serp']:candidate(s['keyword'],'SERP_OBSERVED')
        for keyword in spec['roots']+spec['topics']:candidate(keyword,'EDITORIAL_SEED_NOT_VERIFIED')
        for keyword in inputs['ai_suggestions']:candidate(keyword,'AI_SUGGESTION_NOT_VERIFIED')
        inventory=inputs['pages'];byurl={p['url']:p for p in inventory};opps=[];cannibal=[]
        products=[]
        for f in inputs['facts']:
            if scope_for(f['product_group']+' '+f['product_name'])==scope and internal(f['product_url']) and not any(p['product_code']==f['product_code'] for p in products):products.append({k:f[k] for k in ('product_code','product_name','product_url')})
        for key,c in sorted(candidates.items()):
            keyword=c['keyword'];intent=self.matcher.classify_intent(keyword);m=cur.get(key);rank_urls=list(m['urls']) if m else []
            matches=self.matcher.match_evidenced_pages(keyword,intent,inventory)
            target=matches[0]['url'] if matches else None
            inventory_known=any(p.get('fresh') and p.get('http_status')==200 for p in inventory)
            existing_state=('EXISTING_MATCH' if byurl[target].get('fresh') and byurl[target].get('http_status')==200 else 'CACHED_MATCH_REQUIRES_REFRESH') if target else 'RANKING_URL_REQUIRES_REVIEW' if rank_urls else 'NO_MATCH_IN_CACHED_INVENTORY' if inventory_known else 'INVENTORY_UNKNOWN'
            # A known commerce page ranking for a clearly different guide
            # intent may justify a draft gap. Missing/stale coverage never does.
            def evidenced_mismatch(url):
                p=byurl.get(url,{});pi='Commercial Investigation' if '/danh-muc-san-pham/' in url else self.matcher.classify_intent(p.get('title',''))
                tokens=set(tokenize_vi(keyword,True));body=set(tokenize_vi(p.get('body_text',''),True))
                return (p.get('fresh') and p.get('http_status')==200 and body and pi!='UNKNOWN' and intent!='UNKNOWN'
                    and not self.matcher.compatible_intent(intent,pi) and len(tokens & body)/max(1,len(tokens))<.6)
            intent_gap=bool(not target and rank_urls and all(evidenced_mismatch(u) for u in rank_urls))
            if intent_gap:existing_state='RANKING_URL_INTENT_GAP'
            elif not target and rank_urls:target=rank_urls[0]
            fresh=bool(m and inputs['gsc'].get('fresh'));demand=bool(fresh and m['impressions']>0)
            serp=next((s for s in inputs['serp'] if self.matcher.normalize_keyword(s['keyword'])==key),None)
            relevant_serp=serp and isinstance(serp.get('results'),list) and bool(serp['results'])
            action='UPDATE' if matches and byurl[target].get('http_status')==200 and byurl[target].get('fresh') else 'AUDIT' if target else 'CREATE' if (demand or relevant_serp) and intent!='UNKNOWN' else 'AUDIT'
            target_status='CACHED_EXISTING_URL' if target else 'PROPOSED_NOT_CREATED' if action=='CREATE' else 'NO_VERIFIED_TARGET'
            proposed=target or ('https://htd.net.vn/'+slugify_vi(keyword)+'/' if action=='CREATE' else None)
            # Exact URL collisions, even with mismatched intent, require audit.
            if not target and proposed in byurl:action='AUDIT';target_status='URL_COLLISION_REQUIRES_REVIEW'
            same=[];unknown=[]
            if fresh and m:
                canonical_seen=set()
                for url,values in m['urls'].items():
                    if values['impressions']<20:continue
                    page=byurl.get(url,{})
                    canonical=page.get('canonical_url');canonical=normalize_url(canonical) if internal(canonical) else url
                    if canonical in canonical_seen:continue
                    canonical_seen.add(canonical)
                    page_intent=self.matcher.classify_intent(page.get('title') or url.replace('-',' '))
                    if self.matcher.compatible_intent(intent,page_intent):same.append(url)
                    elif page_intent=='UNKNOWN':unknown.append(url)
                if len(same)>1:
                    cannibal.append({'keyword':keyword,'urls':same,'status':'RISK_SAME_INTENT','evidence':m['urls'],'action':'AUDIT','auto_redirect':False,'auto_canonical':False})
                elif len(same)+len(unknown)>1 and unknown:cannibal.append({'keyword':keyword,'urls':same+unknown,'status':'REVIEW_REQUIRED_INTENT_UNVERIFIED','evidence':m['urls'],'action':'AUDIT','auto_redirect':False,'auto_canonical':False})
            trend=None;trend_evidence=None
            if fresh and inputs['gsc']['previous'] is not None:
                before=prior.get(key)
                if before and before['impressions']>0:
                    trend=(m['impressions']-before['impressions'])/before['impressions']
                    trend_evidence={'previous_impressions':before['impressions'],'current_impressions':m['impressions'],'previous_window':inputs['gsc']['previous_window']}
            metrics={k:m[k] for k in ('clicks','impressions','ctr','position')} if m else None
            conversion=None
            if inputs['ga4'].get('fresh') and target:
                rows=[r for r in inputs['ga4']['rows'] if normalize_url(r['landing_page_path'])==target]
                if rows:conversion={'sessions':sum(r['sessions'] for r in rows),'key_events':sum(r['key_events'] for r in rows),'attribution':'LANDING_PAGE_NOT_QUERY','data_label':data_label}
            group=self._topic_group(keyword,scope)
            brand=next((b for b in ('htd','vietmap','70mai','xiaomi','vinfast','icar','gotech','zestech') if ' '+b+' ' in ' '+key+' '),None)
            item={'keyword':keyword,'keyword_key':key,'variants':m['variants'] if m else [keyword],
                'sources':c['sources'],'data_label':data_label,'intent':intent,'intent_basis':'RULE_BASED_REQUIRES_REVIEW',
                'brand_class':'BRAND' if brand else 'NON_BRAND','brand_token':brand,'brand_basis':'CONFIGURED_TOKEN_RULES',
                'metrics':metrics,'metrics_fresh':fresh,'gsc_source':{k:v for k,v in inputs['gsc'].items() if k not in ('rows','previous')},
                'low_ctr':(m['ctr']<.02 if m and m['impressions']>=100 and m['ctr'] is not None else None) if fresh else None,
                'low_ctr_policy':'LOCAL_SCREEN_IMPRESSIONS_GE_100_CTR_LT_2_PERCENT',
                'near_top10':(10<m['position']<=20 if m['position'] else None) if fresh else None,
                'near_top3':(3<m['position']<=10 if m['position'] else None) if fresh else None,
                'ranking_url_semantics':'WEIGHTED_GSC_AVERAGE_NOT_INSTANT_SERP_RANK','ranking_urls':m['urls'] if m else {},
                'impression_trend':trend,'trend_evidence':trend_evidence,'matches':matches,'gap_status':existing_state,
                'proposed_target_url':proposed,'target_status':target_status,'action':action,'serp':serp,
                'search_volume':None,'cpc':None,'keyword_difficulty':None,'conversion':conversion,
                'topic_group':group,'topic_key':key,'scope_match':True,'pillar':scope,
                'cannibalization':any(x['keyword']==keyword for x in cannibal),
                'link_count':0,'links_verified':False,'approval_status':'PENDING'}
            if item['cannibalization']:item['action']='AUDIT'
            opps.append(item)
        guides=[]
        for item in opps:
            guides.extend(item['matches'])
        links=InternalLinkService(self.db).propose_evidenced_links(scope,inventory,guides,products)
        for item in opps:
            item['link_count']=sum(l['source_url']==item['proposed_target_url'] for l in links)
            item['links_verified']=bool(links and item['proposed_target_url'] in byurl)
            item['priority']=OpportunityScorerService(self.db).score_keyword_evidence(item)
        topics=self._topics(opps)
        report={'run_id':id,'rules_version':RULES,'input_hash':input_hash,'as_of':inputs['as_of'],'created_at':utc_now_iso(),
            'status':'ANALYZED_CACHE' if any(i['metrics_fresh'] and i['metrics'] or i['serp'] for i in opps) else 'RESEARCH_ONLY',
            'scope_name':spec['name'],'pillar':scope,'data_label':data_label,'provenance':'CACHED','sources':{n:{k:v for k,v in inputs[n].items() if k not in ('rows','previous')} for n in ('gsc','ga4')},
            'opportunities':opps,'content_clusters':topics,'cannibalization':cannibal,'internal_links':links,
            'verified_product_evidence':inputs['facts'],'ai_suggestions':inputs['ai_suggestions'],
            'execution_enabled':False,'cms_write_authorized':False,'ranking_guaranteed':False,'from_cache':False}
        self.db.execute('INSERT OR IGNORE INTO keyword_intelligence_runs VALUES (?,?,?,?,?,?,?)',(id,scope,data_label,RULES,input_hash,json.dumps(report,ensure_ascii=False),utc_now_iso()))
        return report

    def _topic_group(self,keyword,scope):
        # Explicit group labels retain the requested semantic themes, not volume.
        text=self.matcher.normalize_keyword(keyword)
        groups=[('lỗi thường gặp',['loi','khong ghi']),('nhật ký lắp đặt',['nhat ky']),('hướng dẫn chọn',['cach chon']),
            ('4K',['4k']),('trước/sau',['truoc sau']),('3 mắt',['3 mat']),('cabin IR',['cabin']),('ADAS',['adas']),
            ('Wi-Fi',['wifi']),('CarPlay/Android Auto',['carplay','android auto']),('SIM 4G',['sim','4g']),
            ('GPS',['gps']),('Vietmap Live',['vietmap']),('tương thích xe',['tuong thich']),('cài đặt',['cai dat']),
            ('định nghĩa',['la gi']),('so sánh theo nhu cầu',['so sanh'])]
        return next((name for name,tokens in groups if any(t in text for t in tokens)),SCOPES[scope]['name'])

    def _topics(self,opps):
        topics=[]
        features=('4k','2k','3 mat','truoc sau','cabin','adas','wifi','sim','gps','vietmap','carplay','android auto')
        for item in sorted(opps,key=lambda x:(-(x['priority']['score'] or 0),x['keyword_key'])):
            if item['intent']=='UNKNOWN':continue
            tokens=set(tokenize_vi(item['keyword'],True));signature=(item['intent'],extract_car_model(item['keyword']),tuple(extract_product_models(item['keyword'])),tuple(t for t in features if t in item['keyword_key']))
            old=next((t for t in topics if t['_signature']==signature and (
                item['proposed_target_url'] and item['proposed_target_url']==t['target_url']
                or len(tokens & t['_tokens'])/max(1,len(tokens | t['_tokens']))>=.8)),None)
            if old:old['covered_queries'].append(item['keyword']);item['topic_key']=old['id'];continue
            id=digest([item['pillar'],signature,sorted(tokens)])
            item['topic_key']=id
            topics.append({'id':id,'group':item['topic_group'],'keyword':item['keyword'],'covered_queries':[item['keyword']],
                'intent':item['intent'],'action':item['action'],'target_url':item['proposed_target_url'],
                'status':'RESEARCH_NEEDED' if not item['metrics_fresh'] and not item['serp'] else 'DRAFT_PROPOSAL',
                'sources':item['sources'],'approval_status':'PENDING','_signature':signature,'_tokens':tokens})
        return [{k:v for k,v in t.items() if not k.startswith('_')} for t in topics]

    def latest(self,scope,label='LIVE'):
        row=self.db.fetch_one('SELECT report_json FROM keyword_intelligence_runs WHERE scope=? AND data_label=? ORDER BY rowid DESC LIMIT 1',(scope,label))
        return json.loads(row['report_json']) if row else None

    def roadmap(self,run_id,horizon,start_date=None):
        row=self.db.fetch_one('SELECT report_json FROM keyword_intelligence_runs WHERE id=?',(run_id,))
        if not row:raise ValueError('KEYWORD_RUN_NOT_FOUND')
        report=json.loads(row['report_json']);start_date=start_date or self.now.date().isoformat()
        plan=TaskPlannerService(self.db).build_evidence_roadmap(report,horizon,start_date)
        ph=digest(plan);id=digest([run_id,ph]);now=utc_now_iso()
        self.db.execute("INSERT OR IGNORE INTO keyword_editorial_roadmaps (id,run_id,horizon,start_date,plan_hash,plan_json,status,created_at,updated_at) VALUES (?,?,?,?,?,?,'DRAFT',?,?)",(id,run_id,horizon,start_date,ph,json.dumps(plan,ensure_ascii=False),now,now))
        return self.get_roadmap(id)

    def get_roadmap(self,id):
        row=self.db.fetch_one('SELECT * FROM keyword_editorial_roadmaps WHERE id=?',(id,))
        if not row:raise ValueError('ROADMAP_NOT_FOUND')
        return dict(row,plan=json.loads(row['plan_json']))

    def approve_roadmap(self,id,*,actor,plan_hash,user_confirmed=False):
        if not user_confirmed or not isinstance(actor,str) or not actor.strip():raise PermissionError('EXPLICIT_ROADMAP_REVIEW_REQUIRED')
        roadmap=self.get_roadmap(id)
        if digest(roadmap['plan'])!=plan_hash or roadmap['plan_hash']!=plan_hash:raise ValueError('ROADMAP_HASH_CHANGED')
        row=self.db.fetch_one('SELECT * FROM keyword_intelligence_runs WHERE id=?',(roadmap['run_id'],));report=json.loads(row['report_json'])
        if digest(self._inputs(row['scope'],row['data_label'],report['ai_suggestions']))!=row['input_hash']:raise ValueError('KEYWORD_EVIDENCE_CHANGED')
        if not any(i['metrics_fresh'] and i['metrics'] and i['metrics']['impressions']>0 or i['serp'] for i in report['opportunities']):raise PermissionError('CURRENT_DEMAND_EVIDENCE_REQUIRED')
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            current=conn.execute('SELECT plan_hash,plan_json FROM keyword_editorial_roadmaps WHERE id=?',(id,)).fetchone()
            if current['plan_hash']!=plan_hash or digest(json.loads(current['plan_json']))!=plan_hash:raise ValueError('ROADMAP_HASH_CHANGED')
            conn.execute("UPDATE keyword_editorial_roadmaps SET status='APPROVED_FOR_PLANNING_ONLY',actor=?,approved_hash=?,expires_at=?,updated_at=? WHERE id=?",(actor.strip(),plan_hash,(self.now+timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S UTC'),utc_now_iso(),id))
        return self.get_roadmap(id)

    def validate_planning_approval(self,id):
        row=self.get_roadmap(id)
        if (row['status']!='APPROVED_FOR_PLANNING_ONLY' or not row['actor'] or row['approved_hash']!=row['plan_hash']
            or digest(row['plan'])!=row['plan_hash'] or not parsed(row['expires_at']) or parsed(row['expires_at'])<=self.now):raise PermissionError('ROADMAP_APPROVAL_MISSING_OR_EXPIRED')
        run=self.db.fetch_one('SELECT * FROM keyword_intelligence_runs WHERE id=?',(row['run_id'],));report=json.loads(run['report_json'])
        if digest(self._inputs(run['scope'],run['data_label'],report['ai_suggestions']))!=run['input_hash']:raise ValueError('KEYWORD_EVIDENCE_CHANGED')
        return {'status':'APPROVED_FOR_PLANNING_ONLY','cms_write_authorized':False,'execution_enabled':False}
