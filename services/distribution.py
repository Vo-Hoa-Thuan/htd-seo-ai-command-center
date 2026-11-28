"""Draft repurposing, scoped consent and mock-only delivery/GA4 attribution.

No visits, clicks, Measurement Protocol events, email or public posts generated.
Distribution calendars never register jobs in the production scheduler.
"""
import hashlib
import html
import json
import re
import uuid
from datetime import date,datetime,timedelta,timezone
from urllib.parse import urlparse,urlunparse,urlencode

from connectors.distribution import CHANNELS,DistributionConnections,require_mock,require_mock_account
from connectors.ga4 import GA4Connector
from connectors.woocommerce_categories import digest
from core.automation_runtime import RuntimeStore
from core.db import utc_now_iso
from services.content_generator import ContentGeneratorService
from services.content_matcher import ContentMatcherService
from services.keyword_intelligence import KeywordIntelligence,SCOPES,scope_for,parsed
from services.qa_pipeline import Advanced15LayerQAPipeline
from services.task_planner import TaskPlannerService

RULES='distribution-v1'
ORDER=[list(SCOPES)[i] for i in (0,1,4,3,2)]


def safe_destination(url):
    p=urlparse(str(url or ''))
    if (p.scheme!='https' or p.netloc!='htd.net.vn' or p.query or p.fragment or p.username
        or any(x in p.path for x in ('..','\\')) or re.search(r'[\x00-\x20<>"\']',p.path)):
        raise ValueError('DISTRIBUTION_DESTINATION_INVALID')
    return url


def build_utm(destination,channel,campaign_id,content_id):
    safe_destination(destination)
    if channel not in CHANNELS or any(not isinstance(x,str) or not re.fullmatch('[a-f0-9]{64}',x) for x in (campaign_id,content_id)):raise ValueError('UTM_CONTROLLED_IDENTIFIERS_REQUIRED')
    spec=CHANNELS[channel];p=urlparse(destination)
    params={'utm_source':spec['source'],'utm_medium':spec['medium'],'utm_campaign':'htd_'+campaign_id[:16],'utm_content':channel+'_'+content_id[:16]}
    return urlunparse((p.scheme,p.netloc,p.path,'',urlencode(params),''))


class DistributionEngine:
    def __init__(self,db,*,now=None,qa=None):self.db=db;self.fixed_now=now;self.qa=qa
    @property
    def now(self):return self.fixed_now or datetime.now(timezone.utc)
    @property
    def connections(self):return DistributionConnections(self.db,self.now)

    def _evidence(self,scope,source,destination):
        if scope not in SCOPES:raise ValueError('DISTRIBUTION_SCOPE_INVALID')
        safe_destination(source);safe_destination(destination)
        inputs=KeywordIntelligence(self.db,self.now)._inputs(scope,'LIVE',[])
        pages={p['url']:p for p in inputs['pages']}
        src=pages.get(source);dest=pages.get(destination)
        if not src or not dest or any(p.get('http_status')!=200 or not p.get('fresh') for p in (src,dest)):raise ValueError('FRESH_CACHED_SOURCE_AND_LANDING_REQUIRED')
        if not src.get('body_text') or scope_for(src.get('title','')+' '+source.replace('-',' '))!=scope:raise ValueError('SOURCE_CONTENT_SCOPE_NOT_VERIFIED')
        facts=[dict(f,verification_status='VERIFIED') for f in inputs['facts']]
        if not facts:raise ValueError('VERIFIED_PRODUCT_FACTS_REQUIRED')
        # GSC is read by label explicitly later; no metrics copied into AI packet.
        return {'scope':scope,'source':src,'destination':dest,'facts':facts,'rules_version':RULES}

    def create_campaign(self,scope,source,*,channels=None,horizon=7,start_date=None,destination=None,accounts=None,policies=None,assets=None,data_label='MOCK'):
        destination=destination or scope;channels=list(CHANNELS) if channels is None else channels
        if data_label not in ('LIVE','MOCK','IMPORTED','DEMO') or not isinstance(channels,list) or not channels or len(channels)!=len(set(channels)) or set(channels)-set(CHANNELS):raise ValueError('INVALID_DISTRIBUTION_CHANNELS_OR_LABEL')
        if type(horizon) is not int or horizon not in (7,14,30):raise ValueError('DISTRIBUTION_HORIZON_INVALID')
        start_date=start_date or (self.now.date()+timedelta(days=1)).isoformat();date.fromisoformat(start_date)
        evidence=self._evidence(scope,source,destination);eh=digest(evidence)
        accounts={} if accounts is None else accounts;policies={} if policies is None else policies;assets={} if assets is None else assets
        if any(not isinstance(value,dict) for value in (accounts,policies,assets)) or any(not isinstance(v,dict) for m in (policies,assets) for v in m.values()):raise ValueError('DISTRIBUTION_METADATA_INVALID')
        resolved={c:accounts.get(c) or self.connections.status(c).get('account') for c in channels}
        id=digest([scope,source,destination,sorted(channels),horizon,start_date,eh,resolved,policies,assets,data_label])
        old=self.db.fetch_one('SELECT id FROM distribution_campaigns WHERE id=?',(id,))
        if old:return self.campaign(id)
        gsc=KeywordIntelligence(self.db,self.now)._source('GSC',data_label)
        demand=sum(r['impressions'] for r in gsc['rows'] if scope_for(r['query'])==scope) if gsc.get('fresh') else None
        items=[]
        for channel in channels:
            account=resolved[channel]
            if account is not None and not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',str(account)):raise ValueError('INVALID_DISTRIBUTION_ACCOUNT')
            cid=digest([id,channel,account]);tracked=build_utm(destination,channel,id,cid)
            payload=ContentGeneratorService.repurpose_distribution_content(SCOPES[scope]['name'],channel,tracked,evidence['facts'],evidence['source'])
            connection=self.connections.status(channel,account)
            meta={'source_url':source,'audience':'Người đang tìm hiểu '+SCOPES[scope]['name'],
                'search_intent':ContentMatcherService.classify_intent(evidence['source']['title']),
                'cta':tracked,'fact_references':[{k:f[k] for k in ('product_code','source_file','sheet_name','cell_or_range')} for f in evidence['facts']],
                'policy':policies.get(channel,{}),'assets':assets.get(channel,{}),'data_label':data_label,
                'source_evidence_hash':eh,'demand':{'impressions':demand,'status':'CACHED_GSC' if demand is not None else 'UNKNOWN'},
                'priority_reasons':['Configured category order','Verified product relevance','Fresh cached source/landing','Clear tracked CTA']}
            score=50+(5-ORDER.index(scope))*3+(15 if demand else 0)+(10 if meta['assets'].get('verified') is True else 0)
            items.append({'id':cid,'channel':channel,'account':account,'connection_id':connection.get('connection_id'),
                'payload':payload,'content_hash':digest(payload),'destination_url':tracked,'metadata':meta,'priority':score})
        calendar=TaskPlannerService(self.db).build_distribution_calendar(items,horizon,start_date)
        times={s['item_id']:s['scheduled_at'] for s in calendar};now=utc_now_iso()
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute('SELECT 1 FROM distribution_campaigns WHERE id=?',(id,)).fetchone():return self.campaign(id)
            conn.execute('INSERT INTO distribution_campaigns VALUES (?,?,?,?,?,?,?,?,?,?,?)',(id,scope,source,destination,data_label,eh,json.dumps(evidence,ensure_ascii=False),horizon,start_date,json.dumps(calendar),now))
            for item in items:
                conn.execute("INSERT INTO distribution_items (id,campaign_id,channel,account,connection_id,content_hash,payload_json,destination_url,scheduled_at,metadata_json,state,history_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,'DRAFT',?,?,?)",
                    (item['id'],id,item['channel'],item['account'],item['connection_id'],item['content_hash'],json.dumps(item['payload'],ensure_ascii=False),item['destination_url'],times[item['id']],json.dumps(item['metadata'],ensure_ascii=False),json.dumps([{'state':'DRAFT','at':now}]),now,now))
        return self.campaign(id)

    def campaign(self,id):
        row=self.db.fetch_one('SELECT * FROM distribution_campaigns WHERE id=?',(id,))
        if not row:raise ValueError('DISTRIBUTION_CAMPAIGN_NOT_FOUND')
        return dict(row,evidence=json.loads(row['evidence_json']),calendar=json.loads(row['plan_json']),items=[self.item(r['id']) for r in self.db.fetch_all('SELECT id FROM distribution_items WHERE campaign_id=? ORDER BY rowid',(id,))])

    def item(self,id):
        row=self.db.fetch_one('SELECT * FROM distribution_items WHERE id=?',(id,))
        if not row:raise ValueError('DISTRIBUTION_ITEM_NOT_FOUND')
        return dict(row,payload=json.loads(row['payload_json']),metadata=json.loads(row['metadata_json']),qa=json.loads(row['qa_json']),approval=json.loads(row['approval_json']))

    def _state(self,id,state,qa=None):
        p=self.item(id);history=json.loads(p['history_json']);history.append({'state':state,'at':utc_now_iso()})
        self.db.execute('UPDATE distribution_items SET state=?,history_json=?,qa_json=?,updated_at=? WHERE id=?',(state,json.dumps(history),json.dumps(qa if qa is not None else p['qa'],ensure_ascii=False),utc_now_iso(),id))

    def _binding(self,p):
        connection=self.connections.status(p['channel'],p['account'])
        return {'channel':p['channel'],'account':p['account'],'content_hash':p['content_hash'],'destination_url':p['destination_url'],
            'scheduled_at':p['scheduled_at'],'metadata_hash':digest(p['metadata']),
            'connection_hash':digest(connection),'source_evidence_hash':p['metadata']['source_evidence_hash']}

    def _review_packet(self,p):
        campaign=self.campaign(p['campaign_id']);evidence=self._evidence(campaign['scope'],campaign['source_url'],campaign['destination_url'])
        if digest(evidence)!=campaign['evidence_hash'] or p['metadata']['source_evidence_hash']!=campaign['evidence_hash'] or digest(p['payload'])!=p['content_hash']:raise ValueError('DISTRIBUTION_SOURCE_OR_CONTENT_HASH_CHANGED')
        expected=build_utm(campaign['destination_url'],p['channel'],campaign['id'],p['id'])
        if p['destination_url']!=expected or p['metadata']['cta']!=expected:raise ValueError('DISTRIBUTION_DESTINATION_CHANGED')
        # Full source is relevant review evidence, not padding of social copy.
        # The packet is local/QA-only; it is never published as channel content.
        content='<h2>Nội dung SEO nguồn cần đối chiếu</h2><p>'+html.escape(evidence['source']['body_text'])+'</p>'
        content+='<h2>Bản chuyển thể cần phúc khảo theo đúng kênh</h2><pre>'+html.escape(json.dumps(p['payload'],ensure_ascii=False,sort_keys=True))+'</pre>'
        content+='<h2>Thông tin sản phẩm có nguồn</h2><ul>'+''.join('<li>'+html.escape(f['product_code']+' '+f['attribute_name']+': '+f['attribute_value'])+'</li>' for f in evidence['facts'])+'</ul>'
        content+='<h2>Ngữ cảnh và CTA</h2><p>'+html.escape(p['metadata']['audience'])+'</p><a href="'+html.escape(expected,quote=True)+'">Tài liệu đích</a><a href="'+html.escape(campaign['source_url'],quote=True)+'">Nguồn HTD</a>'
        binding=self._binding(p)
        context={'target_url':campaign['destination_url'],'search_intent':p['metadata']['search_intent'],'action':'DISTRIBUTION_REVIEW_PACKET',
            'extra':{'category':{'scope':campaign['scope']},'distribution':{'rules_version':RULES,'binding':binding,
                'review_subject':'VERIFY_OUTBOUND_CHANNEL_COPY_AGAINST_SOURCE_AND_VERIFIED_FACTS','outbound_payload':p['payload']}}}
        return campaign,content,context

    def _policy_guard(self,p):
        policy=p['metadata']['policy'];channel=p['channel']
        if CHANNELS[channel].get('video_required'):
            assets=p['metadata']['assets']
            if not (assets.get('verified') is True and assets.get('rights_confirmed') is True and assets.get('kind')=='VIDEO'
                and re.fullmatch('[a-f0-9]{64}',str(assets.get('content_hash',''))) and assets.get('verified_by')):raise PermissionError('VERIFIED_VIDEO_AND_USAGE_RIGHTS_REQUIRED')
        if channel in ('email','facebook_group','partner'):
            field={'email':'consent_list_hash','facebook_group':'group_permission_hash','partner':'agreement_hash'}[channel]
            if not policy.get('verified_by') or policy.get('authorized') is not True or not re.fullmatch('[a-f0-9]{64}',str(policy.get(field,''))):raise PermissionError('CHANNEL_CONSENT_OR_AGREEMENT_REQUIRED')
            if (policy.get('account')!=p['account'] or not parsed(policy.get('verified_at')) or parsed(policy['verified_at'])>self.now
                or not parsed(policy.get('expires_at')) or parsed(policy['expires_at'])<=self.now):raise PermissionError('CHANNEL_PERMISSION_SCOPE_OR_EXPIRY_INVALID')
        if channel=='email':
            if type(policy.get('consented_count')) is not int or policy['consented_count']<1:raise PermissionError('OPT_IN_RECIPIENT_LIST_REQUIRED')
            safe_destination(policy.get('unsubscribe_url'))
            page=self.db.fetch_one('SELECT http_status,crawled_at FROM crawled_pages WHERE normalized_url=?',(policy['unsubscribe_url'],))
            if not page or page['http_status']!=200 or not parsed(page['crawled_at']) or not timedelta(0)<=self.now-parsed(page['crawled_at'])<=timedelta(days=7):raise PermissionError('VERIFIED_UNSUBSCRIBE_PAGE_REQUIRED')
        return True

    def run_qa(self,id):
        from core.config import settings
        p=self.item(id)
        if p['state'] in ('PUBLISHED','VERIFIED','NEEDS_RECONCILIATION'):raise ValueError('DISTRIBUTION_ALREADY_SENT')
        self._state(id,'QA_PENDING')
        try:
            self._policy_guard(p);campaign,content,context=self._review_packet(p)
        except (ValueError,PermissionError) as exc:
            self._state(id,'QA_PENDING',{'status':'NOT_VERIFIED','reason':str(exc)});return self.item(id)
        if settings.qa_reviewer_provider!='groq' or not settings.groq_free_review_mode:
            self._state(id,'QA_PENDING',{'status':'NOT_VERIFIED','reason':'FREE_INDEPENDENT_REVIEW_REQUIRED'});return self.item(id)
        qa=self.qa or Advanced15LayerQAPipeline(self.db)
        report=qa.evaluate_15_layers(content,SCOPES[campaign['scope']]['roots'][0],target_url=campaign['destination_url'],search_intent=context['search_intent'],
            rec_action='DISTRIBUTION_REVIEW_PACKET',wp_theme_renders_h1=True,force_refresh=True,review_context_extra=context['extra'])
        data=json.loads(report.to_json_str());data['payload_hash']=p['content_hash'];data['binding']=context['extra']['distribution']['binding']
        data['evaluation_id']=(self.db.fetch_one('SELECT id FROM qa_evaluations WHERE content_hash=? AND target_url=? ORDER BY id DESC LIMIT 1',(report.content_hash,campaign['destination_url'])) or {}).get('id')
        if report.can_deploy_or_approve:
            qa.require_reviewed_evaluation(data['evaluation_id'],content,SCOPES[campaign['scope']]['roots'][0],campaign['destination_url'],context)
            self._state(id,'QA_PASSED',data);self._state(id,'READY_FOR_APPROVAL')
        else:self._state(id,'FAILED' if report.blocker_count or report.high_count else 'QA_PENDING',data)
        return self.item(id)

    def _qa_guard(self,p):
        self._policy_guard(p);c,content,context=self._review_packet(p)
        if p['qa'].get('binding')!=self._binding(p) or p['qa'].get('payload_hash')!=p['content_hash']:raise ValueError('DISTRIBUTION_QA_BINDING_CHANGED')
        Advanced15LayerQAPipeline(self.db).require_reviewed_evaluation(p['qa'].get('evaluation_id'),content,SCOPES[c['scope']]['roots'][0],c['destination_url'],context)

    def approve(self,id,*,actor,binding_hash,user_confirmed=False,action='MANUAL_EXPORT',ttl_seconds=86400):
        p=self.item(id)
        if not user_confirmed or not isinstance(actor,str) or not actor.strip() or not p['account'] or p['state'] not in ('READY_FOR_APPROVAL','APPROVED'):raise PermissionError('EXPLICIT_SCOPED_DISTRIBUTION_APPROVAL_REQUIRED')
        self._qa_guard(p);binding=self._binding(p)
        if digest(binding)!=binding_hash or action not in ('MANUAL_EXPORT','MOCK_PUBLISH'):raise ValueError('DISTRIBUTION_APPROVAL_SCOPE_CHANGED')
        if type(ttl_seconds) is not int or not 1<=ttl_seconds<=30*86400:raise ValueError('DISTRIBUTION_APPROVAL_EXPIRY_INVALID')
        if action=='MOCK_PUBLISH':
            connection=self.connections.status(p['channel'],p['account'])
            if connection['status']!='CONNECTED' or connection['data_mode']!='MOCK' or not CHANNELS[p['channel']]['mock_publish']:raise PermissionError('MOCK_CHANNEL_NOT_CONNECTED')
        approval={'actor':actor.strip(),'binding':binding,'binding_hash':binding_hash,'action':action,
            'expires_at':(self.now+timedelta(seconds=ttl_seconds)).strftime('%Y-%m-%d %H:%M:%S UTC'),'scope':'ONE_CHANNEL_ACCOUNT_PAYLOAD_DESTINATION_AND_TIME','public_live_authorized':False}
        if not parsed(p['scheduled_at']) or parsed(approval['expires_at'])<=parsed(p['scheduled_at']):raise ValueError('APPROVAL_MUST_COVER_SCHEDULED_TIME')
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE');current=conn.execute('SELECT state,content_hash,history_json FROM distribution_items WHERE id=?',(id,)).fetchone()
            if current['content_hash']!=p['content_hash'] or current['state'] not in ('READY_FOR_APPROVAL','APPROVED'):raise ValueError('DISTRIBUTION_ITEM_CHANGED')
            history=json.loads(current['history_json']);history.append({'state':'APPROVED','actor':actor.strip(),'at':utc_now_iso()})
            conn.execute("UPDATE distribution_items SET state='APPROVED',approval_json=?,history_json=?,updated_at=? WHERE id=?",(json.dumps(approval),json.dumps(history),utc_now_iso(),id))
        return self.item(id)

    def _approval_guard(self,p,action):
        a=p['approval']
        if not a.get('actor') or a.get('action')!=action or a.get('binding')!=self._binding(p) or not parsed(a.get('expires_at')) or parsed(a['expires_at'])<=self.now:raise PermissionError('DISTRIBUTION_APPROVAL_MISSING_EXPIRED_OR_CHANGED')
        self._qa_guard(p)

    def schedule(self,id):
        p=self.item(id)
        if p['state']!='APPROVED':raise PermissionError('DISTRIBUTION_NOT_APPROVED')
        self._approval_guard(p,p['approval'].get('action'))
        if not parsed(p['scheduled_at']) or parsed(p['scheduled_at'])<self.now:raise ValueError('DISTRIBUTION_SCHEDULE_IN_PAST')
        self._state(id,'SCHEDULED');return self.item(id)

    def reject(self,id,actor):
        p=self.item(id)
        if not actor or p['state'] in ('PUBLISHED','VERIFIED','NEEDS_RECONCILIATION') or self.db.fetch_one("SELECT 1 FROM distribution_receipts WHERE item_id=? AND status IN ('SENDING','PUBLISHED','NEEDS_RECONCILIATION')",(id,)):raise PermissionError('DISTRIBUTION_REJECTION_NOT_ALLOWED')
        self.db.execute("UPDATE distribution_items SET approval_json='{}' WHERE id=?",(id,));self._state(id,'REJECTED')

    def publish_mock(self,id,client):
        require_mock(client);p=self.item(id)
        receipt=self.db.fetch_one('SELECT * FROM distribution_receipts WHERE item_id=?',(id,))
        if receipt:return {'status':receipt['status'] if receipt['status'] in ('VERIFIED','FAILED') else 'NEEDS_RECONCILIATION','receipt_id':receipt['id'],'data_mode':'MOCK','from_cache':True}
        if p['state']!='SCHEDULED' or parsed(p['scheduled_at'])>self.now:raise PermissionError('DISTRIBUTION_NOT_DUE_OR_SCHEDULED')
        self._approval_guard(p,'MOCK_PUBLISH')
        require_mock_account(p['channel'],p['account'],client)
        if self.connections.status(p['channel'],p['account'])['status']!='CONNECTED':raise PermissionError('MOCK_CHANNEL_NOT_CONNECTED')
        store=RuntimeStore(self.db);control=store.state()
        if not control or control['mode']!='RUNNING' or store.emergency_active():raise PermissionError('DISTRIBUTION_RUNTIME_NOT_RUNNING')
        owner=uuid.uuid4().hex;resource='distribution:'+id
        if not store.acquire(resource,owner,120):raise PermissionError('DISTRIBUTION_ITEM_OWNED')
        key=digest([id,p['content_hash'],p['scheduled_at'],p['account']]);sent=False
        try:
            frozen={k:p[k] for k in ('channel','account','content_hash','destination_url','scheduled_at')}
            self.db.execute("INSERT INTO distribution_receipts (id,item_id,status,data_mode,receipt_json,created_at,updated_at) VALUES (?,?,'SENDING','MOCK',?,?,?)",(key,id,json.dumps({'request_binding':frozen}),utc_now_iso(),utc_now_iso()))
            self._approval_guard(self.item(id),'MOCK_PUBLISH')
            if store.emergency_active() or (store.state() or {}).get('mode')!='RUNNING' or not store.renew(resource,owner,120):raise PermissionError('DISTRIBUTION_WRITE_NOT_OWNED')
            sent=True;response=client.publish(channel=p['channel'],account=p['account'],payload=p['payload'],destination_url=p['destination_url'],idempotency_key=key)
            if not isinstance(response,dict):raise ValueError('DISTRIBUTION_UNKNOWN_RESPONSE')
            if response.get('status')=='FAILED' and response.get('http_status') in (400,401,403,429):
                self.db.execute("UPDATE distribution_receipts SET status='FAILED',error='EXPLICIT_API_FAILURE' WHERE id=?",(key,));self._state(id,'FAILED')
                return {'status':'FAILED','receipt_id':key,'data_mode':'MOCK'}
            external=response.get('external_id')
            if not isinstance(external,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',external):raise ValueError('DISTRIBUTION_RECEIPT_UNKNOWN')
            self.db.execute("UPDATE distribution_receipts SET external_id=?,status='PUBLISHED' WHERE id=?",(external,key));self._state(id,'PUBLISHED')
            return self.reconcile_mock(key,client)
        except Exception as exc:
            status='NEEDS_RECONCILIATION' if sent else 'FAILED'
            self.db.execute('UPDATE distribution_receipts SET status=?,error=?,updated_at=? WHERE id=?',(status,type(exc).__name__,utc_now_iso(),key));self._state(id,status)
            return {'status':status,'receipt_id':key,'data_mode':'MOCK'}
        finally:store.release(resource,owner)

    def reconcile_mock(self,key,client):
        require_mock(client);r=self.db.fetch_one('SELECT * FROM distribution_receipts WHERE id=?',(key,))
        if not r:raise ValueError('DISTRIBUTION_RECEIPT_MISSING')
        if r['status']=='VERIFIED':return {'status':'VERIFIED','receipt_id':key,'data_mode':'MOCK','from_cache':True}
        if r['status']=='FAILED':raise ValueError('DISTRIBUTION_DEFINITIVELY_FAILED')
        p=self.item(r['item_id']);frozen=json.loads(r['receipt_json']).get('request_binding',{})
        require_mock_account(p['channel'],p['account'],client)
        proof=client.inspect_publication(external_id=r['external_id'],idempotency_key=key)
        expected={k:frozen.get(k) for k in ('channel','account','content_hash','destination_url')}
        external=proof.get('external_id') if isinstance(proof,dict) else None
        verified=(isinstance(proof,dict) and proof.get('verified') is True and proof.get('status')=='PUBLISHED' and proof.get('data_mode')=='MOCK'
            and isinstance(external,str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',external)
            and all(expected[k]==p[k] and proof.get(k)==v for k,v in expected.items()) and (not r['external_id'] or r['external_id']==external))
        status='VERIFIED' if verified else 'NEEDS_RECONCILIATION'
        saved={**expected,'request_binding':frozen,'verified':bool(verified),'data_mode':'MOCK','real_traffic_generated':False,'live_publication_verified':False}
        self.db.execute('UPDATE distribution_receipts SET status=?,external_id=?,receipt_json=?,updated_at=? WHERE id=?',(status,external if verified else r['external_id'],json.dumps(saved),utc_now_iso(),key));self._state(p['id'],status)
        return {'status':status,'receipt_id':key,'data_mode':'MOCK','receipt':saved}

    def run_due_mock(self,clients,limit=10):
        if type(limit) is not int or not 1<=limit<=20:raise ValueError('DISTRIBUTION_RUN_LIMIT_INVALID')
        control=RuntimeStore(self.db).state()
        if not control or control['mode']!='RUNNING' or RuntimeStore(self.db).emergency_active():return []
        rows=self.db.fetch_all("SELECT id,channel FROM distribution_items WHERE state='SCHEDULED' AND scheduled_at<=? AND json_extract(approval_json,'$.action')='MOCK_PUBLISH' ORDER BY scheduled_at,id LIMIT ?",(self.now.strftime('%Y-%m-%d %H:%M:%S UTC'),limit))
        results=[]
        for row in rows:
            if row['channel'] not in clients:continue
            try:results.append(self.publish_mock(row['id'],clients[row['channel']]))
            except (ValueError,PermissionError) as exc:
                results.append({'item_id':row['id'],'status':'BLOCKED','reason':type(exc).__name__,'data_mode':'MOCK'})
        return results

    def export_draft(self,id):
        p=self.item(id)
        return {'payload':p['payload'],'source_url':p['metadata']['source_url'],'utm':p['destination_url'],
            'qa_status':p['qa'].get('overall_status','NOT_VERIFIED'),'approval_status':p['state'],'public_live_authorized':False}


def traffic_bucket(row):
    group=row['channel_group'].casefold();source=row['source'].casefold();medium=row['medium'].casefold()
    if group.startswith('paid') or group=='cross-network' or medium in ('cpc','ppc','cpm','paid_social','paid_video'):return 'PAID'
    if group=='organic search' and medium=='organic':return 'ORGANIC_GOOGLE_SEARCH' if source=='google' else 'OTHER_ORGANIC_SEARCH'
    if group=='organic social':return 'ORGANIC_SOCIAL'
    if group=='organic video':return 'ORGANIC_VIDEO'
    if group=='referral' and medium=='referral':return 'REFERRAL'
    if group=='email' and medium=='email':return 'EMAIL'
    if group=='direct' and source=='(direct)' and medium in ('(none)','(not set)'):return 'DIRECT'
    return 'UNKNOWN'


class DistributionAttribution:
    def __init__(self,db):self.db=db

    def cache_report(self,property_id,body,start_date,end_date,*,data_label='IMPORTED',captured_at=None,key_events_configured=False):
        if data_label not in ('MOCK','IMPORTED'):raise PermissionError('LIVE_ATTRIBUTION_INGEST_NOT_ENABLED')
        report=GA4Connector.parse_distribution_report(body,start_date,end_date,key_events_configured=key_events_configured)
        id=digest([str(property_id),data_label,report]);stamp=captured_at or utc_now_iso()
        if not parsed(stamp):raise ValueError('GA4_CAPTURE_TIME_REQUIRED')
        stamp=parsed(stamp).astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
        self.db.execute('INSERT OR IGNORE INTO distribution_attribution_snapshots VALUES (?,?,?,?,?,?,?,?)',(id,str(property_id),data_label,start_date,end_date,json.dumps(report,ensure_ascii=False),stamp,utc_now_iso()))
        return id

    def report(self,property_id,start_date,end_date,*,data_label='LIVE',campaign_name=None):
        start=date.fromisoformat(start_date);end=date.fromisoformat(end_date)
        if not 0<=(end-start).days<=90:raise ValueError('ATTRIBUTION_WINDOW_INVALID')
        snapshots=self.db.fetch_all('SELECT * FROM distribution_attribution_snapshots WHERE property_id=? AND data_label=? AND start_date<=? AND end_date>=? ORDER BY captured_at DESC,rowid DESC',(str(property_id),data_label,end_date,start_date))
        valid=[]
        for record in snapshots:
            try:
                payload=json.loads(record['report_json'])
                if record['id']!=digest([str(property_id),data_label,payload]) or not parsed(record['captured_at']):continue
                if payload.get('complete') is not True or payload.get('start_date')!=record['start_date'] or payload.get('end_date')!=record['end_date']:continue
            except (ValueError,TypeError):continue
            valid.append(record)
        snapshots=valid;rows=[];missing=[];used=set()
        for n in range((end-start).days+1):
            day=(start+timedelta(days=n)).isoformat();record=next((r for r in snapshots if r['start_date']<=day<=r['end_date']),None)
            if not record:missing.append(day);continue
            used.add(record['id']);payload=json.loads(record['report_json'])
            rows.extend(dict(r,snapshot_id=record['id'],captured_at=record['captured_at'],traffic_type=traffic_bucket(r)) for r in payload['rows'] if r['date']==day and (campaign_name is None or r['campaign']==campaign_name))
        totals={}
        for row in rows:
            item=totals.setdefault(row['traffic_type'],{'sessions':0,'engaged_sessions':0,'key_events':0,'key_events_status':'CONFIGURED'})
            item['sessions']+=row['sessions'];item['engaged_sessions']+=row['engaged_sessions']
            if row['key_events'] is None:item['key_events_status']='UNKNOWN_NOT_CONFIGURED'
            else:item['key_events']+=row['key_events']
        for item in totals.values():
            if item['key_events_status']!='CONFIGURED':item['key_events']=None
        return {'status':'CACHED_COMPLETE_WINDOW' if not missing else 'NOT_VERIFIED_MISSING_DAYS','data_label':data_label,
            'rows':rows,'traffic_types':totals,'missing_days':missing,'snapshot_ids':sorted(used),
            'campaign_filter':campaign_name,'sessions_total':sum(r['sessions'] for r in rows) if not missing else None,
            'organic_google_sessions':totals.get('ORGANIC_GOOGLE_SEARCH',{}).get('sessions') if not missing else None,
            'attribution_scope':'SESSION_SOURCE_REPORT_NOT_CAUSAL_LIFT','traffic_generated':False}
