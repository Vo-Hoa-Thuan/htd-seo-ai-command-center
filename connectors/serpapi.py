"""SerpApi Google search with sanitized evidence, cache, and local request cap."""
import hashlib
import json
from datetime import datetime,timedelta,timezone
from urllib.parse import urlparse,urlunparse,parse_qsl,urlencode
import requests

from core.config import settings
from core.db import db_manager,utc_now_iso

SEARCH_URL='https://serpapi.com/search.json'
ACCOUNT_URL='https://serpapi.com/account.json'


def normalize_citation_url(url):
    """Evidence identity, not a claim of canonical redirects or organic rank."""
    import re
    if not isinstance(url,str) or len(url)>2048 or re.search(r'[\x00-\x20\\]',url):raise ValueError('INVALID_CITATION_URL')
    try:
        p=urlparse(url);host=(p.hostname or '').encode('idna').decode().lower().rstrip('.')
        if p.scheme.lower()!='https' or not host or '.' not in host or p.username or p.password or p.port not in (None,443):raise ValueError()
        if not re.fullmatch(r'[a-z0-9.-]+',host) or '..' in host:raise ValueError()
        pairs=parse_qsl(p.query,keep_blank_values=True)
        if any(re.search(r'(^|_)(api_?key|key|token|auth|password|credential|signature|secret)(_|$)',k,re.I) for k,_ in pairs):raise ValueError()
        safe=[(k,v) for k,v in pairs if not k.lower().startswith('utm_') and k.lower() not in ('gclid','fbclid')]
        return urlunparse(('https',host,p.path or '/','',urlencode(sorted(safe)),''))
    except (ValueError,UnicodeError):raise ValueError('INVALID_CITATION_URL') from None


class SerpApiConnector:
    def __init__(self,db=None,http_session=None,api_key=None):
        self.db=db or db_manager
        self.http=http_session or requests
        self.api_key=(settings.serpapi_api_key if api_key is None else api_key).strip()

    def test_connection(self):
        """Account API only, invoked explicitly by the operator; never a search."""
        if not self.api_key:return {'status':'NOT_VERIFIED','reason':'MISSING_SERPAPI_API_KEY'}
        try:
            response=self.http.get(ACCOUNT_URL,params={'api_key':self.api_key},timeout=(5,15),allow_redirects=False)
            if response.status_code!=200:return {'status':'NOT_VERIFIED','reason':'SERP_HTTP_'+str(response.status_code)}
            body=response.json()
            if body.get('error') or str(body.get('account_status','')).lower()!='active':
                return {'status':'NOT_VERIFIED','reason':'SERP_ACCOUNT_NOT_ACTIVE'}
            safe={k:body[k] for k in ('plan_name','searches_per_month','total_searches_left','this_month_usage') if k in body and type(body[k]) in (int,float,str)}
            return {'status':'SUCCESS','data_label':'LIVE','checked_at':utc_now_iso(),'quota':safe}
        except Exception as exc:
            return {'status':'NOT_VERIFIED','reason':'SERP_ACCOUNT_'+type(exc).__name__}

    def usage(self):
        row=self.db.fetch_one("SELECT COUNT(*) AS n FROM sync_runs WHERE source_name='serpapi' AND sync_type='serp_search' AND SUBSTR(started_at,1,7)=SUBSTR(?,1,7)",(utc_now_iso(),))
        return {'requests_reserved_this_month':row['n'],'local_monthly_limit':settings.serpapi_monthly_request_limit}

    def _ai_evidence(self, body):
        """Only citations actually included in this SERP; never save page tokens,
        summaries, provider URLs containing credentials or synthetic AI ranks.
        """
        if 'ai_overview' not in body:
            return {'status':'NOT_PRESENT_IN_RESPONSE','references':[],'overview_state':'UNKNOWN','references_complete':False}
        overview=body['ai_overview']
        if not isinstance(overview,dict) or overview.get('error'):
            return {'status':'NOT_VERIFIED','reason':'AI_OVERVIEW_UNAVAILABLE','references':[],'overview_state':'UNKNOWN','references_complete':False}
        present='PRESENT' if isinstance(overview.get('text_blocks'),list) and overview['text_blocks'] else 'UNKNOWN'
        references=overview.get('references')
        if not isinstance(references,list) or not references or len(references)>40:
            return {'status':'NOT_VERIFIED','reason':'SEPARATE_AI_REQUEST_REQUIRED' if overview.get('page_token') or overview.get('serpapi_link') else 'NO_VERIFIABLE_AI_REFERENCES','references':[],'overview_state':present,'references_complete':False}
        safe=[]
        for n,reference in enumerate(references,1):
            url=reference.get('link') if isinstance(reference,dict) else None
            if not isinstance(url,str): return {'status':'NOT_VERIFIED','reason':'INVALID_AI_REFERENCE','references':[]}
            try:
                parsed=urlparse(url)
                valid=(parsed.scheme=='https' and bool(parsed.hostname) and not parsed.username and not parsed.password and parsed.port in (None,443))
            except ValueError: valid=False
            if not valid or (self.api_key and self.api_key in url):
                return {'status':'NOT_VERIFIED','reason':'INVALID_AI_REFERENCE','references':[]}
            try:normalize_citation_url(url)
            except ValueError:return {'status':'NOT_VERIFIED','reason':'INVALID_AI_REFERENCE','references':[],'overview_state':present,'references_complete':False}
            safe.append({'url':url,'reference_order':n})
        complete=not bool(overview.get('page_token') or overview.get('serpapi_link'))
        return {'status':'VERIFIED_REFERENCES' if complete else 'NOT_VERIFIED','references':safe,
            'overview_state':'PRESENT','references_complete':complete,
            **({} if complete else {'reason':'SEPARATE_AI_REQUEST_REQUIRED'})}

    def search(self,keyword,capture_ai=False):
        unavailable={'verified':False,'provider':'serpapi','checked_at':utc_now_iso(),'data_label':'NONE'}
        if not self.api_key:return dict(unavailable,reason='MISSING_SERPAPI_API_KEY')
        if not isinstance(keyword,str) or not keyword.strip():return dict(unavailable,reason='MISSING_KEYWORD')
        params={'engine':'google','q':keyword.strip(),'google_domain':'google.com.vn','gl':settings.serpapi_gl,'hl':settings.serpapi_hl}
        if settings.serpapi_location:params['location']=settings.serpapi_location
        key=hashlib.sha256(json.dumps([params,hashlib.sha256(self.api_key.encode()).hexdigest()],sort_keys=True).encode()).hexdigest()
        now=utc_now_iso()
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            cached=conn.execute('SELECT response_json FROM serp_search_cache WHERE cache_key=? AND expires_at>?',(key,now)).fetchone()
            if cached:
                old=json.loads(cached['response_json'])
                if not capture_ai or 'ai_overview_evidence' in old:return dict(old,from_cache=True)
            used=conn.execute("SELECT COUNT(*) FROM sync_runs WHERE source_name='serpapi' AND sync_type='serp_search' AND SUBSTR(started_at,1,7)=SUBSTR(?,1,7)",(now,)).fetchone()[0]
            if used>=max(0,settings.serpapi_monthly_request_limit):
                if cached and capture_ai:
                    return dict(old,from_cache=True,ai_overview_evidence={'status':'NOT_VERIFIED','reason':'SERP_LOCAL_MONTHLY_LIMIT','references':[]})
                return dict(unavailable,reason='SERP_LOCAL_MONTHLY_LIMIT')
            reservation=conn.execute("INSERT INTO sync_runs (sync_type,source_name,status,data_label,error_details,started_at) VALUES ('serp_search','serpapi','RESERVED','LIVE',?,?)",(json.dumps({'request_hash':key}),now)).lastrowid
        result=unavailable
        try:
            response=self.http.get(SEARCH_URL,params=dict(params,api_key=self.api_key),timeout=(5,20),allow_redirects=False)
            if response.status_code!=200:
                result=dict(unavailable,reason='SERP_HTTP_'+str(response.status_code))
            else:
                body=response.json()
                raw=body.get('organic_results')
                if body.get('error') or body.get('search_metadata',{}).get('status')!='Success':
                    result=dict(unavailable,reason='SERP_PROVIDER_NOT_SUCCESS')
                elif not isinstance(raw,list) or not raw:
                    result=dict(unavailable,reason='SERP_NO_ORGANIC_RESULTS')
                else:
                    rows=[];positions=set()
                    for item in raw:
                        url=item.get('link','');position=item.get('position');parsed=urlparse(url)
                        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or type(position) is not int or position<1 or position in positions:
                            raise ValueError('Invalid organic result')
                        positions.add(position);rows.append({'url':url,'position':position})
                    label=body.get('data_label','LIVE')
                    if label not in ('LIVE','MOCK','IMPORTED'):raise ValueError('Invalid label')
                    # Never persist raw provider JSON: it can echo api_key and account data.
                    result={'verified':True,'provider':'serpapi','source_url':SEARCH_URL,'keyword':keyword.strip(),'checked_at':now,'data_label':label,'results':rows,
                            'gl':params['gl'],'hl':params['hl'],'location':params.get('location',''),'from_cache':False,
                            'response_hash':hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()}
                    result['ai_overview_evidence']=self._ai_evidence(body)
                    returned_parameters=body.get('search_parameters')
                    device=returned_parameters.get('device') if isinstance(returned_parameters,dict) else None
                    result['device']=device if device in ('desktop','mobile','tablet') else 'UNKNOWN'
                    result['source_engine']='google'
        except requests.Timeout:
            result=dict(unavailable,reason='SERP_TIMEOUT')
        except Exception as exc:
            result=dict(unavailable,reason='SERP_INVALID_OR_FAILED:'+type(exc).__name__)
        with self.db.connect() as conn:
            conn.execute("UPDATE sync_runs SET status=?,data_label=?,records_processed=?,error_details=?,finished_at=? WHERE id=?",
                         ('SUCCESS' if result['verified'] else 'NOT_VERIFIED',result.get('data_label','NONE'),len(result.get('results',[])),json.dumps({'request_hash':key,'reason':result.get('reason','')}),utc_now_iso(),reservation))
            if result['verified']:
                expires=(datetime.now(timezone.utc)+timedelta(hours=max(0,settings.serpapi_cache_ttl_hours))).strftime('%Y-%m-%d %H:%M:%S UTC')
                conn.execute('INSERT INTO serp_search_cache VALUES (?,?,?,?) ON CONFLICT(cache_key) DO UPDATE SET response_json=excluded.response_json,checked_at=excluded.checked_at,expires_at=excluded.expires_at',(key,json.dumps(result,ensure_ascii=False),now,expires))
        return result
