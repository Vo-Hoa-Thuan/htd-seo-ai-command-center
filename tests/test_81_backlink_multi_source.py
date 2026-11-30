"""Provider contracts, classification and storage through the existing Backlink UI."""
import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from connectors.backlink_sources import PROVIDERS, import_snapshot, overpass_query
from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import ANDROID, CAMERA
from services.backlink_multi_source import MultiSourceDiscovery, discovery_queries, evidence_csv, verification_proposal

KEYWORD = "camera hành trình ô tô"
NOW = datetime(2026, 11, 30, 3, tzinfo=UTC)
SOURCE = "https://review.example/camera"


@pytest.fixture
def sources():
    engine = BacklinkDiscovery(now=lambda: NOW)
    try:
        yield MultiSourceDiscovery(engine)
    finally:
        engine.close()


def _link_file(*rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Linking page", "Target URL", "Anchor Text"))
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def _search(url=SOURCE, text="Blog ô tô, hướng dẫn camera hành trình HTD"):
    return json.dumps({"results": [{"url": url, "title": "Chuyên trang đánh giá ô tô", "content": text}]}).encode()


def test_provider_health_and_unapproved_search():
    assert PROVIDERS["GSC"].health()["status"] == "AVAILABLE_LOCAL"
    assert PROVIDERS["SEARXNG"].health()["network_status"] == "CONFIGURATION_REQUIRED"
    assert PROVIDERS["BRAVE"].health()["network_requests_enabled"] == 0
    assert PROVIDERS["AHREFS"].health()["status"] == "UNSUPPORTED"
    with pytest.raises(ValueError, match="UNSUPPORTED_PROVIDER_CAPABILITY"):
        import_snapshot("AHREFS", b"ignored")
    with pytest.raises(ValueError, match="UNSUPPORTED_PROVIDER_CAPABILITY"):
        PROVIDERS["GSC"].search("test")
    with pytest.raises(PermissionError, match="PROVIDER_LIVE_APPROVAL_REQUIRED"):
        PROVIDERS["SEARXNG"].search("test")


def test_csv_formats_and_malformed_headers():
    claims, errors = import_snapshot("GSC", b"More sample links\nhttps://example.org/review\n")
    assert not errors and claims[0].target_url == ""
    claims, errors = import_snapshot("GSC", b"Top linking sites,Linking pages\nexample.org,25\n")
    assert not errors and claims[0].domain == "example.org"
    claims, errors = import_snapshot("BING", b"Referring Page URL,Target Page URL,Anchor Texts\nhttps://example.org/a,,camera\n")
    assert not errors and claims[0].anchor == "camera"
    with pytest.raises(ValueError, match="MALFORMED_CSV"):
        import_snapshot("GSC", b'Linking page\n"broken')
    with pytest.raises(ValueError, match="CSV_SOURCE_OR_DOMAIN_REQUIRED"):
        import_snapshot("GSC", b"source,linking page\nhttps://a.example,https://b.example")
    with pytest.raises(ValueError, match="INVALID_INPUT_BYTE_BUDGET"):
        import_snapshot("GSC", b"x" * 1_000_001)


def test_providers_deduplicate_without_erasing_conflicts(sources):
    data = _link_file((SOURCE, CAMERA, "camera"), (SOURCE, CAMERA, "camera"),
                      (SOURCE, CAMERA, "camera khác"), ("https://review.example/files", "", ""))
    first = sources.ingest(KEYWORD, CAMERA, "GSC", data, query="stale query from another adapter")
    assert first["accepted"] == 3 and first["created"]
    assert not sources.ingest(KEYWORD, CAMERA, "GSC", data)["created"]
    sources.ingest(KEYWORD, CAMERA, "BING", _link_file((SOURCE, CAMERA, "Bing anchor")))
    sources.ingest(KEYWORD, CAMERA, "SEARXNG", _search(), query="camera đánh giá")
    counts, page = sources.overview(KEYWORD, CAMERA)
    assert counts == {"opportunities": 2, "domains": 1, "evidence": 5}
    result = next(row for row in page if row["source_url"] == SOURCE)
    assert result["providers"] == ["BING", "GSC", "SEARXNG"]
    assert result["classification"] == "OBSERVED_BACKLINK" and result["last_verified_date"] is None
    records = sources.evidence(KEYWORD, CAMERA)
    assert {r["anchor"] for r in records} >= {"camera", "camera khác", "Bing anchor"}
    assert all(r["label"] == "IMPORTED" and r["verification"] == "UNVERIFIED" for r in records)
    assert all(not r["query"] for r in records if r["provider"] != "SEARXNG")
    assert any(r["target_url"] == "" and r["observed_on"] is None for r in records)


def test_graph_osm_and_search_are_not_inbound(sources):
    with pytest.raises(ValueError, match="GRAPH_RELEASE_REQUIRED"):
        sources.ingest(KEYWORD, CAMERA, "COMMON_CRAWL", b"source_domain,target_domain\npartner.example,htd.net.vn")
    sources.ingest(KEYWORD, CAMERA, "COMMON_CRAWL",
                   b"source_domain,target_domain\npartner.example,htd.net.vn", dataset="cc-fixture")
    osm = {"elements": [{"id": 10, "type": "way", "tags": {"name": "Gara mẫu", "shop": "car_repair"}},
                        {"id": 11, "type": "node", "tags": {"shop": "bakery"}}]}
    sources.ingest(KEYWORD, CAMERA, "OSM", json.dumps(osm).encode())
    brave = {"web": {"results": [{"url": SOURCE, "title": "Test", "description": "generic"}]}}
    sources.ingest(KEYWORD, CAMERA, "BRAVE", json.dumps(brave).encode(), query="tìm kiếm")
    rows = sources.evidence(KEYWORD, CAMERA)
    assert {r["classification"] for r in rows} == {"POTENTIAL_LINK_SOURCE", "BUSINESS_OPPORTUNITY", "SEARCH_RESULT"}
    assert all(not r["target_url"] for r in rows)
    sources.ingest(KEYWORD, CAMERA, "MANUAL", _link_file((SOURCE, CAMERA, "user claim")))
    assert next(r for r in sources.evidence(KEYWORD, CAMERA) if r["provider"] == "MANUAL")["classification"] == "UNVERIFIED"
    assert next(r for r in rows if r["provider"] == "OSM")["evidence_url"].endswith("/way/10")
    assert "ODbL 1.0" in evidence_csv(rows).decode("utf-8-sig")
    assert "out tags 200" in overpass_query(10.72, 106.61, 10.87, 106.78)
    with pytest.raises(ValueError, match="OVERPASS_BBOX_OUT_OF_BOUNDS"):
        overpass_query(0, 0, 5, 8)


def test_opaque_html_credential_redaction_and_csv(sources):
    receipt = sources.ingest(KEYWORD, CAMERA, "SEARXNG",
                            _search("https://review.example/?AcCeSs%5FToKeN=private_marker"), query="x")
    assert receipt["rejected"] == 1
    token_value = "ghp_" + "a" * 36
    masked = "%2567" + token_value[1:]
    hidden = sources.ingest(KEYWORD, CAMERA, "SEARXNG",
                            _search(f"https://review.example/topic?ref={masked}"), query="x")
    assert hidden["rejected"] == 1
    url_path = sources.ingest(KEYWORD, CAMERA, "GSC",
                              _link_file((f"https://review.example/{token_value}", CAMERA, "")))
    assert url_path["rejected"] == 1
    token_domain = "sk-proj-" + "b" * 32 + ".example"
    domain_only, rejected_domains = import_snapshot("GSC", f"Top linking sites\n{token_domain}\n".encode())
    assert not domain_only and len(rejected_domains) == 1
    graph, rejected_edges = import_snapshot("COMMON_CRAWL",
        f"source_domain,target_domain\n{token_domain},htd.net.vn\nother.example,{token_domain}\n".encode())
    assert not graph and len(rejected_edges) == 2
    html = '<script>INERT_TEST_MARKER</script> token=public_synthetic_marker password=synthetic_password'
    sources.ingest(KEYWORD, CAMERA, "SEARXNG", _search(text=html), query="camera")
    sources.ingest(KEYWORD, CAMERA, "GSC", _link_file((SOURCE, CAMERA, "=HYPERLINK(1)")))
    data = evidence_csv(sources.evidence(KEYWORD, CAMERA)).decode("utf-8-sig")
    assert "private_marker" not in data and "synthetic_password" not in data
    assert "'=HYPERLINK" in data
    assert "VERIFIED_BACKLINK" not in data


def test_competitor_gap_scope_and_rate_budget(sources, monkeypatch):
    rival = sources.engine.add_competitor(KEYWORD, "rival.example")
    competitor_data = _link_file(("https://other.example/a", "https://rival.example/path", ""),
                                 (CAMERA, "https://rival.example/path", "internal source"))
    assert sources.ingest(KEYWORD, CAMERA, "BING", competitor_data, competitor=rival)["rejected"] == 1
    assert not sources.gap(KEYWORD, CAMERA, rival)
    sources.ingest(KEYWORD, CAMERA, "BING", _link_file((SOURCE, CAMERA, "known")))
    assert sources.gap(KEYWORD, CAMERA, rival)[0]["domain"] == "other.example"
    monkeypatch.setattr("services.backlink_multi_source.MAX_BATCHES", 2)
    with pytest.raises(ValueError, match="LOCAL_SCOPE_BUDGET_EXHAUSTED"):
        sources.ingest(KEYWORD, CAMERA, "GSC", _link_file((SOURCE, CAMERA, "later")))
    assert not sources.ingest(KEYWORD, CAMERA, "BING", competitor_data, competitor=rival)["created"]


def test_restart_and_foreign_key_integrity(tmp_path):
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path), now=lambda: NOW)
    service = MultiSourceDiscovery(engine)
    service.ingest(KEYWORD, CAMERA, "GSC", _link_file((SOURCE, CAMERA, "test")), observed_on="2026-11-29")
    reopened = MultiSourceDiscovery(BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path)))
    assert reopened.evidence(KEYWORD, CAMERA) == service.evidence(KEYWORD, CAMERA)
    assert not engine.db.fetch_all("PRAGMA foreign_key_check")


def test_vietnamese_queries_and_exact_source_proposal():
    assert all(row["language"] == "vi" and "camera hành trình" in row["query"] for row in discovery_queries(CAMERA))
    assert all("android box" in row["query"] for row in discovery_queries(ANDROID))
    args = {"pilot_id": "fixture-review", "expires": 1800000000}
    plan, review = verification_proposal([(SOURCE, CAMERA)], **args)
    assert plan.urls == (SOURCE,) and plan.robots == ("https://review.example/robots.txt",)
    assert review != verification_proposal([(SOURCE, ANDROID)], **args)[1]
    with pytest.raises(PermissionError, match="PILOT_URL_NOT_APPROVED"):
        plan.authorize("https://review.example/other")
    with pytest.raises(ValueError, match="VERIFICATION_REQUIRES_EXTERNAL_SOURCE"):
        verification_proposal([(CAMERA, CAMERA)], **args)


def test_existing_streamlit_dashboard_workflow():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    at.switch_page("pages/14_Backlink_Discovery.py").run()
    assert not at.exception
    at.session_state["backlink_discovery_session"].add_competitor(KEYWORD, "rival.example")
    assert at.selectbox(key="ms_provider").value == "GSC"
    at.selectbox(key="ms_provider").set_value("BING").run()
    assert not at.exception and any("CSV Backlinks" in c.value for c in at.caption)
    button = next(btn for btn in at.button if btn.label == "Nhập bằng chứng")
    button.click().run()
    assert any("Chọn file bằng chứng" in info.value for info in at.warning)
    at.file_uploader(key="ms_upload_BING").upload(
        "bing-test.csv", _link_file((SOURCE, CAMERA, "=example")), "text/csv")
    next(btn for btn in at.button if btn.label == "Nhập bằng chứng").click().run()
    assert not at.exception
    assert any("1 bằng chứng" in info.value for info in at.success)
    assert any("source_url" in df.value.columns and SOURCE in df.value["source_url"].tolist() for df in at.dataframe)
    assert any("Tải CSV bằng chứng đa nguồn" == n.proto.label and not n.proto.disabled
               for n in at.get("download_button"))
    next(choice for choice in at.selectbox if choice.label == "Phạm vi file").set_value("rival.example")
    at.selectbox(key="ms_provider").set_value("GSC").run()
    at.file_uploader(key="ms_upload_GSC").upload(
        "gsc-test.csv", _link_file(("https://gsc.example/post", CAMERA, "camera")), "text/csv")
    next(btn for btn in at.button if btn.label == "Nhập bằng chứng").click().run()
    assert not at.exception
    assert any("1 bằng chứng" in info.value for info in at.success)
    assert any("source_url" in df.value.columns and "https://gsc.example/post" in df.value["source_url"].tolist()
               for df in at.dataframe)
