"""URL identity for external pages. HTD's internal canonicalizer has different rules."""
import ipaddress
import re
import unicodedata
from urllib.parse import quote, unquote, urlsplit, urlunsplit

_CREDENTIAL_KEYS = {
    "token", "accesstoken", "refreshtoken", "idtoken", "authtoken", "bearertoken", "apikey", "key",
    "password", "passwd", "secret", "clientsecret", "authorization", "auth", "session", "sessionid",
    "signature", "sig", "credential", "credentials", "code", "jwt", "oauth", "awsaccesskeyid",
    "securitytoken", "signedtoken", "clientassertion", "policy", "keypairid", "signedheaders",
    "sharedaccesssignature",
    "xapikey", "accesskey", "awssecretaccesskey", "secretkey", "clienttoken", "sessiontoken",
    "cookie", "setcookie", "sessioncookie", "csrftoken", "xsrftoken", "resettoken",
}
_URL_FIELDS = {"source_url", "target_url", "suggested_target", "scope_url", "final_url", "fetch_url", "target",
               "canonical", "redirect_chain", "alternatives"}
_URL_IN_TEXT = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
_URL_HIDDEN = "[URL_REDACTED]"


def _credential_parts(component):
    # Check escaped names and escaped delimiters before discarding a fragment
    # or preserving the query. Bounded decoding fails closed on deeper layers.
    for _ in range(6):
        for field in re.split(r"[?&;#/]", component):
            key, sep, _ = field.partition("=")
            if not sep:
                continue
            key = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", key).casefold())
            if key in _CREDENTIAL_KEYS or key.startswith(("xamz", "xgoog", "xms", "oauth")):
                raise ValueError("URL_CREDENTIAL_NOT_ALLOWED")
        decoded = unquote(component)
        if decoded == component:
            return
        component = decoded
    raise ValueError("INVALID_URL_ENCODING")


def redact_url_text(value: str) -> str:
    """Hide an unsafe URL in free text without returning its raw value."""
    def replace(match):
        candidate = match[0]
        try:
            normalize_external_url(candidate)
        except ValueError:
            return _URL_HIDDEN
        return candidate

    return _URL_IN_TEXT.sub(replace, value)


def safe_url_record(value, field=""):
    """Project a legacy record for UI/export. Never repair or fetch a rejected URL."""
    if isinstance(value, dict):
        return {key: safe_url_record(item, key) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        result = [safe_url_record(item, field) for item in value]
        return tuple(result) if isinstance(value, tuple) else result
    if isinstance(value, str):
        if field in _URL_FIELDS and value:
            try:
                normalize_external_url(value)
            except ValueError:
                return ""
            return value
        return redact_url_text(value)
    return value


def normalize_host(value: str) -> str:
    value = value.strip().lower().removesuffix(".")
    try:
        return ipaddress.ip_address(value).compressed
    except ValueError:
        host = value.encode("idna").decode("ascii")
        labels = host.split(".")
        if len(host) > 253 or len(labels) < 2 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        ):
            raise ValueError("INVALID_HOST")
        return host


def normalize_external_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("INVALID_URL")
    value = value.strip(" ")
    if re.search(r"[\\\x00-\x20\x7f]", value):
        raise ValueError("INVALID_URL")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError("INVALID_URL") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("INVALID_URL")
    if "@" in parts.netloc:
        raise ValueError("URL_CREDENTIAL_NOT_ALLOWED")
    if "%" in parts.netloc or port not in (None, 443 if parts.scheme == "https" else 80):
        raise ValueError("INVALID_AUTHORITY")
    if any(re.search(r"%(?![0-9a-fA-F]{2})", component) for component in (parts.path, parts.query, parts.fragment)):
        raise ValueError("INVALID_URL_ENCODING")
    _credential_parts(parts.query)
    _credential_parts(parts.fragment)
    try:
        host = normalize_host(parts.hostname)
        authority = f"[{host}]" if ":" in host else host
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        query = quote(parts.query, safe="/?%:@!$&'()*+,;=-._~[]")
    except UnicodeError:
        raise ValueError("INVALID_URL_ENCODING") from None
    return urlunsplit((parts.scheme, authority, path, query, ""))
