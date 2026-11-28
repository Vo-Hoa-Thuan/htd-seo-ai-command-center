import json
from datetime import datetime,timedelta,timezone
from unittest.mock import MagicMock
import pytest
from core.config import settings
from core.db import DatabaseManager
from core.automation_runtime import RuntimeStore
from services.autonomous_planner import AutonomousPlanner
from tests.test_26_daily_optimization import fresh


@pytest.fixture
def db(tmp_path,monkeypatch):
    db=DatabaseManager(tmp_path/'auto.db');db.init_db()
    monkeypatch.setattr(settings,'autonomous_mode',True)
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (1,'test','test','test','test','Definition','P1','mock','mock',1)")
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,evidence_reason) VALUES (1,1,'test','UPDATE','https://htd.net.vn/test/','mock')")
    db.execute("INSERT INTO opportunities (master_id,stt,target_keyword,target_url,recommended_action,priority_tier,opportunity_score) VALUES (1,1,'test','https://htd.net.vn/test/','UPDATE','P1',80)")
    fresh(db)
    RuntimeStore(db).set_state('RUNNING',True)
    return db


def llm(offset=0,mutate=None):
    result=MagicMock(api_key='mock-ai-key',model_name='mock-planner')
    def call(**kwargs):
        prompt=json.loads(kwargs['user_prompt']);candidate=prompt['candidates'][0]
        item={'stt':candidate['stt'],'url':candidate['url'],'action':candidate['action'],'day_offset':offset,'reason':'Existing article opportunity','instructions':'Improve structure using verified facts'}
        if mutate:mutate(item)
        return {'status':'LIVE_GEMINI','text':json.dumps({'items':[item]})}
    result.generate_with_evidence.side_effect=call
    return result


def test_ai_plan_is_validated_cached_and_due_tasks_are_persisted(db):
    ai=llm();planner=AutonomousPlanner(db,ai)
    result=planner.run('job')
    assert result['status']=='SUCCESS'
    assert planner.run('again')['from_cache'] and ai.generate_with_evidence.call_count==1
    due=planner.due_items()
    assert len(due)==1 and due[0]['stt']==1
    assert db.fetch_one("SELECT COUNT(*) AS n FROM seo_tasks WHERE task_type='AI_PLANNED_CONTENT'")['n']==1
    ledger=db.fetch_one("SELECT * FROM token_usage_log WHERE module='AUTONOMOUS_PLAN_RESERVED'")
    assert ledger['total_tokens']>0
    payload=json.loads(ai.generate_with_evidence.call_args.kwargs['user_prompt'])
    assert payload['raw_google_metrics_withheld'] is True
    assert 'clicks' not in json.dumps(payload) and 'impressions' not in json.dumps(payload)


def test_future_tasks_not_executed_today(db):
    planner=AutonomousPlanner(db,llm(offset=4))
    assert planner.run('job')['status']=='SUCCESS'
    assert planner.due_items()==[]


@pytest.mark.parametrize('mutate',[lambda i:i.update(stt=999),lambda i:i.update(url='https://invented.example/'),lambda i:i.update(day_offset=-1),lambda i:i.update(action='PUBLISH')])
def test_invented_ids_urls_actions_and_dates_are_rejected_without_tasks(db,mutate):
    ai=llm(mutate=mutate);planner=AutonomousPlanner(db,ai)
    assert planner.run('job')['status']=='NOT_VERIFIED'
    assert not db.fetch_all('SELECT * FROM autonomous_plan_items')
    assert not db.fetch_all('SELECT * FROM seo_tasks')
    assert planner.run('again')['status']=='NOT_VERIFIED' and ai.generate_with_evidence.call_count==1


@pytest.mark.parametrize('fault',['key','budget','paused','fallback'])
def test_no_fake_ai_plan_when_unavailable(db,monkeypatch,fault):
    ai=llm()
    if fault=='key':ai.api_key=''
    if fault=='budget':monkeypatch.setattr(settings,'daily_token_budget',1)
    if fault=='paused':RuntimeStore(db).set_state('PAUSED')
    if fault=='fallback':
        ai.generate_with_evidence.side_effect=None
        ai.generate_with_evidence.return_value={'status':'FALLBACK_DETERMINISTIC','text':'{"items":[]}'}
    result=AutonomousPlanner(db,ai).run('job')
    assert result['status']=='NOT_VERIFIED' and not db.fetch_all('SELECT * FROM autonomous_plan_items')
    if fault!='fallback':ai.generate_with_evidence.assert_not_called()


def test_data_change_replans_same_task_without_duplicates(db):
    ai=llm();planner=AutonomousPlanner(db,ai)
    planner.run('one');fresh(db,clicks=20);planner.run('two')
    assert ai.generate_with_evidence.call_count==2
    assert db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']==1
    assert db.fetch_one('SELECT COUNT(*) AS n FROM autonomous_plan_items')['n']==1
