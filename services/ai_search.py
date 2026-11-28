"""Cached AI Overview evidence and local content proposals, never CMS writes.

Organic ranks, GSC averages and AI citations are independent evidence. Only
the existing SerpApi sanitized AIO payload is consumed; no follow-up search.
"""
import hashlib
import json
import re
from datetime import datetime,timedelta,timezone
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from connectors.serpapi import normalize_citation_url
from connectors.woocommerce_categories import digest,TARGETS
from core.db import utc_now_iso
from services.content_matcher import ContentMatcherService
from services.content_generator import ContentGeneratorService
from services.keyword_intelligence import KeywordIntelligence,SCOPES,scope_for,parsed
from services.page_auditor import PageAuditorService
from services.qa_pipeline import Advanced15LayerQAPipeline

RULES='ai-search-v1'
OWN_DOMAINS={'htd.net.vn','www.htd.net.vn'}


class AISearchGrowth:
    def __init__(self,db,*,now=None,qa=None):
        self.db=db;self.fixed_now=now;self.qa=qa

    @property
    def now(self):return self.fixed_now or datetime.now(timezone.utc)

    def _store_observation(self,scope,query,label,ai,locale,device,observed,expires,reference):
        if scope not in SCOPES or scope_for(query)!=scope:raise ValueError('INVALID_AI_SEARCH_SCOPE')
        locale={k:locale.get(k) if isinstance(locale,dict) and isinstance(locale.get(k),str) and re.fullmatch(r'[a-zA-Z_-]{2,16}',locale[k]) else 'UNKNOWN' for k in ('gl','hl')}
        state=ai.get('overview_state','UNKNOWN')
        if state not in ('PRESENT','ABSENT','UNKNOWN'):state='UNKNOWN'
        references=[];bad=False
        raw=ai.get('references',[])
        if not isinstance(raw,list) or len(raw)>40:raw=[];bad=True
        for ref in raw:
            try:url=normalize_citation_url(ref['url'])
            except (KeyError,TypeError,ValueError):bad=True;continue
            if url not in [r['url'] for r in references]:references.append({'url':url,'domain':urlparse(url).hostname})
        # A malformed reference invalidates the set; do not make negative claims.
        if bad:references=[]
        complete=ai.get('references_complete') is True and not bad
        if references:state='PRESENT'
        if state=='ABSENT' and (references or not ai.get('explicit_absence')):state='UNKNOWN';complete=False
        if state=='UNKNOWN':complete=False
        cited='CITED' if any(r['domain'] in OWN_DOMAINS for r in references) else 'NOT_CITED' if state=='PRESENT' and complete and references else 'UNKNOWN'
        value={'query':query,'query_key':ContentMatcherService.normalize_keyword(query),'scope':scope,
            'locale':locale,'device':device if device in ('desktop','mobile','tablet') else 'UNKNOWN',
            'observed_at':observed,'expires_at':expires,'provider':'serpapi','data_label':label,
            'provenance':'MOCK' if label=='MOCK' else 'CACHED','overview_state':state,
            'citation_urls':[r['url'] for r in references],'citation_domains':sorted({r['domain'] for r in references}),
            'references_complete':complete,'htd_cited':cited,'evidence_reference':reference,
            'citation_scope':'ONLY_RETURNED_REFERENCES_NOT_ALL_GOOGLE_RESULTS','ai_mode':'NOT_SUPPORTED',
            'reason':'INVALID_CITATION_DATA' if bad else ai.get('reason','SANITIZED_PROVIDER_EVIDENCE'),
            'reference_order_is_rank':False}
        eh=digest({k:v for k,v in value.items() if k!='evidence_reference'})
        id=digest([scope,value['query_key'],locale,value['device'],observed,label,eh])
        value.update(id=id,evidence_hash=eh)
        self.db.execute('INSERT OR IGNORE INTO ai_search_observations VALUES (?,?,?,?,?,?,?,?,?)',
            (id,scope,query,label,observed,expires,eh,json.dumps(value,ensure_ascii=False),utc_now_iso()))
        return id

    def ingest_cache(self,scope,label='LIVE'):
        if scope not in SCOPES or label not in ('LIVE','MOCK','IMPORTED','DEMO'):raise ValueError('INVALID_AI_SEARCH_SCOPE_OR_LABEL')
        ids=[]
        for row in self.db.fetch_all('SELECT cache_key,response_json,checked_at,expires_at FROM serp_search_cache ORDER BY cache_key'):
            try:body=json.loads(row['response_json'])
            except (ValueError,TypeError):continue
            if not isinstance(body,dict) or body.get('provider')!='serpapi' or body.get('verified') is not True or body.get('data_label')!=label or scope_for(body.get('keyword'))!=scope or body.get('source_engine',body.get('engine','google'))!='google':continue
            ai=body.get('ai_overview_evidence',{})
            if not isinstance(ai,dict):ai={}
            ai={k:ai[k] for k in ('overview_state','references_complete','references','reason') if k in ai}
            status=body.get('ai_overview_evidence',{}).get('status') if isinstance(body.get('ai_overview_evidence'),dict) else None
            if status=='VERIFIED_REFERENCES':ai.update(overview_state='PRESENT',references_complete=ai.get('references_complete',True))
            # Missing/empty overview is never evidence of absence in organic SERP.
            if ai.get('overview_state')=='ABSENT':ai['overview_state']='UNKNOWN'
            ai['reason']=ai.get('reason') if ai.get('reason') in ('SEPARATE_AI_REQUEST_REQUIRED','AI_OVERVIEW_UNAVAILABLE','INVALID_AI_REFERENCE','NO_VERIFIABLE_AI_REFERENCES') else 'SANITIZED_PROVIDER_EVIDENCE'
            locale={k:body.get(k) if isinstance(body.get(k),str) and re.fullmatch(r'[a-zA-Z_-]{2,16}',body[k]) else 'UNKNOWN' for k in ('gl','hl')}
            # Do not persist arbitrary locations, page tokens, raw JSON or keys.
            reference='serp_search_cache:sha256:'+digest([row['cache_key'],row['response_json']])
            stamps=[s for s in (parsed(body.get('checked_at')),parsed(row['checked_at'])) if s]
            observed=min(stamps).strftime('%Y-%m-%d %H:%M:%S UTC') if stamps else 'UNKNOWN'
            ids.append(self._store_observation(scope,body['keyword'],label,ai,locale,body.get('device'),observed,row['expires_at'],reference))
        return {'observations_indexed':len(set(ids)),'ids':sorted(set(ids)),'network_calls':0,'ai_mode':'NOT_SUPPORTED'}

    def ingest_mock(self,scope,query,*,state='UNKNOWN',references=None,complete=False,explicit_absence=False,locale=None,device='desktop',observed=None,expires=None):
        """Explicit fixture contract. Cannot masquerade as a LIVE measurement."""
        return self._store_observation(scope,query,'MOCK',{'overview_state':state,'references_complete':complete,
            'references':[{'url':u} for u in references or []],'explicit_absence':explicit_absence},
            locale or {'gl':'vn','hl':'vi'},device,observed or self.now.strftime('%Y-%m-%d %H:%M:%S UTC'),
            expires or (self.now+timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S UTC'),'mock:sha256:'+digest([scope,query,state,references,complete,observed,locale,device]))

    def observations(self,scope,label='LIVE'):
        items=[]
        for row in self.db.fetch_all('SELECT id,evidence_hash,observation_json FROM ai_search_observations WHERE scope=? AND data_label=? ORDER BY observed_at DESC,id',(scope,label)):
            try:item=json.loads(row['observation_json'])
            except (ValueError,TypeError):continue
            if not isinstance(item,dict):continue
            valid=(item.get('id')==row['id'] and item.get('evidence_hash')==row['evidence_hash']
                and digest({k:v for k,v in item.items() if k not in ('id','evidence_hash','evidence_reference')})==row['evidence_hash'])
            stamp=parsed(item.get('observed_at'));expiry=parsed(item.get('expires_at'))
            item['freshness']='UNKNOWN' if not valid or not stamp or not expiry else 'CURRENT' if stamp<=self.now<expiry and self.now-stamp<=timedelta(days=7) else 'STALE'
            item['evidence_valid']=valid
            if not valid:item.update(overview_state='UNKNOWN',htd_cited='UNKNOWN',citation_urls=[],citation_domains=[],references_complete=False,reason='EVIDENCE_HASH_MISMATCH')
            items.append(item)
        return items

    def _category_context(self,scope,label):
        row=self.db.fetch_one("SELECT * FROM category_snapshots WHERE url=? AND data_mode=? AND status='VERIFIED' ORDER BY id DESC LIMIT 1",(scope,label))
        if row:
            value=json.loads(row['snapshot_json']);stamp=parsed(value.get('captured_at',row['created_at']))
            if stamp and timedelta(0)<=self.now-stamp<=timedelta(days=7):
                return {'snapshot_id':row['id'],'snapshot_hash':row['snapshot_hash'],'html':value.get('html',''),
                    'body':BeautifulSoup(value.get('html',''),'html.parser').get_text(' ',strip=True),
                    'observed':value.get('observed',{}),'captured_at':value.get('captured_at'),
                    'provenance':'MOCK' if label=='MOCK' else 'CACHED','mapping_status':'VERIFIED_CACHED_NOT_WRITE_AUTHORITY'}
        page=self.db.fetch_one('SELECT * FROM crawled_pages WHERE normalized_url=?',(scope,))
        stamp=parsed(page.get('crawled_at')) if page else None
        if page and page['http_status']==200 and stamp and timedelta(0)<=self.now-stamp<=timedelta(days=7):
            return {'snapshot_id':None,'snapshot_hash':digest(page),'html':None,'body':page.get('body_text',''),
                'observed':{'canonical':page.get('canonical_url'),'robots':page.get('robots_meta'),
                    'h1':[page.get('h1')],'h2':json.loads(page.get('h2_json') or '[]'),'x_robots_tag':page.get('x_robots_tag')},
                'captured_at':page['crawled_at'],'provenance':'CACHED_HTML_LABEL_UNKNOWN','mapping_status':'NOT_VERIFIED'}
        return {'snapshot_id':None,'snapshot_hash':None,'html':None,'body':None,'observed':{},'captured_at':None,'provenance':'UNKNOWN','mapping_status':'NOT_VERIFIED'}

    def _competitor(self,url,label):
        for row in self.db.fetch_all('SELECT * FROM competitor_audit_runs WHERE competitor_url=? ORDER BY id DESC LIMIT 3',(url,)):
            try:raw=json.loads(row['evidence_json'])
            except (ValueError,TypeError):continue
            page=raw.get('page',raw);serp=raw.get('serp',{})
            stamp=parsed(row['checked_at'])
            if (isinstance(page,dict) and page.get('verified') is True and page.get('http_status')==200
                and serp.get('data_label')==label and stamp and timedelta(0)<=self.now-stamp<=timedelta(days=7)):
                return {'status':'MOCK_VERIFIED' if label=='MOCK' else 'CACHED_VERIFIED','checked_at':row['checked_at'],
                    'evidence_reference':'competitor_audit_runs:'+str(row['id']),
                    **{k:page.get(k) for k in ('title','h2_sections','has_faq','has_comparison_table','content_hash')}}
        return {'status':'UNKNOWN_NO_FRESH_MATCHING_LABEL_SNAPSHOT'}

    def analyze(self,scope,label='LIVE'):
        self.ingest_cache(scope,label)
        keyword=KeywordIntelligence(self.db,self.now).build(scope,label)
        context=self._category_context(scope,label);body=context['body'];fold=ContentMatcherService.normalize_keyword(body)
        schema=PageAuditorService.inspect_ai_structured_data(context['html'])
        visible_faq=bool(body is not None and ('cau hoi' in fold or '?' in body))
        short_answer='UNKNOWN'
        if context['html']:
            soup=BeautifulSoup(context['html'],'html.parser')
            short_answer='OBSERVED_SHORT_PARAGRAPH_REQUIRES_REVIEW' if any(40<=len(p.get_text(' ',strip=True))<=400 for p in soup.find_all('p')) else 'NOT_OBSERVED_IN_CAPTURE'
        observations=self.observations(scope,label);latest={}
        for o in observations:latest.setdefault((o['query_key'],digest(o['locale']),o['device']),o)
        gaps=[];opportunities=[]
        for o in latest.values():
            match=next((i for i in keyword['opportunities'] if i['keyword_key']==o['query_key']),None)
            cited=[{'url':u,'domain':urlparse(u).hostname,'content':self._competitor(u,label)} for u in o['citation_urls'] if urlparse(u).hostname not in OWN_DOMAINS]
            gap={'query':o['query'],'observation_id':o['id'],'locale':o['locale'],'device':o['device'],
                'freshness':o['freshness'],'overview_state':o['overview_state'],'htd_cited':o['htd_cited'],
                'intent':match['intent'] if match else ContentMatcherService.classify_intent(o['query']),
                'coverage':match.get('gap_status') if match else 'UNKNOWN','htd_url':scope,
                'faq':'OBSERVED_IN_CAPTURE' if visible_faq else 'NOT_OBSERVED_IN_CAPTURE' if body is not None else 'UNKNOWN',
                'direct_answer':short_answer,'competitor_citations':cited,
                'product_facts_status':'VERIFIED_SCOPED' if keyword['verified_product_evidence'] else 'UNKNOWN',
                'author_business_signals':{'organization_markup_observed':('Organization' in schema['types']) if schema['syntax']!='UNKNOWN' else None,
                    'author_markup_observed':schema.get('author_markup_observed'),
                    'identity_and_expertise_verification':'UNKNOWN_NO_VERIFICATION','google_authority_score':None},
                'internal_links':{'suggestions':keyword['internal_links'],'public_links_verified':'UNKNOWN'},
                'crawl_index':{'canonical':context['observed'].get('canonical'),'robots':context['observed'].get('robots'),
                    'x_robots_tag':context['observed'].get('x_robots_tag'),'google_index_status':'UNKNOWN'},
                'evidence_reference':o['evidence_reference'],'claims_about_unfetched_competitor_content':False}
            gaps.append(gap);opportunities.append(self._priority(scope,o,gap,match,keyword['verified_product_evidence']))
        return {'scope':scope,'data_label':label,'provenance':'MOCK' if label=='MOCK' else 'CACHED','ai_mode':'NOT_SUPPORTED',
            'keyword_run_id':keyword['run_id'],'keyword_input_hash':keyword['input_hash'],
            'content_clusters':keyword['content_clusters'],'category_context':context,'schema':schema,
            'observations':observations,'citation_gaps':gaps,'opportunities':opportunities,
            'facts':keyword['verified_product_evidence'],'ai_visibility_score':None,'citation_guaranteed':False}

    def _priority(self,scope,o,gap,keyword,facts):
        current=o['freshness']=='CURRENT';parts={}
        def add(name,value,weight,why,evidence):parts[name]={'status':'KNOWN_LOCAL_ESTIMATE' if value is not None else 'UNKNOWN','value':value,'weight':weight,'points':round(value*weight,2) if value is not None else None,'reason':why,'evidence':evidence}
        add('query_relevance',1 if scope_for(o['query'])==scope else None,10,'Configured category/query relation',scope)
        m=keyword.get('metrics') if keyword and keyword['metrics_fresh'] else None
        add('gsc_evidence',min(1,m['impressions']/1000) if m else None,15,'Stored GSC evidence, not AI-specific traffic',m)
        add('overview_observation',1 if current and o['overview_state'] in ('PRESENT','ABSENT') else None,15,'Explicit observation; never inferred from organic ranking',o['evidence_reference'])
        add('content_gap',1 if gap['faq']=='NOT_OBSERVED_IN_CAPTURE' or gap['direct_answer']=='NOT_OBSERVED_IN_CAPTURE' else .3 if gap['faq']=='OBSERVED_IN_CAPTURE' else None,15,'Only observed HTD capture, not an assertion of Google requirements',{'faq':gap['faq'],'direct_answer':gap['direct_answer']})
        add('product_relevance',1 if facts else None,10,'Verified, provenanced category facts available',[f['product_code'] for f in facts])
        add('citation_gap',1 if current and o['overview_state']=='PRESENT' and o['htd_cited']=='NOT_CITED' else 0 if current and o['htd_cited']=='CITED' else None,15,'Missing only in a complete observed reference list',o['evidence_reference'])
        add('evidence_confidence',1 if current and o['references_complete'] and o['device']!='UNKNOWN' and 'UNKNOWN' not in o['locale'].values() else .5 if current and o['overview_state']=='PRESENT' else None,10,'Local evidence-completeness estimate, not Google trust',{'freshness':o['freshness'],'device':o['device'],'locale':o['locale']})
        add('implementation_effort',.6 if facts and gap['faq']!='UNKNOWN' else None,10,'Editorial effort estimate requires review',gap['product_facts_status'])
        return {'query':o['query'],'observation_id':o['id'],'priority':round(sum(p['points'] or 0 for p in parts.values()),1),
            'components':parts,'evidence_coverage_percent':sum(p['weight'] for p in parts.values() if p['value'] is not None),
            'score_type':'LOCAL_WORK_PRIORITY_NOT_AI_VISIBILITY','ai_visibility_score':None,'approval_status':'PENDING'}

    def _evidence(self,analysis,query):
        key=ContentMatcherService.normalize_keyword(query)
        if scope_for(query)!=analysis['scope']:raise ValueError('AI_QUERY_OUTSIDE_CATEGORY')
        return {'scope':analysis['scope'],'query':query,'data_label':analysis['data_label'],
            'keyword_run_id':analysis['keyword_run_id'],'keyword_input_hash':analysis['keyword_input_hash'],
            'category_snapshot_id':analysis['category_context']['snapshot_id'],'category_snapshot_hash':analysis['category_context']['snapshot_hash'],
            'category_capture_hash':digest([analysis['category_context']['html'],analysis['category_context']['body'],analysis['category_context']['observed']]),
            'facts':analysis['facts'],'observations':[{k:o[k] for k in ('id','evidence_hash','freshness')} for o in analysis['observations'] if o['query_key']==key],
            'schema':analysis['schema'],'rules_version':RULES}

    def create_proposal(self,scope,query,label='LIVE',*,html_content=None):
        analysis=self.analyze(scope,label);evidence=self._evidence(analysis,query)
        facts=[dict(f,verification_status='VERIFIED') for f in evidence['facts']]
        brief=ContentGeneratorService.compose_ai_search_fragment(query,scope,facts)
        content=brief['html_content'] if html_content is None else html_content
        self._validate_html(content)
        ch=hashlib.sha256(content.encode()).hexdigest();eh=digest(evidence);ph=digest([scope,query,label,ch,eh,RULES]);id=ph
        old=self.db.fetch_one('SELECT id FROM ai_search_proposals WHERE id=?',(id,))
        if old:return self.proposal(id)
        now=utc_now_iso()
        self.db.execute("INSERT INTO ai_search_proposals (id,scope,query,data_label,keyword_run_id,category_snapshot_id,content_hash,evidence_hash,proposal_hash,html_content,brief_json,evidence_json,state,history_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'DRAFT',?,?,?)",
            (id,scope,query,label,analysis['keyword_run_id'],evidence['category_snapshot_id'],ch,eh,ph,content,json.dumps(brief,ensure_ascii=False),json.dumps(evidence,ensure_ascii=False),json.dumps([{'state':'DRAFT','at':now}]),now,now))
        return self.proposal(id)

    @staticmethod
    def _validate_html(content):
        if not isinstance(content,str) or not content.strip():raise ValueError('AI_CONTENT_REQUIRED')
        soup=BeautifulSoup(content,'html.parser')
        if soup.find(['script','style','link','meta','base','iframe','object','embed','svg','form','input','h1','html','head','body']):raise ValueError('UNSAFE_AI_PROPOSAL_HTML')
        if any(any(k.lower().startswith('on') or k.lower() in ('style','srcdoc') for k in t.attrs) for t in soup.find_all(True)):raise ValueError('UNSAFE_AI_PROPOSAL_HTML')
        for tag in soup.find_all(True):
            for key in ('href','src','xlink:href','action'):
                if tag.get(key) and urlparse(str(tag[key])).scheme not in ('','https','mailto','tel'):raise ValueError('UNSAFE_AI_PROPOSAL_URL')

    def proposal(self,id):
        row=self.db.fetch_one('SELECT * FROM ai_search_proposals WHERE id=?',(id,))
        if not row:raise ValueError('AI_PROPOSAL_NOT_FOUND')
        return dict(row,brief=json.loads(row['brief_json']),evidence=json.loads(row['evidence_json']),qa=json.loads(row['qa_json']))

    def _state(self,id,state,qa=None):
        row=self.proposal(id);history=json.loads(row['history_json']);history.append({'state':state,'at':utc_now_iso()})
        self.db.execute('UPDATE ai_search_proposals SET state=?,history_json=?,qa_json=?,updated_at=? WHERE id=?',(state,json.dumps(history),json.dumps(qa if qa is not None else row['qa'],ensure_ascii=False),utc_now_iso(),id))

    def _guard(self,p):
        self._validate_html(p['html_content'])
        if hashlib.sha256(p['html_content'].encode()).hexdigest()!=p['content_hash'] or digest(p['evidence'])!=p['evidence_hash'] or digest([p['scope'],p['query'],p['data_label'],p['content_hash'],p['evidence_hash'],RULES])!=p['proposal_hash']:raise ValueError('AI_PROPOSAL_HASH_CHANGED')
        current=self._evidence(self.analyze(p['scope'],p['data_label']),p['query'])
        if digest(current)!=p['evidence_hash']:raise ValueError('AI_PROPOSAL_EVIDENCE_CHANGED')
        return {'target_url':p['scope'],'search_intent':ContentMatcherService.classify_intent(p['query']),
            'action':'AI_SEARCH_PROPOSAL','extra':{'category':{'scope':p['scope'],'proposal_hash':p['proposal_hash'],'evidence_hash':p['evidence_hash']}}}

    def run_qa(self,id):
        from core.config import settings
        p=self.proposal(id);context=self._guard(p)
        if settings.qa_reviewer_provider!='groq' or not settings.groq_free_review_mode:
            self._state(id,'QA_PENDING',{'status':'NOT_VERIFIED','reason':'FREE_INDEPENDENT_REVIEW_REQUIRED'});return self.proposal(id)
        pipeline=self.qa or Advanced15LayerQAPipeline(self.db)
        self._state(id,'QA_PENDING')
        report=pipeline.evaluate_15_layers(p['html_content'],p['query'],target_url=p['scope'],search_intent=context['search_intent'],
            rec_action='AI_SEARCH_PROPOSAL',wp_theme_renders_h1=True,force_refresh=True,review_context_extra=context['extra'])
        data=json.loads(report.to_json_str());data['evaluation_id']=(self.db.fetch_one('SELECT id FROM qa_evaluations WHERE content_hash=? AND target_url=? ORDER BY id DESC LIMIT 1',(p['content_hash'],p['scope'])) or {}).get('id')
        native=[l for l in report.layers.values() if l.layer_num<14]
        state='FAILED' if len(native)!=13 or any(l.status not in ('PASS','WARNING') for l in native) or report.blocker_count or report.high_count else 'REVIEW_PENDING'
        if report.can_deploy_or_approve:
            pipeline.require_reviewed_evaluation(data['evaluation_id'],p['html_content'],p['query'],p['scope'],context);state='READY_FOR_APPROVAL'
        self._state(id,state,data);return self.proposal(id)

    def approve(self,id,*,actor,proposal_hash,user_confirmed=False):
        p=self.proposal(id);context=self._guard(p)
        if not user_confirmed or not isinstance(actor,str) or not actor.strip() or proposal_hash!=p['proposal_hash'] or p['state'] not in ('READY_FOR_APPROVAL','APPROVED_LOCAL_ONLY'):raise PermissionError('EXPLICIT_AI_PROPOSAL_APPROVAL_REQUIRED')
        Advanced15LayerQAPipeline(self.db).require_reviewed_evaluation(p['qa'].get('evaluation_id'),p['html_content'],p['query'],p['scope'],context)
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT state,proposal_hash,history_json FROM ai_search_proposals WHERE id=?',(id,)).fetchone()
            if row['proposal_hash']!=proposal_hash or row['state'] not in ('READY_FOR_APPROVAL','APPROVED_LOCAL_ONLY'):raise ValueError('AI_PROPOSAL_CHANGED')
            history=json.loads(row['history_json']);history.append({'state':'APPROVED_LOCAL_ONLY','actor':actor.strip(),'at':utc_now_iso()})
            conn.execute("UPDATE ai_search_proposals SET state='APPROVED_LOCAL_ONLY',history_json=?,actor=?,approved_hash=?,approval_expires_at=?,updated_at=? WHERE id=?",(json.dumps(history),actor.strip(),proposal_hash,(self.now+timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S UTC'),utc_now_iso(),id))
        return self.proposal(id)

    def edit(self,id,html_content):
        p=self.proposal(id);replacement=self.create_proposal(p['scope'],p['query'],p['data_label'],html_content=html_content)
        if replacement['id']!=id:
            self.db.execute('UPDATE ai_search_proposals SET actor=NULL,approved_hash=NULL,approval_expires_at=NULL WHERE id=?',(id,));self._state(id,'SUPERSEDED')
        return replacement

    def category_handoff(self,id):
        from services.category_seo import CategoryGrowth
        p=self.proposal(id);context=self._guard(p)
        if p['state']!='APPROVED_LOCAL_ONLY' or not p['actor'] or p['approved_hash']!=p['proposal_hash'] or not parsed(p['approval_expires_at']) or parsed(p['approval_expires_at'])<=self.now:raise PermissionError('AI_LOCAL_APPROVAL_MISSING_OR_EXPIRED')
        Advanced15LayerQAPipeline(self.db).require_reviewed_evaluation(p['qa'].get('evaluation_id'),p['html_content'],p['query'],p['scope'],context)
        if p['scope'] not in TARGETS or not p['category_snapshot_id']:raise PermissionError('CATEGORY_MAPPING_NOT_VERIFIED')
        if p['category_proposal_id']:return CategoryGrowth(self.db).proposal(p['category_proposal_id'])
        service=CategoryGrowth(self.db);s=service.snapshot(p['category_snapshot_id'])
        if s['data_mode']!=p['data_label'] or not parsed(s['created_at']) or self.now-parsed(s['created_at'])>timedelta(hours=24):raise ValueError('CATEGORY_BASELINE_STALE_OR_MODE_MISMATCH')
        # New field proposal gets its own QA/approvals. No consent is copied.
        from core.automation_runtime import RuntimeStore
        import uuid
        store=RuntimeStore(self.db);owner=uuid.uuid4().hex;resource='ai-category-handoff:'+id
        if not store.acquire(resource,owner,60):raise PermissionError('AI_HANDOFF_ALREADY_RUNNING')
        try:
            existing=self.db.fetch_one("SELECT id FROM category_proposals WHERE snapshot_id=? AND json_extract(recommendations_json,'$.ai_search_proposal_id')=? ORDER BY rowid LIMIT 1",(s['id'],id))
            target=service.proposal(existing['id']) if existing else service.create(s['id'],{'description':s['fields']['description']+'\n'+p['html_content']},recommendations={'ai_search_proposal_id':id,'requires_separate_category_qa_and_field_approval':True})
            self.db.execute('UPDATE ai_search_proposals SET category_proposal_id=? WHERE id=?',(target['id'],id))
            return target
        finally:store.release(resource,owner)


def approval_queue(db):
    """Typed local items for the existing Approval Center; never WP drafts."""
    return db.fetch_all("SELECT id,scope,query,state,data_label,created_at FROM ai_search_proposals WHERE state IN ('QA_PENDING','REVIEW_PENDING','READY_FOR_APPROVAL','APPROVED_LOCAL_ONLY') ORDER BY rowid DESC")
