"""Bounded offline adapters for provider exports and response snapshots."""
import csv
import json
import re
from dataclasses import dataclass
from io import StringIO
from urllib.parse import unquote

from services.backlink_evidence import Claim, MAX_CSV_BYTES, MAX_ROWS, hostname, read_claims
from services.backlink_pilot_observations import evidence_text as redact_evidence_text, evidence_url

ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0) — https://opendatacommons.org/licenses/odbl/1-0/"
_SECRET_TEXT = re.compile(
    r'(?i)\b(?:Bearer\s+[^\s<>,;]+|(?:access[_-]?token|api[_-]?key|password|client[_-]?secret)'
    r'\s*[:=]\s*[^\s<>,;]+|AIza[\w-]{35}|ghp_[a-z0-9]{36}|sk-proj-[\w-]{30,}|tvly-[\w-]{20,})'
)


def safe_source_domain(value):
    return not _SECRET_TEXT.search(value) and "[REDACTED]" not in redact_evidence_text(value, limit=2048)


def safe_source_url(value):
    """Accept a normalized source URL only if its nested encodings contain no known secret."""
    if not evidence_url(value, keep_query=True):
        return False
    for _ in range(6):
        if not safe_source_domain(value):
            return False
        decoded = unquote(value)
        if decoded == value:
            return True
        value = decoded
    return False


def evidence_text(value):
    if not isinstance(value, str):
        return ""
    return redact_evidence_text(_SECRET_TEXT.sub("[REDACTED]", value))


@dataclass(frozen=True)
class DataSource:
    name: str
    title: str
    import_format: str
    requirements: str
    network_status: str
    cost: str
    freshness: str
    calls_per_batch: int = 0
    min_interval_seconds: int = 0

    def health(self):
        return {
            "provider": self.name, "name": self.title, "status": "AVAILABLE_LOCAL" if self.import_format else self.network_status,
            "format": self.import_format, "network_status": self.network_status,
            "requirements": self.requirements, "auth": "OFFLINE_FILE" if self.import_format else "UNCONFIGURED",
            "cost": self.cost, "freshness": self.freshness,
            "future_attempt_cap": self.calls_per_batch, "future_min_interval_s": self.min_interval_seconds,
            "retry": "NONE", "pagination": "LOCAL_OFFSET" if self.import_format else "UNSUPPORTED",
            "network_requests_enabled": 0,
        }

    def search(self, query):
        """The file adapters never dispatch, even if a caller supplies a query."""
        if self.calls_per_batch:
            raise PermissionError("PROVIDER_LIVE_APPROVAL_REQUIRED")
        raise ValueError("UNSUPPORTED_PROVIDER_CAPABILITY")


PROVIDERS = {source.name: source for source in (
    DataSource("GSC", "Google Search Console Links", "csv", "CSV từ property đã xác minh",
               "UNSUPPORTED", "0 khi nhập file", "Ngày báo cáo nếu người dùng cung cấp"),
    DataSource("BING", "Bing Webmaster Tools", "csv", "CSV Backlinks hoặc so sánh đối thủ",
               "CONFIGURATION_REQUIRED", "0 khi nhập file", "Ngày báo cáo nếu người dùng cung cấp"),
    DataSource("SEARXNG", "SearXNG", "json", "JSON từ instance tự vận hành có bật format json",
               "CONFIGURATION_REQUIRED", "0 khi nhập file; hạ tầng và upstream tính riêng", "Ngày snapshot", 5, 3),
    DataSource("COMMON_CRAWL", "Common Crawl", "csv", "CSV trích xuất source_domain,target_domain từ một release",
               "UNSUPPORTED", "0 khi nhập file; lưu trữ và xử lý dữ liệu tính riêng", "Ngày/release của đồ thị"),
    DataSource("OSM", "OpenStreetMap / Overpass", "json", "JSON với vùng đã giới hạn, kèm attribution ODbL",
               "CONFIGURATION_REQUIRED", "0 khi nhập file; fair use hoặc chi phí tự host", "Ngày snapshot", 1, 10),
    DataSource("BRAVE", "Brave Search API", "json", "JSON đã xuất hợp lệ; sử dụng API cần key và phê duyệt riêng",
               "BLOCKED", "0 khi nhập file; API có thanh toán theo lượt", "Ngày snapshot", 5, 3),
    DataSource("TAVILY", "Tavily Search", "json", "Khóa server và xác nhận quota miễn phí",
               "CONFIGURATION_REQUIRED", "1 credit/search basic trong quota free", "Ngày snapshot", 5, 3),
    DataSource("MANUAL", "Nguồn do người dùng cung cấp", "csv", "CSV source_url,target_url; chỉ lưu nhận định",
               "UNSUPPORTED", "0", "Ngày nguồn nếu người dùng cung cấp"),
    DataSource("AHREFS", "Ahrefs", "", "Adapter chưa triển khai", "UNSUPPORTED", "Không phát sinh", "N/A"),
    DataSource("SEMRUSH", "Semrush", "", "Adapter chưa triển khai", "UNSUPPORTED", "Không phát sinh", "N/A"),
    DataSource("DATAFORSEO", "DataForSEO", "", "Adapter chưa triển khai", "UNSUPPORTED", "Không phát sinh", "N/A"),
)}

_HEADERS = {
    "GSC": {"source": {"more sample links", "liên kết mẫu khác"},
            "target": {"target url (if different)", "url đích (nếu khác)"},
            "domain": {"trang web liên kết hàng đầu"},
            "anchor": {"linking text", "top linking text", "văn bản liên kết"}},
    "BING": {"source": {"referring url", "referring page url", "source page url"},
             "domain": {"referring site", "referring website", "referring domain"},
             "target": {"target page url", "link target"},
             "anchor": {"anchor texts"}},
}


@dataclass(frozen=True)
class Record:
    kind: str
    source_url: str = ""
    domain: str = ""
    target_url: str = ""
    target_domain: str = ""
    evidence_url: str = ""
    title: str = ""
    context: str = ""
    anchor: str = ""
    rel: tuple = ()
    category: str = ""


def _csv_records(provider, raw):
    claims, errors = read_claims(raw, extra_aliases=_HEADERS.get(provider))
    rows = []
    for claim in claims:
        if not safe_source_domain(claim.domain) or any(
                value and not safe_source_url(value) for value in (claim.source, claim.target)):
            errors.append({"reason": "UNSAFE_PROVIDER_URL_OR_DOMAIN"})
            continue
        rows.append(Record("LINK_REPORT", claim.source, claim.domain, claim.target, anchor=evidence_text(claim.anchor),
                           rel=claim.rel, context=evidence_text(claim.context)))
    return rows, errors


def _graph_records(raw):
    rows, errors = [], []
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, []) != ["source_domain", "target_domain"]:
            raise ValueError("GRAPH_DOMAIN_PAIR_REQUIRED")
        for number, fields in enumerate(reader, 2):
            if number > MAX_ROWS + 1:
                raise ValueError("PROVIDER_ROW_LIMIT")
            if not fields:
                continue
            try:
                if len(fields) != 2 or any("://" in value for value in fields):
                    raise ValueError("INVALID_GRAPH_EDGE")
                source, target = (hostname(value) for value in fields)
                if source == target or not all(safe_source_domain(name) for name in (source, target)):
                    raise ValueError("INVALID_GRAPH_EDGE")
                rows.append(Record("DOMAIN_EDGE", domain=source, target_domain=target))
            except ValueError:
                errors.append({"row": number, "reason": "INVALID_GRAPH_EDGE"})
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("MALFORMED_GRAPH_CSV") from exc
    return rows, errors


def _payload_rows(provider, raw):
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("MALFORMED_PROVIDER_JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("INVALID_PROVIDER_JSON_SHAPE")
    if provider == "BRAVE":
        data = data.get("web")
        if not isinstance(data, dict):
            raise ValueError("INVALID_PROVIDER_JSON_SHAPE")
    rows = data.get("elements" if provider == "OSM" else "results")
    if not isinstance(rows, list):
        raise ValueError("INVALID_PROVIDER_JSON_SHAPE")
    if len(rows) > MAX_ROWS:
        raise ValueError("PROVIDER_ROW_LIMIT")
    return rows


def _search_row(provider, row):
    claim = Claim.create(source=row.get("url") or "")
    if not safe_source_url(claim.source):
        raise ValueError("UNSAFE_PROVIDER_URL")
    return Record("SEARCH_RESULT", source_url=claim.source, domain=claim.domain,
                  title=evidence_text(row.get("title")),
                  context=evidence_text(row.get("description" if provider == "BRAVE" else "content")))


def _osm_row(row):
    categories = {"car_repair": "GARAGE", "car": "DEALER", "car_parts": "CAR_ACCESSORIES",
                  "tyres": "AUTOMOTIVE_SERVICE"}
    tags, kind, oid = row.get("tags"), row.get("type"), row.get("id")
    if (not isinstance(tags, dict) or kind not in ("node", "way", "relation")
            or type(oid) is not int or not 0 < oid < 2**63):
        raise ValueError("INVALID_OSM_OBJECT")
    shop = tags.get("shop")
    electrical = tags.get("service:vehicle:electrical") == "yes" or tags.get("service:vehicle:audio") == "yes"
    category = "AUTOMOTIVE_ELECTRONICS" if electrical else categories.get(shop) if isinstance(shop, str) else None
    if category is None:
        return None
    url = tags.get("website") or tags.get("contact:website") or ""
    claim = Claim.create(source=url) if url else None
    if claim and not safe_source_url(claim.source):
        raise ValueError("UNSAFE_PROVIDER_URL")
    return Record("BUSINESS_OPPORTUNITY", source_url=claim.source if claim else "",
                  domain=claim.domain if claim else "", evidence_url=f"https://www.openstreetmap.org/{kind}/{oid}",
                  title=evidence_text(tags.get("name")), category=category)


def import_snapshot(provider, raw):
    source = PROVIDERS.get(provider)
    if source is None or not source.import_format:
        raise ValueError("UNSUPPORTED_PROVIDER_CAPABILITY")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_CSV_BYTES:
        raise ValueError("INVALID_INPUT_BYTE_BUDGET")
    if provider == "COMMON_CRAWL":
        return _graph_records(raw)
    if source.import_format == "csv":
        return _csv_records(provider, raw)
    rows, errors = [], []
    for number, item in enumerate(_payload_rows(provider, raw), 1):
        try:
            if not isinstance(item, dict):
                raise ValueError("INVALID_PROVIDER_ROW")
            pair = _osm_row(item) if provider == "OSM" else _search_row(provider, item)
            if pair:
                rows.append(pair)
        except (AttributeError, TypeError, ValueError):
            errors.append({"row": number, "reason": "INVALID_PROVIDER_ROW"})
    return rows, errors


def overpass_query(south, west, north, east):
    coordinates = (south, west, north, east)
    if (any(type(n) not in (int, float) for n in coordinates)
            or not -90 <= south < north <= 90 or not -180 <= west < east <= 180
            or north - south > .25 or east - west > .25):
        raise ValueError("OVERPASS_BBOX_OUT_OF_BOUNDS")
    box = ",".join(f"{n:.6f}" for n in coordinates)
    return (
        f'[out:json][timeout:15];(nwr["shop"~"^(car|car_repair|car_parts|tyres)$"]({box});'
        f'nwr["service:vehicle:electrical"="yes"]({box});nwr["service:vehicle:audio"="yes"]({box}););out tags 200;'
    )
