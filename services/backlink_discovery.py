"""Backlink discovery, verification and gap analysis over scoped local evidence."""
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from connectors.backlink_http import FetchError
from connectors.backlink_providers import fixture_http
from core.backlink_schema import migrate_fixture
from core.backlink_storage import LocalBacklinkDatabase, hold_fixture_path
from core.backlink_urls import normalize_external_url, safe_url_record
from core.db import DatabaseManager
from services.backlink_evidence import (
    MAX_ROWS,
    automotive_signal,
    classify,
    extract_external_links,
    hostname,
    htd_target,
    is_htd_host,
    keyword_key,
    plain,
)

_CACHE_SECONDS = 900
_MAX_CHECKS = 25


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _id(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


class BacklinkDiscovery:
    """Use a session fixture or an explicit local-only persistent store."""

    def __init__(self, *, now=None, local_db: LocalBacklinkDatabase | None = None):
        if local_db is not None and not isinstance(local_db, LocalBacklinkDatabase):
            raise TypeError("BACKLINK_LOCAL_ADAPTER_REQUIRED")
        self.now = now or (lambda: datetime.now(UTC))
        self._directory = None
        self.storage_mode = "LOCAL_PERSISTENT" if local_db is not None else "FIXTURE"
        if local_db is not None:
            self.db = local_db
        else:
            self._directory = TemporaryDirectory(prefix="htd_backlink_")
            fixture = Path(self._directory.name) / "backlink-fixture.db"
            with hold_fixture_path(fixture):
                self.db = DatabaseManager(fixture)
                self.db.init_db()
                migrate_fixture(self.db)

    def close(self):
        if self._directory is not None:
            self._directory.cleanup()

    def _scope(self, keyword, target):
        keyword = keyword_key(keyword)
        if not keyword:
            raise ValueError("KEYWORD_REQUIRED")
        return keyword, htd_target(target)

    def _snapshot(self, value):
        return date.fromisoformat(value).isoformat() if value else self.now().date().isoformat()

    def _audit(self, conn, action, entity, details, status):
        conn.execute(
            """INSERT INTO audit_logs(actor, action_type, entity_type, entity_id, details_json, status, created_at)
               VALUES ('LOCAL_SESSION', ?, 'BACKLINK', ?, ?, ?, ?)""",
            (action, entity, _json(safe_url_record(details)), status, self.now().isoformat()),
        )

    def add_competitor(self, keyword, value, *, guard=None):
        key = keyword_key(keyword)
        if not key:
            raise ValueError("KEYWORD_REQUIRED")
        url = normalize_external_url(value if "://" in value else f"https://{value}")
        host = hostname(url)
        if is_htd_host(host):
            raise ValueError("COMPETITOR_MUST_DIFFER_FROM_HTD")
        with self.db.connect() as conn:
            if guard:
                conn.execute("BEGIN IMMEDIATE")
                guard(conn)
            conn.execute("INSERT OR IGNORE INTO backlink_domains(hostname) VALUES (?)", (host,))
            changed = conn.execute(
                "INSERT OR IGNORE INTO backlink_competitors VALUES (?, ?, ?, ?)",
                (key, host, url, self.now().isoformat()),
            ).rowcount
            if changed:
                self._audit(conn, "COMPETITOR_ADD", host, {"keyword": key}, "SAVED")
        return host

    def competitors(self, keyword):
        return safe_url_record(self.db.fetch_all(
            "SELECT hostname, scope_url FROM backlink_competitors WHERE keyword=? ORDER BY hostname",
            (keyword_key(keyword),),
        ))

    def remove_competitor(self, keyword, host):
        """Unlist the competitor for the keyword while retaining prior evidence."""
        key, host = keyword_key(keyword), hostname(host)
        with self.db.connect() as conn:
            changed = conn.execute(
                "DELETE FROM backlink_competitors WHERE keyword=? AND hostname=?", (key, host),
            ).rowcount
            if changed:
                self._audit(conn, "COMPETITOR_UNLIST", host, {"keyword": key}, "SAVED")
        return bool(changed)

    def _new_run(self, conn, key, *, kind, label, provider, keyword, target, competitor,
                 snapshot, status, evidence):
        provider = plain(provider, 80)
        evidence = safe_url_record(evidence)
        identity = _id([kind, label, provider, keyword, target, competitor, snapshot, key])
        changed = conn.execute(
            """INSERT INTO backlink_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO NOTHING""",
            (identity, kind, label, provider, keyword, target, competitor, snapshot, status,
             _json(evidence), self.now().isoformat()),
        ).rowcount
        if changed:
            self._audit(conn, kind, identity, {"label": label, "provider": provider}, status)
        return identity, changed

    def _record_claims(self, kind, keyword, target, competitor, snapshot, provider, claims, errors, guard):
        if provider.label not in {"IMPORTED", "FIXTURE", "BLOCKED"} or len(claims) > MAX_ROWS:
            raise ValueError("UNSUPPORTED_PROVIDER_OR_LIMIT")
        by_pair = {}
        for claim in claims:
            if any(url and normalize_external_url(url) != url for url in (claim.source, claim.target)):
                raise ValueError("UNSAFE_BACKLINK_CLAIM")
            if hostname(claim.domain) != claim.domain or (claim.source and hostname(claim.source) != claim.domain):
                raise ValueError("UNSAFE_BACKLINK_CLAIM")
            if any(plain(value) != value for value in (claim.anchor, claim.context)):
                raise ValueError("UNSAFE_BACKLINK_CLAIM")
            key = (claim.domain, claim.source, claim.target)
            by_pair.setdefault(key, set()).add(claim)
        evidence_rows = [
            sorted(variants, key=lambda c: (not c.anchor, not c.context, _json(asdict(c))))
            for _, variants in sorted(by_pair.items())
        ]
        normalized_input = [[asdict(c) for c in variants] for variants in evidence_rows]
        evidence = {"accepted": len(by_pair), "duplicates": len(claims) - len(by_pair),
                    "error_count": len(errors), "errors": errors[:20]}
        status = "BLOCKED" if provider.label == "BLOCKED" else ("READY" if by_pair else "DATA_NOT_AVAILABLE")
        with self.db.connect() as conn:
            if guard:
                conn.execute("BEGIN IMMEDIATE")
                guard(conn)
            run, changed = self._new_run(
                conn, [normalized_input, evidence],
                kind=kind, label=provider.label, provider=provider.name, keyword=keyword, target=target,
                competitor=competitor, snapshot=snapshot, status=status, evidence=evidence,
            )
            if changed:
                conn.executemany("INSERT OR IGNORE INTO backlink_domains VALUES (?)",
                                 ((variants[0].domain,) for variants in evidence_rows))
                for variants in evidence_rows:
                    representative = variants[0]
                    details = [{"anchor": c.anchor, "rel": c.rel, "context": c.context} for c in variants]
                    conn.execute(
                        "INSERT INTO backlink_claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (run, representative.domain, representative.source, representative.target, representative.anchor,
                         " ".join(representative.rel), representative.context,
                         classify(representative.domain, representative.context), _json(details)),
                    )
        return self.run(run)

    def discover(self, keyword, target, provider, *, snapshot=None, guard=None):
        keyword, target = self._scope(keyword, target)
        claims = provider.search(keyword)
        claims = [c for c in claims if not is_htd_host(c.domain)]
        return self._record_claims("DISCOVERY", keyword, target, "", self._snapshot(snapshot), provider, claims, [], guard)

    def import_backlinks(self, keyword, target, provider, *, competitor="", snapshot=None, guard=None):
        keyword, target = self._scope(keyword, target)
        scope = target
        if competitor:
            competitor = hostname(competitor)
            configured = {row["hostname"]: row["scope_url"] for row in self.competitors(keyword)}
            if competitor not in configured:
                raise ValueError("UNREGISTERED_COMPETITOR")
            scope = configured[competitor]
            if not scope:
                raise ValueError("UNSAFE_STORED_COMPETITOR")
        if provider.label == "BLOCKED":
            claims, errors = [], [{"reason": "PAID_API_BLOCKED"}]
        else:
            claims, errors = provider.backlinks(scope)
        valid = []
        for claim in claims:
            if claim.domain == hostname(scope) or (not competitor and is_htd_host(claim.domain)):
                errors.append({"reason": "INTERNAL_LINK"})
            elif claim.target and (hostname(claim.target) != competitor if competitor else claim.target != target):
                errors.append({"reason": "OUTSIDE_TARGET_SCOPE"})
            else:
                valid.append(claim)
        return self._record_claims("IMPORT", keyword, target, competitor, self._snapshot(snapshot), provider, valid,
                                   errors, guard)

    def run(self, run_id):
        row = self.db.fetch_one("SELECT * FROM backlink_runs WHERE id=?", (run_id,))
        if row:
            row["evidence"] = json.loads(row.pop("evidence_json"))
            safe = safe_url_record(row)
            if safe != row:
                safe["legacy_urls_hidden"] = True
            return safe
        return None

    def history(self, keyword, target):
        key, url = self._scope(keyword, target)
        return safe_url_record(self.db.fetch_all(
            """SELECT id, kind, label, provider, snapshot, status, created_at FROM backlink_runs
               WHERE keyword=? AND target=? AND kind!='VERIFY' ORDER BY rowid DESC LIMIT 100""",
            (key, url),
        ))

    def imports(self, keyword, target, *, competitor=""):
        key, url = self._scope(keyword, target)
        return safe_url_record(self.db.fetch_all(
            """SELECT id, label, provider, snapshot, status, created_at FROM backlink_runs
               WHERE kind='IMPORT' AND keyword=? AND target=? AND competitor=?
               ORDER BY created_at DESC LIMIT 100""", (key, url, competitor),
        ))

    def opportunities(self, run_id):
        run = self.run(run_id)
        if not run:
            raise ValueError("UNKNOWN_RUN")
        if run["kind"] == "GAP":
            return run["evidence"]["opportunities"]
        if run["kind"] not in {"IMPORT", "DISCOVERY"}:
            raise ValueError("INVALID_OPPORTUNITY_RUN")
        rows = self.db.fetch_all(
            """SELECT hostname, source_url, target_url, anchor, rel, category, context, variants_json
               FROM backlink_claims WHERE run_id=? ORDER BY hostname, source_url, target_url""", (run_id,),
        )
        output = []
        for row in rows:
            variants = json.loads(row.pop("variants_json"))
            safe_row, safe_variants = safe_url_record(row), safe_url_record(variants)
            hidden = safe_row != row or safe_variants != variants
            row, variants = safe_row, safe_variants
            result = dict(
                row, provider=run["provider"], label=run["label"], collected_at=run["created_at"],
                snapshot=run["snapshot"], suggested_target=run["target"], verification="UNVERIFIED",
                automotive_signal=automotive_signal(row["hostname"], row["context"]),
            )
            if len(variants) > 1:
                result["claim_variants"] = variants
            if hidden:
                result["legacy_urls_hidden"] = True
            # Cached fixture observations only attach to fixture claims. A mock result cannot verify imported data.
            if run["label"] == "FIXTURE" and row["source_url"]:
                observation = self._cached(row["source_url"], run["target"])
                if observation:
                    result["verification"] = observation["status"]
                    result["verification_label"] = "MOCK"
                    result["observed_at"] = datetime.fromtimestamp(observation["checked_epoch"], UTC).isoformat()
                    result["fetch_status"] = observation["http_status"]
                    result["fetch_reason"] = observation["reason"]
                    result["fetch_url"] = observation["final_url"]
                    result["mock_evidence"] = json.loads(observation["evidence_json"])
            output.append(result)
        return sorted(output, key=lambda row: not row["automotive_signal"])

    def _cached(self, source, target):
        if not source or not target:
            return None
        row = self.db.fetch_one(
            """SELECT o.* FROM backlink_observations o JOIN backlink_runs r ON r.id=o.run_id
               WHERE o.source_url=? AND o.target_url=? AND r.label='MOCK' AND o.checked_epoch>?
               ORDER BY o.checked_epoch DESC, r.created_at DESC LIMIT 1""",
            (source, target, int(self.now().timestamp()) - _CACHE_SECONDS),
        )
        if row:
            evidence = json.loads(row["evidence_json"])
            fields = {name: value for name, value in row.items() if name != "evidence_json"}
            if safe_url_record(fields) == fields and safe_url_record(evidence) == evidence:
                return row
        return None

    def verify_fixture(self, run_id, *, fetcher=None):
        run = self.run(run_id)
        if (not run or not run["target"] or run["label"] != "FIXTURE" or run["competitor"]
                or run["kind"] not in {"IMPORT", "DISCOVERY"}):
            raise PermissionError("ONLY_FIXTURE_CHECK_ALLOWED")
        fetcher = fetcher or fixture_http(run["target"])
        sources = sorted({row["source_url"] for row in self.opportunities(run_id) if row["source_url"]})
        results, cached, checked = [], 0, 0
        for source in sources:
            if self._cached(source, run["target"]):
                cached += 1
                continue
            if checked >= _MAX_CHECKS:
                break
            checked += 1
            try:
                response = fetcher.fetch(source)
                final_url = normalize_external_url(response.final_url)
                matches, usable = ([], False)
                if response.response.status == 200:
                    links, usable = extract_external_links(response.response.body, final_url)
                    matches = [link for link in links if link["target"] == run["target"]]
                status = "MATCHED_IN_MOCK" if matches else "ABSENT_IN_MOCK_HTML" if usable else "UNKNOWN"
                reason = "" if usable else "NO_VERIFIABLE_HTML"
                results.append((source, run["target"], final_url, status, reason, response.response.status,
                                _json({"links": matches[:30], "link_variants": len(matches), "redirects": response.redirects})))
            except (FetchError, ValueError) as exc:
                code = plain(str(exc), 80) if isinstance(exc, FetchError) else "INVALID_URL"
                results.append((source, run["target"], "", "BLOCKED" if code.endswith("BLOCKED") or code == "ROBOTS_DENIED"
                                else "UNKNOWN", code, None, "{}"))
        evidence = {"checked": checked, "cached": cached, "total_sources": len(sources)}
        if results:
            timestamp = int(self.now().timestamp())
            with self.db.connect() as conn:
                verification_id, inserted = self._new_run(
                    conn, [run_id, timestamp, results], kind="VERIFY", label="MOCK", provider="HTTP_MOCK",
                    keyword=run["keyword"], target=run["target"], competitor="", snapshot=run["snapshot"],
                    status="COMPLETED", evidence=evidence,
                )
                if inserted:
                    conn.executemany("INSERT INTO backlink_observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                     ((verification_id, *result, timestamp) for result in results))
        return dict(evidence, label="MOCK")

    def gap(self, keyword, target, competitor, own_run, competitor_run, *, guard=None):
        keyword, target = self._scope(keyword, target)
        competitor = hostname(competitor) if competitor else ""
        own = self.run(own_run)
        rival = self.run(competitor_run)
        hits = []
        sample = {}
        reason = "MISSING_COMPARABLE_DATASETS"
        label = "BLOCKED"
        if (
            own and rival and competitor and own["kind"] == rival["kind"] == "IMPORT"
            and own["keyword"] == rival["keyword"] == keyword and own["target"] == rival["target"] == target
            and own["competitor"] == "" and rival["competitor"] == competitor
            and own["label"] == rival["label"] in {"IMPORTED", "FIXTURE"}
            and own["snapshot"] == rival["snapshot"]
        ):
            label = own["label"]
            # Incomplete exports may establish candidates, but cannot establish a source/target pair for gap.
            own_rows = self.opportunities(own_run)
            own_pairs = [r for r in own_rows if r["source_url"] and r["target_url"]]
            own_domains = {r["hostname"] for r in own_rows}
            competitor_claims = [r for r in self.opportunities(competitor_run) if r["source_url"] and r["target_url"]]
            if own_pairs and competitor_claims:
                reason = ""
                sample = {"htd_pairs": len(own_pairs), "competitor_pairs": len(competitor_claims),
                          "htd_candidate_hostnames_excluded": len(own_domains)}
                selected = set()
                for row in competitor_claims:
                    host = row["hostname"]
                    if is_htd_host(host) or host in own_domains or host in selected:
                        continue
                    selected.add(host)
                    hits.append(dict(row, coverage="OBSERVED_SAMPLE", own_snapshot=own["snapshot"]))
            else:
                reason = "MISSING_EXPLICIT_SOURCE_TARGET_PAIRS"
        status = "DATA_NOT_AVAILABLE" if reason else "OBSERVED_SAMPLE"
        evidence = {"opportunities": hits, "reason": reason, "htd_run": own_run,
                    "competitor_run": competitor_run, "sample": sample}
        with self.db.connect() as conn:
            if guard:
                conn.execute("BEGIN IMMEDIATE")
                guard(conn)
            run_id, _ = self._new_run(
                conn, [own_run, competitor_run, reason], kind="GAP", label=label, provider="LOCAL_GAP",
                keyword=keyword, target=target, competitor=competitor,
                snapshot=own["snapshot"] if own else "", status=status, evidence=evidence,
            )
        return self.run(run_id)
