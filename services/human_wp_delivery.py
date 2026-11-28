"""Human-authorized draft transport, shared by a separate explicit Agent policy.

The default service always requires human approval. Published parents never change.
Uncertain HTTP outcomes are reconciled by GET, never blindly posted a second time.
"""
import hashlib
import json
import uuid
from urllib.parse import urlparse

from core.config import settings
from core.db import utc_now_iso
from core.approvals import approve_draft,require_approval,payload_hash
from core.automation_runtime import RuntimeStore
from core.normalization import normalize_url
from connectors.wordpress import WordPressConnector


class HumanDraftDelivery:
    receipt_table = 'human_wp_deliveries'
    key_scope = 'HUMAN_DRAFT_ONLY'
    def __init__(self,db,http_session=None):
        self.db=db
        self.wp=WordPressConnector(db,http_session=http_session,read_only_mode=True)

    def _get(self,path,params=None):
        response=self.wp.http.get(self.wp.base_url+path,params=params,headers=self.wp._auth_headers(),timeout=(5,20),allow_redirects=False)
        if response.status_code!=200:raise ValueError('WP_READ_HTTP_'+str(response.status_code))
        return response.json()

    def _same_content(self,post,draft):
        return isinstance(post,dict) and (post.get('content') or {}).get('raw')==draft['html_content'] and (post.get('title') or {}).get('raw')==draft['seo_title'] and (post.get('excerpt') or {}).get('raw')==(draft.get('excerpt') or draft['meta_description'])

    def _finish(self,key,draft_id,remote_id,kind):
        with self.db.connect() as conn:
            conn.execute(f"UPDATE {self.receipt_table} SET status='DELIVERED',remote_id=?,delivery_type=?,error='',updated_at=? WHERE delivery_key=?",(remote_id,kind,utc_now_iso(),key))
            conn.execute("UPDATE approval_queue SET status='DELIVERED' WHERE draft_id=? AND status='APPROVED'",(draft_id,))
            conn.execute("UPDATE article_drafts SET approval_status='WP_DRAFT_DELIVERED',updated_at=? WHERE id=?",(utc_now_iso(),draft_id))
            conn.execute("UPDATE seo_tasks SET kanban_status='Done',updated_at=? WHERE id IN (SELECT task_id FROM content_optimization_runs WHERE draft_id=?)",(utc_now_iso(),draft_id))
            if kind=='DRAFT':conn.execute('UPDATE article_drafts SET wp_post_id=? WHERE id=?',(remote_id,draft_id))
            conn.execute("UPDATE workflow_jobs SET status='COMPLETED',updated_at=? WHERE status='APPROVAL_PENDING' AND job_id IN (SELECT job_id FROM approval_queue WHERE draft_id=?) AND NOT EXISTS (SELECT 1 FROM approval_queue a WHERE a.job_id=workflow_jobs.job_id AND a.status IN ('PENDING','APPROVED'))",(utc_now_iso(),draft_id))
        return {'status':'DELIVERED','delivery_type':kind,'remote_id':remote_id,'public_post_changed':False}

    def approve_and_send(self,draft_id,*,actor='Admin',user_confirmed=False):
        return self._deliver(draft_id,actor=actor,user_confirmed=user_confirmed)

    def _check_grant(self,user_confirmed):
        if settings.manual_review_only:raise PermissionError('MANUAL_REVIEW_MODE_EXPORT_LOCALLY')
        if not user_confirmed:raise PermissionError('EXPLICIT_HUMAN_APPROVAL_REQUIRED')
        if not settings.allow_human_approved_wp_drafts:raise PermissionError('HUMAN_APPROVED_WP_DRAFTS_DISABLED')

    def _authorize(self,draft_id,post_id,actor):
        approve_draft(self.db,draft_id,actor=actor,user_confirmed=True,post_id=post_id,mock_mode=False)

    def _require(self,draft,post_id):
        require_approval(self.db,draft,post_id=post_id,mock_mode=False,base_url=self.wp.base_url)

    def _deliver(self,draft_id,*,actor,user_confirmed):
        self._check_grant(user_confirmed)
        if RuntimeStore(self.db).emergency_active():raise PermissionError('EMERGENCY_STOP_ACTIVE')
        if urlparse(self.wp.base_url).scheme!='https' or urlparse(self.wp.base_url).hostname not in ('htd.net.vn','www.htd.net.vn'):
            raise PermissionError('WORDPRESS_DESTINATION_NOT_ALLOWED')
        if not self.wp.username or not self.wp.app_password:raise PermissionError('WORDPRESS_CREDENTIALS_MISSING')
        draft=self.db.fetch_one('SELECT * FROM article_drafts WHERE id=?',(draft_id,))
        if not draft or draft['recommended_action'] not in ('NEW','UPDATE'):raise ValueError('DRAFT_ACTION_NOT_SUPPORTED')
        post_id=draft.get('wp_post_id') if draft['recommended_action']=='UPDATE' else None
        key=hashlib.sha256(json.dumps([draft_id,payload_hash(draft),post_id,self.wp.base_url,self.key_scope]).encode()).hexdigest()
        old=self.db.fetch_one(f'SELECT * FROM {self.receipt_table} WHERE delivery_key=?',(key,))
        if old and old['status']=='DELIVERED':return {'status':'DELIVERED','remote_id':old['remote_id'],'delivery_type':old['delivery_type'],'from_cache':True,'public_post_changed':False}
        owner=uuid.uuid4().hex;store=RuntimeStore(self.db)
        resource='wp-draft:'+hashlib.sha256(json.dumps([draft_id,post_id,self.wp.base_url]).encode()).hexdigest()
        if not store.acquire(resource,owner,180):return {'status':'PENDING','reason':'DELIVERY_ALREADY_OWNED'}
        sent=False
        try:
            self._authorize(draft_id,post_id,actor)
            other_table='agent_wp_deliveries' if self.receipt_table=='human_wp_deliveries' else 'human_wp_deliveries'
            cross_unknown=self.db.fetch_one(f"SELECT 1 FROM {other_table} WHERE draft_id=? AND status IN ('SENDING','UNKNOWN')",(draft_id,))
            uncertain=bool(cross_unknown or (old and old['status'] in ('SENDING','UNKNOWN')))
            now=utc_now_iso()
            self.db.execute(f"INSERT INTO {self.receipt_table} (delivery_key,draft_id,status,created_at,updated_at) VALUES (?,?,'SENDING',?,?) ON CONFLICT(delivery_key) DO UPDATE SET status='SENDING',updated_at=excluded.updated_at",(key,draft_id,now,now))
            if post_id:
                cached=self.db.fetch_one('SELECT * FROM wordpress_posts WHERE wp_post_id=? AND is_mock=0',(post_id,))
                if not cached or normalize_url(cached['url'])!=normalize_url(draft['target_existing_url']):raise ValueError('UPDATE_DESTINATION_NOT_VERIFIED')
                parent=self._get('/wp-json/wp/v2/posts/'+str(post_id),{'context':'edit'})
                if parent.get('id')!=post_id or normalize_url(parent.get('link',''))!=normalize_url(draft['target_existing_url']):raise ValueError('REMOTE_PARENT_BINDING_MISMATCH')
                if parent.get('status')!='publish':raise ValueError('UPDATE_PARENT_MUST_REMAIN_PUBLISHED')
                baseline=self.db.fetch_one("SELECT change_reason FROM article_versions WHERE draft_id=? AND created_by='AUTONOMOUS_BASELINE' ORDER BY id DESC LIMIT 1",(draft_id,))
                if not baseline:raise ValueError('VERIFIED_BASELINE_MISSING')
                baseline=json.loads(baseline['change_reason']);current=(parent.get('content') or {}).get(baseline.get('basis','raw'))
                if baseline.get('post_id')!=post_id or not isinstance(current,str) or hashlib.sha256(current.encode()).hexdigest()!=baseline.get('hash'):
                    raise ValueError('REMOTE_CONTENT_CHANGED_REPLAN_REQUIRED')
                autosaves=self._get('/wp-json/wp/v2/posts/'+str(post_id)+'/autosaves',{'context':'edit'})
                if not isinstance(autosaves,list):raise ValueError('INVALID_AUTOSAVES_RESPONSE')
                for saved in autosaves:
                    if self._same_content(saved,draft) and saved.get('parent')==post_id and type(saved.get('id')) is int:
                        return self._finish(key,draft_id,saved['id'],'AUTOSAVE_REVISION')
                if autosaves:raise ValueError('EXISTING_AUTOSAVE_CONFLICT')
                endpoint='/wp-json/wp/v2/posts/'+str(post_id)+'/autosaves';kind='AUTOSAVE_REVISION'
                payload={'title':draft['seo_title'],'content':draft['html_content'],'excerpt':draft.get('excerpt') or draft['meta_description']}
            else:
                posts=self._get('/wp-json/wp/v2/posts',{'context':'edit','slug':draft['slug'],'status[]':['publish','draft','pending','private','future']})
                if not isinstance(posts,list):raise ValueError('INVALID_POST_LOOKUP')
                for post in posts:
                    if post.get('status')=='draft' and self._same_content(post,draft) and type(post.get('id')) is int:
                        return self._finish(key,draft_id,post['id'],'DRAFT')
                if posts:raise ValueError('NEW_SLUG_ALREADY_EXISTS')
                endpoint='/wp-json/wp/v2/posts';kind='DRAFT'
                payload={'title':draft['seo_title'],'slug':draft['slug'],'status':'draft','content':draft['html_content'],'excerpt':draft.get('excerpt') or draft['meta_description'],
                         'meta':{'rank_math_title':draft['seo_title'],'rank_math_description':draft['meta_description'],'rank_math_focus_keyword':draft['primary_keyword']}}
            if uncertain:raise ValueError('UNKNOWN_DELIVERY_NOT_RECONCILED_NO_REPOST')
            current=self.db.fetch_one('SELECT * FROM article_drafts WHERE id=?',(draft_id,))
            if payload_hash(current)!=payload_hash(draft):raise ValueError('DRAFT_CHANGED_AFTER_APPROVAL')
            self._require(current,post_id)
            if store.emergency_active():raise PermissionError('EMERGENCY_STOP_ACTIVE')
            if getattr(self,'job_guard',None) is not None and not self.job_guard():raise ValueError('DELIVERY_JOB_LEASE_LOST')
            sent=True
            response=self.wp.http.post(self.wp.base_url+endpoint,headers=self.wp._auth_headers(),json=payload,timeout=(5,30),allow_redirects=False)
            if response.status_code not in (200,201):
                if response.status_code in (400,401,403,404,429):sent=False
                raise ValueError('WP_WRITE_HTTP_'+str(response.status_code))
            result=response.json()
            if type(result.get('id')) is not int or result['id']<=0:raise ValueError('INVALID_WORDPRESS_WRITE_RESULT')
            if kind=='DRAFT' and result.get('status')!='draft':raise ValueError('WORDPRESS_DID_NOT_CONFIRM_DRAFT')
            if kind=='AUTOSAVE_REVISION' and result.get('parent')!=post_id:raise ValueError('AUTOSAVE_PARENT_MISMATCH')
            if not self._same_content(result,draft):
                expected_id=result['id']
                path='/wp-json/wp/v2/posts/'+str(result['id']) if kind=='DRAFT' else '/wp-json/wp/v2/posts/'+str(post_id)+'/autosaves/'+str(result['id'])
                result=self._get(path,{'context':'edit'})
                if result.get('id')!=expected_id or (kind=='DRAFT' and result.get('status')!='draft') or (kind=='AUTOSAVE_REVISION' and result.get('parent')!=post_id):
                    raise ValueError('WORDPRESS_READBACK_BINDING_MISMATCH')
                if not self._same_content(result,draft):raise ValueError('REMOTE_CONTENT_DOES_NOT_MATCH_APPROVED_DRAFT')
            if kind=='AUTOSAVE_REVISION':
                after=self._get('/wp-json/wp/v2/posts/'+str(post_id),{'context':'edit'})
                if after.get('status')!='publish' or hashlib.sha256(str((after.get('content') or {}).get(baseline.get('basis','raw'),'')).encode()).hexdigest()!=baseline['hash']:
                    raise ValueError('PUBLISHED_PARENT_CHANGED_DURING_AUTOSAVE')
            return self._finish(key,draft_id,result['id'],kind)
        except Exception as exc:
            reason=str(exc) if isinstance(exc,ValueError) and str(exc).isupper() else type(exc).__name__
            status='UNKNOWN' if sent or (old and old['status'] in ('SENDING','UNKNOWN')) else 'FAILED'
            self.db.execute(f'UPDATE {self.receipt_table} SET status=?,error=?,updated_at=? WHERE delivery_key=?',(status,reason,utc_now_iso(),key))
            if reason=='REMOTE_CONTENT_CHANGED_REPLAN_REQUIRED':
                self.db.execute("UPDATE approval_queue SET status='INVALIDATED' WHERE draft_id=? AND status='APPROVED'",(draft_id,))
                self.db.execute("UPDATE seo_tasks SET kanban_status='Blocked',change_log=? WHERE id IN (SELECT task_id FROM content_optimization_runs WHERE draft_id=?)",(reason,draft_id))
                self.db.execute("UPDATE content_optimization_runs SET status='QA_FAILED',error=? WHERE draft_id=?",(reason,draft_id))
            else:
                self.db.execute("UPDATE approval_queue SET status='PENDING' WHERE draft_id=? AND status='APPROVED'",(draft_id,))
            return {'status':'NOT_VERIFIED','reason':reason,'write_outcome':status}
        finally:store.release(resource,owner)
