"""Local-only Phase 03 scoring, providers, monitoring, and Streamlit regression."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from connectors.backlink_http import FetchLimits, Response, SafeHTTPFetcher
from connectors.backlink_providers import CSVBacklinkProvider, ManualSearch
from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import ANDROID, CAMERA, safe_csv
from services.backlink_intelligence import (
    WEIGHTS,
    PublicWebsiteSnapshot,
    anchor_options,
    anchor_type,
    business_contacts,
    rank_opportunities,
    save_anchor_option,
)
from services.backlink_monitoring import BacklinkMonitor

KEYWORD = "camera hành trình ô tô"
ORIGIN = "https://garage.example"
SOURCE = f"{ORIGIN}/guide"
END = f"{ORIGIN}/article"
PAGE = Path(__file__).resolve().parents[1] / "pages/14_Backlink_Discovery.py"


@pytest.fixture
def local_engine():
    clock = [datetime(2026, 11, 28, tzinfo=UTC)]
    engine = BacklinkDiscovery(now=lambda: clock[0])
    try:
        yield engine, clock
    finally:
        engine.close()


def test_internal_score_reasons_exclude_spam_and_preserve_provenance(local_engine):
    engine, _ = local_engine
    raw = (
        f"source_url,target_url,anchor,context\n{SOURCE},{CAMERA},{KEYWORD},"
        f"Gara hướng dẫn {KEYWORD}\n"
        f"https://directory.example/farm,{CAMERA},Click here,buy backlinks link farm\n"
        "https://books.example/intro,,read more,bookshop\n"
    ).encode()
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(raw, gsc=True))
    qualified, irrelevant, spam = rank_opportunities(engine, run["id"])
    assert qualified["score"] == 78 and qualified["eligible"]
    assert qualified["status"] == "OBSERVED" and qualified["evidence_label"] == "IMPORTED"
    assert qualified["evidence_basis"]["provider"] == "GSC_LINKS_EXPORT"
    assert sum(WEIGHTS.values()) == 100
    assert sum(val["points"] for val in qualified["breakdown"].values()) == qualified["score"]
    assert all(value["reason"] and 0 <= value["points"] <= value["max"] for value in qualified["breakdown"].values())
    assert qualified["anchor_type"] == "EXACT"
    assert not irrelevant["eligible"] and irrelevant["relevance"] == 0
    assert spam["risk"] == "HIGH" and spam["status"] == "BLOCKED" and not spam["eligible"]


def test_missing_evidence_and_competitor_csv_stay_sampled(local_engine):
    engine, _ = local_engine
    seed = engine.discover(KEYWORD, CAMERA, ManualSearch(["garage.example"]))
    row = rank_opportunities(engine, seed["id"])[0]
    assert row["status"] == "DISCOVERED" and row["confidence"] == "LOW"
    assert row["breakdown"]["technical"]["points"] == 0
    competitor = engine.add_competitor(KEYWORD, "rival.example")
    raw = b"Latest links\nhttps://garage.example/guide\n"
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(raw, gsc=True))
    assert rank_opportunities(engine, run["id"])[0]["status"] == "UNVERIFIED"
    rival_data = f"source_url,target_url\n{SOURCE},https://rival.example/page\n".encode()
    peer = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(rival_data), competitor=competitor)
    sampled = rank_opportunities(engine, peer["id"])[0]
    assert peer["competitor"] == competitor and sampled["status"] == "OBSERVED"
    assert sampled["target_url"] == "https://rival.example/page"


@pytest.mark.parametrize(("anchor", "category"), [
    ("HTD Việt Nam", "BRAND"),
    ("xem thêm", "GENERIC"),
    ("https://htd.net.vn/", "URL"),
    ("camera hành trình ô tô", "EXACT"),
    ("Camera hành trình hướng dẫn", "PARTIAL"),
    ("hướng dẫn lắp đặt", "EDITORIAL"),
    ("", "MISSING"),
])
def test_anchor_types(anchor, category):
    assert anchor_type(anchor, KEYWORD) == category


def test_anchor_plan_deduplicated_and_csv_sanitized(local_engine):
    engine, _ = local_engine
    with pytest.raises(ValueError, match="USE_NATURAL_ANCHOR"):
        save_anchor_option(engine, KEYWORD, CAMERA, KEYWORD)
    save_anchor_option(engine, KEYWORD, CAMERA, "=HTD")
    save_anchor_option(engine, KEYWORD, CAMERA, "=HTD")
    saved = anchor_options(engine, KEYWORD, CAMERA)
    assert len(saved) == 1 and saved[0]["anchor_type"] == "BRAND"
    assert b"'=HTD" in safe_csv(saved, ["anchor"])
    assert anchor_options(engine, KEYWORD, ANDROID) == []


def test_local_public_html_provider_and_business_contact_limits(local_engine):
    engine, _ = local_engine
    raw = b'''<title>Automotive garage guide</title><meta name="description" content="Car accessories">
    <a href="mailto:sales@garage.example?subject=private-canary">Sales</a>
    <a href="mailto:someone@garage.example">Individual</a>
    <a href="mailto:info@other.example">Third party</a>
    <div hidden><a href="mailto:support@garage.example">Hidden</a></div>
    <a href="tel:+84912345678">Individual phone</a>
    <a href="tel:+84988888888">Hotline</a>'''
    run = engine.discover(KEYWORD, CAMERA, PublicWebsiteSnapshot(raw, SOURCE))
    result = rank_opportunities(engine, run["id"])[0]
    assert result["eligible"] and result["status"] == "DISCOVERED" and result["target_url"] == ""
    assert result["evidence_basis"]["provider"] == "PUBLIC_HTML_UPLOAD"
    assert {item["contact"] for item in business_contacts(raw, SOURCE)} == {"+84988888888", "sales@garage.example"}
    with pytest.raises(ValueError):
        business_contacts(raw, SOURCE + "?access_token=synthetic")
    with pytest.raises(ValueError, match="INVALID_PUBLIC_HTML_SIZE"):
        PublicWebsiteSnapshot(b"x" * 1_000_001, SOURCE)


def _client(routes, dns=None, http=None):
    def request(url, ip, limits):
        return routes.get(url, Response(404, {}))

    return SafeHTTPFetcher(approved_urls=[ORIGIN], mock=True, resolver=dns or (lambda *_: ["93.184.216.34"]),
                           request=http or request, limits=FetchLimits(interval=0, retries=0))


def _page(body, **headers):
    return Response(200, {"content-type": "text/html", **headers}, body.encode())


def test_monitor_presence_change_loss_and_recovery_with_redirect(local_engine):
    engine, clock = local_engine
    monitor = BacklinkMonitor(engine)
    identity = monitor.register(SOURCE, CAMERA, 900)
    assert monitor.register(SOURCE, CAMERA, 900) == identity
    routes = {
        SOURCE: Response(302, {"location": END}),
        END: _page(f'<link rel="canonical" href="{END}"><a href="{CAMERA}" rel="nofollow">HTD</a>'),
    }
    fetcher = _client(routes)
    assert monitor.run_due(fetcher=fetcher) == [identity]
    first = monitor.entries()[0]
    assert first["status"] == "VERIFIED" and first["evidence"]["label"] == "MOCK"
    assert first["first_seen"] == first["last_seen"]
    assert first["evidence"]["redirect_chain"] == [SOURCE, END]
    assert first["evidence"]["technical_indexability"] == "INDEXABLE_SIGNALS"
    assert "google_index_status" not in first["evidence"]
    assert not monitor.run_due(fetcher=fetcher)

    clock[0] += timedelta(minutes=15)
    routes[END] = _page(f'<a href="{CAMERA}" rel="ugc sponsored">Mô tả mới</a>',
                        **{"x-robots-tag": "googlebot: noindex"})
    monitor.run_due(fetcher=fetcher)
    changed = monitor.entries()[0]
    assert changed["status"] == "CHANGED"
    assert changed["evidence"]["technical_indexability"] == "NOINDEX"
    assert changed["evidence"]["links"][0]["rel"] == ["sponsored", "ugc"]
    assert changed["evidence"]["links"][0]["anchor"] == "Mô tả mới"
    assert changed["last_seen"] != first["last_seen"]

    clock[0] += timedelta(minutes=15)
    routes[END] = _page(f'<a href="{ANDROID}">Khác</a>')
    monitor.run_due(fetcher=fetcher)
    lost = monitor.entries()[0]
    assert lost["status"] == "LOST" and lost["last_seen"] == changed["last_seen"]
    assert lost["evidence"]["recovery"] == "REVIEW_CHANGED_HTD_TARGET"
    assert lost["evidence"]["alternatives"] == [ANDROID]

    clock[0] += timedelta(minutes=15)
    routes[END] = _page(f'<a href="{CAMERA}">HTD</a>')
    monitor.run_due(fetcher=fetcher)
    assert [check["status"] for check in monitor.history(identity)] == ["VERIFIED", "LOST", "CHANGED", "VERIFIED"]
    assert monitor.entries()[0]["evidence"]["recovery"] == "LINK_RETURNED"


def test_monitor_absence_without_baseline_retry_and_blocked_credentials(local_engine):
    engine, clock = local_engine
    monitor = BacklinkMonitor(engine)
    with pytest.raises(ValueError, match="URL_CREDENTIAL_NOT_ALLOWED"):
        monitor.register(SOURCE + "?session_id=synthetic", CAMERA)
    with pytest.raises(ValueError, match="INVALID_MONITOR_INTERVAL"):
        monitor.register(SOURCE, CAMERA, 899)
    monitor.register(SOURCE, CAMERA, 900)
    routes = {SOURCE: Response(410, {})}
    fetcher = _client(routes)
    monitor.run_due(fetcher=fetcher)
    assert monitor.entries()[0]["status"] == "UNVERIFIED"
    assert monitor.entries()[0]["first_seen"] is None
    clock[0] += timedelta(minutes=15)
    routes[SOURCE] = Response(503, {})
    monitor.run_due(fetcher=fetcher)
    entry = monitor.entries()[0]
    assert entry["status"] == "UNVERIFIED" and entry["failures"] == 1
    assert entry["next_due"] == int(clock[0].timestamp()) + 120
    clock[0] += timedelta(seconds=120)
    routes[SOURCE] = Response(302, {"location": f"{END}?access_token=hidden-canary"})
    monitor.run_due(fetcher=fetcher)
    entry = monitor.entries()[0]
    assert entry["status"] == "BLOCKED"
    assert "hidden-canary" not in repr(monitor.history(entry["id"]))


def test_monitor_live_gate_robots_and_limits(local_engine):
    engine, _ = local_engine
    monitor = BacklinkMonitor(engine)
    monitor.register(SOURCE, CAMERA)
    dns, dial = Mock(), Mock()
    live = SafeHTTPFetcher(approved_urls=[ORIGIN], allow_external_crawl=True, resolver=dns, request=dial)
    with pytest.raises(PermissionError, match="OFFLINE_FETCHER_REQUIRED"):
        monitor.run_due(fetcher=live)
    dns.assert_not_called()
    dial.assert_not_called()
    with pytest.raises(ValueError, match="INVALID_MONITOR_BATCH"):
        monitor.run_due(limit=21)
    fetcher = _client({f"{ORIGIN}/robots.txt": Response(200, {"content-type": "text/plain"}, b"User-agent: *\nDisallow: /")})
    monitor.run_due(fetcher=fetcher)
    entry = monitor.entries()[0]
    assert entry["status"] == "BLOCKED" and entry["evidence"]["robots_access"] == "DENIED"


def test_prior_observation_survives_inconclusive_checks(local_engine):
    engine, clock = local_engine
    raw = f"source_url,target_url,context\n{SOURCE},{CAMERA},Gara hướng dẫn {KEYWORD}\n".encode()
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(raw))
    monitor = BacklinkMonitor(engine)
    monitor.register(SOURCE, CAMERA, 900)
    routes = {SOURCE: _page(f'<a href="{CAMERA}">HTD</a>')}
    fetcher = _client(routes)
    monitor.run_due(fetcher=fetcher)
    ranked = rank_opportunities(engine, run["id"], monitor.entries())[0]
    assert ranked["score"] == 100 and ranked["evidence_label"] == "MOCK"
    clock[0] += timedelta(minutes=15)
    routes[SOURCE] = _page("<title>404 Page Not Found</title><p>Offline error</p>")
    monitor.run_due(fetcher=fetcher)
    assert monitor.entries()[0]["status"] == "UNVERIFIED"
    clock[0] += timedelta(minutes=15)
    routes[SOURCE] = _page(f'<a href="{CAMERA}">Cẩm nang của HTD</a>')
    monitor.run_due(fetcher=fetcher)
    assert monitor.entries()[0]["status"] == "CHANGED"


def test_concurrent_due_workers_do_not_duplicate_checks(local_engine):
    engine, _ = local_engine
    monitor = BacklinkMonitor(engine)
    identity = monitor.register(SOURCE, CAMERA)
    entered, release = Event(), Event()

    def mock_get(url, ip, limits):
        if url.endswith("robots.txt"):
            return Response(404, {})
        entered.set()
        assert release.wait(5)
        return _page(f'<a href="{CAMERA}">HTD</a>')

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(monitor.run_due, fetcher=_client({}, http=mock_get))
        try:
            assert entered.wait(5)
            assert pool.submit(monitor.run_due).result(timeout=5) == []
        finally:
            release.set()
        assert first.result(timeout=5) == [identity]
    assert len(monitor.history(identity)) == 1


def test_local_v1_migration_preserves_discovery_and_adds_monitor(tmp_path):
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    run = engine.discover(KEYWORD, CAMERA, ManualSearch([f"{SOURCE} | automotive"]))
    with engine.db.connect() as conn:
        for table in ("backlink_monitor_checks", "backlink_monitors", "backlink_anchor_options"):
            conn.execute(f"DROP TABLE {table}")
        conn.execute("PRAGMA user_version=1")
    reopened = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    assert reopened.db.fetch_one("PRAGMA user_version")["user_version"] == 2
    assert reopened.opportunities(run["id"]) == engine.opportunities(run["id"])
    assert BacklinkMonitor(reopened).register(SOURCE, CAMERA)
    assert reopened.db.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"


def test_streamlit_intelligence_and_mock_monitor_workflow():
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    next(widget for widget in app.selectbox if widget.label == "Data provider").select("Fixture").run(timeout=20)
    next(widget for widget in app.button if widget.label == "Chạy Discovery").click().run(timeout=20)
    assert not app.exception
    assert any(item.label == "Điểm HTD tối thiểu" for item in app.slider)
    assert any(item.label == "Dataset Intelligence theo keyword" for item in app.selectbox)
    next(item for item in app.text_input if item.label == "URL nguồn cần theo dõi").set_value("https://garage.example/blog")
    next(item for item in app.button if item.label == "Lưu lịch theo dõi").click().run(timeout=20)
    next(item for item in app.button if item.label == "Chạy các lịch đến hạn (MOCK)").click().run(timeout=20)
    assert not app.exception
    assert any("Hoàn thành 1 lượt MOCK" in item.value for item in app.success)
    assert any("status" in table.value and "VERIFIED" in list(table.value["status"]) for table in app.dataframe)
    next(item for item in app.selectbox if item.label == "URL SEO mục tiêu").select(ANDROID).run(timeout=20)
    next(item for item in app.text_input if item.label == "URL nguồn cần theo dõi").set_value("https://garage.example/blog")
    next(item for item in app.button if item.label == "Lưu lịch theo dõi").click().run(timeout=20)
    history = next(item for item in app.selectbox if item.label == "Lịch sử nguồn theo dõi")
    assert len(history.options) == 2
    assert any(CAMERA in option for option in history.options) and any(ANDROID in option for option in history.options)
