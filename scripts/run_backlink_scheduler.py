"""Explicit local Backlink tick. Does not install Windows scheduled tasks."""
import argparse
import os
import time

from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_campaign import CampaignWorkflow
from services.backlink_discovery import BacklinkDiscovery


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="Run the local scheduler until interrupted")
    parser.add_argument("--interval", type=int, default=45)
    args = parser.parse_args()
    if not 15 <= args.interval <= 300:
        parser.error("--interval must be between 15 and 300 seconds")
    if os.getenv("HTD_BACKLINK_LOCAL_PERSISTENT") != "1":
        parser.error("Enable the isolated LOCAL_PERSISTENT Backlink store explicitly")
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase())
    workflow = CampaignWorkflow(engine)
    try:
        while True:
            planned = workflow.tick()
            processed = workflow.run_ready(limit=6)
            print(f"LOCAL added={len(planned)} handled={len(processed)}", flush=True)
            if not args.watch:
                return
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return
    finally:
        engine.close()


if __name__ == "__main__":
    main()
