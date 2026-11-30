"""Shared timing rules for HTD periodic jobs and local Backlink monitoring."""
from datetime import UTC, datetime, timedelta


def next_schedule_time(last_run: datetime | str, interval: timedelta) -> datetime:
    if isinstance(last_run, str):
        last_run = datetime.fromisoformat(last_run.replace(" UTC", "+00:00"))
    if last_run.tzinfo is None:
        last_run = last_run.replace(tzinfo=UTC)
    return last_run + interval
