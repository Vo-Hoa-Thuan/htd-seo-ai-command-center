import json
from unittest.mock import MagicMock, patch
import pytest

from core.db import DatabaseManager
from services.incremental_sync import IncrementalSync, gsc_scope, ga4_scope, gsc_summary
from connectors.gsc import GSCConnector
from connectors.ga4 import GA4Connector


@pytest.fixture
def db(tmp_path):
    value = DatabaseManager(tmp_path / "sync.db")
    value.init_db()
    return value


def metric(day, source="GSC", count=10):
    if source == "GSC":
        return {"metric_date": day,"query":"test","page_url":"https://htd.net.vn/test/","clicks":count,"impressions":100,"ctr":count/100,"average_position":3}
    return {"metric_date":day,"landing_page_path":"/test/","channel_group":"Organic Search","sessions":count,"engaged_sessions":5,"engagement_rate":.5,"key_events":1}


@pytest.mark.parametrize("source", ["GSC","GA4"])
def test_lookback_retry_replaces_instead_of_adding(db, source):
    sync = IncrementalSync(db, source, "property-a")
    assert sync.plan(days=3,end_date="2026-11-03") == ("2026-11-01","2026-11-03")
    original = [metric(f"2026-11-0{i}",source) for i in range(1,4)]
    sync.commit("2026-11-01","2026-11-03",original)
    assert sync.plan(lookback=2,end_date="2026-11-04") == ("2026-11-02","2026-11-04")
    changed = [metric(f"2026-11-0{i}",source,20 if i==2 else 10) for i in range(2,5)]
    sync.commit("2026-11-02","2026-11-04",changed)
    sync.commit("2026-11-02","2026-11-04",changed)
    rows=sync.rows()
    assert len(rows)==4
    assert sum(r["clicks" if source=="GSC" else "sessions"] for r in rows)==50
    assert sync.watermark()["through_date"]=="2026-11-04"


def test_missing_days_advance_only_contiguous_coverage(db):
    sync=IncrementalSync(db,"GSC","a")
    sync.commit("2026-11-01","2026-11-01",[metric("2026-11-01")])
    sync.commit("2026-11-03","2026-11-03",[metric("2026-11-03")])
    assert sync.watermark()["through_date"]=="2026-11-01"
    assert sync.plan(lookback=0,end_date="2026-11-03")==("2026-11-02","2026-11-03")
    sync.commit("2026-11-02","2026-11-02",[])
    assert sync.watermark()["through_date"]=="2026-11-03"
    assert sync.plan(lookback=0,end_date="2026-11-03") is None


def test_labels_and_properties_are_separate(db):
    for index,label in enumerate(("LIVE","MOCK","DEMO","IMPORTED"),1):
        IncrementalSync(db,"GSC","a",label).commit("2026-11-01","2026-11-01",[metric("2026-11-01",count=index)])
    IncrementalSync(db,"GSC","b","LIVE").commit("2026-11-01","2026-11-01",[metric("2026-11-01",count=99)])
    assert len(db.fetch_all("SELECT * FROM sync_watermarks"))==5
    for index,label in enumerate(("LIVE","MOCK","DEMO","IMPORTED"),1):
        assert IncrementalSync(db,"GSC","a",label).rows()[0]["clicks"]==index


@pytest.mark.parametrize("status", ["ERROR","TRUNCATED","AUTH_REQUIRED"])
def test_error_cannot_advance_watermark(db,status):
    sync=IncrementalSync(db,"GSC","a")
    result=sync.sync(lambda *a:{"status":status,"message":"mock failure"},days=1,end_date="2026-11-01")
    assert result["status"]=="ERROR"
    assert sync.watermark() is None
    assert sync.rows() is None


def test_database_write_failure_rolls_back_metrics_and_watermark(db):
    sync=IncrementalSync(db,"GSC","a")
    sync.commit("2026-11-01","2026-11-01",[metric("2026-11-01")])
    db.execute("CREATE TRIGGER prevent_advance BEFORE INSERT ON sync_day_coverage BEGIN SELECT RAISE(ABORT,'mock disk error'); END")
    with pytest.raises(Exception,match="mock disk error"):
        sync.commit("2026-11-01","2026-11-02",[metric("2026-11-01",count=99)])
    assert sync.rows()[0]["clicks"]==10
    assert sync.watermark()["through_date"]=="2026-11-01"


@pytest.mark.parametrize("source", ["GSC","GA4"])
def test_real_connector_daily_transport_with_mock_http(db,source):
    http=MagicMock()
    response=MagicMock(status_code=200)
    response.json.return_value=({"rows":[{"keys":["2026-11-01","test","https://htd.net.vn/test/"],"clicks":3,"impressions":10,"ctr":.3,"position":2}]} if source=="GSC" else
                                {"rows":[{"dimensionValues":[{"value":"/test/"},{"value":"Organic Search"},{"value":"20261101"}],"metricValues":[{"value":"10"},{"value":"5"},{"value":"0.5"},{"value":"1"}]}]})
    http.post.return_value=response
    connector=GSCConnector(db,http_session=http) if source=="GSC" else GA4Connector(db,property_id="123",http_session=http)
    with patch.object(connector,"_auth_headers",return_value={"Authorization":"mock"}):
        result=connector.sync_incremental(days=1,end_date="2026-11-01")
    assert result["status"]=="SUCCESS" and result["days_synced"]==1
    assert db.fetch_one("SELECT COUNT(*) AS n FROM source_daily_metrics")["n"]==1
    request=http.post.call_args.kwargs["json"]
    assert "date" in (request["dimensions"] if source=="GSC" else [d["name"] for d in request["dimensions"]])


@pytest.mark.parametrize("status", [429,500])
def test_google_http_failure_preserves_watermark(db,status):
    http=MagicMock()
    http.post.return_value.status_code=status
    http.post.return_value.text="mock failure"
    connector=GSCConnector(db,http_session=http)
    with patch.object(connector,"_auth_headers",return_value={}):
        result=connector.sync_incremental(days=1,end_date="2026-11-01")
    assert result["status"]=="ERROR"
    assert db.fetch_one("SELECT COUNT(*) AS n FROM sync_watermarks")["n"]==0


def test_mock_rows_cannot_be_labeled_live(db):
    with pytest.raises(ValueError,match="LIVE"):
        GSCConnector(db).sync_incremental(data_label="LIVE",mock_rows=[])
    result=GSCConnector(db).sync_incremental(days=1,end_date="2026-11-01",data_label="MOCK",mock_rows=[metric("2026-11-01")])
    assert result["data_label"]=="MOCK"


def test_canonical_summary_and_join_use_same_days_and_labels(db):
    gsc=GSCConnector(db)
    scope=gsc_scope(gsc._resolve_active_site_url())
    IncrementalSync(db,"GSC",scope).commit("2026-11-01","2026-11-02",[metric("2026-11-01"),metric("2026-11-02")])
    IncrementalSync(db,"GA4",ga4_scope("123")).commit("2026-11-01","2026-11-01",[metric("2026-11-01","GA4")])
    ga4=GA4Connector(db,property_id="123")
    assert ga4.get_joined_gsc_ga4_by_url()[0]["ga4_label"]=="NONE"
    IncrementalSync(db,"GA4",ga4_scope("123")).commit("2026-11-02","2026-11-02",[metric("2026-11-02","GA4")])
    joined=ga4.get_joined_gsc_ga4_by_url()[0]
    assert joined["gsc_clicks"]==20 and joined["ga4_organic_sessions"]==20
    assert gsc_summary(db,"LIVE")["total_clicks"]==20
