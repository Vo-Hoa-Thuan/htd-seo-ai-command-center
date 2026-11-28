import hashlib
import json
from unittest.mock import MagicMock
import pytest
import requests

from core.config import settings, AppConfig
from core.db import DatabaseManager
from core.approvals import approve_draft
from services.independent_reviewer import IndependentReviewer, CHECKS
from services.qa_pipeline import Advanced15LayerQAPipeline


@pytest.fixture
def db(tmp_path, monkeypatch):
    value = DatabaseManager(tmp_path / "review.db")
    value.init_db()
    monkeypatch.setattr(settings, "qa_reviewer_api_key", "mock-review-key")
    monkeypatch.setattr(settings, "qa_independent_review_required", True)
    monkeypatch.setattr(settings, "qa_independent_review_enabled", True)
    return value


def transport(verdict="PASS", status=200):
    http = MagicMock()
    def post(*args, **kwargs):
        request = json.loads(kwargs["json"]["contents"][0]["parts"][0]["text"])
        result = {"content_hash": request["content_hash"], "evidence_hash": request["evidence_hash"],
                  "verdict": verdict, "checks": {k: verdict == "PASS" for k in CHECKS},
                  "issues": [] if verdict == "PASS" else [{"severity": "HIGH", "message": "Unsupported warranty claim", "evidence": "bảo hành 10 năm"}]}
        response = MagicMock(status_code=status)
        response.json.return_value = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(result)}]}}],
                                      "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50}}
        return response
    http.post.side_effect = post
    return http


def test_required_by_default():
    assert AppConfig().qa_independent_review_required is True


@pytest.mark.parametrize("verdict", ["PASS", "FAIL"])
def test_real_separate_review_result(db, verdict):
    http = transport(verdict)
    qa = Advanced15LayerQAPipeline(db, reviewer=IndependentReviewer(db, http))
    layer = qa.run_layer_14_independent_review({}, [], "<p>bảo hành 10 năm</p>" if verdict == "FAIL" else "<p>Bài viết</p>", "test")
    assert layer.status == verdict
    assert layer.layer_type == "LLM_REVIEWED"
    assert layer.details["llm_reviewed"] is True
    assert len(layer.issues) > 0 if verdict == "FAIL" else not layer.issues
    assert http.post.call_args.kwargs["timeout"] == (5, 20)
    assert http.post.call_args.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("scenario,reason", [("credential", "MISSING_CREDENTIAL"), ("budget", "BUDGET_EXCEEDED"), ("timeout", "TIMEOUT"), ("error", "HTTP_500")])
def test_unverified_never_passes(db, monkeypatch, scenario, reason):
    http = transport(status=500 if scenario == "error" else 200)
    if scenario == "credential":
        monkeypatch.setattr(settings, "qa_reviewer_api_key", "")
        monkeypatch.setattr(settings, "gemini_api_key", "")
    if scenario == "budget":
        monkeypatch.setattr(settings, "daily_token_budget", 1)
    if scenario == "timeout":
        http.post.side_effect = requests.Timeout()
    layer = Advanced15LayerQAPipeline(db, reviewer=IndependentReviewer(db, http)).run_layer_14_independent_review({}, [], "<p>Article</p>", "test")
    assert layer.status == "NOT_VERIFIED"
    assert layer.details["reason"] == reason
    assert layer.details["llm_reviewed"] is False
    if scenario in {"credential", "budget"}:
        http.post.assert_not_called()


def test_cache_content_evidence_rules_and_expiry(db, monkeypatch):
    import services.independent_reviewer as module
    http = transport()
    reviewer = IndependentReviewer(db, http)
    reviewer.review("<p>D14</p>", "D14")
    assert reviewer.review("<p>D14</p>", "D14")["from_cache"]
    assert http.post.call_count == 1
    reviewer.review("<p>D14 changed</p>", "D14")
    db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES ('D14','D14','test','mock','mock')")
    reviewer.review("<p>D14</p>", "D14")
    monkeypatch.setattr(module, "REVIEW_RULESET", "changed-rules")
    reviewer.review("<p>D14</p>", "D14")
    db.execute("UPDATE independent_reviews SET expires_at='2000-01-01 00:00:00 UTC'")
    reviewer.review("<p>D14</p>", "D14")
    assert http.post.call_count == 5


def test_review_receives_source_evidence_and_cannot_rewrite(db):
    db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES ('D14','D14','test','mock','mock')")
    db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range) VALUES ('D14','hardware','RAM','4GB','mock','sheet','B2')")
    http = transport()
    reviewer = IndependentReviewer(db, http)
    result = reviewer.review("<p>D14 RAM 4GB</p>", "D14", {"search_intent": "Definition"})
    payload = json.loads(http.post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"])
    assert payload["evidence"]["facts"][0]["attribute_value"] == "4GB"
    assert payload["evidence"]["context"]["search_intent"] == "Definition"
    assert "article" not in result and "html_content" not in result


def test_invalid_or_mismatched_review_is_not_verified(db):
    http = transport()
    response = MagicMock(status_code=200)
    response.json.return_value = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"verdict":"PASS"}'}]}}]}
    http.post.side_effect = None
    http.post.return_value = response
    result = IndependentReviewer(db, http).review("<p>Article</p>", "test")
    assert result["status"] == "NOT_VERIFIED"
    assert db.fetch_one("SELECT COUNT(*) AS n FROM independent_reviews")["n"] == 0


def test_optional_rules_are_explicitly_unverified(db, monkeypatch):
    monkeypatch.setattr(settings, "qa_independent_review_enabled", False)
    layer = Advanced15LayerQAPipeline(db).run_layer_14_independent_review({}, [], "<p>Article</p>", "test")
    assert layer.layer_type == "RULE_BASED" and layer.status == "NOT_VERIFIED"
    assert not layer.details["llm_reviewed"]


def test_approval_requires_persisted_review_proof(db):
    html = "<p>Article</p>"
    report = {"overall_status": "PASS", "content_hash": hashlib.sha256(html.encode()).hexdigest()}
    d = db.execute("INSERT INTO article_drafts (primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action,qa_status,qa_report_json) VALUES ('test','Title','Description','test','test','Definition',?,'NEW','PASS',?)", (html, json.dumps(report)))
    with pytest.raises(ValueError, match="Mandatory independent"):
        approve_draft(db, d, actor="human", user_confirmed=True)
    result = IndependentReviewer(db, transport()).review(html, "test")
    report["independent_review"] = {**result, "review_context": {}}
    db.execute("UPDATE article_drafts SET qa_report_json=? WHERE id=?", (json.dumps(report), d))
    approve_draft(db, d, actor="human", user_confirmed=True)
    db.execute("UPDATE independent_reviews SET expires_at='2000-01-01 00:00:00 UTC'")
    with pytest.raises(ValueError, match="expired"):
        approve_draft(db, d, actor="human", user_confirmed=True)


def test_pipeline_pending_cannot_be_averaged_into_approval(db, monkeypatch):
    from core.schemas import QALayerResultDTO
    monkeypatch.setattr(settings, "qa_reviewer_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    qa = Advanced15LayerQAPipeline(db)
    layers = [(1,"data_integrity"),(2,"technical_seo"),(3,"indexability_arch"),(4,"search_intent"),
              (5,"vietnamese_lang"),(6,"product_facts"),(7,"content_helpfulness"),(8,"duplicate_cannibalization"),
              (9,"ai_search_semantic"),(10,"media_structured_data"),(11,"ux_mobile_a11y"),(12,"conversion_commercial"),(13,"security_wp_safety")]
    for number, name in layers:
        result = QALayerResultDTO(layer_num=number,layer_id=name.upper(),layer_name=name,layer_type="DETERMINISTIC",status="PASS",score=100,checks_passed=1,total_checks=1)
        monkeypatch.setattr(qa, f"run_layer_{number:02d}_{name}", lambda *args, _result=result, **kw: _result)
    report = qa.evaluate_15_layers("<p>Article</p>", "test")
    assert report.overall_status == "PENDING"
    assert report.can_deploy_or_approve is False
    assert report.layers["INDEPENDENT_REVIEW"].status == "NOT_VERIFIED"
    assert report.layers["POST_DEPLOYMENT"].status == "NOT_APPLICABLE"
