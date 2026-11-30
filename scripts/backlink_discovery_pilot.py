"""Prepare, approve and execute exactly scoped discovery and verification pilots."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import json
import os
from pathlib import Path
from time import time


def workspace(tavily=False):
    return Path.home() / "AppData" / "Local" / "HTDBacklink" / ("discovery-tavily" if tavily else "discovery")


def bootstrap(path):
    app_db = path / "isolated-app.sqlite3"
    env = {
        "HTD_BACKLINK_PILOT_ISOLATED": "1", "HTD_BACKLINK_LOCAL_PERSISTENT": "0",
        "SQLITE_PATH": str(app_db), "DATABASE_URL": "sqlite:///" + app_db.as_posix(),
        "WP_READ_ONLY_MODE": "true", "ALLOW_AUTOPUBLISH": "false",
        "ALLOW_AUTO_OUTREACH": "false", "ALLOW_PAID_API": "false",
    }
    os.environ.update(env)


def load_manifest(path, pilot_id):
    import re
    from core.backlink_discovery_scope import DiscoveryPlan, stable_json
    from core.backlink_storage import _check_path
    from core.backlink_win32 import pin
    from services.backlink_live_discovery import source_plan

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pilot_id):
        raise ValueError("INVALID_DISCOVERY_PILOT_ID")
    file = path / f"{pilot_id}.json"
    with ExitStack() as stack:
        for folder in reversed(file.parents):
            stack.enter_context(pin(folder, directory=True))
        _check_path(file)
        _, identity = stack.enter_context(pin(file, deny_write=True))
        stat = file.stat()
        if (stat.st_dev, stat.st_ino) != identity or stat.st_size > 64_000:
            raise PermissionError("DISCOVERY_MANIFEST_IDENTITY")
        manifest = json.loads(file.read_text(encoding="utf-8"))
    expected_sqlite = str(path / "data" / "backlink_local" / "backlinks.sqlite3")
    if (not isinstance(manifest, dict) or set(manifest) != {"plan", "sqlite", "database_identity", "approval_hash"}
            or not isinstance(manifest["plan"], dict) or manifest["sqlite"] != expected_sqlite
            or not isinstance(manifest["approval_hash"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", manifest["approval_hash"])
            or not isinstance(manifest["database_identity"], dict)
            or set(manifest["database_identity"]) != {"dev", "ino"}
            or any(type(value) is not int for value in manifest["database_identity"].values())):
        raise ValueError("INVALID_DISCOVERY_MANIFEST")
    if manifest["plan"]["stage"] == "SEARCH_DISCOVERY":
        scope = DiscoveryPlan.from_manifest(manifest["plan"])
        plan = scope.ledger_plan()
    else:
        scope = manifest["plan"]
        plan, pairs = source_plan(scope["name"], scope["pairs"], scope["expires"])
        if stable_json(scope) != stable_json(_source_manifest(scope["name"], plan, pairs)):
            raise ValueError("VERIFICATION_MANIFEST_CHANGED")
    if plan.id != pilot_id or plan.mode != "LIVE":
        raise ValueError("DISCOVERY_MANIFEST_CHANGED")
    return manifest, plan, scope


def _source_manifest(name, plan, pairs):
    return {"stage": "BACKLINK_VERIFICATION", "name": name, "pairs": pairs, "expires": plan.expires,
            "id": plan.id, "allowlist": plan.urls, "robots": plan.robots, "limits": asdict(plan.limits)}


def approval_status(path, manifest, plan):
    """Read the same file binding and grant as the execution gate, without SQLite writes."""
    from core.backlink_pilot import bound_approval_hash
    from core.backlink_storage import LocalBacklinkDatabase

    with LocalBacklinkDatabase.read_existing(path) as (conn, stat):
        nonce = conn.execute("SELECT nonce FROM backlink_pilot_store WHERE id=1").fetchone()
        digest = bound_approval_hash(plan, path.resolve(), stat, nonce[0]) if nonce else None
        if (digest != manifest["approval_hash"]
                or manifest["database_identity"] != {"dev": stat.st_dev, "ino": stat.st_ino}):
            return "PILOT_APPROVAL_MISMATCH"
        if plan.expires <= time():
            return "PILOT_APPROVAL_EXPIRED"
        grant = conn.execute("SELECT approval_hash,binding,stopped FROM backlink_pilots WHERE id=?",
                             (plan.id,)).fetchone()
        if grant is None:
            return "PILOT_APPROVAL_REQUIRED"
        if grant["approval_hash"] != digest or grant["binding"] != plan.serialized():
            return "PILOT_APPROVAL_MISMATCH"
        return grant["stopped"] or "APPROVED"


def require_manifest_binding(entry, plan, ledger):
    from core.backlink_pilot import PilotError

    stat = ledger.db.db_path.stat()
    if (entry["approval_hash"] != ledger.approval_hash(plan) or entry["sqlite"] != str(ledger.db.db_path)
            or entry["database_identity"] != {"dev": stat.st_dev, "ino": stat.st_ino}):
        raise PilotError("PILOT_APPROVAL_MISMATCH")
    return entry["approval_hash"]


def execute_manifest(path, pilot_id, ledger):
    from core.backlink_discovery_scope import DiscoveryPlan
    from services.backlink_live_discovery import DiscoveryRunner, source_observations, verify_sources

    entry, plan, scope = load_manifest(path, pilot_id)
    require_manifest_binding(entry, plan, ledger)
    if type(scope) is DiscoveryPlan:
        return DiscoveryRunner(ledger).run(scope)
    verify_sources(ledger, scope["name"], scope["pairs"], scope["expires"])
    rows = source_observations(path, pilot_id=pilot_id)
    return {"verified": sum(row["classification"] == "VERIFIED_BACKLINK" for row in rows),
            "observed": len(rows), "not_observed": len(scope["pairs"]) - len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(required=True, dest="action")
    prepare = action.add_parser("prepare")
    prepare.add_argument("id")
    prepare.add_argument("--provider", choices=("SEARXNG", "OSM", "BRAVE", "TAVILY"), default="SEARXNG")
    prepare.add_argument("--endpoint")
    prepare.add_argument("--campaign", choices=("camera", "android"), default="camera")
    prepare.add_argument("--query", action="append", default=[])
    prepare.add_argument("--engine", action="append", default=[])
    prepare.add_argument("--bbox", nargs=4, type=float)
    prepare.add_argument("--profile", choices=("PILOT", "EXPANDED"), default="PILOT")
    prepare.add_argument("--expires", type=int)
    prepare.add_argument("--minimum-score", type=int, default=0)
    source = action.add_parser("prepare-source")
    source.add_argument("name")
    source.add_argument("pairs_file", type=Path)
    source.add_argument("--expires", type=int)
    for cmd in ("approve", "run", "stop", "status"):
        p = action.add_parser(cmd)
        p.add_argument("id")
        if cmd in ("approve", "stop"):
            p.add_argument("--reviewer", required=True)
            p.add_argument("--hash", required=True)
    action.add_parser("dashboard").add_argument("--tavily", action="store_true")
    args = parser.parse_args()
    include_tavily = (getattr(args, "provider", "") == "TAVILY" or getattr(args, "tavily", False)
                      or getattr(args, "id", "").startswith("htd-tavily-"))
    path = workspace(include_tavily)
    if args.action in ("prepare", "prepare-source"):
        path.mkdir(parents=True, exist_ok=True)
    bootstrap(path)
    if args.action in ("run", "dashboard"):
        os.environ["ALLOW_EXTERNAL_CRAWL"] = "true"
    if args.action == "dashboard":
        from scripts.run_app import main as run_app
        return run_app(["--server.address=127.0.0.1", "--browser.gatherUsageStats=false"])

    from connectors.backlink_live_provider import provider_ready, tavily_key, tavily_key_identity
    from core.backlink_discovery_scope import DiscoveryLimits, DiscoveryPlan, ENDPOINTS, PROFILES
    from core.backlink_pilot import PilotError, PilotLedger
    from services.backlink_evidence import ANDROID, CAMERA
    from services.backlink_live_discovery import expanded_queries, source_plan
    from services.backlink_publication import Operator

    try:
        if args.action in ("prepare", "prepare-source"):
            now = int(time())
            expires = args.expires if args.expires is not None else now + 86400
            if not now < expires <= now + 86400:
                raise ValueError("DISCOVERY_APPROVAL_EXPIRY_OUT_OF_RANGE")
            if args.action == "prepare":
                campaign = CAMERA if args.campaign == "camera" else ANDROID
                qn, per_query, raw_count, urls, domains, pages = PROFILES[args.profile]
                if args.provider == "OSM":
                    queries = tuple(args.query)
                    requests, pages = 1, 1
                else:
                    intents = {"REVIEW", "INSTALLATION", "GARAGE", "BRAND_MENTION", "EDITORIAL"}
                    queries = tuple(args.query or [
                        row["query"] for row in expanded_queries(campaign) if row["intent"] in intents])
                    requests = len(queries) * pages
                limits = DiscoveryLimits(qn, per_query, raw_count, urls, domains, requests,
                                         1_000_000, min(20_000_000, requests * 1_000_000), 300,
                                         args.minimum_score, requests * 5000 if args.provider == "BRAVE" else 0)
                endpoint = args.endpoint or (os.getenv("HTD_SEARXNG_ENDPOINT", "http://127.0.0.1:8888/search")
                                             if args.provider == "SEARXNG" else ENDPOINTS[args.provider])
                credential, credits = "", 0
                if args.provider == "TAVILY":
                    if not args.id.startswith("htd-tavily-"):
                        raise ValueError("TAVILY_ID_PREFIX_REQUIRED")
                    try:
                        credential = tavily_key_identity(tavily_key())
                    except PilotError:
                        credential = "PENDING"
                    credits = requests
                elif include_tavily:
                    raise ValueError("TAVILY_ISOLATED_STORE_REQUIRED")
                scope = DiscoveryPlan(args.id, args.provider, endpoint, campaign, queries, expires, limits,
                                      pages, tuple(args.engine), tuple(args.bbox or ()),
                                      credential_id=credential, credit_limit=credits)
                plan, public = scope.ledger_plan(), scope.manifest()
            else:
                if args.pairs_file.stat().st_size > 32_000:
                    raise ValueError("VERIFICATION_INPUT_TOO_LARGE")
                rows = json.loads(args.pairs_file.read_text(encoding="utf-8"))
                if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
                    raise ValueError("INVALID_VERIFICATION_BATCH")
                plan, pairs = source_plan(args.name, [(r["source_url"], r["target_url"]) for r in rows], expires)
                public = _source_manifest(args.name, plan, pairs)
            ledger = PilotLedger(path)
            result = {"plan": public, "approval_hash": ledger.approval_hash(plan),
                      "sqlite": str(ledger.db.db_path), "database_identity": {
                          "dev": ledger.db.db_path.stat().st_dev, "ino": ledger.db.db_path.stat().st_ino}}
            with ledger.db._hold_paths(read_only=True):
                with (path / f"{plan.id}.json").open("x", encoding="utf-8", newline="\n") as out:
                    json.dump(result, out, ensure_ascii=False, indent=2)
        else:
            entry, plan, scope = load_manifest(path, args.id)
            ledger = PilotLedger(path)
            digest = require_manifest_binding(entry, plan, ledger)
            if args.action in ("approve", "stop"):
                if args.hash != digest:
                    raise PilotError("PILOT_APPROVAL_MISMATCH")
                from connectors.backlink_sources import evidence_text
                if evidence_text(args.reviewer) != args.reviewer:
                    raise PilotError("INVALID_DISCOVERY_REVIEWER")
                actor = Operator(args.reviewer, "REVIEWER")
                if args.action == "approve":
                    if type(scope) is DiscoveryPlan and scope.provider == "TAVILY":
                        provider_ready(scope)
                    ledger.approve(plan, actor=actor, expected_hash=digest, confirmed=True)
                else:
                    ledger.stop(plan, actor=actor, confirmed=True)
                result = ledger.status(plan)
            elif args.action == "run":
                result = execute_manifest(path, args.id, ledger)
            else:
                result = ledger.status(plan)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        code = str(exc)
        if not code.isascii() or not code.replace("_", "").isalnum() or not code.isupper():
            code = "DISCOVERY_OPERATION_FAILED"
        print(json.dumps({"status": "BLOCKED", "reason": code}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result.get("status") == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
