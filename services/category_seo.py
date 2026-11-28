"""Category scope over existing audit, facts, 15-layer QA and WP transport.

No scheduler hooks, inferred IDs, article approvals or live public writes.
All proposed edits retain an immutable baseline and field-specific consent.
"""
import html
import json
import re
import uuid
from datetime import datetime,timedelta,timezone
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from connectors.woocommerce_categories import CategoryAdapter,TARGETS,digest,valid_url
from core.automation_runtime import RuntimeStore,deadline
from core.db import utc_now_iso
from services.page_auditor import PageAuditorService
from services.qa_pipeline import Advanced15LayerQAPipeline,RULESET_VERSION

FIELDS={'description','seo_title','meta_description','canonical'}
FINAL={'DEPLOYED','VERIFIED','NEEDS_RECONCILIATION'}


def decode(row,column):return json.loads(row[column])


class CategoryGrowth:
    def __init__(self,db,adapter=None,qa=None):
        self.db=db;self.adapter=adapter or CategoryAdapter(db);self.qa=qa

    def snapshot(self,id):
        row=self.db.fetch_one('SELECT * FROM category_snapshots WHERE id=?',(id,))
        if not row:raise ValueError('CATEGORY_SNAPSHOT_MISSING')
        return dict(decode(row,'snapshot_json'),id=row['id'],created_at=row['created_at'])

    def latest(self,url):
        row=self.db.fetch_one('SELECT id FROM category_snapshots WHERE url=? ORDER BY id DESC LIMIT 1',(url,))
        return self.snapshot(row['id']) if row else None

    def _save_snapshot(self,value):
        id=self.db.execute('INSERT INTO category_snapshots (url,term_id,status,data_mode,snapshot_hash,snapshot_json,created_at) VALUES (?,?,?,?,?,?,?)',
            (value['url'],value.get('term_id'),value['status'],value['data_mode'],value.get('snapshot_hash',''),json.dumps(value,ensure_ascii=False),utc_now_iso()))
        return self.snapshot(id)

    def discover(self,url):
        if not valid_url(url):raise ValueError('CATEGORY_URL_NOT_ALLOWED')
        try:value=self.adapter.discover(url)
        except Exception as exc:
            reason=str(exc) if isinstance(exc,(ValueError,PermissionError)) and str(exc).isupper() else type(exc).__name__
            value={'url':url,'term_id':None,'status':'NOT_VERIFIED','data_mode':self.adapter.mode,
                   'reason':reason,'live_status':'NOT_VERIFIED','captured_at':utc_now_iso()}
        return self._save_snapshot(value)

    def facts(self,snapshot):
        links=set(snapshot.get('observed',{}).get('internal_links',[]));products=[];facts=[]
        for p in self.db.fetch_all('SELECT product_code,product_name,product_url FROM products ORDER BY product_code'):
            if p['product_url'] not in links:continue
            rows=self.db.fetch_all("SELECT product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range FROM product_facts WHERE product_code=? AND verification_status='VERIFIED' AND coalesce(source_file,'')!='' AND coalesce(sheet_name,'')!='' AND coalesce(cell_or_range,'')!='' ORDER BY id",(p['product_code'],))
            if rows:products.append(p);facts.extend(rows)
        return {'products':products,'facts':facts,'snapshot_hash':snapshot.get('snapshot_hash'),'url':snapshot['url']}

    def audit(self,snapshot_id):
        s=self.snapshot(snapshot_id)
        if s['status']!='VERIFIED':return {'status':'NOT_VERIFIED','reason':s.get('reason'),'provenance':'UNKNOWN'}
        page=PageAuditorService(self.db).audit_html_payload(s['url'],200,s['html'],headers={'X-Robots-Tag':s['observed'].get('x_robots_tag','')})
        facts=self.facts(s);o=s['observed'];findings=[]
        for name,ok in [('H1_UNIQUE',len(o['h1'])==1),('META_DESCRIPTION_PRESENT',bool(o['meta_description'])),
            ('CANONICAL_SELF',o['canonical']==s['url']),('PRODUCT_LINK_EVIDENCE',bool(facts['products'])),
            ('FAQ_PRESENT',o['faq_observed']),('MOBILE_VIEWPORT',o['viewport_present'])]:
            findings.append({'check':name,'status':'PASS' if ok else 'NEEDS_REVIEW','evidence':{'snapshot_hash':s['snapshot_hash'],'url':s['url']}})
        gsc={'provenance':'UNKNOWN','rows':[]};serp={'provenance':'UNKNOWN','results':[]}
        try:
            from services.incremental_sync import active_gsc_rows
            rows=active_gsc_rows(self.db,'LIVE',28)
            if rows is not None:
                gsc={'provenance':'CACHED','source_label':'LIVE_STORED','rows':[r for r in rows if r['page_url'].rstrip('/')==s['url'].rstrip('/')]}
        except (ValueError,TypeError,KeyError):pass
        for row in self.db.fetch_all('SELECT response_json,checked_at,expires_at FROM serp_search_cache'):
            try:item=decode(row,'response_json')
            except (ValueError,TypeError):continue
            if item.get('keyword') in TARGETS[s['url']] and item.get('verified') is True and item.get('data_label')=='LIVE':
                serp['results'].append({'keyword':item['keyword'],'checked_at':row['checked_at'],'expires_at':row['expires_at'],
                    'stale':row['expires_at']<=utc_now_iso(),'results':item.get('results',[])})
        if serp['results']:serp['provenance']='CACHED'
        crawled=self.db.fetch_one('SELECT content_hash FROM crawled_pages WHERE normalized_url=?',(s['url'],)) or {}
        duplicates=self.db.fetch_all('SELECT normalized_url,title FROM crawled_pages WHERE normalized_url!=? AND content_hash=?',(s['url'],crawled['content_hash'])) if crawled.get('content_hash') else []
        return {'status':'AUDITED','provenance':'MOCK' if s['data_mode']=='MOCK' else 'CACHED',
            'snapshot_data_mode':s['data_mode'],'snapshot_captured_at':s['captured_at'],'checked_at':utc_now_iso(),
            'intent':{'value':'Commercial Investigation','provenance':'RULE_BASED_ESTIMATE'},'keywords':TARGETS[s['url']],
            'page':page,'headings':{k:o[k] for k in ('h1','h2','h3')},'intro_description':s['fields']['description'],
            'product_coverage':{'reported_term_count':s.get('product_count'),'observed_verified_products':facts['products'],'completeness':'UNKNOWN'},
            'faq':o['faq_observed'],'internal_links':o['internal_links'],'video_placement':{'count':o['video_count'],'provenance':'OBSERVED_HTML'},
            'structured_data':o['schema'],'canonical':o['canonical'],'robots':o['robots'],'indexability':page.get('technical_indexability'),
            'duplicate_candidates':duplicates,'cannibalization':{'status':'UNKNOWN','reason':'INTENT_COMPARISON_REQUIRES_REVIEW'},
            'mobile_ux':{'static_viewport_check':o['viewport_present'],'interactive_test':'UNKNOWN'},
            'core_web_vitals':{'provenance':'UNKNOWN','reason':'NO_VERIFIED_FIELD_METRICS'},'gsc':gsc,'serp':serp,
            'findings':findings,'opportunities':[x['check'] for x in findings if x['status']!='PASS'],'ranking_guaranteed':False}

    def _binding(self,s,scope,changes,evidence):
        return digest([s['snapshot_hash'],s['term_id'],scope,{x['field']:[x['original'],x['proposed']] for x in changes},digest(evidence)])

    def create(self,snapshot_id,values=None,*,scope='DEPLOY',recommendations=None):
        s=self.snapshot(snapshot_id)
        if s['status']!='VERIFIED' or type(s.get('term_id')) is not int or s['term_id']<=0:raise ValueError('CATEGORY_MAPPING_NOT_VERIFIED')
        if scope not in ('DEPLOY','ROLLBACK'):raise ValueError('CATEGORY_ACTION_SCOPE_INVALID')
        if scope=='ROLLBACK':
            receipt=self.db.fetch_one("SELECT * FROM category_deployments WHERE id=? AND status='VERIFIED'",((recommendations or {}).get('rollback_of'),))
            if not receipt or receipt['after_snapshot_id']!=snapshot_id:raise PermissionError('CATEGORY_ROLLBACK_SNAPSHOT_REQUIRED')
            original=self.snapshot(receipt['before_snapshot_id'])
            expected={f:original['fields'][f] for f in decode(receipt,'fields_json')}
            if values!=expected:raise PermissionError('CATEGORY_ROLLBACK_FIELDS_MUST_MATCH_SNAPSHOT')
        evidence=self.facts(s);keyword=TARGETS[s['url']][0]
        if values is None:
            rows=[]
            for p in evidence['products']:
                facts=[f for f in evidence['facts'] if f['product_code']==p['product_code']]
                text='; '.join(html.escape(f['attribute_name'])+': '+html.escape(f['attribute_value']) for f in facts[:2])
                rows.append('<li><a href="'+html.escape(p['product_url'],quote=True)+'">'+html.escape(p['product_name'])+'</a>: '+text+'</li>')
            intro='<h2>Thông tin '+html.escape(keyword)+' tại HTD</h2><p>Đối chiếu nhu cầu sử dụng với thông tin sản phẩm đã được xác minh dưới đây.</p>'
            extended='<h2>Sản phẩm và thông tin đã xác minh</h2><ul>'+''.join(rows)+'</ul>'
            faq='<h2>Câu hỏi thường gặp</h2><h3>Đối chiếu thông số ở đâu?</h3><p>Xem trang sản phẩm được liên kết và yêu cầu HTD xác nhận các thông tin còn thiếu trước khi lựa chọn.</p>'
            values={'description':s['fields']['description']+'\n'+intro+extended+faq,
                'seo_title':keyword.capitalize()+' | HTD Việt Nam',
                'meta_description':'Tìm hiểu '+keyword+' tại HTD Việt Nam. Đối chiếu sản phẩm, nhu cầu sử dụng và thông tin đã được xác minh trước khi lựa chọn.',
                'canonical':s['url']}
            recommendations={'generation':'RULE_BASED_DRAFT','intro_content':intro,'extended_content':extended,
                'heading_structure':['Thông tin '+keyword,'Sản phẩm và thông tin đã xác minh','Câu hỏi thường gặp'],
                'faq':[{'question':'Đối chiếu thông số ở đâu?','answer':'Xem trang sản phẩm và xác nhận với HTD.'}],
                'internal_links':[p['product_url'] for p in evidence['products']],
                'video_suggestions':{'status':'NOT_VERIFIED','suggestion':'Chỉ bổ sung video HTD sau khi xác minh URL và nội dung; chưa nhúng video.'},
                'product_recommendations':evidence['products'],
                'schema_recommendations':{'types':['CollectionPage','ItemList'],'status':'RECOMMENDATION_ONLY_NOT_WRITTEN'}}
        if not isinstance(values,dict) or not values or set(values)-FIELDS:raise ValueError('CATEGORY_FIELDS_NOT_ALLOWED')
        changes=[]
        for field,value in values.items():
            if not isinstance(value,str):raise ValueError('CATEGORY_VALUE_INVALID')
            if value==s['fields'].get(field):continue
            changes.append({'field':field,'original':s['fields'].get(field),'proposed':value,
                'reason':'Đề xuất theo keyword, snapshot danh mục và dữ liệu sản phẩm đã xác minh.',
                'supporting_evidence':{'url':s['url'],'snapshot_hash':s['snapshot_hash'],'evidence_hash':digest(evidence)},
                'expected_seo_impact':'Ước lượng: làm rõ nội dung/intent; chưa đo, không cam kết thứ hạng.',
                'risk':'HIGH_PUBLIC_CHANGE','content_hash':digest(value),'approval_status':'PENDING',
                'writable':s['profile']['write_fields'].get(field,False)})
        if not changes:raise ValueError('CATEGORY_NO_CHANGES')
        id=uuid.uuid4().hex;now=utc_now_iso();ph=self._binding(s,scope,changes,evidence)
        self.db.execute('INSERT INTO category_proposals (id,snapshot_id,scope,state,proposal_hash,changes_json,evidence_json,evidence_hash,recommendations_json,history_json,created_at,updated_at) VALUES (?,?,?,\'DRAFT\',?,?,?,?,?,?,?,?)',
            (id,snapshot_id,scope,ph,json.dumps(changes,ensure_ascii=False),json.dumps(evidence,ensure_ascii=False),digest(evidence),json.dumps(recommendations or {},ensure_ascii=False),json.dumps([{'state':'DRAFT','at':now}]),now,now))
        return self.proposal(id)

    def proposal(self,id):
        p=self.db.fetch_one('SELECT * FROM category_proposals WHERE id=?',(id,))
        if not p:raise ValueError('CATEGORY_PROPOSAL_MISSING')
        p.update(changes=decode(p,'changes_json'),evidence=decode(p,'evidence_json'),qa=decode(p,'qa_json'),recommendations=decode(p,'recommendations_json'))
        for c in p['changes']:
            approval=self.db.fetch_one('SELECT status,expires_at FROM category_approvals WHERE proposal_id=? AND field=? ORDER BY rowid DESC LIMIT 1',(id,c['field']))
            c['approval_status']=('EXPIRED' if approval['status']=='APPROVED' and approval['expires_at']<=utc_now_iso() else approval['status']) if approval else 'PENDING'
        return p

    def _state(self,id,state,qa=None):
        with self.db.connect() as conn:
            row=conn.execute('SELECT history_json FROM category_proposals WHERE id=?',(id,)).fetchone()
            history=json.loads(row['history_json']);history.append({'state':state,'at':utc_now_iso()})
            conn.execute('UPDATE category_proposals SET state=?,history_json=?,updated_at=? WHERE id=?',(state,json.dumps(history),utc_now_iso(),id))
            if qa is not None:conn.execute('UPDATE category_proposals SET qa_json=? WHERE id=?',(json.dumps(qa,ensure_ascii=False),id))

    def _integrity(self,p):
        s=self.snapshot(p['snapshot_id'])
        if s['status']!='VERIFIED' or not valid_url(s['url']) or type(s['term_id']) is not int or s['term_id']<=0:raise ValueError('CATEGORY_MAPPING_NOT_VERIFIED')
        captured=datetime.strptime(s['created_at'],'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
        if not timedelta(0)<=datetime.now(timezone.utc)-captured<timedelta(hours=24):raise ValueError('CATEGORY_SNAPSHOT_STALE')
        if (digest(p['evidence'])!=p['evidence_hash'] or digest(self.facts(s))!=p['evidence_hash']
                or self._binding(s,p['scope'],p['changes'],p['evidence'])!=p['proposal_hash']):raise ValueError('CATEGORY_CONTENT_OR_EVIDENCE_HASH_CHANGED')
        for c in p['changes']:
            if c['field'] not in FIELDS or c['original']!=s['fields'].get(c['field']) or digest(c['proposed'])!=c['content_hash']:raise ValueError('CATEGORY_DIFF_BINDING_INVALID')
            if c['field']=='description':
                if p['scope']=='DEPLOY' and not c['proposed'].startswith(s['fields']['description']):raise ValueError('CATEGORY_ORIGINAL_CONTENT_MUST_BE_PRESERVED')
                soup=BeautifulSoup(c['proposed'],'html.parser')
                forbidden=['script','style','link','meta','base','iframe','object','embed','svg','html','head','body','form','input','button','h1']
                unsafe_url=any(urlparse(str(t.get(k,''))).scheme.lower() not in ('','http','https','mailto','tel')
                    for t in soup.find_all(True) for k in ('href','src','xlink:href','action','formaction','poster'))
                if soup.find(forbidden) or unsafe_url or any(any(k.lower().startswith('on') or k.lower() in ('style','srcdoc') for k in t.attrs) for t in soup.find_all(True)):
                    raise ValueError('CATEGORY_THEME_OR_UNSAFE_HTML_CHANGE')
            elif re.search(r'[<>\r\n]',c['proposed']):raise ValueError('CATEGORY_METADATA_UNSAFE')
            elif p['scope']=='DEPLOY' and c['original'] and not c['proposed'].strip():raise ValueError('CATEGORY_OLD_SEO_CONTENT_MUST_NOT_BE_DELETED')
            if c['field']=='canonical' and c['proposed']!=s['url']:raise ValueError('CATEGORY_CANONICAL_SCOPE_INVALID')
        return s

    def _content(self,p,fields):
        s=self._integrity(p);values=dict(s['fields'])
        for c in p['changes']:
            if c['field'] in fields:values[c['field']]=c['proposed']
        title=values.get('seo_title') or s['observed']['title'] or ''
        meta=values.get('meta_description') or s['observed']['meta_description'] or ''
        content='<!-- SEO_TITLE: '+title+'\nMETA_DESCRIPTION: '+meta+' -->\n'+values['description']
        extra={'category':{'term_id':s['term_id'],'snapshot_hash':s['snapshot_hash'],'proposal_hash':p['proposal_hash'],
            'evidence_hash':p['evidence_hash'],'scope':p['scope'],'fields':sorted(fields),'field_values':values}}
        return s,content,extra

    def run_qa(self,id,fields=None):
        p=self.proposal(id)
        if p['state'] in FINAL:raise ValueError('CATEGORY_ALREADY_SENT')
        fields=fields or [c['field'] for c in p['changes'] if c['writable']]
        self._fields(p,fields);s,content,extra=self._content(p,fields)
        if not p['evidence']['facts']:raise ValueError('CATEGORY_VERIFIED_PRODUCT_EVIDENCE_MISSING')
        if s['observed']['canonical']!=s['url'] or 'noindex' in ((s['observed']['robots'] or '')+' '+s['observed'].get('x_robots_tag','')).lower():raise ValueError('CATEGORY_INDEXABILITY_NOT_VERIFIED')
        self._state(id,'QA_PENDING')
        pipeline=self.qa or Advanced15LayerQAPipeline(self.db)
        report=pipeline.evaluate_15_layers(html_content=content,primary_keyword=TARGETS[s['url']][0],target_url=s['url'],
            search_intent='Commercial Investigation',rec_action='CATEGORY_'+p['scope'],draft_id=None,
            wp_theme_renders_h1=True,is_post_deployment=False,force_refresh=True,review_context_extra=extra)
        data=json.loads(report.to_json_str());data['fields']=sorted(fields);data['extra']=extra
        data['evaluation_id']=(self.db.fetch_one('SELECT id FROM qa_evaluations WHERE target_url=? AND content_hash=? ORDER BY id DESC LIMIT 1',(s['url'],report.content_hash)) or {}).get('id')
        layers=list(report.layers.values());native=[x for x in layers if x.layer_num<=13]
        native_ok=len(native)==13 and all(x.status in ('PASS','WARNING') for x in native) and not report.blocker_count and not report.high_count
        if not native_ok:self._state(id,'FAILED',data)
        else:
            self._state(id,'QA_PASSED',data);self._state(id,'REVIEW_PENDING')
            if report.can_deploy_or_approve:
                self._qa_guard(self.proposal(id),fields);self._state(id,'READY_FOR_APPROVAL')
        return self.proposal(id)

    def _fields(self,p,fields):
        if not isinstance(fields,list) or not fields or len(fields)!=len(set(fields)):raise ValueError('CATEGORY_FIELD_SCOPE_REQUIRED')
        allowed={c['field'] for c in p['changes'] if c['writable']}
        if set(fields)-allowed:raise PermissionError('CATEGORY_FIELD_NOT_WRITABLE')

    def _qa_guard(self,p,fields):
        from services.independent_reviewer import IndependentReviewer
        s,content,extra=self._content(p,fields);q=p['qa']
        if q.get('fields')!=sorted(fields) or q.get('content_hash')!=__import__('hashlib').sha256(content.encode()).hexdigest():raise ValueError('CATEGORY_QA_HASH_OR_SCOPE_MISMATCH')
        row=self.db.fetch_one('SELECT * FROM qa_evaluations WHERE id=?',(q.get('evaluation_id'),))
        if not row or row['ruleset_version']!=RULESET_VERSION or row['content_hash']!=q['content_hash'] or row['target_url']!=s['url'] or row['overall_status']!='READY_FOR_APPROVAL' or row['blocker_count'] or row['high_count'] or row['composite_score']<65:raise ValueError('CATEGORY_QA_NOT_PASSED')
        layers=self.db.fetch_all('SELECT layer_num,status FROM qa_layer_results WHERE evaluation_id=?',(row['id'],))
        if len(layers)!=15 or {x['layer_num'] for x in layers}!=set(range(1,16)) or any(x['status'] not in ('PASS','WARNING') for x in layers if x['layer_num']<14) or next(x['status'] for x in layers if x['layer_num']==14)!='PASS' or next(x['status'] for x in layers if x['layer_num']==15)!='NOT_APPLICABLE':raise ValueError('CATEGORY_ALL_QA_LAYERS_REQUIRED')
        context={'target_url':s['url'],'search_intent':'Commercial Investigation','action':'CATEGORY_'+p['scope'],'extra':extra}
        reviewer=IndependentReviewer(self.db);key,_=reviewer.prepare(content,TARGETS[s['url']][0],context);proof=reviewer.cached(key)
        if not proof or proof.get('status')!='PASS' or proof.get('review_mode')!='LLM_REVIEWED':raise ValueError('CATEGORY_INDEPENDENT_REVIEW_NOT_PASSED')
        return s

    def approve(self,id,fields,*,actor,user_confirmed=False,scope='DEPLOY',ttl_seconds=3600):
        if not user_confirmed or not isinstance(actor,str) or not actor.strip():raise PermissionError('CATEGORY_EXPLICIT_ACTOR_APPROVAL_REQUIRED')
        p=self.proposal(id);self._fields(p,fields)
        if p['state'] not in ('READY_FOR_APPROVAL','APPROVED') or p['scope']!=scope:raise PermissionError('CATEGORY_APPROVAL_SCOPE_INVALID')
        s=self._qa_guard(p,fields)
        if type(ttl_seconds) is not int or not 1<=ttl_seconds<=86400:raise ValueError('CATEGORY_APPROVAL_EXPIRATION_INVALID')
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            current=conn.execute('SELECT proposal_hash,state,history_json FROM category_proposals WHERE id=?',(id,)).fetchone()
            if current['proposal_hash']!=p['proposal_hash'] or current['state'] not in ('READY_FOR_APPROVAL','APPROVED'):raise ValueError('CATEGORY_PROPOSAL_CHANGED')
            for c in p['changes']:
                if c['field'] in fields:
                    conn.execute('INSERT INTO category_approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                        (uuid.uuid4().hex,id,actor.strip(),s['term_id'],c['field'],c['content_hash'],p['proposal_hash'],s['snapshot_hash'],scope,deadline(ttl_seconds),'APPROVED',utc_now_iso()))
            history=json.loads(current['history_json']);history.append({'state':'APPROVED','at':utc_now_iso(),'actor':actor.strip()})
            conn.execute("UPDATE category_proposals SET state='APPROVED',history_json=?,updated_at=? WHERE id=?",(json.dumps(history),utc_now_iso(),id))
        return self.proposal(id)

    def _approval_guard(self,p,s,fields):
        for c in p['changes']:
            if c['field'] not in fields:continue
            row=self.db.fetch_one("SELECT 1 FROM category_approvals WHERE proposal_id=? AND field=? AND term_id=? AND value_hash=? AND proposal_hash=? AND snapshot_hash=? AND scope=? AND status='APPROVED' AND actor!='' AND expires_at>?",
                (p['id'],c['field'],s['term_id'],c['content_hash'],p['proposal_hash'],s['snapshot_hash'],p['scope'],utc_now_iso()))
            if not row:raise PermissionError('CATEGORY_FIELD_APPROVAL_MISSING_OR_EXPIRED')

    def edit(self,id,values):
        p=self.proposal(id)
        if p['state'] in FINAL or self.db.fetch_one("SELECT 1 FROM category_deployments WHERE proposal_id=? AND status IN ('PREPARED','SENDING','NEEDS_RECONCILIATION')",(id,)):raise ValueError('CATEGORY_EDIT_AFTER_SEND_FORBIDDEN')
        replacement=self.create(p['snapshot_id'],values,scope=p['scope'],recommendations=p['recommendations'])
        # New immutable proposal identity; retain prior proposal and approvals as REJECTED history.
        self.reject(id,actor='proposal-editor')
        return replacement

    def reject(self,id,*,actor):
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            p=conn.execute('SELECT state,history_json FROM category_proposals WHERE id=?',(id,)).fetchone()
            if not p or not isinstance(actor,str) or not actor.strip() or p['state'] in FINAL or conn.execute("SELECT 1 FROM category_deployments WHERE proposal_id=? AND status IN ('PREPARED','SENDING','NEEDS_RECONCILIATION')",(id,)).fetchone():raise PermissionError('CATEGORY_REJECTION_NOT_ALLOWED')
            conn.execute("UPDATE category_approvals SET status='REVOKED' WHERE proposal_id=?",(id,))
            history=json.loads(p['history_json']);history.append({'state':'REJECTED','actor':actor.strip(),'at':utc_now_iso()})
            conn.execute("UPDATE category_proposals SET state='REJECTED',history_json=?,updated_at=? WHERE id=?",(json.dumps(history),utc_now_iso(),id))

    def deploy(self,id,fields):
        p=self.proposal(id);self._fields(p,fields);s=self._integrity(p)
        if s['data_mode']!=self.adapter.mode:raise PermissionError('CATEGORY_MODE_MISMATCH')
        key=digest([id,p['proposal_hash'],p['scope'],sorted(fields),s['snapshot_hash']])
        old=self.db.fetch_one('SELECT * FROM category_deployments WHERE id=?',(key,))
        if old:
            return {'status':old['status'] if old['status'] in ('VERIFIED','FAILED') else 'NEEDS_RECONCILIATION',
                    'receipt_id':key,'data_mode':old['data_mode'],'from_cache':True,'live_status':'NOT_VERIFIED'}
        if p['state']!='APPROVED':raise PermissionError('CATEGORY_PROPOSAL_NOT_APPROVED')
        self._qa_guard(p,fields);self._approval_guard(p,s,fields)
        if s['data_mode']!=self.adapter.mode:raise PermissionError('CATEGORY_MODE_MISMATCH')
        if self.adapter.mode!='MOCK':raise PermissionError('LIVE_CATEGORY_WRITES_DISABLED')
        store=RuntimeStore(self.db);owner=uuid.uuid4().hex;resource='category-write:'+str(s['term_id'])
        if store.emergency_active() or not store.acquire(resource,owner,300):raise PermissionError('CATEGORY_WRITE_NOT_OWNED')
        sent=False
        try:
            self.db.execute('INSERT INTO category_deployments (id,proposal_id,scope,status,data_mode,fields_json,before_snapshot_id,created_at,updated_at) VALUES (?,?,?,\'PREPARED\',?,?,?,?,?)',
                (key,id,p['scope'],self.adapter.mode,json.dumps(fields),s['id'],utc_now_iso(),utc_now_iso()))
            current=self.adapter.discover(s['url'])
            if current['snapshot_hash']!=s['snapshot_hash']:raise ValueError('CATEGORY_PUBLIC_SNAPSHOT_CHANGED')
            if not current['profile']['conditional_write_verified'] or not current.get('etag'):raise PermissionError('CONDITIONAL_WRITE_NOT_VERIFIED')
            payload={c['field']:c['proposed'] for c in p['changes'] if c['field'] in fields}
            with self.db.connect() as conn:
                conn.execute('BEGIN IMMEDIATE')
                live=conn.execute('SELECT proposal_hash,state FROM category_proposals WHERE id=?',(id,)).fetchone()
                if live['proposal_hash']!=p['proposal_hash'] or live['state']!='APPROVED':raise ValueError('CATEGORY_PROPOSAL_CHANGED')
                if conn.execute('SELECT status FROM category_deployments WHERE id=?',(key,)).fetchone()['status']!='PREPARED':raise ValueError('CATEGORY_DEPLOYMENT_ALREADY_EXISTS')
                conn.execute("UPDATE category_deployments SET status='SENDING',updated_at=? WHERE id=?",(utc_now_iso(),key))
            self._qa_guard(self.proposal(id),fields);self._approval_guard(p,s,fields)
            if not store.renew(resource,owner,300):raise PermissionError('CATEGORY_WRITE_LEASE_LOST')
            sent=True;response=self.adapter.write(current,payload)
            if response.get('id')!=s['term_id'] or response.get('taxonomy')!='product_cat':raise ValueError('CATEGORY_WRITE_READBACK_BINDING_INVALID')
            self.db.execute("UPDATE category_deployments SET status='DEPLOYED',updated_at=? WHERE id=?",(utc_now_iso(),key));self._state(id,'DEPLOYED')
            return self.reconcile(key)
        except Exception as exc:
            reason=str(exc) if isinstance(exc,(ValueError,PermissionError)) and str(exc).isupper() else type(exc).__name__
            status='NEEDS_RECONCILIATION' if sent and reason not in ('CATEGORY_HTTP_400','CATEGORY_HTTP_401','CATEGORY_HTTP_403','CATEGORY_HTTP_404','CATEGORY_HTTP_412','CATEGORY_HTTP_429') else 'FAILED'
            self.db.execute('UPDATE category_deployments SET status=?,error=?,updated_at=? WHERE id=?',(status,reason,utc_now_iso(),key));self._state(id,status)
            return {'status':status,'reason':reason,'receipt_id':key,'data_mode':self.adapter.mode,'live_status':'NOT_VERIFIED'}
        finally:store.release(resource,owner)

    def reconcile(self,key):
        receipt=self.db.fetch_one('SELECT * FROM category_deployments WHERE id=?',(key,))
        if not receipt:raise ValueError('CATEGORY_RECEIPT_MISSING')
        if receipt['data_mode']!=self.adapter.mode:raise PermissionError('CATEGORY_MODE_MISMATCH')
        if receipt['status'] not in ('SENDING','DEPLOYED','NEEDS_RECONCILIATION','VERIFIED'):raise ValueError('CATEGORY_WRITE_NOT_SENT')
        if receipt['status']=='VERIFIED':
            return {'status':'VERIFIED','receipt_id':key,'data_mode':receipt['data_mode'],'live_status':'NOT_VERIFIED','receipt':decode(receipt,'receipt_json'),'from_cache':True}
        p=self.proposal(receipt['proposal_id']);s=self.snapshot(receipt['before_snapshot_id']);fields=decode(receipt,'fields_json')
        if receipt['data_mode']!=self.adapter.mode:raise PermissionError('CATEGORY_MODE_MISMATCH')
        current=self.adapter.discover(s['url']);expected={c['field']:c['proposed'] for c in p['changes'] if c['field'] in fields}
        matched=(current['term_id']==s['term_id'] and current['slug']==s['slug'] and current['parent']==s['parent']
            and all(current['fields'][f]==expected.get(f,s['fields'][f]) for f in FIELDS))
        if not matched:
            self.db.execute("UPDATE category_deployments SET status='NEEDS_RECONCILIATION',updated_at=? WHERE id=?",(utc_now_iso(),key));self._state(p['id'],'NEEDS_RECONCILIATION')
            return {'status':'NEEDS_RECONCILIATION','receipt_id':key,'data_mode':self.adapter.mode,'live_status':'NOT_VERIFIED'}
        after=self._save_snapshot(current)
        proof={'term_id':s['term_id'],'scope':p['scope'],'fields':fields,'before_hash':s['snapshot_hash'],
               'after_hash':after['snapshot_hash'],'verified_at':utc_now_iso(),'data_mode':self.adapter.mode,'public_theme_css_changed':False}
        self.db.execute("UPDATE category_deployments SET status='VERIFIED',after_snapshot_id=?,receipt_json=?,error='',updated_at=? WHERE id=?",(after['id'],json.dumps(proof),utc_now_iso(),key));self._state(p['id'],'VERIFIED')
        return {'status':'VERIFIED','receipt_id':key,'data_mode':self.adapter.mode,'live_status':'NOT_VERIFIED','receipt':proof}

    def deployment_plan(self,id,fields):
        p=self.proposal(id);self._fields(p,fields);s=self._qa_guard(p,fields)
        if p['state']!='APPROVED':raise PermissionError('CATEGORY_PROPOSAL_NOT_APPROVED')
        self._approval_guard(p,s,fields)
        return {'status':'PREPARED_ONLY_NOT_DEPLOYED','proposal_id':id,'scope':p['scope'],'term_id':s['term_id'],
            'endpoint':s['profile']['detail_path'],'snapshot_hash':s['snapshot_hash'],'proposal_hash':p['proposal_hash'],
            'fields':{c['field']:c['proposed'] for c in p['changes'] if c['field'] in fields},
            'data_mode':s['data_mode'],'live_writes_enabled':False,'live_status':'NOT_VERIFIED',
            'optimistic_concurrency':'MOCK_VERIFIED' if s['profile']['conditional_write_verified'] else 'NOT_VERIFIED'}

    def rollback(self,receipt_id):
        receipt=self.db.fetch_one("SELECT * FROM category_deployments WHERE id=? AND status='VERIFIED'",(receipt_id,))
        if not receipt:raise ValueError('CATEGORY_VERIFIED_RECEIPT_REQUIRED')
        original=self.snapshot(receipt['before_snapshot_id']);after=self.snapshot(receipt['after_snapshot_id'])
        return self.create(after['id'],{f:original['fields'][f] for f in decode(receipt,'fields_json')},scope='ROLLBACK',
            recommendations={'rollback_of':receipt_id,'approval_required':'SEPARATE_ROLLBACK_FIELD_APPROVAL'})
