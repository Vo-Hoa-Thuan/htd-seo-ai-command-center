"""Explainable SEO Opportunity Scorer (0–100 Internal Priority Score) for HTD SEO AI Command Center.
Strictly follows Section 11 & Section 15 Test #7:
- Computes 7 transparent score components:
  1. Position Opportunity (0–25): Highest for GSC position 4–10 and 11–20.
  2. Impression / Demand Opportunity (0–20): Based on GSC impressions when available.
  3. Commercial & Business Priority (0–20): Based on Master Priority P0/P1/P2 & Commercial Investigation intent.
  4. Content Gap & Cannibalization Urgency (0–15): Based on UPDATE/MERGE_REVIEW/NEW status.
  5. Technical Severity (0–10): Boosts priority when a high-value URL has fixable technical issues.
  6. Effort Efficiency (0–5): Quick-win updates score higher efficiency than from-scratch case studies.
  7. Evidence Confidence (0–5): Verified MASTER PRODUCT facts & existing URLs vs HOLD missing evidence.
- Never fabricates ranking probabilities or fake GSC numbers when GSC is missing; clearly labels `SNAPSHOT` vs `DEMO` vs `LIVE` and warns when GSC metrics are absent.
"""
import json
from typing import Any, Dict, List, Optional

from connectors.gsc import classify_position_bucket
from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.schemas import OpportunityScoreBreakdownDTO

logger = get_logger("opportunity_scorer")


class OpportunityScorerService:
    """Calculates explainable Opportunity Scores (0-100) for all matched keywords and URLs."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager

    def score_keyword_evidence(self,item):
        """Evidence-only extension. Missing components are None, not zero facts.

        Published priority is the weighted sum of observed components (0..100),
        with a separate coverage denominator. It is not ranking probability.
        """
        components={}
        def add(name,value,weight,reason,evidence):
            components[name]={'status':'KNOWN' if value is not None else 'UNKNOWN',
                'value':value,'weight':weight,'reason':reason,'evidence':evidence,
                'points':round(value*weight,2) if value is not None else None}
        m=item.get('metrics');fresh=item.get('metrics_fresh',False);known=m if fresh else None
        base=self.compute_score_for_item('P1',item['intent'],'UPDATE' if item['action']=='UPDATE' else 'NEW',
            known.get('position') if known else None,known.get('impressions') if known else None,
            known.get('ctr') if known else None)
        add('search_intent',None if item['intent']=='UNKNOWN' else (1 if 'Commercial' in item['intent'] or item['intent']=='Transactional' else .7),10,'Rule-classified intent; needs editorial confirmation',item['intent'])
        add('business_relevance',1 if item.get('scope_match') else None,15,'Exact configured category/query evidence',item.get('pillar'))
        add('gsc_evidence',min(1,known['impressions']/1000) if known else None,15,'Observed GSC impressions, not search volume',item.get('gsc_source'))
        add('current_position',base.position_opportunity/25 if known and known.get('position') is not None else None,10,'Existing scorer position bands over weighted GSC average',known)
        trend=item.get('impression_trend')
        add('impression_trend',min(1,max(0,.5+trend/2)) if trend is not None else None,10,'Equal complete previous/current windows only',item.get('trend_evidence'))
        add('ctr_opportunity',1 if item.get('low_ctr') is True else .2 if item.get('low_ctr') is False else None,10,'Local screening threshold, not an industry CTR benchmark',known)
        gap=item.get('gap_status')
        add('content_gap',1 if gap in ('NO_MATCH_IN_CACHED_INVENTORY','RANKING_URL_INTENT_GAP') else .6 if gap=='EXISTING_MATCH' else None,10,'Cached inventory coverage, not proof of absence on the live site',{'status':gap,'matching_urls':item.get('matches'),'ranking_urls':item.get('ranking_urls')})
        serp=item.get('serp')
        add('competition_evidence',.5 if serp and serp.get('results') else None,5,'Verified fresh provider results available; no invented keyword difficulty',serp)
        add('internal_linking',min(1,item['link_count']/3) if item.get('links_verified') else None,5,'Validated cached endpoints with proposed context',item.get('link_count'))
        conversion=item.get('conversion')
        add('conversion_relevance',min(1,conversion['key_events']/conversion['sessions']*5) if conversion and conversion['sessions']>0 else None,10,'Observed organic landing-page key events, not keyword attribution',conversion)
        points=sum(c['points'] for c in components.values() if c['points'] is not None)
        coverage=sum(c['weight'] for c in components.values() if c['value'] is not None)
        return {'score':round(points,1) if coverage else None,'scale':100,'evidence_coverage_percent':coverage,
            'components':components,'interpretation':'Internal prioritization hypothesis; UNKNOWN adds no measured evidence, never a Top-3 guarantee'}

    def compute_score_for_item(
        self,
        priority: str,
        search_intent: str,
        recommended_action: str,
        gsc_avg_position: Optional[float] = None,
        gsc_impressions: Optional[int] = None,
        gsc_ctr: Optional[float] = None,
        has_tech_issue: bool = False,
        data_label: str = "SNAPSHOT",
    ) -> OpportunityScoreBreakdownDTO:
        """Compute transparent 0-100 internal prioritization score with full component explanation."""
        notes: List[str] = []

        # 1. Position Opportunity (0 - 25 pts)
        pos_score = 0.0
        if gsc_avg_position is not None and gsc_avg_position > 0:
            bucket = classify_position_bucket(gsc_avg_position)
            if bucket == "4-10":
                pos_score = 25.0
                notes.append(f"Vị trí trung bình {gsc_avg_position:.1f} (Nhóm 4-10 sát Top 3: +25đ)")
            elif bucket == "11-20":
                pos_score = 21.0
                notes.append(f"Vị trí trung bình {gsc_avg_position:.1f} (Nhóm 11-20 trang 2 dễ bứt phá lên trang 1: +21đ)")
            elif bucket == "1-3":
                pos_score = 12.0 if (gsc_ctr is not None and gsc_ctr < 0.08) else 8.0
                notes.append(f"Vị trí {gsc_avg_position:.1f} (Đã ở nhóm 1-3, tối ưu CTR/duy trì: +{pos_score}đ)")
            elif bucket == "21-30":
                pos_score = 14.0
                notes.append(f"Vị trí {gsc_avg_position:.1f} (Nhóm 21-30: +14đ)")
            else:
                pos_score = 6.0
        else:
            notes.append("Chưa có dữ liệu vị trí GSC cho mục này (0đ Position; cần kết nối GSC để đo thứ hạng thực)")

        # 2. Impression Opportunity (0 - 20 pts)
        imp_score = 0.0
        if gsc_impressions is not None and gsc_impressions > 0:
            if gsc_impressions >= 2500:
                imp_score = 20.0
            elif gsc_impressions >= 1000:
                imp_score = 16.0
            elif gsc_impressions >= 300:
                imp_score = 12.0
            else:
                imp_score = 6.0
            notes.append(f"Impressions GSC = {gsc_impressions} (+{imp_score}đ)")
        else:
            notes.append("Chưa có dữ liệu Impressions GSC (0đ Impression)")

        # 3. Commercial & Business Priority (0 - 20 pts)
        comm_score = 10.0
        if priority == "P0":
            comm_score = 14.0
        elif priority == "P1":
            comm_score = 10.0
        else:
            comm_score = 5.0

        if "Commercial" in search_intent:
            comm_score += 6.0
        elif "Troubleshooting" in search_intent or "Informational" in search_intent:
            comm_score += 4.0
        comm_score = min(20.0, comm_score)
        notes.append(f"Độ ưu tiên {priority} & Intent '{search_intent}' (+{comm_score}đ)")

        # 4. Content Gap & Action Urgency (0 - 15 pts)
        gap_score = 0.0
        if recommended_action == "UPDATE":
            gap_score = 15.0
            notes.append("Đã có URL đúng intent cần UPDATE tối ưu sâu (+15đ)")
        elif recommended_action == "MERGE_REVIEW":
            gap_score = 14.0
            notes.append("Cần xử lý nguy cơ trùng lặp/cannibalization nhiều URL (+14đ)")
        elif recommended_action == "TECH_FIX":
            gap_score = 15.0
            notes.append("Cần sửa lỗi kỹ thuật chặn hiển thị (+15đ)")
        elif recommended_action == "NEW":
            gap_score = 12.0
            notes.append("Content Gap: Chưa có bài đúng intent trên website (+12đ)")
        elif recommended_action == "HOLD":
            gap_score = 2.0
            notes.append("Đang HOLD do thiếu tư liệu ca lắp đặt/sự kiện thật (+2đ)")

        # 5. Technical Severity (0 - 10 pts)
        tech_score = 10.0 if (has_tech_issue or recommended_action == "TECH_FIX") else 4.0

        # 6. Effort Efficiency (0 - 5 pts)
        if recommended_action in ("UPDATE", "TECH_FIX"):
            effort_score = 5.0
        elif recommended_action in ("NEW", "MERGE_REVIEW"):
            effort_score = 3.5
        else:
            effort_score = 1.0

        # 7. Evidence Confidence (0 - 5 pts)
        if recommended_action == "HOLD":
            ev_score = 0.0
        elif gsc_impressions is not None and gsc_impressions > 0:
            ev_score = 5.0
        else:
            ev_score = 3.5

        total = round(
            min(100.0, pos_score + imp_score + comm_score + gap_score + tech_score + effort_score + ev_score),
            1,
        )
        if recommended_action == "HOLD":
            total = min(total, 25.0)

        explanation = (
            f"[{data_label}] Điểm ưu tiên nội bộ = {total}/100 ({'; '.join(notes)}). "
            "Lưu ý: Đây là điểm ưu tiên công việc nội bộ, KHÔNG phải xác suất lên Top Google."
        )

        return OpportunityScoreBreakdownDTO(
            position_opportunity=pos_score,
            impression_opportunity=imp_score,
            commercial_relevance=comm_score,
            content_gap_score=gap_score,
            technical_severity=tech_score,
            effort_adjustment=effort_score,
            evidence_confidence=ev_score,
            total_score=total,
            data_source_label=data_label,
            explanation=explanation,
        )

    def build_all_opportunities(self) -> Dict[str, Any]:
        """Calculate and persist Opportunity Scores for all 117 matched topics."""
        query = """
            SELECT
                m.id AS master_id,
                m.stt,
                m.primary_keyword,
                m.wp_category,
                m.seo_cluster,
                m.search_intent,
                m.priority,
                km.recommended_action,
                km.primary_matched_url,
                km.cannibalization_risk
            FROM content_master m
            JOIN keyword_url_matches km ON m.stt = km.stt
            ORDER BY m.stt ASC
        """
        rows = self.db.fetch_all(query)

        # Lookup aggregated GSC metrics by page_url without double-counting overlapping date ranges or mixing LIVE/DEMO
        active_label_row = self.db.fetch_one(
            "SELECT MAX(data_label) as label FROM gsc_queries WHERE data_label = 'LIVE'"
        )
        target_label = active_label_row["label"] if (active_label_row and active_label_row.get("label")) else "DEMO"
        from services.incremental_sync import active_gsc_label
        target_label = active_gsc_label(self.db) or target_label

        # Query metrics using latest imported batch for target_label, weighted CTR & weighted position
        gsc_page_rows = self.db.fetch_all(
            """
            WITH latest_records AS (
                SELECT page_url, query, clicks, impressions, average_position, data_label,
                       ROW_NUMBER() OVER (PARTITION BY page_url, query ORDER BY imported_at DESC, id DESC) as rn
                FROM gsc_queries
                WHERE data_label = ?
            )
            SELECT
                page_url,
                SUM(clicks) AS clicks,
                SUM(impressions) AS impressions,
                CASE WHEN SUM(impressions) > 0 THEN CAST(SUM(clicks) AS REAL) / SUM(impressions) ELSE 0 END AS ctr,
                CASE WHEN SUM(impressions) > 0 THEN SUM(average_position * impressions) / SUM(impressions) ELSE AVG(average_position) END AS avg_pos,
                MAX(data_label) AS data_label
            FROM latest_records
            WHERE rn = 1
            GROUP BY page_url
            """,
            (target_label,)
        )
        from services.incremental_sync import active_gsc_rows, gsc_pages
        canonical = active_gsc_rows(self.db, target_label)
        if canonical is not None:
            gsc_page_rows = [{**r, "data_label": target_label} for r in gsc_pages(canonical)]
        gsc_by_url = {r["page_url"]: r for r in gsc_page_rows}

        issue_rows = self.db.fetch_all("SELECT DISTINCT page_url FROM crawl_issues WHERE severity IN ('Critical', 'High')")
        urls_with_issues = {r["page_url"] for r in issue_rows}

        now_str = utc_now_iso()
        count = 0

        with self.db.connect() as conn:
            conn.execute("DELETE FROM opportunities")
            for r in rows:
                url = r["primary_matched_url"] or f"https://htd.net.vn/[NEW-SLUG-STT-{r['stt']}]/"
                gsc_info = gsc_by_url.get(r["primary_matched_url"] or "")
                has_gsc = gsc_info is not None

                avg_pos = float(gsc_info["avg_pos"]) if has_gsc else None
                impr = int(gsc_info["impressions"]) if has_gsc else None
                ctr = float(gsc_info["ctr"]) if has_gsc else None
                d_label = str(gsc_info["data_label"]) if has_gsc else "SNAPSHOT_NO_GSC"

                breakdown = self.compute_score_for_item(
                    priority=r["priority"],
                    search_intent=r["search_intent"],
                    recommended_action=r["recommended_action"],
                    gsc_avg_position=avg_pos,
                    gsc_impressions=impr,
                    gsc_ctr=ctr,
                    has_tech_issue=(r["primary_matched_url"] in urls_with_issues),
                    data_label=d_label,
                )

                pos_bucket = classify_position_bucket(avg_pos) if avg_pos else "NO_GSC_DATA"
                if breakdown.total_score >= 70:
                    impact = "High"
                elif breakdown.total_score >= 45:
                    impact = "Medium"
                else:
                    impact = "Low"

                conf_level = "High" if has_gsc else ("Low (HOLD)" if r["recommended_action"] == "HOLD" else "Medium (Snapshot)")
                effort = (
                    "S (1-2 giờ)"
                    if r["recommended_action"] in ("TECH_FIX", "HOLD")
                    else ("M (2-3 giờ)" if r["recommended_action"] == "UPDATE" else "L (3-5 giờ)")
                )

                conn.execute(
                    """
                    INSERT INTO opportunities (
                        website_id, master_id, stt, target_keyword, target_url,
                        recommended_action, priority_tier, cluster, position_bucket,
                        opportunity_score, score_breakdown_json, expected_impact,
                        confidence_level, effort_estimate, data_source_label,
                        explanation, created_at
                    )
                    VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["master_id"],
                        r["stt"],
                        r["primary_keyword"],
                        url,
                        r["recommended_action"],
                        r["priority"],
                        r["seo_cluster"],
                        pos_bucket,
                        breakdown.total_score,
                        breakdown.to_json_str(),
                        impact,
                        conf_level,
                        effort,
                        d_label,
                        breakdown.explanation,
                        now_str,
                    ),
                )
                count += 1

        return {"status": "SUCCESS", "opportunities_scored": count}
