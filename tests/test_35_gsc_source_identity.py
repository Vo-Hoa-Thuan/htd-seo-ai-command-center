"""Keep real GSC source rows distinct when their URLs share a local canonical URL."""
import math
from unittest.mock import MagicMock,patch
import pytest
from connectors.gsc import GSCConnector
from services.incremental_sync import IncrementalSync,gsc_scope,gsc_summary
from tests.test_22_incremental_watermarks import db,metric


@pytest.mark.parametrize('variant',['https://htd.net.vn/test/?srsltid=mock-tracking','http://www.htd.net.vn/test'])
def test_real_gsc_http_rows_with_same_canonical_url_sync_without_loss_or_retry_double_count(db,variant):
    http=MagicMock()
    http.post.return_value.status_code=200
    http.post.return_value.json.return_value={'rows':[
        {'keys':['2026-11-01','test','https://htd.net.vn/test/'],'clicks':3,'impressions':10,'ctr':.3,'position':2},
        {'keys':['2026-11-01','test',variant],'clicks':2,'impressions':20,'ctr':.1,'position':5},
    ]}
    connector=GSCConnector(db,http_session=http)
    with patch.object(connector,'_auth_headers',return_value={}):
        for _ in range(2):
            result=connector.sync_incremental(days=1,end_date='2026-11-01')
            assert result['status']=='SUCCESS',result
    sync=IncrementalSync(db,'GSC',gsc_scope(connector._resolve_active_site_url()))
    rows=sync.rows()
    assert len(rows)==2
    assert {r['page_url'] for r in rows}=={'https://htd.net.vn/test/'}
    assert {r['source_page_url'] for r in rows}=={'https://htd.net.vn/test/',variant}
    assert sync.watermark()['through_date']=='2026-11-01'
    assert gsc_summary(db,'LIVE')['total_clicks']==5
    assert gsc_summary(db,'LIVE')['total_impr']==30
    assert gsc_summary(db,'LIVE')['weighted_ctr']==pytest.approx(5/30)
    assert gsc_summary(db,'LIVE')['avg_pos']==pytest.approx(4)


@pytest.mark.parametrize('fault,reason',[
    ('duplicate','DUPLICATE_DAILY_IDENTITY'),
    ('range','METRIC_DATE_OUTSIDE_FETCHED_RANGE'),
    ('metric','INVALID_METRIC'),
    ('identity','MISSING_GSC_IDENTITY'),
])
def test_sync_validation_reports_safe_actionable_reason_and_preserves_last_watermark(db,fault,reason):
    sync=IncrementalSync(db,'GSC','property')
    sync.commit('2026-11-01','2026-11-01',[metric('2026-11-01')])
    old=sync.watermark();row=metric('2026-11-02');rows=[row]
    if fault=='duplicate':rows.append(dict(row))
    if fault=='range':row['metric_date']='2026-11-03'
    if fault=='metric':row['clicks']=math.nan
    if fault=='identity':row['query']=''
    result=sync.sync(lambda *args:{'status':'SUCCESS','data_label':'LIVE','rows':rows},days=1,lookback=0,end_date='2026-11-02')
    assert result['status']=='ERROR' and result['reason']==reason
    assert sync.watermark()==old
    assert len(sync.rows())==1


def test_unknown_exception_does_not_expose_credential_in_result(db):
    sync=IncrementalSync(db,'GSC','property')
    def fetch(*args):raise ValueError('mock-private-credential')
    result=sync.sync(fetch,days=1,end_date='2026-11-01')
    assert result['reason']=='ValueError'
    assert 'mock-private-credential' not in str(result)
