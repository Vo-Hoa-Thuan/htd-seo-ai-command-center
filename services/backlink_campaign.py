"""Run local Backlink stages. Publication remains a separate human MOCK action."""
import json
import re
import sqlite3

from connectors.backlink_providers import (
    FIXTURE_COMPETITOR,
    FixtureBacklinks,
    FixtureSearch,
    fixture_http,
)
from core.backlink_urls import safe_url_record
from services.backlink_campaign_queue import STAGES, CampaignQueue
from services.backlink_editorial import EditorialStudio
from services.backlink_evidence import ANDROID, CAMERA, hostname
from services.backlink_growth import CampaignAnalytics
from services.backlink_intelligence import rank_opportunities
from services.backlink_monitoring import BacklinkMonitor
from services.backlink_publication import PublicationQueue

_GUIDANCE = {
    CAMERA: "Khi cân nhắc camera hành trình, xem cách lưu và tìm lại clip. "
            "Kiểm tra vị trí gắn có che tầm nhìn hay không, rồi hỏi kỹ thuật viên về đường đi dây.",
    ANDROID: "Với Android Box, đối chiếu kết nối mà đầu xe hỗ trợ và thao tác chuyển về giao diện gốc. "
             "Thử điều khiển khi xe đang đỗ và ghi lại các quyền ứng dụng cần cấp.",
}
MAX_BATCH = len(STAGES)


def _local_error(exc):
    code = str(exc)
    return code if re.fullmatch(r"[A-Z0-9_]{3,60}", code) else "LOCAL_STAGE_ERROR"


class CampaignWorkflow(CampaignQueue):
    def run_ready(self, campaign=None, *, limit=MAX_BATCH):
        if type(limit) is not int or not 1 <= limit <= MAX_BATCH:
            raise ValueError("INVALID_BATCH_LIMIT")
        processed = []
        for _ in range(limit):
            job = self.claim(campaign)
            if not job:
                break
            status, result, reason = "SUCCEEDED", {}, ""
            try:
                self.heartbeat(job)
                scope = self.get(job["campaign_id"])
                result = self._run_stage(job, scope)
                self.heartbeat(job)
            except PermissionError as exc:
                status, reason = "WAITING", _local_error(exc)
            except (ValueError, KeyError, TypeError, sqlite3.IntegrityError) as exc:
                status, reason = "FAILED", _local_error(exc)
            except (OSError, RuntimeError, sqlite3.OperationalError) as exc:
                # A bounded local retry; raw exception strings can contain URLs.
                status, reason = "QUEUED", type(exc).__name__.upper()
            if self.finish(job, status, result, reason):
                processed.append(job["id"])
            if campaign is not None and status != "SUCCEEDED":
                break
        return processed

    def _need(self, job, stage):
        found = self.checkpoint(job, stage)
        if not found:
            raise PermissionError(f"{stage}_REQUIRED")
        return found

    def _latest_import(self, scope, slot, competitor=""):
        rows = self.engine.imports(scope["keyword"], scope["target_url"], competitor=competitor)
        return next((row for row in rows if row["label"] == "IMPORTED" and row["status"] == "READY" and row["snapshot"] <= slot), None)

    def _discovery(self, job, scope):
        key, target, slot = scope["keyword"], scope["target_url"], job["slot"]
        sources = scope["config"]["sources"]
        runs = []
        if "LOCAL_CSV" in sources and (local := self._latest_import(scope, slot)):
            runs.append(local["id"])
        if "FIXTURE" in sources:
            def guard(conn):
                self._assert_owned(conn, job)

            runs.append(self.engine.discover(key, target, FixtureSearch(), snapshot=slot, guard=guard)["id"])
            runs.append(self.engine.import_backlinks(key, target, FixtureBacklinks(), snapshot=slot, guard=guard)["id"])
        if not runs:
            raise PermissionError("AUTHORIZED_LOCAL_DATA_REQUIRED")
        return {"run_ids": list(dict.fromkeys(runs))}

    def _gap(self, job, scope):
        key, target, slot = scope["keyword"], scope["target_url"], job["slot"]
        rivals, sources = scope["config"]["competitors"], scope["config"]["sources"]
        runs = []

        def guard(conn):
            self._assert_owned(conn, job)

        if "LOCAL_CSV" in sources and (own := self._latest_import(scope, slot)):
            for rival in rivals:
                peer = next((row for row in self.engine.imports(key, target, competitor=rival)
                             if row["label"] == "IMPORTED" and row["status"] == "READY"
                             and row["snapshot"] == own["snapshot"]), None)
                if peer:
                    result = self.engine.gap(key, target, rival, own["id"], peer["id"], guard=guard)
                    if result["status"] == "OBSERVED_SAMPLE":
                        runs.append(result["id"])
        if "FIXTURE" in sources:
            rival = self.engine.add_competitor(key, FIXTURE_COMPETITOR, guard=guard)
            own = self.engine.import_backlinks(key, target, FixtureBacklinks(), snapshot=slot, guard=guard)
            peer = self.engine.import_backlinks(key, target, FixtureBacklinks(), competitor=rival, snapshot=slot, guard=guard)
            result = self.engine.gap(key, target, rival, own["id"], peer["id"], guard=guard)
            if result["status"] == "OBSERVED_SAMPLE":
                runs.append(result["id"])
        if not runs:
            raise PermissionError("COMPARABLE_COMPETITOR_DATA_REQUIRED")
        return {"run_ids": runs}

    def _score(self, job):
        sources = self._need(job, "DISCOVERY")["run_ids"] + self.checkpoint(job, "GAP").get("run_ids", [])
        pairs = {}
        for run_id in sources:
            self.heartbeat(job)
            for row in rank_opportunities(self.engine, run_id):
                key = (row["source_url"] or row["hostname"], row["target_url"])
                old = pairs.get(key)
                if not old or row["score"] > old["score"]:
                    pairs[key] = dict(row, run_id=run_id)
        candidates = sorted(pairs.values(), key=lambda r: (not r["eligible"], -r["score"], r["hostname"], r["source_url"]))
        return {"evaluated": len(candidates), "opportunities": candidates[:60]}

    def _rank(self, job):
        result = self._need(job, "FILTER")
        items = sorted(result["opportunities"], key=lambda r: (-r["score"], r["hostname"], r["source_url"]))[:30]
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._assert_owned(conn, job)
            for row in items:
                conn.execute("""INSERT INTO backlink_campaign_links VALUES (?,?,?,?) ON CONFLICT DO UPDATE
                             SET opportunity=excluded.opportunity""",
                             (job["campaign_id"], row["source_url"] or row["hostname"], row["target_url"],
                              json.dumps(safe_url_record(row), ensure_ascii=False)))
        return {"count": len(items), "opportunities": items}

    def _proposal(self, job, scope):
        ranked = self._need(job, "RANK")
        if not ranked["opportunities"]:
            raise PermissionError("ELIGIBLE_OPPORTUNITY_REQUIRED")
        ranked_rows = ranked["opportunities"]
        row = ranked_rows[0]
        if not row["source_url"]:
            row = next((item for item in ranked_rows if item["source_url"]), row)
        platform = scope["config"]["channels"][0]
        studio = EditorialStudio(self.engine)
        payload = studio.prepare(platform, scope["config"]["content_plan"]["kind"], scope["keyword"],
                                 scope["target_url"], opportunity=row["run_id"])
        payload["audience"] = scope["audience"]
        if advice := _GUIDANCE.get(scope["target_url"]):
            payload["body"] += "\n\n" + advice
        if last := self.checkpoint(job, "PROPOSAL"):
            old = self.db.fetch_one("SELECT payload FROM backlink_editorial_drafts WHERE id=?", (last["draft_id"],))
            if old:
                prior = json.loads(old["payload"])
                fields = ("platform", "body", "audience", "target_url")
                if all(prior.get(name) == payload[name] for name in fields):
                    return dict(last, cached=True)
        identity = studio.save(payload, guard=lambda conn: self._reserve(conn, job, len(payload["body"].encode())))
        return {"draft_id": identity, "label": "FIXTURE", "platform": platform}

    def _qa(self, job):
        proposal = self._need(job, "PROPOSAL")
        draft = self.db.fetch_one("SELECT qa,fingerprint,revision FROM backlink_editorial_drafts WHERE id=?", (proposal["draft_id"],))
        if not draft:
            raise PermissionError("CONTENT_DRAFT_REQUIRED")
        qa = json.loads(draft["qa"])
        if qa["blockers"]:
            raise PermissionError("CONTENT_QA_BLOCKED")
        return dict(proposal, qa=qa, fingerprint=draft["fingerprint"], revision=draft["revision"])

    def _approval(self, job):
        context = self._need(job, "QA")
        if context["platform"] not in {"BLOGGER", "WORDPRESS"}:
            raise PermissionError("MANUAL_CHANNEL_REVIEW_REQUIRED")
        if context["draft_id"] != self._need(job, "PROPOSAL")["draft_id"]:
            raise PermissionError("CURRENT_QA_REQUIRED")
        publisher = PublicationQueue(self.engine)
        with self.db.connect(write=False) as conn:
            conn.execute("BEGIN")
            for row in conn.execute("""SELECT id FROM backlink_publish_approvals WHERE draft_id=?
                                    ORDER BY rowid DESC LIMIT 100""", (context["draft_id"],)):
                try:
                    binding, _ = publisher._approved(conn, row["id"])
                except PermissionError:
                    continue
                # The existing approval service rechecks QA for any edited revision.
                return {"draft_id": context["draft_id"], "revision": binding["revision"], "approval_id": row["id"],
                        "mode": "MOCK"}
        raise PermissionError("HUMAN_APPROVAL_REQUIRED")

    def _publisher(self, job):
        context = self._need(job, "APPROVAL")
        with self.db.connect(write=False) as conn:
            candidates = conn.execute("""SELECT j.state,j.receipt,a.revision,a.action,d.revision AS current_revision
                                      FROM backlink_publish_jobs j JOIN backlink_publish_approvals a ON j.approval_id=a.id
                                      JOIN backlink_editorial_drafts d ON d.id=a.draft_id
                                      WHERE j.draft_id=? AND a.mode='MOCK' ORDER BY j.rowid DESC LIMIT 100""",
                                      (context["draft_id"],)).fetchall()
        for row in candidates:
            if row["revision"] != row["current_revision"]:
                continue
            if row["state"] == "NEEDS_RECONCILIATION":
                raise PermissionError("PUBLICATION_RECONCILIATION_REQUIRED")
            if row["state"] == "PUBLISHED" and row["action"] == "PUBLISH":
                receipt = json.loads(row["receipt"])
                if receipt["mode"] == "MOCK" and hostname(receipt["url"]) in {"publisher.example", "blogger.example"}:
                    return {"receipt": receipt, "draft_id": context["draft_id"]}
        raise PermissionError("MOCK_PUBLISH_RECEIPT_REQUIRED")

    def _monitor(self, job, scope):
        monitor = BacklinkMonitor(self.engine)
        target = scope["target_url"]

        def guard(conn):
            self._assert_owned(conn, job)

        published = self.checkpoint(job, "PUBLISHER").get("receipt")
        original = self.checkpoint(job, "DISCOVERY").get("run_ids", [])
        rows = [row for run_id in original for row in self.engine.opportunities(run_id)
                if row["source_url"] and row["target_url"] == target and row["label"] == "FIXTURE"]
        urls = [row["source_url"] for row in rows]
        mock_links = [published["url"]] if published else []
        ids = []
        for url in list(dict.fromkeys(mock_links + urls))[:12]:
            self.heartbeat(job)
            ids.append(monitor.register(url, target, guard=guard))
        if ids:
            with self.db.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                self._assert_owned(conn, job)
                conn.executemany("INSERT OR IGNORE INTO backlink_campaign_monitors VALUES(?,?)",
                                 ((job["campaign_id"], identity) for identity in ids))
        due = self.db.fetch_all("""SELECT m.id,m.source_url FROM backlink_campaign_monitors c JOIN backlink_monitors m ON c.monitor_id=m.id
                                WHERE c.campaign_id=? AND m.next_due<=? ORDER BY m.next_due,m.id LIMIT 3""",
                               (job["campaign_id"], self._now()))
        if not ids and not due and not self.db.fetch_one("SELECT 1 FROM backlink_campaign_monitors WHERE campaign_id=?",
                                                         (job["campaign_id"],)):
            raise PermissionError("CAMPAIGN_MONITOR_REQUIRED")
        for row in due:
            source = row["source_url"]
            if source not in mock_links and hostname(source) in {"publisher.example", "blogger.example"}:
                prior = self.db.fetch_one("""SELECT 1 FROM backlink_campaign_jobs WHERE campaign_id=? AND slot<=?
                                          AND stage='PUBLISHER' AND state='SUCCEEDED'
                                          AND json_extract(result,'$.receipt.url')=?
                                          AND json_extract(result,'$.receipt.mode')='MOCK' LIMIT 1""",
                                          (job["campaign_id"], job["slot"], source))
                if prior:
                    mock_links.append(source)
        done = monitor.run_due(limit=3, fetcher=fixture_http(target, mock_links=mock_links),
                               monitor_ids=[row["id"] for row in due], before_check=lambda: self.heartbeat(job),
                               guard=guard)
        return {"checked": len(done), "monitor_ids": done, "label": "MOCK"}

    def _run_stage(self, job, scope):
        stage = job["stage"]
        if stage == "DISCOVERY":
            return self._discovery(job, scope)
        if stage == "GAP":
            return self._gap(job, scope)
        if stage == "SCORING":
            return self._score(job)
        if stage == "FILTER":
            score = self._need(job, "SCORING")
            return {"opportunities": [r for r in score["opportunities"] if r["eligible"] and r["risk"] != "HIGH"],
                    "examined": score["evaluated"]}
        if stage == "RANK":
            return self._rank(job)
        if stage == "PROPOSAL":
            return self._proposal(job, scope)
        if stage == "QA":
            return self._qa(job)
        if stage == "APPROVAL":
            return self._approval(job)
        if stage == "PUBLISHER":
            return self._publisher(job)
        if stage == "MONITORING":
            return self._monitor(job, scope)
        analytics = CampaignAnalytics(self.engine)
        if stage == "REPORT":
            return analytics.report(job["campaign_id"])
        if stage in {"LOST_ALERT", "APPROVAL_REMINDER", "FAILED_NOTIFICATION"}:
            return analytics.alert(job["campaign_id"], stage)
        raise ValueError("UNKNOWN_LOCAL_STAGE")
