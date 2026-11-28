"""Read stored evidence without refreshing a token, calling an API or starting jobs."""
from datetime import date

from core.config import settings
from services.incremental_sync import ga4_scope, gsc_scope


def source_inventory(db, source):
    """Inventory metadata only; never infer daily coverage from period aggregates."""
    if source == 'GSC':
        from connectors.gsc import GSCConnector
        scope = gsc_scope(GSCConnector(db)._resolve_active_site_url())
    elif source == 'GA4':
        scope = ga4_scope(settings.ga4_property_id)
    else:
        raise ValueError('Unknown source')
    row = db.fetch_one("SELECT data_label,range_start,through_date,last_success_at FROM sync_watermarks WHERE source=? AND scope=? ORDER BY CASE data_label WHEN 'LIVE' THEN 0 WHEN 'IMPORTED' THEN 1 WHEN 'DEMO' THEN 2 ELSE 3 END,last_success_at DESC LIMIT 1", (source, scope))
    if row:
        count = db.fetch_one("SELECT COUNT(*) AS n FROM source_daily_metrics WHERE source=? AND scope=? AND data_label=? AND metric_date BETWEEN ? AND ?",
                             (source, scope, row['data_label'], row['range_start'], row['through_date']))['n']
        return dict(row, source=source, basis='SCOPED_DAILY', property_binding='VERIFIED_SCOPE',
                    available=True, record_count=count)
    table = {'GSC': 'gsc_queries', 'GA4': 'ga4_landing_metrics'}[source]
    # Connections originally saved aggregate windows without a daily watermark.
    # Keep that real evidence visible, while exposing its weaker property binding.
    row = db.fetch_one(f"""SELECT data_label,date_range_start AS range_start,
        date_range_end AS through_date,MAX(imported_at) AS last_success_at,COUNT(*) AS record_count
        FROM {table} WHERE data_label IN ('LIVE','IMPORTED','SNAPSHOT','DEMO','MOCK')
        GROUP BY data_label,date_range_start,date_range_end
        ORDER BY CASE data_label WHEN 'LIVE' THEN 0 WHEN 'IMPORTED' THEN 1 WHEN 'SNAPSHOT' THEN 2 ELSE 3 END,
                 date_range_end DESC,last_success_at DESC LIMIT 1""")
    if row:
        return dict(row, source=source, basis='PERIOD_AGGREGATE',
                    property_binding='LEGACY_WEBSITE_ONLY', available=True)
    return {'source': source, 'available': False, 'record_count': 0,
            'data_label': None, 'range_start': None, 'through_date': None,
            'last_success_at': None, 'basis': 'NONE', 'property_binding': 'UNKNOWN'}


def source_status(db, source):
    row = source_inventory(db, source)
    if not row['available']:
        return {'label': 'CHƯA CÓ DỮ LIỆU', 'through_date': None, 'stale': True}
    try:
        age = (date.today() - date.fromisoformat(row['through_date'])).days
        stale = age < 0 or age > 4
    except (TypeError, ValueError):
        stale = True
    suffix = ' · dữ liệu lưu' if row['basis'] == 'SCOPED_DAILY' else ' · tổng hợp kỳ; chưa xác minh property'
    return {'label': row['data_label'] + suffix, 'through_date': row['through_date'], 'stale': stale}


def daily_chart_rows(db, label, days):
    from services.incremental_sync import active_gsc_rows
    rows = active_gsc_rows(db, label, days)
    if rows is None:
        from services.dashboard_metrics import load_gsc_dashboard_metrics, VALID_SOURCES
        return load_gsc_dashboard_metrics(db, label, days)['daily_rows'] if label in VALID_SOURCES else []
    grouped = {}
    for row in rows:
        day = grouped.setdefault(row['metric_date'], {'metric_date': row['metric_date'], 'clicks': 0, 'impressions': 0, 'position_sum': 0})
        day['clicks'] += row['clicks']
        day['impressions'] += row['impressions']
        day['position_sum'] += row['average_position'] * row['impressions']
    return [dict(metric_date=day['metric_date'], clicks=day['clicks'], impressions=day['impressions'],
                 ctr=day['clicks']/day['impressions'] if day['impressions'] else 0,
                 average_position=day['position_sum']/day['impressions'] if day['impressions'] else 0)
            for _, day in sorted(grouped.items())]


def top10_keyword_count(db, label, days):
    from services.incremental_sync import active_gsc_rows
    rows = active_gsc_rows(db, label, days)
    if rows is None:
        from services.dashboard_metrics import load_gsc_dashboard_metrics, VALID_SOURCES
        return load_gsc_dashboard_metrics(db, label, days)['top10_count'] if label in VALID_SOURCES else None
    keywords = {}
    for row in rows:
        item = keywords.setdefault(row['query'], [0, 0])
        item[0] += row['impressions']
        item[1] += row['impressions'] * row['average_position']
    return sum(impressions > 0 and position_sum / impressions <= 10 for impressions, position_sum in keywords.values())
