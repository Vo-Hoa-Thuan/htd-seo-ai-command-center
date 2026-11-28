"""Altair Chart Builders for HTD SEO AI Command Center.
Colorful Premium SaaS analytics charts: modern color gradients, dual-metric timelines, and clear opportunity breakdowns.
"""
from typing import Any
import pandas as pd
import altair as alt
from ui.theme import get_chart_palette


def build_gsc_time_series_chart(df_daily: pd.DataFrame, height: int = 280) -> alt.Chart:
    """Builds an elegant dual-line time series chart for Clicks (Blue) & Impressions (Violet)."""
    palette = get_chart_palette()
    
    df_plot = df_daily.copy()
    if not pd.api.types.is_datetime64_any_dtype(df_plot["metric_date"]):
        df_plot["metric_date"] = pd.to_datetime(df_plot["metric_date"])
        
    base = alt.Chart(df_plot).encode(
        x=alt.X(
            "metric_date:T",
            title="Thời gian (Ngày)",
            axis=alt.Axis(
                format="%d/%m",
                labelColor=palette["axis"],
                titleColor=palette["text"],
                titleFontWeight="bold",
                gridColor=palette["grid"],
            ),
        )
    )

    # Subtle area fill under clicks curve
    clicks_area = base.mark_area(
        opacity=0.12,
        color=palette["primary"],
    ).encode(
        y=alt.Y("clicks:Q", axis=None),
    )

    clicks_line = base.mark_line(
        color=palette["primary"],
        strokeWidth=3,
        point=alt.OverlayMarkDef(color=palette["primary"], size=45),
    ).encode(
        y=alt.Y(
            "clicks:Q",
            title="Số lượt click (Clicks)",
            axis=alt.Axis(
                titleColor=palette["primary"],
                labelColor=palette["axis"],
                titleFontWeight="bold",
                gridColor=palette["grid"],
            ),
        ),
        tooltip=[
            alt.Tooltip("metric_date:T", title="Ngày", format="%d/%m/%Y"),
            alt.Tooltip("clicks:Q", title="Clicks", format=","),
            alt.Tooltip("impressions:Q", title="Hiển thị", format=","),
            alt.Tooltip("ctr:Q", title="CTR", format=".2%"),
            alt.Tooltip("average_position:Q", title="Vị trí", format=".1f"),
        ],
    )

    impr_line = base.mark_line(
        color=palette["secondary"],
        strokeWidth=2.5,
        strokeDash=[4, 4],
        point=alt.OverlayMarkDef(color=palette["secondary"], size=35),
    ).encode(
        y=alt.Y(
            "impressions:Q",
            title="Lượt hiển thị (Impressions)",
            axis=alt.Axis(
                orient="right",
                titleColor=palette["secondary"],
                labelColor=palette["axis"],
                titleFontWeight="bold",
                grid=False,
            ),
        ),
    )

    chart = alt.layer(clicks_area, clicks_line, impr_line).resolve_scale(y="independent").properties(height=height)
    return chart



def build_opportunity_donut_chart(df_matches: pd.DataFrame, height: int = 260) -> alt.Chart:
    """Builds a vibrant donut chart showing Action Breakdown."""
    action_names = {
        "UPDATE": "Cần nâng cấp (UPDATE)",
        "MERGE_REVIEW": "Rà soát trùng (MERGE)",
        "NEW": "Viết mới (NEW)",
        "HOLD": "Tạm khóa (HOLD)",
        "TECH_FIX": "Sửa kỹ thuật (TECH_FIX)",
    }
    df_plot = df_matches.copy()
    df_plot["label"] = df_plot["recommended_action"].map(lambda x: action_names.get(x, x))

    chart = (
        alt.Chart(df_plot)
        .mark_arc(innerRadius=52, stroke="#FFFFFF", strokeWidth=2)
        .encode(
            theta=alt.Theta("cnt:Q", title="Số lượng"),
            color=alt.Color(
                "recommended_action:N",
                scale=alt.Scale(
                    domain=["UPDATE", "MERGE_REVIEW", "NEW", "HOLD", "TECH_FIX"],
                    range=["#2563EB", "#7C3AED", "#16A34A", "#D97706", "#0D9488"],
                ),
                legend=alt.Legend(
                    title="Nhóm hành động",
                    orient="bottom",
                    labelColor="#0F172A",
                    titleColor="#0F172A",
                    titleFontWeight="bold",
                ),
            ),
            tooltip=[
                alt.Tooltip("label:N", title="Hành động"),
                alt.Tooltip("cnt:Q", title="Số đề tài"),
            ],
        )
        .properties(height=height)
    )
    return chart
