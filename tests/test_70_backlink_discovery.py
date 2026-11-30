"""Local SQLite, evidence parser, and Streamlit workflow for Phase 02."""
import csv
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import Mock

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from connectors.backlink_http import FetchResult, Response
from connectors.backlink_providers import (
    FIXTURE_COMPETITOR,
    CSVBacklinkProvider,
    DisabledBacklinkAPI,
    FixtureBacklinks,
    FixtureSearch,
    ManualSearch,
)
from core import backlink_schema
from core.backlink_urls import normalize_external_url
from core.db import DatabaseManager
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import (
    ANDROID,
    CAMERA,
    extract_external_links,
    read_claims,
    safe_csv,
)

KEYWORD = "camera hành trình ô tô"
SNAPSHOT = "2026-11-28"
RIVAL = "competitor.example"


@pytest.fixture
def engine():
    data = BacklinkDiscovery()
    try:
        yield data
    finally:
        data.close()


def table(rows, header="source_url,target_url,anchor,rel,context"):
    return (header + "\n" + "\n".join(rows) + "\n").encode()


def test_url_identity_preserves_page_selectors_and_normalizes_hostname():
    assert normalize_external_url("HTTPS://Gara.Example.:443/Bài?topic=4K#top") == (
        "https://gara.example/B%C3%A0i?topic=4K"
    )
    assert normalize_external_url("http://xn--mnchen-3ya.example:80/report/") == "http://xn--mnchen-3ya.example/report/"
    assert normalize_external_url("https://münchen.example/report") == "https://xn--mnchen-3ya.example/report"


def test_external_link_parser_keeps_distinct_rel_tokens_and_counts():
    body = b"""
      <base href="https://garage.example/posts/">
      <a href="./how-to">Internal</a>
      <a href="//catalog.example/car?q=4K#intro" rel="UGC nofollow"><img alt="Camera 4K"></a>
      <a href="https://catalog.example/car?q=4K" rel="nofollow ugc"><img alt="Camera 4K"></a>
      <a href="https://catalog.example/car?q=4K" rel="sponsored">Overview</a>
      <a href="mailto:editor@example.test">Contact</a>
      <a href="https://catalog.example/car?q=4K" rel="broken%attribute">Second</a>
      <a href="#top">Jump</a>"""
    output, usable = extract_external_links(body, "https://garage.example/from")
    assert usable
    assert output == [
        {"target": "https://catalog.example/car?q=4K", "anchor": "Camera 4K", "rel": ["nofollow", "ugc"], "count": 2},
        {"target": "https://catalog.example/car?q=4K", "anchor": "Overview", "rel": ["sponsored"], "count": 1},
        {"target": "https://catalog.example/car?q=4K", "anchor": "Second", "rel": [], "count": 1},
    ]
    assert extract_external_links(b"<title>Just a moment</title>" + body, "https://garage.example/from") == ([], False)


def test_gsc_top_sites_and_latest_links_remain_unverified_and_export_safely(engine):
    ranked = table(["Garage.Example.,5,1"], "Top linking sites,Linking pages,Target pages")
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(ranked, gsc=True))
    row, = engine.opportunities(run["id"])
    assert row["hostname"] == "garage.example" and not row["source_url"] and not row["target_url"]
    assert row["provider"] == "GSC_LINKS_EXPORT" and row["verification"] == "UNVERIFIED"
    raw = table(["https://garage.example/story,2026-11-27"], "Latest links,Last crawled")
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(raw, gsc=True))
    row, = engine.opportunities(run["id"])
    assert row["source_url"] and row["suggested_target"] == CAMERA and not row["target_url"]
    assert read_claims(safe_csv([dict(row, anchor="=2+2")], ("hostname", "source_url", "target_url", "anchor")))[0][0].anchor == "'=2+2"
    exported = safe_csv([{"anchor": "=2+2", "context": "normal, text"}], ("anchor", "context"))
    assert list(csv.DictReader(StringIO(exported.decode("utf-8-sig")))) == [{"anchor": "'=2+2", "context": "normal, text"}]


def test_discovery_deduplicates_hostname_and_preserves_distinct_page_paths(engine):
    run = engine.discover(KEYWORD, CAMERA, ManualSearch([
        "https://Garage.Example./Story?section=install#top | gara",
        "https://garage.example/Story?section=install | gara",
        "https://garage.example/story?section=camera | gara",
        CAMERA,
    ]))
    assert run["evidence"]["duplicates"] == 1
    assert [r["hostname"] for r in engine.opportunities(run["id"])] == ["garage.example", "garage.example"]
    assert engine.db.fetch_one("SELECT COUNT(*) n FROM backlink_domains")["n"] == 1
    assert all(r["category"] == "GARAGE" and r["verification"] == "UNVERIFIED"
               for r in engine.opportunities(run["id"]))


def test_import_preserves_different_anchors_without_double_counting_the_edge(engine):
    data = [
        f"https://garage.example/story,{CAMERA},A,nofollow,gara",
        f"https://garage.example/story#b,{CAMERA},B,sponsored,gara",
    ]
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(table(data)))
    reversed_run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(table(reversed(data))))
    assert run["id"] == reversed_run["id"]
    row, = engine.opportunities(run["id"])
    assert {(v["anchor"], tuple(v["rel"])) for v in row["claim_variants"]} == {
        ("A", ("nofollow",)), ("B", ("sponsored",)),
    }


def test_scoped_gap_checks_imports_duplicates_overlap_and_pending_candidates(engine):
    engine.add_competitor(KEYWORD, RIVAL)
    own = table([
        f"https://garage.example/a,{CAMERA},brand,nofollow,gara",
        f"https://Garage.Example./a#x,{CAMERA},brand,nofollow,gara",
        "https://seen.example/article,,,,candidate",
        f"https://out-of-scope.example/a,{ANDROID},irrelevant,,",
    ])
    rival = table([
        f"https://garage.example/b,https://{RIVAL}/,overlap,,gara",
        f"https://press.example/a,https://{RIVAL}/guide,publisher,sponsored,báo chí",
        f"https://press.example/b,https://{RIVAL}/,publisher,,báo chí",
        f"https://seen.example/other,https://{RIVAL}/,no gap,,",
    ])
    htd = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(own), snapshot=SNAPSHOT)
    other = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(rival), competitor=RIVAL, snapshot=SNAPSHOT)
    assert htd["evidence"] == {"accepted": 2, "duplicates": 1, "error_count": 1,
                               "errors": [{"reason": "OUTSIDE_TARGET_SCOPE"}]}
    again = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(own), snapshot=SNAPSHOT)
    assert again["id"] == htd["id"]
    gap = engine.gap(KEYWORD, CAMERA, RIVAL, htd["id"], other["id"])
    assert gap["status"] == "OBSERVED_SAMPLE"
    row, = engine.opportunities(gap["id"])
    assert row["hostname"] == "press.example" and row["category"] == "PRESS"
    assert row["verification"] == "UNVERIFIED" and row["suggested_target"] == CAMERA
    assert row["snapshot"] == SNAPSHOT and row["collected_at"]
    assert gap["evidence"]["sample"]["competitor_pairs"] == 4
    assert engine.gap(KEYWORD, CAMERA, RIVAL, htd["id"], "")["status"] == "DATA_NOT_AVAILABLE"
    assert engine.gap(KEYWORD, ANDROID, RIVAL, htd["id"], other["id"])["status"] == "DATA_NOT_AVAILABLE"
    fixture = engine.import_backlinks(KEYWORD, CAMERA, FixtureBacklinks(), snapshot=SNAPSHOT)
    assert engine.gap(KEYWORD, CAMERA, RIVAL, fixture["id"], other["id"])["status"] == "DATA_NOT_AVAILABLE"
    later = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(rival), competitor=RIVAL, snapshot="2026-11-29")
    assert engine.gap(KEYWORD, CAMERA, RIVAL, htd["id"], later["id"])["status"] == "DATA_NOT_AVAILABLE"


def test_fixture_evidence_cache_and_recheck_never_verify_imported_claim():
    now = [datetime(2026, 11, 28, 10, tzinfo=UTC)]
    engine = BacklinkDiscovery(now=lambda: now[0])
    try:
        run = engine.discover(KEYWORD, CAMERA, FixtureSearch())
        assert engine.verify_fixture(run["id"]) == {"checked": 3, "cached": 0, "total_sources": 3, "label": "MOCK"}
        row = engine.opportunities(run["id"])[0]
        assert row["label"] == "FIXTURE" and row["verification_label"] == "MOCK"
        assert row["verification"] == "MATCHED_IN_MOCK"
        assert row["mock_evidence"]["links"][0]["rel"] == ["nofollow", "sponsored"]
        offline = Mock()
        assert engine.verify_fixture(run["id"], fetcher=offline)["cached"] == 3
        offline.fetch.assert_not_called()
        imported = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(
            table([f"{row['source_url']},{CAMERA},candidate,,"])))
        assert engine.opportunities(imported["id"])[0]["verification"] == "UNVERIFIED"
        with pytest.raises(PermissionError, match="ONLY_FIXTURE"):
            engine.verify_fixture(imported["id"])
        now[0] += timedelta(minutes=16)
        offline.fetch.side_effect = lambda url: FetchResult(url, Response(200, {}, b"<p>Changed</p>"), 0)
        assert engine.verify_fixture(run["id"], fetcher=offline)["checked"] == 3
        assert engine.opportunities(run["id"])[0]["verification"] == "ABSENT_IN_MOCK_HTML"
        now[0] += timedelta(minutes=16)
        assert engine.verify_fixture(run["id"])["checked"] == 3
        assert engine.opportunities(run["id"])[0]["verification"] == "MATCHED_IN_MOCK"
    finally:
        engine.close()


def test_paid_provider_has_no_invocation_and_no_fabricated_numbers(engine):
    provider = DisabledBacklinkAPI()
    provider.backlinks = Mock(side_effect=AssertionError("Paid provider called"))
    run = engine.import_backlinks(KEYWORD, CAMERA, provider)
    assert run["label"] == "BLOCKED" and run["status"] == "BLOCKED"
    assert engine.opportunities(run["id"]) == []
    provider.backlinks.assert_not_called()


def test_migration_is_idempotent_and_restores_fixture_with_history(engine, tmp_path, monkeypatch):
    backup = tmp_path / "backlink-backup.sqlite"
    # A failed first migration reverts both schema and version on a legacy fixture.
    fixture = DatabaseManager(tmp_path / "synthetic.db")
    fixture.execute("CREATE TABLE preexisting(data TEXT)")
    fixture.execute("INSERT INTO preexisting VALUES ('preserved')")
    with monkeypatch.context() as patch:
        patch.setattr(backlink_schema, "DDL", (*backlink_schema.DDL, "invalid ddl"))
        with pytest.raises(sqlite3.OperationalError):
            backlink_schema.migrate_fixture(fixture)
    assert fixture.list_tables() == ["preexisting"]
    assert fixture.fetch_one("PRAGMA user_version")["user_version"] == 0
    backlink_schema.migrate_fixture(fixture)
    assert fixture.fetch_one("SELECT data FROM preexisting")["data"] == "preserved"

    run = engine.discover(KEYWORD, CAMERA, FixtureSearch())
    backlink_schema.migrate_fixture(engine.db)
    assert len(engine.opportunities(run["id"])) == 3
    assert engine.db.fetch_all("PRAGMA foreign_key_check") == []
    with pytest.raises(sqlite3.IntegrityError):
        engine.db.execute("INSERT INTO backlink_claims VALUES ('invalid','unregistered','','','','','','','[]')")
    with engine.db.connect(write=False) as source, closing(sqlite3.connect(backup)) as saved:
        source.backup(saved)
    restored = DatabaseManager(tmp_path / "restored.sqlite")
    with closing(sqlite3.connect(backup)) as saved, restored.connect() as destination:
        saved.backup(destination)
    assert restored.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert restored.fetch_all("PRAGMA foreign_key_check") == []
    assert restored.fetch_one("SELECT COUNT(*) n FROM backlink_claims")["n"] == 3
    assert restored.fetch_one("SELECT COUNT(*) n FROM audit_logs WHERE entity_type='BACKLINK'")["n"] == 1


def test_streamlit_discovery_mock_and_gap(monkeypatch, tmp_path):
    from core.db import db_manager

    marker = tmp_path / "existing-application.db"
    monkeypatch.setattr(db_manager, "db_path", marker)
    page = str(Path(__file__).resolve().parents[1] / "pages/14_Backlink_Discovery.py")
    ui = AppTest.from_file(page).run(timeout=15)
    assert not ui.exception and not marker.exists()
    provider = next(w for w in ui.selectbox if w.label == "Data provider")
    provider.set_value("Fixture").run()
    next(w for w in ui.button if w.label == "Chạy Discovery").click().run()
    assert any("FIXTURE · FIXTURE_SEARCH" in w.value for w in ui.caption)
    next(w for w in ui.button if w.label == "Xác minh HTTP mock").click().run()
    assert any("MOCK · 3" in w.value for w in ui.success)
    assert "MOCK" in ui.dataframe[0].value["verification_label"].values
    assert list(ui.dataframe[0].value["label"].unique()) == ["FIXTURE"]
    next(w for w in ui.button if w.label == "Tạo hai dataset fixture để thử gap").click().run()
    next(w for w in ui.selectbox if w.label == "Đối thủ phân tích").set_value(RIVAL).run()
    engine = ui.session_state.backlink_discovery_session
    own = engine.imports(KEYWORD, CAMERA)[0]["id"]
    peer = engine.imports(KEYWORD, CAMERA, competitor=RIVAL)[0]["id"]
    next(w for w in ui.selectbox if w.label == "Dataset HTD").set_value(own)
    next(w for w in ui.selectbox if w.label == "Dataset đối thủ").set_value(peer)
    next(w for w in ui.button if w.label == "Chạy Backlink Gap").click().run()
    assert not ui.exception
    assert any("OBSERVED_SAMPLE" in w.value for w in ui.caption)
    assert list(ui.dataframe[0].value["hostname"]) == ["dealer.example"]
    assert not marker.exists()
    engine.close()


def test_fixture_backlink_provider_is_scoped(engine):
    engine.add_competitor(KEYWORD, FIXTURE_COMPETITOR)
    own = engine.import_backlinks(KEYWORD, CAMERA, FixtureBacklinks())
    rival = engine.import_backlinks(KEYWORD, CAMERA, FixtureBacklinks(), competitor=RIVAL)
    assert engine.gap(KEYWORD, CAMERA, RIVAL, own["id"], rival["id"])["evidence"]["sample"] == {
        "htd_pairs": 2, "competitor_pairs": 2, "htd_candidate_hostnames_excluded": 2,
    }


def test_streamlit_upload_uses_imported_provenance(monkeypatch):
    data = b"Latest links,Last crawled\nhttps://garage.example/story,2026-11-27\n"
    upload = BytesIO(data)
    upload.size = len(data)
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: upload)
    root = Path(__file__).resolve().parents[1]
    dashboard = AppTest.from_file(str(root / "app.py")).run(timeout=15)
    assert not dashboard.exception
    assert any(link.proto.label == "Backlink Discovery" for link in dashboard.get("page_link"))
    ui = AppTest.from_file(str(root / "pages/14_Backlink_Discovery.py")).run(timeout=15)
    next(w for w in ui.selectbox if w.label == "Data provider").set_value("GSC Links export").run()
    next(w for w in ui.button if w.label == "Chạy Discovery").click().run()
    assert not ui.exception
    assert any("IMPORTED · GSC_LINKS_EXPORT" in w.value for w in ui.caption)
    rows = ui.dataframe[0].value
    assert list(rows["target_url"]) == [""] and list(rows["verification"]) == ["UNVERIFIED"]
    assert ui.get("download_button")
    ui.session_state.backlink_discovery_session.close()
