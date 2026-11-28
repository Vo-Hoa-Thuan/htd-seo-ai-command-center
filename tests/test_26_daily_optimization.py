import json
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

from core.db import DatabaseManager
from core.normalization import get_rolling_date_range
from services.content_optimization import DailyContentOptimization
from services.incremental_sync import IncrementalSync,gsc_scope
from connectors.gsc import GSCConnector
from connectors.gemini_llm import GeminiLLMConnector
from core.config import settings


@pytest.fixture
def db(tmp_path):
    db=DatabaseManager(tmp_path/'daily.db');db.init_db()
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (1,'test','test','test','test','Definition','P1','mock','mock',1)")
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,evidence_reason) VALUES (1,1,'test','UPDATE','https://htd.net.vn/test/','mock')")
    db.execute("INSERT INTO opportunities (stt,target_keyword,target_url,recommended_action,priority_tier,opportunity_score) VALUES (1,'test','https://htd.net.vn/test/','UPDATE','P1',80)")
    db.execute("INSERT INTO crawled_pages (url,normalized_url,canonical_path,http_status,body_text) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test','/test/',200,'Existing article')")
    db.execute("INSERT INTO wordpress_posts (wp_post_id,url,is_mock,title,slug,content_html) VALUES (42,'https://htd.net.vn/test',0,'Existing','test','Existing article')")
    return db


def fresh(db, clicks=10):
    _,day=get_rolling_date_range()
    scope=gsc_scope(GSCConnector(db)._resolve_active_site_url())
    IncrementalSync(db,'GSC',scope,'MOCK').commit(day,day,[{'metric_date':day,'query':'test','page_url':'https://htd.net.vn/test/','clicks':clicks,'impressions':100,'average_position':5,'ctr':clicks/100}])


class Generator:
    llm=None
    def __init__(self,db):self.db=db;self.calls=0
    def generate_html_draft(self,stt,**kwargs):
        self.calls+=1
        if self.llm:self.llm.generate_with_evidence(system_instruction='system',user_prompt='evidence')
        d=self.db.execute("INSERT INTO article_drafts (stt,primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action) VALUES (1,'test','Title','Description','test','test','Definition','<p>Draft</p>','UPDATE')")
        return {'draft_id':d,'html_content':'<p>Draft</p>'}


def qa(status='READY_FOR_APPROVAL'):
    pipeline=MagicMock()
    pipeline.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=status=='READY_FOR_APPROVAL',overall_status=status)
    return pipeline


def test_no_fresh_data_or_major_issue_spends_nothing(db):
    gen=Generator(db);pipeline=qa()
    result=DailyContentOptimization(db,gen,pipeline).run('job')
    assert result['status']=='SKIPPED' and gen.calls==0
    pipeline.evaluate_15_layers.assert_not_called()
    assert not db.fetch_all('SELECT * FROM content_optimization_runs')


def test_new_data_creates_local_task_qa_and_one_approval(db):
    fresh(db);gen=Generator(db);pipeline=qa();service=DailyContentOptimization(db,gen,pipeline)
    result=service.run('first')
    assert result['status']=='APPROVAL_PENDING' and gen.calls==1
    run=db.fetch_one('SELECT * FROM content_optimization_runs')
    assert run['status']=='APPROVAL_PENDING' and run['task_id'] and run['draft_id']
    assert json.loads(run['checkpoint_json'])['stage']=='HUMAN_APPROVAL'
    assert run['actual_cost_usd'] is None
    assert db.fetch_one('SELECT COUNT(*) AS n FROM approval_queue')['n']==1
    assert db.fetch_one('SELECT wp_post_id FROM article_drafts')['wp_post_id']==42
    assert pipeline.evaluate_15_layers.call_args.kwargs['is_post_deployment'] is False
    assert pipeline.evaluate_15_layers.call_args.kwargs['rec_action']=='UPDATE'
    assert service.run('next')['status']=='SKIPPED' and gen.calls==1
    fresh(db)  # Refetched identical data is not a new signal.
    assert service.run('retry')['status']=='SKIPPED' and gen.calls==1


def test_changed_metric_allows_new_proposal(db):
    fresh(db);gen=Generator(db);service=DailyContentOptimization(db,gen,qa())
    service.run('one');fresh(db,clicks=20);service.run('two')
    assert gen.calls==2 and db.fetch_one('SELECT COUNT(*) AS n FROM content_optimization_runs')['n']==2


def test_pending_qa_resumes_saved_draft_without_regeneration(db):
    fresh(db);gen=Generator(db);pipeline=qa('PENDING');service=DailyContentOptimization(db,gen,pipeline)
    assert service.run('one')['status']=='NOT_VERIFIED'
    pipeline.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=True,overall_status='READY_FOR_APPROVAL')
    assert service.run('retry')['status']=='APPROVAL_PENDING'
    assert gen.calls==1 and db.fetch_one('SELECT COUNT(*) AS n FROM article_drafts')['n']==1


def test_failed_qa_and_missing_post_id_never_queue_or_write(db):
    fresh(db);gen=Generator(db);service=DailyContentOptimization(db,gen,qa('BLOCKED'))
    assert service.run('one')['status']=='FAILED'
    assert not db.fetch_all('SELECT * FROM approval_queue')
    assert service.run('same')['status']=='SKIPPED' and gen.calls==1
    fresh(db,clicks=30);db.execute('DELETE FROM wordpress_posts')
    assert service.run('missing')['status']=='BLOCKED_BY_CONFIGURATION'
    assert gen.calls==1


def test_generation_budget_is_accounted_per_task(db,monkeypatch):
    fresh(db);gen=Generator(db);http=MagicMock()
    http.post.return_value.status_code=200
    http.post.return_value.json.return_value={'candidates':[{'content':{'parts':[{'text':'<p>Draft</p>'}]}}],'usageMetadata':{'promptTokenCount':3,'candidatesTokenCount':3}}
    gen.llm=GeminiLLMConnector(db,api_key='mock-key',http_session=http)
    service=DailyContentOptimization(db,gen,qa())
    assert service.run('job')['status']=='APPROVAL_PENDING'
    run=db.fetch_one('SELECT * FROM content_optimization_runs')
    assert run['tokens_reserved']>0 and run['reserved_cost_usd']>0 and run['actual_cost_usd'] is None
    ledger=db.fetch_one('SELECT * FROM token_usage_log')
    assert ledger['job_id']=='optimization:'+run['run_key']


def test_budget_blocked_before_http_call_and_no_approval(db,monkeypatch):
    fresh(db);gen=Generator(db);http=MagicMock()
    gen.llm=GeminiLLMConnector(db,api_key='mock-key',http_session=http)
    monkeypatch.setattr(settings,'daily_token_budget',1)
    result=DailyContentOptimization(db,gen,qa()).run('budget')
    assert result['status']=='BLOCKED_BY_CONFIGURATION'
    http.post.assert_not_called()
    assert not db.fetch_all('SELECT * FROM approval_queue')
    assert not db.fetch_all('SELECT * FROM token_usage_log')


def test_significant_open_issue_is_signal_but_resolved_issue_is_not(db):
    db.execute("INSERT INTO crawl_issues (page_url,issue_code,severity,issue_type,description,evidence,recommended_fix,status) VALUES ('https://htd.net.vn/test/','TITLE','High','SEO','title','snapshot','review','RESOLVED')")
    gen=Generator(db);service=DailyContentOptimization(db,gen,qa())
    assert service.run('resolved')['status']=='SKIPPED'
    db.execute("UPDATE crawl_issues SET status='OPEN'")
    assert service.run('open')['status']=='APPROVAL_PENDING' and gen.calls==1
    assert service.run('same-issue')['status']=='SKIPPED' and gen.calls==1


def test_old_update_prioritized_over_new_even_with_lower_score(db):
    fresh(db)
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (2,'test','test','new','new','Definition','P1','mock','mock',2)")
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,evidence_reason) VALUES (2,2,'new','NEW','https://htd.net.vn/new/','mock')")
    db.execute("INSERT INTO opportunities (stt,target_keyword,target_url,recommended_action,priority_tier,opportunity_score) VALUES (2,'new','https://htd.net.vn/new/','NEW','P1',100)")
    db.execute("INSERT INTO crawl_issues (page_url,issue_code,severity,issue_type,description,evidence,recommended_fix) VALUES ('https://htd.net.vn/new/','TITLE','High','SEO','title','snapshot','review')")
    gen=Generator(db)
    assert DailyContentOptimization(db,gen,qa()).run('priority',max_proposals=1)['status']=='APPROVAL_PENDING'
    assert db.fetch_one('SELECT stt FROM content_optimization_runs')['stt']==1
    assert gen.calls==1
