"""Unified local provider evidence for Backlink Discovery."""
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import asdict
from datetime import date

from connectors.backlink_sources import (
    ATTRIBUTION,
    evidence_text,
    import_snapshot,
    safe_source_domain,
    safe_source_url,
)
from core.backlink_pilot_scope import PilotLimits, PilotPlan, pilot_url
from core.backlink_source_schema import install_source_schema
from core.backlink_urls import safe_url_record
from core.normalization import remove_vietnamese_accents
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import ANDROID, CAMERA, hostname, htd_target, is_htd_host, keyword_key, safe_csv
from services.backlink_intelligence import assess_opportunity
from services.backlink_monitoring import BacklinkMonitor

MAX_BATCHES = 50
MAX_SCOPE_ROWS = 10000
PAGE_SIZE = 50
COMPETITOR_PROVIDERS = frozenset({"BING", "COMMON_CRAWL", "MANUAL"})
QUERY_PROVIDERS = frozenset({"SEARXNG", "BRAVE", "TAVILY"})

_QUERY_TERMS = {
    "TECHNOLOGY": "công nghệ ô tô",
    "REVIEW": "đánh giá trải nghiệm",
    "INSTALLATION": "hướng dẫn lắp đặt gara",
    "ACCESSORIES": "phụ kiện ô tô",
    "COMMUNITY": "cộng đồng đánh giá ô tô",
    "GARAGE": "gara ô tô lắp đặt",
    "DEALER": "đại lý phụ kiện ô tô",
    "BRAND_MENTION": '"HTD" trải nghiệm',
    "EDITORIAL": "bài đánh giá chuyên trang ô tô",
    "GUEST_POST": "tiêu chuẩn biên tập cộng tác viên ô tô",
    "RESOURCE": "tài liệu hướng dẫn sử dụng ô tô",
    "PARTNER": "đối tác lắp đặt phụ kiện ô tô",
}


def discovery_queries(target, *, verified_context=""):
    target = htd_target(target)
    topic = "android box ô tô" if target == ANDROID else "camera hành trình ô tô" if target == CAMERA else None
    if topic is None:
        raise ValueError("QUERY_CAMPAIGN_UNSUPPORTED")
    context = evidence_text(verified_context)
    topic = f'{topic} "{context.replace(chr(34), "")}"' if context else topic
    return [{"intent": intent, "query": f"{topic} {terms}", "language": "vi", "country": "VN"}
            for intent, terms in _QUERY_TERMS.items()]


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _scope(keyword, target):
    keyword, target = keyword_key(keyword), htd_target(target)
    if not keyword:
        raise ValueError("KEYWORD_REQUIRED")
    return keyword, target


def _bounded_record(record, campaign, competitor):
    if is_htd_host(record.domain):
        return False
    if record.kind == "LINK_REPORT":
        if record.domain == competitor:
            return False
        if not record.target_url:
            return True
        return hostname(record.target_url) == competitor if competitor else record.target_url == campaign
    if record.kind == "DOMAIN_EDGE":
        target_host = competitor or hostname(campaign)
        return record.target_domain == target_host or (not competitor and is_htd_host(record.target_domain))
    return True


def _identity(row):
    if row["kind"] == "DOMAIN_EDGE":
        return ("EDGE", row["domain"], row["target_domain"])
    if row["source_url"]:
        # Keep explicit link destinations attached to the evidence, including competing observations.
        return ("URL", row["source_url"])
    if row["evidence_url"]:
        return ("ENTITY", row["evidence_url"])
    return ("DOMAIN", row["domain"])


def _signals(row, keyword):
    context = " ".join(filter(None, (row["title"], row["context"], row["category"]))).replace("_", " ")
    report = row["kind"] == "LINK_REPORT" and row["provider"] in {"GSC", "BING"}
    score = assess_opportunity({
        **row, "hostname": row["domain"], "context": context, "label": "IMPORTED",
        "snapshot": row["observed_on"],
    }, {"keyword": keyword, "kind": "IMPORT" if report else "DISCOVERY"}, None)
    flags = set()
    if row["category"] in {"GARAGE", "DEALER", "CAR_ACCESSORIES", "AUTOMOTIVE_SERVICE"}:
        flags.add(row["category"])
    # Query text is provenance rather than proof of a result's topic.
    content = remove_vietnamese_accents(context.casefold())
    if any(t in content for t in ("camera hanh trinh", "android box", "o to", "dashcam", "automotive")):
        flags.add("AUTOMOTIVE_RELEVANT")
        if any(t in content for t in ("review", "blog", "danh gia", "tap chi", "chuyen trang")):
            flags.add("AUTOMOTIVE_BLOG")
        if any(t in content for t in ("cong tac vien", "guest post", "editorial guidelines")):
            flags.add("GUEST_POST")
        if any(t in content for t in ("tai lieu", "huong dan", "resources")):
            flags.add("RESOURCE_PAGE")
    if re.search(r"\bhtd\b", content):
        flags.add("BRAND_MENTION")
    category = score["category"]
    if category in {"GARAGE", "DEALER", "PARTNER"}:
        flags.add(category)
    observed_pair = report and row["source_url"] and row["target_url"]
    state = {
        "LINK_REPORT": "OBSERVED_BACKLINK" if observed_pair else "UNVERIFIED",
        "DOMAIN_EDGE": "POTENTIAL_LINK_SOURCE", "BUSINESS_OPPORTUNITY": "BUSINESS_OPPORTUNITY",
        "SEARCH_RESULT": "SEARCH_RESULT",
    }[row["kind"]]
    if score["status"] == "BLOCKED":
        state = "BLOCKED"
    elif state == "SEARCH_RESULT" and flags - {"BRAND_MENTION"}:
        state = "POTENTIAL_LINK_SOURCE"
    return {"classification": state, "signals": sorted(flags),
            "content_relevance": score["relevance"] if context else None,
            "business_relevance": score["breakdown"]["cooperation"]["points"] if context else None,
            "editorial_opportunity": score["breakdown"]["editorial"]["points"] if context else None,
            "internal_score": score["score"] if context else None,
            "risk": score["risk"], "confidence": score["confidence"], "last_verified_date": None,
            "verification": "UNVERIFIED", "label": "IMPORTED"}


class MultiSourceDiscovery:
    def __init__(self, engine):
        if not isinstance(engine, BacklinkDiscovery):
            raise TypeError("BACKLINK_DISCOVERY_REQUIRED")
        self.engine = engine

    def ingest(self, keyword, target, provider, raw, *, competitor="", query="", dataset="", observed_on=None):
        keyword, target = _scope(keyword, target)
        if competitor:
            competitor = hostname(competitor)
            if (is_htd_host(competitor) or provider not in COMPETITOR_PROVIDERS
                    or competitor not in {row["hostname"] for row in self.engine.competitors(keyword)}):
                raise ValueError("UNREGISTERED_OR_UNSUPPORTED_COMPETITOR")
        query = evidence_text(query) if provider in QUERY_PROVIDERS else ""
        if provider in QUERY_PROVIDERS and not query:
            raise ValueError("DISCOVERY_QUERY_REQUIRED")
        if provider == "COMMON_CRAWL" and not evidence_text(dataset):
            raise ValueError("GRAPH_RELEASE_REQUIRED")
        date_value = date.fromisoformat(observed_on).isoformat() if observed_on else None
        dataset = evidence_text(dataset)
        records, errors = import_snapshot(provider, raw)
        valid = {}
        for item in records:
            if not _bounded_record(item, target, competitor):
                errors.append({"reason": "OUTSIDE_TARGET_SCOPE"})
                continue
            row = asdict(item)
            valid[_digest(row)] = row
        ordered = sorted(valid.items())
        batch = _digest([provider, keyword, target, competitor, query, dataset, date_value, ordered, errors])
        with self.engine.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            install_source_schema(conn)
            if conn.execute("SELECT 1 FROM backlink_source_batches WHERE id=?", (batch,)).fetchone():
                return self._receipt(batch, valid, errors, False)
            params = (keyword, target)
            total_batches, total_rows = conn.execute(
                """SELECT COUNT(*), COALESCE(SUM(accepted),0) FROM backlink_source_batches
                   WHERE keyword=? AND campaign_target=?""", params).fetchone()
            if total_batches >= MAX_BATCHES or total_rows + len(valid) > MAX_SCOPE_ROWS:
                raise ValueError("LOCAL_SCOPE_BUDGET_EXHAUSTED")
            conn.execute("INSERT INTO backlink_source_batches VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (batch, provider, keyword, target, competitor, query, dataset, date_value,
                          self.engine.now().isoformat(), len(valid), _json(errors[:20])))
            conn.executemany("INSERT INTO backlink_source_evidence VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             ((batch, key, row["kind"], row["source_url"], row["domain"], row["target_url"],
                               row["target_domain"], row["evidence_url"], row["title"], row["context"], row["anchor"],
                               _json(row["rel"]), row["category"]) for key, row in ordered))
            self.engine._audit(conn, "SOURCE_IMPORT", batch, {
                "provider": provider, "accepted": len(valid), "rejected": len(errors), "label": "IMPORTED",
            }, "SAVED")
        return self._receipt(batch, valid, errors, True)

    @staticmethod
    def _receipt(batch, rows, errors, created):
        return {"batch": batch, "accepted": len(rows), "rejected": len(errors), "created": created, "errors": errors[:20]}

    def evidence(self, keyword, target, *, competitor=""):
        keyword, target = _scope(keyword, target)
        if not self.engine.db.fetch_one(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='backlink_source_evidence'"):
            return []
        rows = self.engine.db.fetch_all(
            """SELECT b.provider,b.query,b.dataset,b.observed_on,b.imported_at,e.*
               FROM backlink_source_batches b JOIN backlink_source_evidence e ON e.batch_id=b.id
               WHERE b.keyword=? AND b.campaign_target=? AND b.competitor=?
               ORDER BY b.imported_at DESC,b.id,e.id""", (keyword, target, hostname(competitor) if competitor else ""))
        rows = [
            row for row in rows
            if all(safe_source_domain(row[key]) for key in ("domain", "target_domain"))
            and all(not row[key] or safe_source_url(row[key]) for key in ("source_url", "target_url"))
        ]
        for row in rows:
            row["rel"] = json.loads(row.pop("rel_json"))
            row.update(_signals(row, keyword))
            row["attribution"] = ATTRIBUTION if row["provider"] == "OSM" else None
        return safe_url_record(rows)

    def overview(self, keyword, target, *, competitor="", offset=0):
        return summarize(self.evidence(keyword, target, competitor=competitor), offset=offset)

    def gap(self, keyword, target, competitor):
        if not competitor:
            raise ValueError("COMPETITOR_REQUIRED")
        own, other = self.evidence(keyword, target), self.evidence(keyword, target, competitor=competitor)
        def valid(row):
            return row["domain"] and row["kind"] in {"LINK_REPORT", "DOMAIN_EDGE"} and row["classification"] != "BLOCKED"

        def dataset(row):
            return row["provider"], row["kind"], row["dataset"] if row["kind"] == "DOMAIN_EDGE" else ""
        own, other = [row for row in own if valid(row)], [row for row in other if valid(row)]
        common = {dataset(row) for row in own} & {dataset(row) for row in other}
        known = defaultdict(set)
        for row in own:
            known[dataset(row)].add(row["domain"])
        result = {}
        for row in other:
            key = dataset(row)
            if key in common and row["domain"] not in known[key]:
                result.setdefault((key, row["domain"]), []).append(row)
        return [{"domain": domain, "provider": key[0], "dataset": key[2],
                 "scope": "ABSENT_IN_OWN_PROVIDER_SAMPLE", "classification": "POTENTIAL_LINK_SOURCE",
                 "evidence_count": len(records)} for (key, domain), records in sorted(result.items())]

    def recovery(self, target):
        target = htd_target(target)
        items = []
        for row in BacklinkMonitor(self.engine).entries():
            if row["target_url"] != target or not row["last_check"]:
                continue
            evidence = row["evidence"]
            # V1.0 monitor is offline. Its results stay visibly MOCK.
            state = "LOST_BACKLINK" if row["status"] == "LOST" else (
                "BLOCKED" if row["status"] == "BLOCKED" else "UNVERIFIED")
            items.append({"source_url": row["source_url"], "target_url": target, "classification": state,
                          "label": "MOCK", "last_check": row["last_check"], "http_status": evidence.get("http_status"),
                          "reason": evidence.get("reason"), "suggested_recovery": evidence.get("recovery"),
                          "broken_candidate": evidence.get("http_status") in (404, 410)})
        return items


def summarize(rows, *, offset=0):
    if type(offset) is not int or not 0 <= offset < MAX_SCOPE_ROWS:
        raise ValueError("INVALID_PAGE")
    grouped = defaultdict(list)
    domains = set()
    for row in rows:
        grouped[_identity(row)].append(row)
        if row["domain"]:
            domains.add(row["domain"])
    rank = {"BLOCKED": 0, "OBSERVED_BACKLINK": 1, "BUSINESS_OPPORTUNITY": 2,
            "POTENTIAL_LINK_SOURCE": 3, "SEARCH_RESULT": 4, "UNVERIFIED": 5}
    counts = {"opportunities": len(grouped), "domains": len(domains), "evidence": len(rows)}
    page = []
    for records in list(grouped.values())[offset:offset + PAGE_SIZE]:
        representative = min(records, key=lambda r: rank[r["classification"]])
        page.append({**representative, "evidence_count": len(records),
                     "providers": sorted({r["provider"] for r in records}),
                     "signals": sorted({signal for r in records for signal in r["signals"]})})
    return counts, page


def evidence_csv(rows):
    return safe_csv(rows, ("label", "provider", "kind", "classification", "source_url", "domain", "target_url",
                           "target_domain", "evidence_url", "title", "context", "anchor", "rel", "query", "dataset",
                           "observed_on", "imported_at", "content_relevance", "business_relevance", "editorial_opportunity",
                           "risk", "confidence", "verification", "last_verified_date", "attribution", "batch_id"))


def verification_proposal(pairs, *, pilot_id, expires):
    if not isinstance(pairs, (list, tuple)) or not 1 <= len(pairs) <= 10:
        raise ValueError("VERIFICATION_BATCH_REQUIRES_1_TO_10_SOURCE_PAIRS")
    pairs = tuple(sorted({(pilot_url(source), htd_target(target)) for source, target in pairs}))
    if any(is_htd_host(hostname(source)) for source, _ in pairs):
        raise ValueError("VERIFICATION_REQUIRES_EXTERNAL_SOURCE")
    if any(not safe_source_url(source) for source, _ in pairs):
        raise ValueError("UNSAFE_PROVIDER_URL")
    urls = tuple(sorted({source for source, _ in pairs}))
    plan = PilotPlan(pilot_id, urls, expires, "LIVE",
                     PilotLimits(requests=30, concurrency=1, response_bytes=2_000_000,
                                 total_bytes=10_000_000, duration=300))
    return plan, _digest({"plan_hash": plan.approval_hash, "source_target_pairs": pairs})
