"""Descriptive measurement over existing caches. No API, execution or causal claims."""
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from connectors.woocommerce_categories import digest
from connectors.distribution import require_mock
from connectors.gsc import GSCConnector
from core.config import settings
from core.db import utc_now_iso
from services.incremental_sync import IncrementalSync, gsc_scope, LABELS
from services.keyword_intelligence import SCOPES, parsed, KeywordIntelligence
from services.content_matcher import ContentMatcherService
from services.distribution import DistributionAttribution, safe_destination
from services.ai_search import AISearchGrowth
from services.category_seo import CategoryGrowth

RULES='growth-measurement-v1'
KINDS=('SEO_TITLE','META_DESCRIPTION','CATEGORY_INTRO','FAQ','INTERNAL_LINKS','CONTENT_UPDATE','VIDEO_PLACEMENT','STRUCTURED_DATA')


class GrowthMeasurement:
    def __init__(self,db,now=None):self.db=db;self.now=now or datetime.now(timezone.utc)

    def baseline(self,scope,start,end,*,landing=None,cluster='',label='LIVE',search_type='web',device='ALL',country='ALL',campaign=None):
        if scope not in SCOPES or label not in LABELS:raise ValueError('INVALID_MEASUREMENT_SCOPE')
        landing=landing or scope;safe_destination(landing)
        a=date.fromisoformat(start);b=date.fromisoformat(end)
        if not 0<=(b-a).days<90 or b>=self.now.date():raise ValueError('INVALID_MEASUREMENT_WINDOW')
        if (search_type,device,country)!=('web','ALL','ALL'):raise ValueError('SEGMENT_NOT_SUPPORTED_BY_CURRENT_GSC_CACHE')
        cluster=ContentMatcherService.normalize_keyword(cluster)
        source_scope=gsc_scope(GSCConnector(self.db)._resolve_active_site_url())
        store=IncrementalSync(self.db,'GSC',source_scope,label)
        rows=store.rows_for_window(start,end)
        stamp=self.db.fetch_one('SELECT MIN(completed_at) AS stamp FROM sync_day_coverage WHERE source=? AND scope=? AND data_label=? AND metric_date BETWEEN ? AND ?',('GSC',source_scope,label,start,end))['stamp']
        fresh=bool(parsed(stamp) and timedelta(0)<=self.now-parsed(stamp)<=timedelta(days=7))
        selected=[r for r in rows or [] if r['page_url']==landing and (not cluster or cluster in ContentMatcherService.normalize_keyword(r['query']))]
        agg=list(KeywordIntelligence._aggregate(selected).values())
        impressions=sum(r['impressions'] for r in agg);clicks=sum(r['clicks'] for r in agg)
        metrics=None if rows is None else {'clicks':clicks,'impressions':impressions,'ctr':clicks/impressions if impressions else None,
            'average_position':sum(r['position']*r['impressions'] for r in agg if r['position'] is not None)/impressions if impressions else None}
        attribution=DistributionAttribution(self.db).report(settings.ga4_property_id,start,end,data_label=label,campaign_name=campaign)
        path=urlparse(landing).path
        ga_rows=[r for r in attribution['rows'] if urlparse(r['landing_page']).path==path]
        traffic={}
        for r in ga_rows:
            t=traffic.setdefault(r['traffic_type'],{'sessions':0,'engaged_sessions':0,'key_events':0})
            t['sessions']+=r['sessions'];t['engaged_sessions']+=r['engaged_sessions']
            t['key_events']=None if t['key_events'] is None or r['key_events'] is None else t['key_events']+r['key_events']
        ga_complete=not attribution['missing_days']
        if not ga_complete:traffic={}
        captures=[self.db.fetch_one('SELECT captured_at FROM distribution_attribution_snapshots WHERE id=?',(id,))['captured_at'] for id in attribution['snapshot_ids']]
        ga_fresh=bool(captures and all(parsed(t) and timedelta(0)<=self.now-parsed(t)<=timedelta(days=7) for t in captures))
        keyword=self.db.fetch_one('SELECT id,input_hash,report_json,created_at FROM keyword_intelligence_runs WHERE scope=? AND data_label=? ORDER BY created_at DESC,rowid DESC LIMIT 1',(scope,label))
        risks=[]
        if keyword:
            report=json.loads(keyword['report_json'])
            if report.get('pillar')==scope and report.get('data_label')==label and parsed(keyword['created_at']) and timedelta(0)<=self.now-parsed(keyword['created_at'])<=timedelta(days=7):risks=report.get('cannibalization',[])
        category=CategoryGrowth(self.db).latest(scope)
        observations=[o for o in AISearchGrowth(self.db,now=self.now).observations(scope,label) if start<=o['observed_at'][:10]<=end]
        payload={'rules':RULES,'scope':scope,'landing':landing,'cluster':cluster,'start':start,'end':end,'search_type':search_type,'device':device,'country':country,
            'label':label,'campaign':campaign,'gsc_property':source_scope,'ga4_property':str(settings.ga4_property_id),
            'gsc':{'status':'MISSING' if rows is None else 'FRESH' if fresh else 'STALE','metrics':metrics,'captured_at':stamp,'source':'CANONICAL_GSC_DAILY','coverage_note':'REPORTED_QUERY_ROWS_NOT_PROPERTY_TOTALS'},
            'ga4':{'status':attribution['status'],'traffic':traffic,'snapshot_ids':attribution['snapshot_ids'],'missing_days':attribution['missing_days'],
                'freshness':'UNKNOWN' if not captures else 'FRESH' if ga_fresh else 'STALE',
                'query_attribution':'NOT_SUPPORTED_LANDING_SCOPE_ONLY','source':'P4_SESSION_ATTRIBUTION'},
            'integration':{'keyword_run':keyword['id'] if keyword else None,'cannibalization_risks':risks,
                'category_snapshot':category['id'] if category and category.get('data_mode')==label else None,
                'ai_overviews':observations,'ai_mode':'NOT_SUPPORTED','ai_conversion_attribution':'UNKNOWN_NOT_MEASURED'},
            'causal_claim':False,'public_write_authorized':False}
        id=digest(payload)
        self.db.execute('INSERT OR IGNORE INTO growth_baselines VALUES (?,?,?,?)',(id,scope,json.dumps(payload,ensure_ascii=False),utc_now_iso()))
        return dict(payload,id=id)

    def get_baseline(self,id):
        row=self.db.fetch_one('SELECT payload_json FROM growth_baselines WHERE id=?',(id,))
        if not row:raise ValueError('BASELINE_MISSING')
        value=json.loads(row['payload_json'])
        if digest(value)!=id:raise ValueError('BASELINE_HASH_MISMATCH')
        return dict(value,id=id)

    def compare(self,before_id,after_id,confounders=None):
        before=self.get_baseline(before_id);after=self.get_baseline(after_id)
        if not isinstance(confounders or [],list) or any(not isinstance(c,str) for c in confounders or []):raise ValueError('INVALID_CONFOUNDERS')
        identity=('scope','landing','cluster','search_type','device','country','label','campaign','gsc_property','ga4_property','rules')
        if any(before[k]!=after[k] for k in identity):raise ValueError('MEASUREMENT_SCOPE_MISMATCH')
        duration=lambda x:(date.fromisoformat(x['end'])-date.fromisoformat(x['start'])).days+1
        if duration(before)!=duration(after) or before['end']>=after['start']:raise ValueError('UNALIGNED_OR_OVERLAPPING_WINDOWS')
        warnings=list(dict.fromkeys(['NO_CONTROL_GROUP','SEASONALITY_ALGORITHM_AND_OTHER_CHANGES_NOT_EXCLUDED']+(confounders or [])))
        a=before['gsc']['metrics'];b=after['gsc']['metrics']
        valid=bool(a is not None and b is not None and before['gsc']['status']=='FRESH' and after['gsc']['status']=='FRESH')
        enough=valid and min(a['impressions'],b['impressions'])>=100
        if not valid:warnings.append('MISSING_OR_STALE_BASELINE')
        elif not enough:warnings.append('LOW_SAMPLE_MIN_100_IMPRESSIONS_PER_WINDOW')
        trends={};signals=[]
        if valid:
            for key in ('clicks','impressions','ctr','average_position'):
                x=a[key];y=b[key];trends[key]={'before':x,'after':y,'delta':y-x if x is not None and y is not None else None,
                    'relative_change':(y-x)/x if x not in (None,0) and y is not None else None}
            if enough:
                for key in ('clicks','impressions'):
                    if b[key]>a[key]:signals.append(key.upper()+'_INCREASE')
                    elif b[key]<a[key]:signals.append(key.upper()+'_DECREASE')
                if b['ctr'] is not None and b['ctr']<.02:signals.append('LOW_CTR')
                if trends['average_position']['delta'] is not None:signals.append('POSITION_IMPROVED' if trends['average_position']['delta']<0 else 'POSITION_DECLINED' if trends['average_position']['delta']>0 else 'POSITION_STABLE')
                if a['clicks']>=10 and b['clicks']==0:signals.append('LANDING_TRAFFIC_LOSS')
                if a['clicks']>=10 and b['clicks']<a['clicks']*.7:signals.append('CONTENT_DECAY_RISK')
        traffic={}
        ga_valid=all(x['ga4']['status']=='CACHED_COMPLETE_WINDOW' and x['ga4']['freshness']=='FRESH' for x in (before,after))
        if ga_valid:
            for channel in set(before['ga4']['traffic'])|set(after['ga4']['traffic']):
                x=before['ga4']['traffic'].get(channel,{'sessions':0});y=after['ga4']['traffic'].get(channel,{'sessions':0})
                traffic[channel]={'before':x,'after':y,'sessions_delta':y['sessions']-x['sessions']}
                if max(x['sessions'],y['sessions'])>=30 and x['sessions']!=y['sessions']:signals.append('TRAFFIC_SOURCE_CHANGE_'+channel)
                if x['sessions']>=30 and y['sessions']==0:signals.append('LANDING_GA4_TRAFFIC_LOSS_'+channel)
                if y['sessions']>=30 and y.get('key_events')==0:signals.append('CONVERSION_OPPORTUNITY_'+channel)
        else:warnings.append('GA4_INCOMPLETE_STALE_OR_MISSING')
        if after['integration']['cannibalization_risks']:signals.append('CANNIBALIZATION_RISK')
        actions=[]
        if not enough:actions=['HOLD','INVESTIGATE']
        else:
            if 'LOW_CTR' in signals:actions.append('UPDATE')
            if 'CONTENT_DECAY_RISK' in signals:actions+=['UPDATE','LINK']
            if 'CANNIBALIZATION_RISK' in signals:actions.append('CONSOLIDATE')
            if 'IMPRESSIONS_INCREASE' in signals and 'CLICKS_INCREASE' in signals:actions.append('EXPAND')
            if 'LANDING_TRAFFIC_LOSS' in signals:actions.append('INVESTIGATE')
            if not actions:actions=['INVESTIGATE']
        recommendations=[{'action':action,'evidence':[before_id,after_id],'reason':signals or warnings,
            'priority':80 if action=='INVESTIGATE' else 70 if after['scope']==list(SCOPES)[0] else 65 if after['scope']==list(SCOPES)[1] else 50,
            'expected_impact_hypothesis':'May improve relevance, discovery or engagement; requires separately approved change and subsequent measurement.',
            'risk':'No causal proof; consolidate requires manual review, never automatic redirect/canonical.',
            'dependencies':['Validate evidence','QA01-14 including independent review','Separate public deployment approval'],
            'approval_requirement':'REQUIRED_SEPARATELY','approval_status':'PENDING','execute_authorized':False} for action in dict.fromkeys(actions)]
        result={'before_id':before_id,'after_id':after_id,'design':'OBSERVATIONAL_BEFORE_AFTER_NOT_AB_TEST','causal_claim':False,
            'confidence':'LOW' if not enough or confounders else 'DESCRIPTIVE_ONLY','warnings':warnings,'trends':trends,'traffic_trends':traffic,
            'signals':signals,'recommendations':recommendations,'ai_mode':'NOT_SUPPORTED','ai_conversion_attribution':'UNKNOWN',
            'ai_observations':after['integration']['ai_overviews'],'public_write_authorized':False}
        id=digest(result);self.db.execute('INSERT OR IGNORE INTO growth_comparisons VALUES (?,?,?,?,?)',(id,before_id,after_id,json.dumps(result,ensure_ascii=False),utc_now_iso()))
        return dict(result,id=id)

    def create_experiment(self,baseline_id,kind,hypothesis,change,start,end):
        baseline=self.get_baseline(baseline_id)
        if kind not in KINDS or not isinstance(hypothesis,str) or not hypothesis.strip() or not isinstance(change,str) or not change.strip():raise ValueError('EXPERIMENT_SPEC_REQUIRED')
        if baseline['gsc']['status']!='FRESH' or baseline['gsc']['metrics'] is None:raise ValueError('VALID_BASELINE_REQUIRED')
        a=date.fromisoformat(start);b=date.fromisoformat(end)
        if baseline['end']>=start or a>b or (b-a).days!=(date.fromisoformat(baseline['end'])-date.fromisoformat(baseline['start'])).days:raise ValueError('EXPERIMENT_WINDOW_INVALID')
        binding={'baseline_id':baseline_id,'target_url':baseline['landing'],'kind':kind,'hypothesis':hypothesis.strip(),'proposed_change':change.strip(),
                 'start':start,'end':end,'label':baseline['label'],'rules':RULES}
        id=digest(binding);self.db.execute("INSERT OR IGNORE INTO growth_experiments (id,baseline_id,binding_json,state,updated_at) VALUES (?,?,?,'DRAFT',?)",(id,baseline_id,json.dumps(binding),utc_now_iso()))
        return self.experiment(id)

    def experiment(self,id):
        row=self.db.fetch_one('SELECT * FROM growth_experiments WHERE id=?',(id,))
        if not row:raise ValueError('EXPERIMENT_MISSING')
        binding=json.loads(row['binding_json'])
        if digest(binding)!=id:raise ValueError('EXPERIMENT_HASH_MISMATCH')
        return dict(row,binding=binding,approval=json.loads(row['approval_json']),receipt=json.loads(row['receipt_json']),outcome=json.loads(row['outcome_json']))

    def approve(self,id,actor,expires_at,confirmed=False):
        p=self.experiment(id)
        if p['state'] not in ('DRAFT','APPROVED') or not confirmed or not isinstance(actor,str) or not actor.strip() or not parsed(expires_at) or parsed(expires_at)<=self.now:raise PermissionError('EXPLICIT_EXPERIMENT_APPROVAL_REQUIRED')
        approval={'actor':actor,'binding_hash':id,'expires_at':expires_at,'scope':'MEASUREMENT_ONLY_NOT_DEPLOYMENT','public_write_authorized':False}
        self.db.execute("UPDATE growth_experiments SET state='APPROVED',approval_json=?,updated_at=? WHERE id=?",(json.dumps(approval),utc_now_iso(),id));return self.experiment(id)

    def attach_mock_receipt(self,id,client):
        require_mock(client);p=self.experiment(id);a=p['approval']
        if p['state'] not in ('APPROVED','MEASURING') or a.get('binding_hash')!=id or not parsed(a.get('expires_at')) or parsed(a['expires_at'])<=self.now:raise PermissionError('EXPERIMENT_NOT_APPROVED')
        if p['binding']['label']!='MOCK':raise PermissionError('LIVE_RECEIPT_IMPORT_NOT_IMPLEMENTED')
        if p['receipt']:return p
        proof=client.read_deployment()
        if not isinstance(proof,dict) or proof.get('verified') is not True or proof.get('data_mode')!='MOCK' or proof.get('experiment_hash')!=id or proof.get('target_url')!=p['binding']['target_url'] or not proof.get('deployment_approval_reference') or not parsed(proof.get('deployed_at')) or parsed(proof['deployed_at'])>self.now or proof['deployed_at'][:10]!=p['binding']['start']:raise ValueError('DEPLOYMENT_RECEIPT_NOT_VERIFIED')
        proof={'evidence':proof,'hash':digest(proof)}
        self.db.execute("UPDATE growth_experiments SET state='MEASURING',receipt_json=?,updated_at=? WHERE id=?",(json.dumps(proof),utc_now_iso(),id));return self.experiment(id)

    def evaluate(self,id,after_id,confounders=None):
        p=self.experiment(id);after=self.get_baseline(after_id)
        if p['state'] not in ('MEASURING','MEASURED') or not p['receipt']:raise PermissionError('VERIFIED_DEPLOYMENT_RECEIPT_REQUIRED')
        if p['receipt'].get('hash')!=digest(p['receipt'].get('evidence')):raise ValueError('DEPLOYMENT_RECEIPT_HASH_MISMATCH')
        if after['start']!=p['binding']['start'] or after['end']!=p['binding']['end'] or self.now.date()<=date.fromisoformat(after['end']):raise ValueError('MEASUREMENT_WINDOW_NOT_COMPLETE')
        result=self.compare(p['baseline_id'],after_id,confounders)
        result['approval_reference']=p['approval'];result['deployment_receipt']=p['receipt']
        self.db.execute("UPDATE growth_experiments SET state='MEASURED',outcome_json=?,updated_at=? WHERE id=?",(json.dumps(result),utc_now_iso(),id));return result
