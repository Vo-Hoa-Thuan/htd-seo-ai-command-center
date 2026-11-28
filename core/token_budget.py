"""
HTD SEO AI Command Center — Token & API Cost Budget Manager.
Theo dõi token usage, chi phí và giới hạn ngân sách hằng ngày.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.db import db_manager, utc_now_iso
from core.logging_utils import get_logger

logger = get_logger("token_budget")

# Cấu hình ngân sách mặc định (có thể override trong .env)
DAILY_TOKEN_BUDGET = int(os.getenv("DAILY_TOKEN_BUDGET", "500000"))
DAILY_API_COST_LIMIT_USD = float(os.getenv("DAILY_API_COST_LIMIT", "5.0"))
MAX_QA_REVISIONS = int(os.getenv("MAX_QA_REVISIONS", "3"))
MAX_CONCURRENT_JOBS = int(os.getenv("MAX_CONCURRENT_JOBS", "3"))


class TokenBudgetManager:
    """Theo dõi và kiểm soát chi phí token/API hằng ngày."""

    def __init__(self):
        self.db = db_manager

    def get_today_usage(self) -> Dict[str, Any]:
        """Lấy tổng token và chi phí trong ngày hôm nay."""
        row = self.db.fetch_one(
            """
            SELECT
                SUM(total_tokens) as tokens,
                SUM(cost_usd) as cost_usd,
                COUNT(*) as api_calls
            FROM token_usage_log
            WHERE SUBSTR(created_at, 1, 10) = strftime('%Y-%m-%d', 'now')
               OR DATE(created_at) = DATE('now')
            """
        ) or {}

        tokens_used = int(row.get("tokens") or 0)
        cost_used = float(row.get("cost_usd") or 0.0)

        return {
            "tokens_used": tokens_used,
            "token_budget": DAILY_TOKEN_BUDGET,
            "token_remaining": max(0, DAILY_TOKEN_BUDGET - tokens_used),
            "token_percent": min(100, round(tokens_used / max(1, DAILY_TOKEN_BUDGET) * 100, 1)),
            "cost_usd": cost_used,
            "cost_limit_usd": DAILY_API_COST_LIMIT_USD,
            "cost_remaining_usd": max(0.0, DAILY_API_COST_LIMIT_USD - cost_used),
            "api_calls": int(row.get("api_calls") or 0),
            "budget_exceeded": tokens_used >= DAILY_TOKEN_BUDGET or cost_used >= DAILY_API_COST_LIMIT_USD,
        }

    def can_proceed(self, estimated_tokens: int = 1000) -> bool:
        """Kiểm tra xem có đủ ngân sách để thực hiện tác vụ không."""
        usage = self.get_today_usage()
        if usage["budget_exceeded"]:
            logger.warning(
                "Ngân sách token/chi phí hôm nay đã vượt. Tokens: %d/%d, Cost: $%.4f/$%.2f",
                usage["tokens_used"], DAILY_TOKEN_BUDGET,
                usage["cost_usd"], DAILY_API_COST_LIMIT_USD,
            )
            return False
        if usage["tokens_used"] + estimated_tokens > DAILY_TOKEN_BUDGET:
            logger.warning(
                "Tác vụ cần %d tokens sẽ vượt ngân sách (%d còn lại)",
                estimated_tokens, usage["token_remaining"],
            )
            return False
        return True

    def log_usage(
        self,
        module: str,
        model_name: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float = 0.0,
        job_id: str = "",
    ) -> None:
        """Ghi nhận token usage vào database."""
        total = prompt_tokens + completion_tokens
        self.db.execute(
            """
            INSERT INTO token_usage_log (
                job_id, module, model_name,
                prompt_tokens, completion_tokens, total_tokens,
                cost_usd, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, module, model_name, prompt_tokens, completion_tokens, total, cost_usd, utc_now_iso()),
        )
        logger.debug(
            "Token usage ghi nhận: module=%s, model=%s, tokens=%d, cost=$%.6f",
            module, model_name, total, cost_usd,
        )

    def get_usage_by_module(self, days: int = 7) -> List[Dict[str, Any]]:
        """Báo cáo chi phí theo module trong N ngày gần nhất."""
        return self.db.fetch_all(
            """
            SELECT module, model_name,
                   SUM(total_tokens) as tokens,
                   SUM(cost_usd) as cost_usd,
                   COUNT(*) as api_calls
            FROM token_usage_log
            WHERE DATE(created_at) >= DATE('now', '-' || ? || ' day')
            GROUP BY module, model_name
            ORDER BY cost_usd DESC
            """,
            (days,),
        )


token_budget = TokenBudgetManager()
