"""Validation shared by aggregate Google reporting windows."""
from datetime import date


def validate_window(start_date, end_date):
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end:
        raise ValueError("Reporting start date must not be after end date")


def prevent_label_collision(conn, table, label, start, end):
    # Current schema keys omit data_label: do not overwrite another source silently.
    row = conn.execute(f"SELECT 1 FROM {table} WHERE date_range_start = ? AND date_range_end = ? AND data_label != ? LIMIT 1", (start, end, label)).fetchone()
    if row:
        raise ValueError("Data label collision; preserve the existing dataset and select a separate reporting window")
