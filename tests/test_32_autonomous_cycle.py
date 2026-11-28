import json
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from core.config import settings
from services.autonomous_seo import run_cycle
from tests.test_31_autonomous_planning import db,llm
from tests.test_26_daily_optimization import Generator,qa
from services.autonomous_planner import AutonomousPlanner


def seed_page(db):
    db.execute("INSERT INTO crawled_pages (url,normalized_url,canonical_path,http_status,body_text) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test/','/test/',200,'Existing article')")
    db.execute("INSERT INTO wordpress_posts (wp_post_id,url,is_mock,title,slug,content_html,seo_meta_json) VALUES (42,'https://htd.net.vn/test/',0,'Existing','test','Existing article','{\"content_basis\":\"raw\"}')")


def test_due_plan_runs_writer_and_qa_automatically_to_human_gate(db):
    seed_page(db);planner=AutonomousPlanner(db,llm());gen=Generator(db);pipeline=qa()
    result=run_cycle(db,'job',planner=planner,generator=gen,qa=pipeline)
    assert result['status']=='APPROVAL_PENDING' and gen.calls==1
    assert db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']==1
    assert db.fetch_one('SELECT status FROM approval_queue')['status']=='PENDING'
    assert db.fetch_one("SELECT COUNT(*) AS n FROM article_versions WHERE created_by='AUTONOMOUS_BASELINE'")['n']==1
    assert run_cycle(db,'next',planner=planner,generator=gen,qa=pipeline)['status']=='SKIPPED'
    assert gen.calls==1


def test_future_plan_does_not_generate_article(db):
    seed_page(db);gen=Generator(db)
    result=run_cycle(db,'job',planner=AutonomousPlanner(db,llm(offset=3)),generator=gen,qa=qa())
    assert result['status']=='SKIPPED' and gen.calls==0


def test_missing_real_post_id_does_not_write_or_spend_writer_tokens(db):
    gen=Generator(db)
    result=run_cycle(db,'job',planner=AutonomousPlanner(db,llm()),generator=gen,qa=qa())
    assert result['status']=='NOT_VERIFIED' and gen.calls==0
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_daily_cap_prevents_more_articles(db,monkeypatch):
    seed_page(db);gen=Generator(db)
    monkeypatch.setattr(settings,'autonomous_daily_article_limit',0)
    result=run_cycle(db,'job',planner=AutonomousPlanner(db,llm()),generator=gen,qa=qa())
    assert result['status']=='SKIPPED' and gen.calls==0


def test_qa_failure_keeps_article_out_of_approval_and_blocks_unchanged_task(db):
    seed_page(db);gen=Generator(db);planner=AutonomousPlanner(db,llm())
    result=run_cycle(db,'job',planner=planner,generator=gen,qa=qa('BLOCKED'))
    assert result['status']=='FAILED' and gen.calls==1
    assert db.fetch_one('SELECT kanban_status FROM seo_tasks')['kanban_status']=='Blocked'
    assert run_cycle(db,'again',planner=planner,generator=gen,qa=qa())['status']=='SKIPPED'
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_new_article_requires_real_absence_and_verified_facts(db):
    db.execute("UPDATE keyword_url_matches SET recommended_action='NEW',primary_matched_url=NULL")
    db.execute("UPDATE opportunities SET recommended_action='NEW'")
    db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES ('D14','D14','test','mock','mock')")
    db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range) VALUES ('D14','hardware','RAM','4GB','mock','mock','B2')")
    class NewGenerator(Generator):
        def generate_html_draft(self,stt,**kwargs):
            result=super().generate_html_draft(stt,**kwargs)
            db.execute("UPDATE article_drafts SET recommended_action='NEW' WHERE id=?",(result['draft_id'],))
            return result
    gen=NewGenerator(db);reader=MagicMock();reader.new_url_absent.return_value=False
    planner=AutonomousPlanner(db,llm())
    assert run_cycle(db,'absent-not-verified',planner=planner,generator=gen,qa=qa(),reader=reader)['status']=='NOT_VERIFIED'
    assert gen.calls==0
    reader.new_url_absent.return_value=True
    result=run_cycle(db,'absent-verified',planner=planner,generator=gen,qa=qa(),reader=reader)
    assert result['status']=='APPROVAL_PENDING' and gen.calls==1
    assert db.fetch_one('SELECT http_status FROM crawled_pages')['http_status']==404


def test_ai_repairs_are_bounded_versioned_and_still_require_fresh_qa(db,monkeypatch):
    from services.autonomous_seo import RepairingQA
    gen=Generator(db);draft=gen.generate_html_draft(1)['draft_id']
    gen.llm=MagicMock(api_key='mock',model_name='mock-editor')
    gen.llm.generate_with_evidence.return_value={'status':'LIVE_GEMINI','text':'<article><h1>Repaired</h1><p>Verified article</p></article>'}
    pipeline=MagicMock()
    pipeline.reviewer.job_id='mock-repair'
    pipeline.reviewer.prepare.return_value=('key',{'evidence':{'facts':[]}})
    bad=SimpleNamespace(can_deploy_or_approve=False,overall_status='REVISION_REQUIRED',all_issues=[SimpleNamespace(error_code='H1',message='Missing H1',evidence='none')])
    good=SimpleNamespace(can_deploy_or_approve=True,overall_status='READY_FOR_APPROVAL')
    pipeline.evaluate_15_layers.side_effect=[bad,good]
    repair=RepairingQA(db,gen,pipeline)
    report=repair.evaluate_15_layers(html_content='<p>Draft</p>',primary_keyword='test',draft_id=draft)
    assert report.can_deploy_or_approve and gen.llm.generate_with_evidence.call_count==1
    assert pipeline.evaluate_15_layers.call_args.kwargs['force_refresh'] is True
    assert db.fetch_one("SELECT COUNT(*) AS n FROM article_versions WHERE created_by='AUTONOMOUS_REPAIR'")['n']==1
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_repair_does_not_mutate_an_already_approved_article(db):
    from services.autonomous_seo import RepairingQA
    gen=Generator(db);draft=gen.generate_html_draft(1)['draft_id']
    db.execute("INSERT INTO approval_queue (draft_id,status) VALUES (?,'APPROVED')",(draft,))
    gen.llm=MagicMock(api_key='mock',model_name='mock-editor')
    gen.llm.generate_with_evidence.return_value={'status':'LIVE_GEMINI','text':'<article>Changed</article>'}
    pipeline=MagicMock();pipeline.reviewer.prepare.return_value=('key',{'evidence':{}})
    pipeline.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=False,overall_status='REVISION_REQUIRED',all_issues=[])
    report=RepairingQA(db,gen,pipeline).evaluate_15_layers(html_content='<p>Draft</p>',primary_keyword='test',draft_id=draft)
    assert not report.can_deploy_or_approve
    gen.llm.generate_with_evidence.assert_not_called()
    assert db.fetch_one('SELECT html_content FROM article_drafts WHERE id=?',(draft,))['html_content']=='<p>Draft</p>'


@pytest.mark.parametrize('budget_blocked',[False,True])
def test_repair_stops_at_three_attempts_or_before_budget_overrun(db,monkeypatch,budget_blocked):
    from services.autonomous_seo import RepairingQA
    gen=Generator(db);draft=gen.generate_html_draft(1)['draft_id']
    gen.llm=MagicMock(api_key='mock',model_name='mock-editor')
    gen.llm.generate_with_evidence.side_effect=[{'status':'LIVE_GEMINI','text':f'<p>Repair {i}</p>'} for i in range(3)]
    pipeline=MagicMock();pipeline.reviewer.job_id='mock-repair'
    pipeline.reviewer.prepare.return_value=('key',{'evidence':{}})
    pipeline.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=False,overall_status='REVISION_REQUIRED',all_issues=[])
    monkeypatch.setattr(settings,'max_qa_revisions',3)
    if budget_blocked:monkeypatch.setattr(settings,'daily_token_budget',1)
    report=RepairingQA(db,gen,pipeline).evaluate_15_layers(html_content='<p>Draft</p>',primary_keyword='test',draft_id=draft)
    assert not report.can_deploy_or_approve
    assert gen.llm.generate_with_evidence.call_count==(0 if budget_blocked else 3)
    assert not db.fetch_all('SELECT * FROM approval_queue')
