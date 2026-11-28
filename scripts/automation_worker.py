"""Windows Task Scheduler entry point. Restore persisted intent; never Start All.

Use --restore (default). --run-seconds bounds a maintenance run. Ctrl+C/SIGTERM
shuts down local threads while preserving SQLite intent for the next restart.
"""
import argparse
import math
from pathlib import Path
import signal
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def run_worker(db, worker, scheduler, stop, run_seconds=None):
    from core.automation_runtime import restore_automation, RuntimeStore
    if run_seconds is not None and (not math.isfinite(run_seconds) or run_seconds<=0):raise ValueError('INVALID_RUN_DURATION')
    if stop.is_set():return 0
    if not restore_automation(db, worker, scheduler):
        return 0
    started = time.monotonic()
    try:
        while not stop.wait(.25):
            state = RuntimeStore(db).state()
            if not state or state["mode"] == "STOPPED":
                break
            if worker._worker_thread is None or not worker._worker_thread.is_alive() or (state["scheduler_enabled"] and (scheduler._scheduler_thread is None or not scheduler._scheduler_thread.is_alive())):
                restore_automation(db, worker, scheduler)
            if run_seconds is not None and time.monotonic()-started >= run_seconds:
                break
    finally:
        scheduler.stop_background_scheduler()
        worker.stop_worker()
    return 0


def run_service(db, worker, scheduler, stop, run_seconds=None):
    """Stay available while STOPPED; only restore persisted user intent.

    A cloud process can remain alive without starting work. Resume through the
    UI takes effect without restarting its container; SIGTERM exits promptly.
    """
    if run_seconds is not None and (not math.isfinite(run_seconds) or run_seconds<=0):raise ValueError('INVALID_RUN_DURATION')
    started = time.monotonic()
    while not stop.is_set():
        remaining = None if run_seconds is None else run_seconds - (time.monotonic() - started)
        if remaining is not None and remaining <= 0: break
        run_worker(db, worker, scheduler, stop, run_seconds=remaining)
        remaining = None if run_seconds is None else run_seconds - (time.monotonic() - started)
        if remaining is not None and remaining <= 0: break
        if stop.wait(min(1.0, remaining) if remaining is not None else 1.0): break
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restore', action='store_true', help='Restore SQLite state without creating a workflow')
    parser.add_argument('--service', action='store_true', help='Stay available on cloud while stopped; never Start All')
    parser.add_argument('--run-seconds', type=float)
    args = parser.parse_args(argv)
    if args.run_seconds is not None and (not math.isfinite(args.run_seconds) or args.run_seconds <= 0):
        parser.error('run-seconds must be positive')
    from core.db import db_manager
    from core.orchestrator import orchestrator
    from core.scheduler import scheduler
    db_manager.init_db()
    stop = threading.Event()
    for event in (signal.SIGINT, signal.SIGTERM):
        signal.signal(event, lambda *_: stop.set())
    runner = run_service if args.service else run_worker
    return runner(db_manager, orchestrator, scheduler, stop, args.run_seconds)


if __name__ == '__main__':
    raise SystemExit(main())
