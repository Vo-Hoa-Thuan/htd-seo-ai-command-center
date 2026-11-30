"""Official Blogger and WordPress request shapes with a local-only HTTP simulator."""
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from connectors.google_oauth import _derive_fernet_key
from core.approvals import content_binding_hash
from core.backlink_urls import normalize_external_url
from services.backlink_evidence import is_htd_host

BLOGGER_SCOPE = "https://www.googleapis.com/auth/blogger"
MOCK_ACCOUNTS = {
    ("BLOGGER", "blogger-demo"): "10001",
    ("WORDPRESS", "wp-demo"): "https://publisher.example",
}


class MockAmbiguousResult(Exception):
    pass


@dataclass(frozen=True)
class MockOAuthConfig:
    account: str
    client_id: str
    scope: str = BLOGGER_SCOPE


class BloggerMockOAuth:
    def __init__(self, configuration, key):
        self.configuration = configuration
        self._cipher = Fernet(_derive_fernet_key(key))

    def readiness(self, account):
        config = self.configuration
        return ("MOCK" if config and config.account == account and config.client_id
                and config.scope == BLOGGER_SCOPE and ("BLOGGER", account) in MOCK_ACCOUNTS
                else "BLOCKED_BY_CONFIGURATION")

    def blogs(self, account):
        if self.readiness(account) != "MOCK":
            raise PermissionError("BLOCKED_BY_CONFIGURATION")
        return [{"id": MOCK_ACCOUNTS[("BLOGGER", account)], "label": "Blog thử nghiệm HTD", "mode": "MOCK"}]

    def access(self, conn, account, now):
        if self.readiness(account) != "MOCK":
            raise PermissionError("BLOCKED_BY_CONFIGURATION")
        row = conn.execute("SELECT encrypted FROM backlink_mock_tokens WHERE account=?", (account,)).fetchone()
        token = {}
        if row:
            try:
                token = json.loads(self._cipher.decrypt(row["encrypted"]))
            except (InvalidToken, ValueError):
                raise PermissionError("BLOCKED_BY_CONFIGURATION") from None
        if token.get("expires", 0) <= now:
            # Model the OAuth token exchange/refresh using fixture tokens only.
            exchange = {"method": "POST", "url": "https://oauth2.googleapis.com/token", "data": {
                "client_id": self.configuration.client_id,
                "grant_type": "refresh_token" if token else "authorization_code",
                "scope": BLOGGER_SCOPE,
            }}
            token = self._mock_exchange(exchange, token, now)
            conn.execute("INSERT INTO backlink_mock_tokens VALUES (?,?) ON CONFLICT(account) "
                         "DO UPDATE SET encrypted=excluded.encrypted",
                         (account, self._cipher.encrypt(json.dumps(token).encode())))
        return token["access_token"]

    @staticmethod
    def _mock_exchange(request, prior, now):
        if request["url"] != "https://oauth2.googleapis.com/token" or request["data"]["scope"] != BLOGGER_SCOPE:
            raise PermissionError("BLOCKED_BY_CONFIGURATION")
        return {"refresh_token": prior.get("refresh_token", "mock-refresh"),
                "access_token": "mock-access-" + str(now), "expires": now + 3600}


class MockPublishingHTTP:
    """No network methods or injected I/O. Store the simulated remote receipt durably."""
    def __init__(self, *, ambiguous=False):
        self.ambiguous = ambiguous

    def submit(self, conn, request, binding, key, *, authorization=None):
        if stored := self.lookup(conn, key):
            return stored
        platform, account, destination, action, post = (
            binding[k] for k in ("platform", "account", "destination", "action", "post_id")
        )
        if platform == "BLOGGER" and not re.fullmatch(r"Bearer mock-access-\d+", authorization or ""):
            raise PermissionError("MOCK_BLOGGER_ACCESS_REQUIRED")
        if request != request_for(platform, destination, action, post, request["payload"]):
            raise PermissionError("MOCK_REQUEST_SCOPE_MISMATCH")
        existing = conn.execute("SELECT * FROM backlink_mock_posts WHERE id=?", (post,)).fetchone() if post else None
        if action != "DRAFT" and (not existing or (account, destination, platform) !=
                                     (existing["account"], existing["destination"], existing["platform"])):
            raise ValueError("UNKNOWN_DESTINATION_POST")
        if action == "PUBLISH" and (
            existing["fingerprint"] != binding["fingerprint"] or existing["status"] != "DRAFT"
        ):
            raise ValueError("PREVIEW_MUST_MATCH_REVIEWED_DRAFT")
        if action != "DRAFT" and existing["status"] != "DRAFT":
            raise ValueError("DRAFT_REQUIRED")
        post = post or str(int(key[:14], 16))
        status = "PUBLISHED" if action == "PUBLISH" else "DRAFT"
        host = "blogger.example" if platform == "BLOGGER" else urlsplit(destination).hostname
        url = f"https://{host}/mock/{post}"
        conn.execute("""INSERT INTO backlink_mock_posts VALUES (?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET fingerprint=excluded.fingerprint,status=excluded.status""",
                     (post, platform, account, destination, binding["fingerprint"], status, url))
        receipt = {"post_id": post, "url": url, "status": status, "mode": "MOCK",
                   "account": account, "platform": platform, "request_key": key}
        conn.execute("INSERT INTO backlink_mock_responses VALUES (?,?,?)", (key, post, json.dumps(receipt)))
        if self.ambiguous:
            raise MockAmbiguousResult()
        return receipt

    @staticmethod
    def lookup(conn, key):
        row = conn.execute("SELECT receipt FROM backlink_mock_responses WHERE request_key=?", (key,)).fetchone()
        return json.loads(row["receipt"]) if row else None


def authorized_destination(platform, account, value):
    if platform == "WORDPRESS":
        value = normalize_external_url(value).rstrip("/")
        if is_htd_host(urlsplit(value).hostname):
            raise PermissionError("HTD_WORDPRESS_READ_ONLY")
    if MOCK_ACCOUNTS.get((platform, account)) != value:
        raise PermissionError("DESTINATION_NOT_AUTHORIZED")
    return value


def request_for(platform, destination, action, post_id, content):
    if action not in {"DRAFT", "PUBLISH", "UPDATE"} or (action == "DRAFT") != (not post_id):
        raise ValueError("INVALID_PUBLISH_ACTION")
    if post_id and not re.fullmatch(r"[0-9]{1,24}", post_id):
        raise ValueError("INVALID_POST_ID")
    if platform == "BLOGGER":
        route = f"https://www.googleapis.com/blogger/v3/blogs/{destination}/posts"
        if action == "DRAFT":
            return {"method": "POST", "url": route, "params": {"isDraft": True}, "payload": content}
        return {"method": "POST" if action == "PUBLISH" else "PATCH",
                "url": f"{route}/{post_id}" + ("/publish" if action == "PUBLISH" else ""),
                "params": {}, "payload": {} if action == "PUBLISH" else content}
    if platform != "WORDPRESS":
        raise ValueError("MANUAL_EXPORT_ONLY")
    route = destination + "/wp-json/wp/v2/posts" + (f"/{post_id}" if post_id else "")
    payload = {k: v for k, v in content.items() if k in {"title", "content", "slug", "excerpt"}}
    payload["status"] = "publish" if action == "PUBLISH" else "draft"
    return {"method": "POST", "url": route, "params": {}, "payload": payload}


def publish_key(binding):
    fields = ("platform", "account", "destination", "action", "post_id", "fingerprint")
    data = {key: binding[key] for key in fields}
    if binding["action"] == "UPDATE":
        data.update(draft_id=binding["draft_id"], revision=binding["revision"])
    return content_binding_hash(data)
