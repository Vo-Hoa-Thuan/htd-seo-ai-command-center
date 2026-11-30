"""HTD opportunity scoring and public business contacts from local evidence."""
import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from core.backlink_urls import normalize_external_url, safe_url_record
from core.normalization import remove_vietnamese_accents
from services.backlink_evidence import (
    MAX_CSV_BYTES,
    Claim,
    automotive_signal,
    classify,
    htd_target,
    keyword_key,
    plain,
)

_SPAM = re.compile(r"\b(link farms?|pbn|private blog network|buy backlinks|mua backlink|spam comments)\b")
_EDITORIAL = re.compile(r"\b(guide|review|editorial|news|huong dan|danh gia|bao chi|nhat ky lap dat)\b")
_PARTNER = re.compile(r"\b(partners?|doi tac|dealer|dai ly|gara|garage|workshop|collaboration|hop tac)\b")
_AUTOMOTIVE = re.compile(r"\b(phu kien o to|oto|dash cam|car accessories|car dealership|android auto|adas)\b")
_GENERIC_ANCHORS = {"click here", "read more", "learn more", "xem them", "tai day", "xem chi tiet", "website"}
_BUSINESS_LOCALPART = re.compile(r"(?:info|contact|sales|support|office|service|editorial|press|lienhe|hotro|kinhdoanh)")

WEIGHTS = {
    "topical": 30, "editorial": 20, "technical": 15, "cooperation": 15, "spam_safety": 10, "confidence": 10,
}


def _words(value):
    return " ".join(re.findall(r"[a-z0-9]+", remove_vietnamese_accents(str(value or "").casefold())))


def anchor_type(anchor, keyword):
    words, key = _words(anchor), _words(keyword)
    if not words:
        return "MISSING"
    if re.match(r"^(https?://|www\.)", anchor.strip(), re.IGNORECASE) or words == "htd net vn":
        return "URL"
    if re.search(r"\bhtd\b", words):
        return "BRAND"
    if words in _GENERIC_ANCHORS:
        return "GENERIC"
    if key and words == key:
        return "EXACT"
    if key and len(set(key.split()) & set(words.split())) >= 2:
        return "PARTIAL"
    return "EDITORIAL"


def assess_opportunity(row, run, monitor):
    source, target = row.get("source_url"), row.get("target_url")
    explicit_pair = bool(source and target)
    context, host = row.get("context", ""), row["hostname"]
    words = _words(f"{host} {context} {row.get('anchor', '')}")
    keyword = _words(run["keyword"])
    topical_context = automotive_signal(host, context) or bool(_AUTOMOTIVE.search(words))
    keyword_match = bool(keyword and re.search(rf"\b{re.escape(keyword)}\b", words))
    spam = bool(_SPAM.search(words))
    quality = bool(context and _EDITORIAL.search(_words(context)))
    cooperation = bool(context and _PARTNER.search(_words(context)))
    evidence = monitor.get("evidence", {}) if monitor else {}
    http_status = evidence.get("http_status") or row.get("fetch_status")
    dataset = run["kind"]
    state = "OBSERVED" if explicit_pair and dataset in {"GAP", "IMPORT"} else (
        "DISCOVERED" if dataset == "DISCOVERY" else "UNVERIFIED"
    )
    evidence_label = row["label"]
    if row.get("verification") == "MATCHED_IN_MOCK":
        state, evidence_label = "VERIFIED", "MOCK"
    if monitor and monitor.get("last_check"):
        state, evidence_label = monitor["status"], monitor["evidence"]["label"]
    if spam:
        state = "BLOCKED"
    signal = evidence.get("technical_indexability")
    scores = {
        "topical": (30, "Khớp keyword trong dữ liệu nguồn") if keyword_match else (
            (21, "Có tín hiệu ô tô") if topical_context else (0, "Thiếu bằng chứng chủ đề ô tô")
        ),
        "editorial": (20, "Bối cảnh có dấu hiệu bài biên tập/hướng dẫn") if quality else (
            (7, "Có mô tả nhưng chưa đủ bằng chứng biên tập") if context else (0, "Thiếu mô tả nguồn")
        ),
        "technical": (15, "HTTP 200, chưa thấy tín hiệu cản index kỹ thuật") if signal == "INDEXABLE_SIGNALS" else (
            (8, "Có quan sát HTTP 200") if http_status == 200 else (0, "Chưa có quan sát HTTP 200")
        ),
        "cooperation": (15, "Có dấu hiệu gara, đại lý hoặc đối tác trong mô tả") if cooperation else (
            (7, "Chủ đề phù hợp để rà soát thủ công") if topical_context or keyword_match else (0, "Thiếu tín hiệu hợp tác")
        ),
        "spam_safety": (0, "Có dấu hiệu link farm, PBN hoặc mua link") if spam else (
            (10, "Mẫu có mô tả và HTML quan sát được") if context and evidence.get("result") == "PRESENT" else (
                (7, "Mẫu mô tả chưa cho thấy dấu hiệu spam rõ") if context else (0, "Thiếu dữ liệu đánh giá spam")
            )
        ),
        "confidence": (10, f"Quan sát trang nguồn ({evidence_label})") if state in {"VERIFIED", "CHANGED", "LOST"} else (
            (6, "Dataset ghi rõ cặp URL nguồn và đích") if explicit_pair and state == "OBSERVED" else (
                (2, "Có URL nguồn nhưng thiếu bằng chứng backlink") if source else (1, "Chỉ có domain")
            )
        ),
    }
    parts = {name: {"points": points, "max": WEIGHTS[name], "reason": reason} for name, (points, reason) in scores.items()}
    domains = ("editorial", "technical", "spam_safety")
    confidence = parts["confidence"]["points"]
    return dict(
        row, category=classify(host, context), status=state, evidence_label=evidence_label,
        score=sum(p["points"] for p in parts.values()), breakdown=parts,
        domain_quality=round(100 * sum(parts[k]["points"] for k in domains) / sum(WEIGHTS[k] for k in domains)),
        relevance=round(100 * parts["topical"]["points"] / WEIGHTS["topical"]),
        risk="HIGH" if spam else "LOW_IN_SAMPLE" if context else "UNKNOWN",
        confidence="HIGH" if confidence == 10 else "MEDIUM" if confidence >= 6 else "LOW",
        anchor_type=anchor_type(row.get("anchor", ""), run["keyword"]),
        eligible=not spam and (topical_context or keyword_match) and state != "BLOCKED",
        evidence_basis={"provider": row["provider"], "dataset_type": dataset, "snapshot": row["snapshot"],
                        "http_status": http_status, "monitor_state": monitor["status"] if monitor else None},
    )


def rank_opportunities(engine, run_id, monitors=()):
    run = engine.run(run_id)
    if not run:
        raise ValueError("UNKNOWN_RUN")
    checks = {(m["source_url"], m["target_url"]): m for m in monitors}
    ranked = [
        assess_opportunity(row, run, checks.get((row["source_url"], row["target_url"])))
        for row in engine.opportunities(run_id)
    ]
    return safe_url_record(sorted(ranked, key=lambda row: (not row["eligible"], -row["score"],
                                                           row["hostname"], row["source_url"], row["target_url"])))


def save_anchor_option(engine, keyword, target, anchor):
    key, dest, text = keyword_key(keyword), htd_target(target), plain(anchor, 120)
    kind = anchor_type(text, key)
    if not key or kind in {"MISSING", "EXACT"}:
        raise ValueError("USE_NATURAL_ANCHOR")
    engine.db.execute(
        "INSERT OR IGNORE INTO backlink_anchor_options VALUES (?,?,?,?,?)",
        (key, dest, text, kind, engine.now().isoformat()),
    )


def anchor_options(engine, keyword, target):
    return safe_url_record(engine.db.fetch_all(
        """SELECT anchor,anchor_type,created_at FROM backlink_anchor_options
           WHERE keyword=? AND target_url=? ORDER BY created_at DESC,anchor LIMIT 100""",
        (keyword_key(keyword), htd_target(target)),
    ))


def _public_snapshot(raw, evidence_url):
    url = normalize_external_url(evidence_url)
    if not raw or len(raw) > MAX_CSV_BYTES:
        raise ValueError("INVALID_PUBLIC_HTML_SIZE")
    return url, BeautifulSoup(raw, "html.parser")


class PublicWebsiteSnapshot:
    """User-provided page metadata is discovery evidence."""

    name = "PUBLIC_HTML_UPLOAD"
    label = "IMPORTED"

    def __init__(self, raw, evidence_url):
        self.source, self.soup = _public_snapshot(raw, evidence_url)

    def search(self, keyword):
        title = self.soup.title.get_text(" ", strip=True) if self.soup.title else ""
        description = self.soup.find("meta", attrs={"name": "description"})
        summary = description.get("content", "") if description else ""
        return [Claim.create(source=self.source, context=plain(f"{title} {summary}"))]


def business_contacts(raw, evidence_url):
    """Read public role mailboxes and business phone links from an uploaded page."""
    url, soup = _public_snapshot(raw, evidence_url)
    host = urlsplit(url).hostname.removeprefix("www.")
    contacts = {}
    for tag in soup.find_all("a", href=True):
        href = tag["href"].strip()
        if any(parent.has_attr("hidden") or parent.get("aria-hidden") == "true" for parent in (tag, *tag.parents)):
            continue
        scheme, _, raw_contact = href.partition(":")
        value = unquote(raw_contact.split("?", 1)[0]).strip()
        scheme = scheme.casefold()
        if scheme == "mailto":
            name, _, domain = value.casefold().partition("@")
            if not _BUSINESS_LOCALPART.fullmatch(name) or domain != host:
                continue
            value = f"{name}@{domain}"
        elif scheme == "tel":
            business_label = re.search(r"\b(hotline|sales|contact|lien he|tong dai|kinh doanh)\b",
                                       _words(tag.get_text(" ", strip=True)))
            if not business_label and tag.find_parent("address") is None:
                continue
            if not re.fullmatch(r"\+?[0-9 ()-]{7,28}", value) or not 7 <= len(re.sub(r"\D", "", value)) <= 15:
                continue
            value = ("+" if value.startswith("+") else "") + re.sub(r"\D", "", value)
        else:
            continue
        contacts[(scheme, value)] = {"type": scheme, "contact": value, "source_url": url, "label": "LOCAL",
                                      "evidence": "PUBLIC_HTML_UPLOAD", "confidence": "UNVERIFIED"}
        if len(contacts) == 20:
            break
    return list(contacts.values())
