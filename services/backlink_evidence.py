"""Parse and label backlink evidence without network or AI."""
import csv
import json
import re
from dataclasses import dataclass
from io import StringIO
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from core.backlink_urls import (
    normalize_external_url,
    normalize_host,
    redact_url_text,
    safe_url_record,
)
from core.normalization import remove_vietnamese_accents

MAX_ROWS = 2000
MAX_CSV_BYTES = 1_000_000
CAMERA = "https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/"
ANDROID = "https://htd.net.vn/danh-muc-san-pham/android-box-o-to/"
PRIORITY_KEYWORDS = (
    "camera hành trình ô tô", "camera hành trình cho ô tô", "camera hành trình 4K",
    "camera hành trình 3 mắt", "camera hành trình 4G", "camera hành trình có ADAS",
    "camera hành trình 3 kênh",
    "android box ô tô", "android box cho ô tô", "mua android box ô tô", "android box ô tô loại nào tốt",
)
CATEGORIES = ("GUEST_POST", "PARTNER", "GARAGE", "DEALER", "PRESS", "COMMUNITY", "REVIEW")


def plain(value, limit=256):
    return " ".join(redact_url_text(str(value or "")).split())[:limit]


def keyword_key(value):
    return plain(value, 160).casefold()


def suggested_target(keyword):
    key = remove_vietnamese_accents(keyword_key(keyword))
    if "android box" in key:
        return ANDROID
    return CAMERA if "camera hanh trinh" in key else ""


def hostname(value):
    value = value.strip()
    return urlsplit(normalize_external_url(value)).hostname if "://" in value else normalize_host(value)


def is_htd_host(host):
    return host == "htd.net.vn" or host.endswith(".htd.net.vn")


def htd_target(value):
    url = normalize_external_url(value)
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in {"htd.net.vn", "www.htd.net.vn"} or parts.query:
        raise ValueError("INVALID_HTD_TARGET")
    return url


def rel_tokens(value):
    tokens = re.split(r"[\s,;]+", plain(value, 160).lower())
    return tuple(sorted({token for token in tokens if re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", token)}))


def classify(host, context):
    text = remove_vietnamese_accents(f"{host} {context}".lower())
    patterns = {
        "COMMUNITY": r"\b(forum|dien dan|cong dong|community)\b",
        "DEALER": r"\b(dai ly|dealership|dealer|showroom)\b",
        "GARAGE": r"\b(garage|gara|workshop|lap dat)\b",
        "PRESS": r"\b(press|bao chi|tap chi|magazine|news|chuyen trang)\b",
        "PARTNER": r"\b(partner|doi tac|phu kien|accessories|cong nghe)\b",
        "GUEST_POST": r"\b(guest post|cong tac vien|contributor|editorial)\b",
    }
    return next((kind for kind, pattern in patterns.items() if re.search(pattern, text)), "REVIEW")


def automotive_signal(host, context):
    text = remove_vietnamese_accents(f"{host} {context}".lower())
    return bool(re.search(r"\b(o to|automotive|garage|gara|workshop|carplay|dashcam|camera hanh trinh|android box)\b", text))


@dataclass(frozen=True)
class Claim:
    domain: str
    source: str = ""
    target: str = ""
    anchor: str = ""
    rel: tuple[str, ...] = ()
    context: str = ""

    @classmethod
    def create(cls, *, domain="", source="", target="", anchor="", rel="", context=""):
        source = normalize_external_url(source) if source.strip() else ""
        declared = hostname(domain) if domain.strip() else ""
        domain = urlsplit(source).hostname if source else declared
        if not domain or (declared and domain != declared):
            raise ValueError("SOURCE_DOMAIN_MISMATCH_OR_MISSING")
        return cls(domain, source, normalize_external_url(target) if target.strip() else "",
                   plain(anchor), rel_tokens(rel), plain(context))


def read_claims(raw: bytes, *, extra_aliases=None) -> tuple[list[Claim], list[dict]]:
    if not raw or len(raw) > MAX_CSV_BYTES:
        raise ValueError("INVALID_CSV_SIZE")
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("CSV_MUST_BE_UTF8") from exc
    if "\x00" in content:
        raise ValueError("INVALID_CSV_TEXT")
    aliases = {
        "source": {"source", "source url", "source page", "linking page", "referring page", "external links", "latest links",
                   "trang liên kết", "liên kết ngoài", "liên kết mới nhất"},
        "target": {"target", "target url", "target page", "linked page", "linked to", "link url", "trang đích"},
        "domain": {"domain", "hostname", "source domain", "referring domain", "linking site", "top linking sites", "site",
                   "trang web liên kết", "trang web liên kết hàng đầu"},
        "anchor": {"anchor", "anchor text", "link text"}, "rel": {"rel", "link attributes", "link attribute"},
        "context": {"context", "title", "notes", "source type"},
    }
    for field, names in (extra_aliases or {}).items():
        aliases[field].update(names)
    reader = csv.reader(StringIO(content, newline=""), strict=True)
    try:
        header = [plain(h, 80).lower().replace("_", " ") for h in next(reader, [])]
        mapped = {name: [i for i, h in enumerate(header) if h in options] for name, options in aliases.items()}
        if not header or len(header) > 32 or any(len(v) > 1 for v in mapped.values()) or not (mapped["source"] or mapped["domain"]):
            raise ValueError("CSV_SOURCE_OR_DOMAIN_REQUIRED")
        indexes = {name: positions[0] for name, positions in mapped.items() if positions}
        claims, errors = [], []
        for number, row in enumerate(reader, 2):
            if number > MAX_ROWS + 1:
                raise ValueError("CSV_ROW_LIMIT")
            if not any(row):
                continue
            if len(row) != len(header):
                errors.append({"row": number, "reason": "CSV_COLUMN_COUNT"})
                continue
            try:
                claims.append(Claim.create(**{key: row[i] for key, i in indexes.items()}))
            except ValueError:
                errors.append({"row": number, "reason": "INVALID_CLAIM"})
    except csv.Error as exc:
        raise ValueError("MALFORMED_CSV") from exc
    return claims, errors


def extract_external_links(body: bytes, source_url: str, *, soup=None) -> tuple[list[dict], bool]:
    """Return distinct external href/anchor/rel observations and whether HTML looks usable."""
    if soup is None:
        soup = BeautifulSoup(body, "html.parser")
    title = plain(soup.title.get_text() if soup.title else "").casefold()
    if not soup.find() or re.search(r"just a moment|captcha|access denied|verify you are human", title):
        return [], False
    base = soup.find("base", href=True)
    base_url = source_url
    if base:
        try:
            base_url = normalize_external_url(urljoin(source_url, base["href"]))
        except ValueError:
            pass
    source_host = urlsplit(source_url).hostname
    results = {}
    # One bounded HTML response per page; don't retain raw HTML in the database.
    for tag in soup.find_all("a", href=True):
        if not tag["href"].strip() or tag["href"].lstrip().startswith("#"):
            continue
        try:
            target = normalize_external_url(urljoin(base_url, tag["href"].strip()))
        except ValueError:
            continue
        if urlsplit(target).hostname == source_host:
            continue
        visible = plain(tag.get_text(" ", strip=True))
        image = tag.find("img", alt=True)
        anchor = visible or (plain(image["alt"]) if image else "")
        rel = rel_tokens(" ".join(tag.get("rel") or []))
        key = (target, anchor, rel)
        if key in results:
            results[key]["count"] += 1
        else:
            results[key] = {"target": target, "anchor": anchor, "rel": list(rel), "count": 1}
    return list(results.values()), True


def safe_csv(rows, fields) -> bytes:
    def cell(value):
        text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, tuple, list)) else str(value if value is not None else "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text

    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        row = safe_url_record(row)
        writer.writerow({name: cell(row.get(name)) for name in fields})
    return output.getvalue().encode("utf-8-sig")
