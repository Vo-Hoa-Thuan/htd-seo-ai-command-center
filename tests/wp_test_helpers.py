"""HTTP-mock-only QA contract fixture; NOT a claim of real editorial QA PASS."""
import hashlib
import json


def set_connector_contract_fixture(db, draft_id):
    record = db.fetch_one("SELECT html_content FROM article_drafts WHERE id=?", (draft_id,))
    html = (record["html_content"] or "").replace(
        "REPLACE_IMAGE_URL", "https://htd.net.vn/wp-content/uploads/verified-for-mock-test.jpg"
    )
    # The WordPress connector contract uses a pre-validated QA payload; here
    # synthetic PASS is deliberately isolated to mock-transport tests.
    report = {
        "overall_status": "PASS", "unreplaced_image_placeholders": 0,
        "checks": [{"rule_code": "HTTP_CONTRACT_FIXTURE", "status": "PASS"}],
        "content_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
    }
    db.execute(
        "UPDATE article_drafts SET html_content=?, qa_status='PASS', qa_report_json=? WHERE id=?",
        (html, json.dumps(report), draft_id),
    )
