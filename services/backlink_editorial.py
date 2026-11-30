"""Vietnamese Backlink proposals, evidence-bound QA, and local AI budgets."""
import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from html import escape

from core.approvals import content_binding_hash
from core.backlink_urls import redact_url_text
from core.normalization import remove_vietnamese_accents
from services.backlink_evidence import htd_target, keyword_key
from services.content_qa import compute_shingle_jaccard

PLATFORMS = ("OTOSAIGON", "TINHTE", "BLOGGER", "WORDPRESS", "EMAIL")
DISCLOSURE = "Nội dung do HTD chuẩn bị. Liên kết dẫn đến tài nguyên của HTD."
TASK_LIMIT, DAILY_LIMIT, MONTHLY_LIMIT = 8000, 12000, 120000
OUTPUT_LENGTHS = {"Ngắn": 320, "Tiêu chuẩn": 650, "Chi tiết": 1000}
STYLES = {
    "EDITORIAL": ("Cách tự đánh giá thiết bị cho xe", "Chủ xe", "Tìm hiểu",
                  "Bắt đầu từ hành trình thường ngày. Ghi lại khi nào cần xem lại hình ảnh và ai sẽ sử dụng thiết bị.",
                  "So sánh cách truy xuất dữ liệu, vị trí màn hình và thao tác khi xe đỗ. Kiểm tra chính sách đổi trả trước khi quyết định."),
    "TECHNOLOGY": ("Hiểu các thành phần của thiết bị ô tô", "Người đọc công nghệ", "Giải thích kỹ thuật",
                   "Tách vai trò của đầu vào, xử lý và lưu trữ. Một thông số riêng lẻ chưa đủ để mô tả trải nghiệm.",
                   "Đọc tài liệu của đúng phiên bản. Kiểm tra nguồn điện, cách cập nhật và khả năng tương thích với xe."),
    "INSTALLATION": ("Mẫu nhật ký chuẩn bị lắp đặt", "Chủ xe và gara", "Chuẩn bị lắp đặt",
                     "Mẫu ghi chép gồm đời xe, vị trí dự kiến, đường đi dây và điều cần xác nhận với kỹ thuật viên.",
                     "Sau khi lắp, điền kết quả kiểm tra tại chỗ và ghi nguồn ảnh. Các mục chưa thực hiện để trống."),
    "GUEST_POST": ("Checklist biên tập cho bài hướng dẫn ô tô", "Độc giả tạp chí ô tô", "Hướng dẫn",
                   "Chọn một bài toán của người lái và mô tả cách tự xác định nhu cầu qua các tình huống cụ thể.",
                   "Dùng chú thích cho ảnh, chỉ rõ giới hạn của ví dụ và thêm danh sách câu hỏi dành cho người đọc."),
    "PARTNERSHIP": ("Đề xuất hợp tác nội dung ô tô", "Đối tác doanh nghiệp", "Hợp tác",
                    "HTD đề xuất trao đổi một chủ đề hữu ích cho khách của hai bên, dựa trên chuyên môn và phạm vi thực tế.",
                    "Hai bên có thể thống nhất người chịu trách nhiệm biên tập, nguồn ảnh và cách công bố quan hệ hợp tác."),
    "RECOVERY": ("Đề nghị rà soát một liên kết tham khảo", "Biên tập viên", "Khôi phục liên kết",
                 "HTD muốn hỏi xem tài nguyên tham khảo trong bài của quý đơn vị còn phù hợp với bối cảnh hiện tại không.",
                 "Nếu bài vẫn cần tài nguyên này, đội biên tập có thể chọn giữ, cập nhật hoặc gỡ đường dẫn theo đánh giá của mình."),
    "OUTREACH": ("Trao đổi về tài nguyên hữu ích cho chủ xe", "Đầu mối doanh nghiệp", "Liên hệ",
                 "Tôi liên hệ đại diện HTD để hỏi về một bài hướng dẫn có thể phù hợp với khách hàng của quý đơn vị.",
                 "Nếu chủ đề phù hợp, xin đề xuất trao đổi ngắn về đối tượng đọc, hướng dẫn kỹ thuật và quyền dùng hình ảnh."),
}
_FIRST_HAND = re.compile(r"\b(da lap dat|da trai nghiem|chung toi da thu|toi da thu|khach hang danh gia|cam ket|bao dam xep hang)\b")
_SPEC = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:mah|mbps|fps|gb|tb|w|v|inch|k|%)\b", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
_SECRET = re.compile(r"(?i)\b(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|client[_ -]?secret)\s*[:=]\s*\S")


def _text(value, limit):
    if not isinstance(value, str):
        raise TypeError("INVALID_TEXT")
    value = value.strip().replace("\r\n", "\n")
    if (len(value) > limit or any(ord(c) < 32 and c not in "\n\t" for c in value)
            or redact_url_text(value) != value or _SECRET.search(value)):
        raise ValueError("UNSAFE_TEXT")
    return value


def _normalized(value):
    return " ".join(re.findall(r"\w+", remove_vietnamese_accents(value.casefold())))


def proposal_qa(payload, previous=()):
    body = payload["body"]
    claims = " ".join(payload[k] for k in ("title", "intro", "body", "anchor"))
    normalized = _normalized(body)
    keyword = _normalized(payload["keyword"])
    blockers, warnings = [], []
    if len(normalized.split()) < 25:
        blockers.append("BODY_TOO_SHORT")
    if _FIRST_HAND.search(_normalized(claims)):
        blockers.append("UNSUPPORTED_EXPERIENCE_OR_PROMISE")
    facts = " ".join(e["value"] for e in payload["evidence"])
    supported_specs = {m.group().casefold().replace(" ", "") for m in _SPEC.finditer(facts)}
    if any(m.group().casefold().replace(" ", "") not in supported_specs for m in _SPEC.finditer(claims)):
        blockers.append("UNSUPPORTED_SPEC")
    if any(url.rstrip(".,)") != payload["target_url"] for url in _URL.findall(claims)):
        blockers.append("UNAPPROVED_LINK")
    if keyword and (normalized.count(keyword) > max(2, len(normalized.split()) // 35)):
        blockers.append("KEYWORD_STUFFING")
    if not payload["title"] or not payload["anchor"] or _normalized(payload["anchor"]) == keyword:
        blockers.append("NATURAL_ANCHOR_AND_TITLE_REQUIRED")
    if re.search(r"\b(pbn|link farm|mua backlink|spam comment)\b", normalized):
        blockers.append("SPAM_RISK")
    if payload["platform"] == "EMAIL" and payload["kind"] not in {"PARTNERSHIP", "RECOVERY", "OUTREACH"}:
        blockers.append("PLATFORM_MISMATCH")
    if not payload["evidence"]:
        warnings.append("MISSING_VERIFIED_PRODUCT_EVIDENCE")
    for old in previous:
        if _normalized(old["body"]) == normalized:
            blockers.append("EXACT_DUPLICATE")
        elif compute_shingle_jaccard(old["body"], body) >= .75:
            blockers.append("NEAR_DUPLICATE")
        if _normalized(old["title"]) == _normalized(payload["title"]):
            warnings.append("REPEATED_TITLE")
        if _normalized(old["anchor"]) == _normalized(payload["anchor"]):
            warnings.append("REPEATED_ANCHOR")
    return {"status": "BLOCKED" if blockers else "WARNING" if warnings else "PASS",
            "blockers": sorted(set(blockers)), "warnings": sorted(set(warnings))}


def format_proposal(payload):
    """Separate channel envelopes over one reviewed, escaped proposal."""
    platform, title, body = (payload[k] for k in ("platform", "title", "body"))
    url, anchor, intro = (payload[k] for k in ("target_url", "anchor", "intro"))
    link = f'<a href="{escape(url, quote=True)}">{escape(anchor)}</a>'
    paragraphs = "".join(f"<p>{escape(p.strip())}</p>" for p in (intro + "\n\n" + body).split("\n\n") if p.strip())
    html = f"{paragraphs}<p>{link}</p><p>{escape(DISCLOSURE)}</p>"
    text = f"{intro}\n\n{body}\n\n{anchor}: {url}\n\n{DISCLOSURE}"
    if platform == "OTOSAIGON":
        return {"title": title, "category": "Thảo luận kỹ thuật ô tô · cần kiểm tra chuyên mục",
                "text": text + "\n\nBạn sẽ kiểm tra mục nào trước?", "images": payload["images"]}
    if platform == "TINHTE":
        return {"title": title, "intro": intro, "text": text, "cover": payload["images"][0],
                "question": "Bạn thấy phép kiểm tra nào thiết thực nhất?"}
    if platform == "BLOGGER":
        return {"title": title, "content": html, "labels": ["Ô tô", "Hướng dẫn"]}
    if platform == "WORDPRESS":
        slug = "-".join(_normalized(title).split())[:75].strip("-") or "htd-editorial"
        return {"title": title, "content": html, "slug": slug, "excerpt": intro,
                "category_suggestion": "Kiến thức ô tô", "tag_suggestions": ["HTD", "Ô tô"],
                "metadata_suggestion": {"description": intro[:160]}}
    return {"subject": title, "body": text, "sender": "Đại diện HTD",
            "follow_up": "HTD xin hỏi quý đơn vị có muốn tiếp tục trao đổi về đề xuất không. "
                         "Nếu không phù hợp, HTD sẽ dừng liên hệ."}


class EditorialStudio:
    def __init__(self, engine):
        self.engine, self.db = engine, engine.db

    def record_publication_receipt(self, keyword, target, source, receipt, platform, actor, *, confirmed=False):
        """Store a reviewer's report about an externally published page, without a fetch."""
        from connectors.backlink_sources import safe_source_url, evidence_text
        from core.backlink_urls import normalize_external_url
        from services.backlink_evidence import hostname, is_htd_host
        from services.backlink_publication import Operator

        if type(actor) is not Operator or confirmed is not True:
            raise PermissionError("EXPLICIT_RECEIPT_REVIEW_REQUIRED")
        actor.require_reviewer()
        keyword, target = self.engine._scope(keyword, target)
        source = normalize_external_url(source)
        if (is_htd_host(hostname(source)) or not safe_source_url(source) or not safe_source_url(target)
                or evidence_text(actor.identity) != actor.identity
                or platform not in (*PLATFORMS[:-1], "OTHER")
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", receipt) or evidence_text(receipt) != receipt):
            raise ValueError("INVALID_MANUAL_PUBLICATION_RECEIPT")
        key = content_binding_hash({"keyword": keyword, "target": target, "source": source,
                                    "platform": platform, "receipt": receipt})
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS backlink_manual_publication_receipts (
                id TEXT PRIMARY KEY, keyword TEXT NOT NULL, target_url TEXT NOT NULL, source_url TEXT NOT NULL,
                platform TEXT NOT NULL, receipt TEXT NOT NULL, reviewer TEXT NOT NULL, recorded_at TEXT NOT NULL
            )""")
            added = conn.execute("""INSERT OR IGNORE INTO backlink_manual_publication_receipts
                      VALUES (?,?,?,?,?,?,?,?)""", (key, keyword, target, source, platform, receipt, actor.identity,
                                                   self.engine.now().isoformat())).rowcount
            if added:
                self.engine._audit(conn, "MANUAL_PUBLICATION_RECEIPT", key, {"platform": platform}, "IMPORTED_UNVERIFIED")
        return bool(added)

    def publication_receipts(self, keyword, target):
        keyword, target = self.engine._scope(keyword, target)
        if not self.db.fetch_one("SELECT 1 FROM sqlite_master WHERE name='backlink_manual_publication_receipts'"):
            return []
        rows = self.db.fetch_all("""SELECT source_url,target_url,platform,receipt,reviewer,recorded_at
                                    FROM backlink_manual_publication_receipts WHERE keyword=? AND target_url=?
                                    ORDER BY recorded_at DESC,id""", (keyword, target))
        return [{"label": "IMPORTED", "review": "HUMAN_REVIEWED", "verification": "UNVERIFIED", **r} for r in rows]

    def _facts(self, product):
        product = _text(product, 60)
        if not product or not self.db.fetch_one("SELECT 1 FROM sqlite_master WHERE name='product_facts'"):
            return []
        from services.content_generator import ContentGeneratorService
        rows = ContentGeneratorService.read_verified_product_facts(self.db, [product]).get(product, [])
        output = []
        for row in rows[:6]:
            try:
                source = _text(str(row["source_file"] or ""), 180)
                if not source:
                    continue
                output.append({"source": source, "name": _text(str(row["attribute_name"]), 110),
                               "value": _text(str(row["attribute_value"]), 190)})
            except ValueError:
                continue
        return output

    def prepare(self, platform, kind, keyword, target, *, opportunity="", product="", title="", body=None, mode="FIXTURE", output_tokens=650):
        if platform not in PLATFORMS or kind not in STYLES or mode not in {"FIXTURE", "LOCAL", "OLLAMA"}:
            raise ValueError("UNSUPPORTED_PROPOSAL")
        if type(output_tokens) is not int or output_tokens not in OUTPUT_LENGTHS.values():
            raise ValueError("INVALID_OUTPUT_LENGTH")
        key, url = keyword_key(_text(keyword, 160)), htd_target(target)
        if not key:
            raise ValueError("KEYWORD_REQUIRED")
        if opportunity:
            run = self.engine.run(opportunity)
            if not run or (run["keyword"], run["target"]) != (key, url):
                raise ValueError("OPPORTUNITY_SCOPE_MISMATCH")
        heading, audience, intent, intro, text = STYLES[kind]
        channel = {"OTOSAIGON": "Trao đổi", "TINHTE": "Góc kỹ thuật", "BLOGGER": "Cẩm nang",
                   "WORDPRESS": "Hướng dẫn", "EMAIL": "Thư từ HTD"}[platform]
        facts = self._facts(product)
        if body is not None:
            text, mode = _text(body, 12000), "LOCAL"
        elif mode == "OLLAMA":
            request = {"platform": platform, "kind": kind, "keyword": key, "evidence": facts}
            if output_tokens != 650:
                request["max_output_tokens"] = output_tokens
            text = self._generate(request)
        elif facts:
            text += "\n\nTài liệu đã xác minh: " + "; ".join(f"{f['name']} — {f['value']}" for f in facts)
        elif mode == "LOCAL":
            raise ValueError("MANUAL_BODY_REQUIRED")
        text = _text(text, 12000)
        return {"platform": platform, "kind": kind, "keyword": key, "target_url": url,
                "audience": audience, "intent": intent, "intro": intro, "body": text,
                "title": _text(title, 160) if title else f"{channel} · {heading}",
                "anchor": "tài nguyên ô tô của HTD", "disclosure": DISCLOSURE, "evidence": facts,
                "images": ["Ảnh minh họa có quyền sử dụng, kèm chú thích đúng bối cảnh."],
                "estimated_tokens": len(text.encode()), "mode": mode, "opportunity": opportunity, "product": product}

    def _generate(self, request):
        if os.getenv("HTD_BACKLINK_ENABLE_OLLAMA") != "1":
            raise PermissionError("BLOCKED_BY_CONFIGURATION")
        from connectors.ollama_llm import OllamaLLMConnector
        from core.config import settings

        instruction = "Viết bài tiếng Việt hữu ích. Chỉ sử dụng bằng chứng đã cho. Không bịa thông số, trải nghiệm, liên kết hay lời chứng thực."
        prompt = json.dumps(request, ensure_ascii=False, sort_keys=True)
        output_tokens = request.get("max_output_tokens", 650)
        reserve = len((instruction + "\n" + prompt).encode()) + 256 + output_tokens
        if reserve > TASK_LIMIT:
            raise PermissionError("TOKEN_BUDGET_EXCEEDED")
        key = content_binding_hash([instruction, request, settings.ollama_model_name, settings.ollama_base_url])
        now = self.engine.now()
        date = now.date().isoformat()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cached = conn.execute("SELECT state,body,created_at FROM backlink_generation_cache WHERE key=?", (key,)).fetchone()
            if cached:
                if cached["state"] == "READY":
                    return cached["body"]
                started = datetime.fromisoformat(cached["created_at"])
                if started.tzinfo is None:
                    started = started.replace(tzinfo=UTC)
                delay = 1200 if cached["state"] == "RESERVED" else 60
                if now < started + timedelta(seconds=delay):
                    raise PermissionError("GENERATION_COOLDOWN")
            used = conn.execute(
                """SELECT COALESCE(SUM(CASE WHEN substr(created_at,1,10)=? THEN tokens ELSE 0 END),0),
                          COALESCE(SUM(tokens),0) FROM backlink_generation_ledger WHERE substr(created_at,1,7)=?""",
                (date, date[:7]),
            ).fetchone()
            if used[0] + reserve > DAILY_LIMIT or used[1] + reserve > MONTHLY_LIMIT:
                raise PermissionError("TOKEN_BUDGET_EXCEEDED")
            conn.execute("INSERT INTO backlink_generation_ledger(cache_key,tokens,created_at) VALUES (?,?,?)",
                         (key, reserve, now.isoformat()))
            conn.execute("""INSERT INTO backlink_generation_cache VALUES (?,?,?,'RESERVED',NULL)
                         ON CONFLICT(key) DO UPDATE SET tokens=excluded.tokens,created_at=excluded.created_at,
                         state='RESERVED',body=NULL""", (key, reserve, now.isoformat()))
        try:
            answer = OllamaLLMConnector(db=self.db).generate_with_evidence(
                instruction, prompt, max_output_tokens=output_tokens, job_id=key, module="BACKLINK_EDITORIAL",
            )
            if answer["status"] != "LOCAL_OLLAMA" or answer.get("cost_usd") != 0:
                raise PermissionError("LOCAL_GENERATION_NOT_VERIFIED")
            body = _text(answer["text"], 12000)
        except BaseException:
            self.db.execute("UPDATE backlink_generation_cache SET state='FAILED',created_at=? WHERE key=?",
                            (self.engine.now().isoformat(), key))
            raise
        self.db.execute("UPDATE backlink_generation_cache SET state='READY',body=? WHERE key=?", (body, key))
        return body

    def save(self, payload, draft_id=None, *, guard=None):
        # This service accepts prepared proposals, then rechecks all persisted text.
        payload = dict(payload)
        for key, limit in (("title", 160), ("body", 12000), ("anchor", 120), ("intro", 500),
                           ("audience", 100), ("intent", 100), ("keyword", 160), ("opportunity", 64), ("product", 60)):
            payload[key] = _text(payload[key], limit)
        payload["target_url"] = htd_target(payload["target_url"])
        if (payload["platform"] not in PLATFORMS or payload["kind"] not in STYLES
                or payload["mode"] not in {"FIXTURE", "LOCAL", "OLLAMA"} or payload["disclosure"] != DISCLOSURE):
            raise ValueError("INVALID_PROPOSAL")
        payload["images"] = [_text(item, 200) for item in payload["images"][:3]]
        if not payload["images"]:
            raise ValueError("IMAGE_GUIDANCE_REQUIRED")
        payload["evidence"] = self._facts(payload["product"])
        payload["estimated_tokens"] = len(payload["body"].encode())
        payload["outreach_managed"] = payload.get("outreach_managed") is True
        keys = ("platform", "kind", "keyword", "target_url", "audience", "intent", "intro", "body", "title",
                "anchor", "disclosure", "evidence", "images", "estimated_tokens", "mode", "opportunity", "product",
                "outreach_managed")
        payload = {key: payload[key] for key in keys}
        fingerprint = content_binding_hash(payload)
        now = self.engine.now().isoformat()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if guard:
                guard(conn)
            prior = conn.execute("SELECT * FROM backlink_editorial_drafts WHERE id=?", (draft_id,)).fetchone()
            if draft_id and not prior:
                raise ValueError("UNKNOWN_DRAFT")
            if prior and prior["fingerprint"] == fingerprint:
                return draft_id
            if prior and (json.loads(prior["payload"]).get("outreach_managed") or conn.execute(
                    "SELECT 1 FROM backlink_outreach_drafts WHERE draft_id=?", (draft_id,)).fetchone()):
                raise PermissionError("OUTREACH_LINKED_DRAFT_IMMUTABLE")
            if not prior:
                same = conn.execute("SELECT id FROM backlink_editorial_drafts WHERE fingerprint=?", (fingerprint,)).fetchone()
                if same:
                    return same["id"]
            candidates = conn.execute(
                "SELECT payload FROM backlink_editorial_drafts WHERE id!=? ORDER BY created_at DESC LIMIT 200",
                (draft_id or "",),
            )
            qa = proposal_qa(payload, (json.loads(row["payload"]) for row in candidates))
            identity, revision = draft_id or uuid.uuid4().hex, prior["revision"] + 1 if prior else 1
            data, report = json.dumps(payload, ensure_ascii=False), json.dumps(qa)
            conn.execute("""INSERT INTO backlink_editorial_drafts VALUES (?,?,?,?,?,?,?)
                         ON CONFLICT(id) DO UPDATE SET opportunity=excluded.opportunity,revision=excluded.revision,
                         payload=excluded.payload,fingerprint=excluded.fingerprint,qa=excluded.qa,created_at=excluded.created_at""",
                         (identity, payload["opportunity"], revision, data, fingerprint, report, now))
            conn.execute("INSERT INTO backlink_editorial_revisions VALUES (?,?,?,?,?,?)",
                         (identity, revision, data, fingerprint, report, now))
            conn.execute("UPDATE backlink_publish_approvals SET revoked=1 WHERE draft_id=?", (identity,))
            self.engine._audit(conn, "EDITORIAL_REVISION", identity, {"revision": revision}, qa["status"])
        return identity

    def drafts(self):
        rows = self.db.fetch_all("SELECT * FROM backlink_editorial_drafts ORDER BY created_at DESC,id LIMIT 200")
        return [dict(row, payload=json.loads(row["payload"]), qa=json.loads(row["qa"])) for row in rows]

    def export_preview(self, draft_id):
        with self.db.connect(write=False) as conn:
            conn.execute("BEGIN")
            row = conn.execute("SELECT payload,qa,fingerprint FROM backlink_editorial_drafts WHERE id=?", (draft_id,)).fetchone()
            if not row or conn.execute("SELECT 1 FROM backlink_outreach_drafts WHERE draft_id=?", (draft_id,)).fetchone():
                raise PermissionError("USE_OUTREACH_APPROVAL")
            payload, qa = json.loads(row["payload"]), json.loads(row["qa"])
            if payload.get("outreach_managed"):
                raise PermissionError("USE_OUTREACH_APPROVAL")
            if qa["blockers"] or qa["status"] not in {"PASS", "WARNING"} or content_binding_hash(payload) != row["fingerprint"]:
                raise PermissionError("CONTENT_QA_BLOCKED")
            return format_proposal(payload)
