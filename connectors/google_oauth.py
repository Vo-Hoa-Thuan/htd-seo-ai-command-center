"""Google OAuth2 Read-Only Desktop Connector & Strict Fernet Encrypted Token Manager for GSC and GA4.
Priority 2 & Priority 5 Compliance:
- Strictly uses `cryptography.fernet.Fernet` (NO XOR fallback allowed).
- Requires a dedicated application secret key (`APP_SECRET_KEY` or auto-generated local `secrets/.fernet.key` excluded from git/ZIP).
- Implements full OAuth2 Desktop Flow (`InstalledAppFlow.run_local_server`) and real token refresh via `https://oauth2.googleapis.com/token`.
"""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken
from google_auth_oauthlib.flow import InstalledAppFlow
import requests

from core.config import PLACEHOLDER_SECRET_KEYS, settings
from core.logging_utils import get_logger

logger = get_logger("google_oauth")

READONLY_SCOPES: List[str] = [
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
]

GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"


class SecurityConfigurationError(RuntimeError):
    """Raised when encryption key is missing, placeholder, or invalid."""


def _derive_fernet_key(raw_secret: str) -> bytes:
    """Derive or validate a 32-byte URL-safe base64 Fernet key from a strong secret string."""
    cleaned = (raw_secret or "").strip()
    if cleaned in PLACEHOLDER_SECRET_KEYS or len(cleaned) < 16:
        raise SecurityConfigurationError(
            "Bắt buộc cấu hình `APP_SECRET_KEY` riêng biệt (tối thiểu 16 ký tự hoặc Fernet key 32-byte) trong `.env` "
            "để mã hóa OAuth token. Không chấp nhận khóa mặc định/placeholder."
        )
    # Check if cleaned is already a valid 44-char base64 Fernet key
    try:
        if len(cleaned) == 44:
            decoded = base64.urlsafe_b64decode(cleaned.encode("ascii"))
            if len(decoded) == 32:
                return cleaned.encode("ascii")
    except Exception:
        pass
    digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class EncryptedTokenStore:
    """Encrypts and decrypts OAuth refresh tokens at-rest strictly using cryptography.fernet.Fernet."""

    def __init__(
        self,
        secret_key: Optional[str] = None,
        token_path: Optional[Path] = None,
        auto_generate_local_key_if_missing: bool = False,
    ):
        self.token_path = Path(token_path or settings.google_oauth_token_file)
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        raw_key = secret_key if secret_key is not None else settings.app_secret_key

        if (not raw_key or raw_key.strip() in PLACEHOLDER_SECRET_KEYS) and auto_generate_local_key_if_missing:
            local_key_file = settings.secrets_dir / ".local_fernet.key"
            local_key_file.parent.mkdir(parents=True, exist_ok=True)
            if local_key_file.exists():
                raw_key = local_key_file.read_text(encoding="utf-8").strip()
            else:
                raw_key = Fernet.generate_key().decode("ascii")
                local_key_file.write_text(raw_key, encoding="utf-8")
                try:
                    local_key_file.chmod(0o600)
                except OSError:
                    pass

        self._fernet_key = _derive_fernet_key(raw_key)
        self._fernet = Fernet(self._fernet_key)

    def encrypt_payload(self, data: Dict[str, Any]) -> bytes:
        raw_bytes = json.dumps(data, ensure_ascii=False).encode("utf-8")
        return self._fernet.encrypt(raw_bytes)

    def decrypt_payload(self, token_bytes: bytes) -> Dict[str, Any]:
        try:
            raw_bytes = self._fernet.decrypt(token_bytes)
            return json.loads(raw_bytes.decode("utf-8"))
        except InvalidToken as exc:
            raise SecurityConfigurationError(
                "Không thể giải mã file OAuth token bằng `APP_SECRET_KEY` hiện tại (Invalid Fernet Token)."
            ) from exc

    def save_token(self, token_data: Dict[str, Any]) -> Path:
        enc = self.encrypt_payload(token_data)
        self.token_path.write_bytes(enc)
        try:
            self.token_path.chmod(0o600)
        except OSError:
            pass
        logger.info("Saved Fernet-encrypted OAuth token to %s", self.token_path.name)
        return self.token_path

    def load_token(self) -> Optional[Dict[str, Any]]:
        if not self.token_path.exists():
            return None
        return self.decrypt_payload(self.token_path.read_bytes())


class GoogleOAuthDesktopManager:
    """Handles Desktop OAuth2 Authorization Flow and real Access Token Refresh for GSC & GA4."""

    def __init__(
        self,
        client_secrets_file: Optional[Path] = None,
        token_file: Optional[Path] = None,
        secret_key: Optional[str] = None,
    ):
        self.client_secrets_file = Path(client_secrets_file or settings.google_oauth_client_secrets_file)
        self.token_file = Path(token_file or settings.google_oauth_token_file)
        self.secret_key = secret_key

    def _get_store(self) -> EncryptedTokenStore:
        return EncryptedTokenStore(
            secret_key=self.secret_key,
            token_path=self.token_file,
            auto_generate_local_key_if_missing=False,
        )

    def run_desktop_oauth_flow(self, port: int = 0) -> Dict[str, Any]:
        """Launch local browser OAuth2 consent flow for Desktop App and store encrypted refresh token."""
        if not self.client_secrets_file.exists():
            raise FileNotFoundError(
                f"Không tìm thấy file OAuth Client Secret tại `{self.client_secrets_file}`. "
                "Hãy tải JSON OAuth Desktop Client từ Google Cloud Console và đặt vào `secrets/google_client_secret.json`."
            )

        store = self._get_store()
        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.client_secrets_file),
            scopes=READONLY_SCOPES,
        )

        # Let the library open the exact URL/state used by its callback server.
        # A second authorization_url() call in a browser thread can replace state.
        creds = flow.run_local_server(
            host="127.0.0.1",
            port=port,
            access_type="offline",
            prompt="consent",
            open_browser=True,
            timeout_seconds=180,
            authorization_prompt_message=None,
            success_message="Xác thực thành công! Bạn có thể đóng tab này lại và quay lại ứng dụng HTD Command Center.",
        )
        token_payload = {
            "access_token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri or GOOGLE_TOKEN_URI,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": list(creds.scopes or READONLY_SCOPES),
            "expiry": creds.expiry.isoformat() if creds.expiry else "",
        }
        store.save_token(token_payload)
        return {"status": "SUCCESS", "scopes": token_payload["scopes"], "token_file": str(self.token_file)}

    def get_valid_access_token(self, http_session: Optional[requests.Session] = None) -> str:
        """Load encrypted token and refresh via Google OAuth2 token endpoint if expired or missing access_token."""
        store = self._get_store()
        token_data = store.load_token()
        if not token_data:
            raise PermissionError(
                "Chưa có file OAuth token đã mã hóa. Vui lòng chạy xác thực OAuth2 Desktop trước."
            )

        access_token = token_data.get("access_token", "")
        expiry_str = token_data.get("expiry", "")
        needs_refresh = not access_token

        if expiry_str and not needs_refresh:
            try:
                exp_dt = datetime.fromisoformat(expiry_str.replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) >= (exp_dt - timedelta(seconds=60)):
                    needs_refresh = True
            except ValueError:
                needs_refresh = True

        if needs_refresh:
            refresh_token = token_data.get("refresh_token")
            client_id = token_data.get("client_id")
            client_secret = token_data.get("client_secret")
            token_uri = token_data.get("token_uri") or GOOGLE_TOKEN_URI

            if not (refresh_token and client_id and client_secret):
                raise PermissionError("Token OAuth thiếu `refresh_token`, `client_id` hoặc `client_secret`.")

            sess = http_session or requests
            resp = sess.post(
                token_uri,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                raise PermissionError(f"Làm mới OAuth Access Token thất bại (HTTP {resp.status_code}): {resp.text}")

            refreshed = resp.json()
            access_token = refreshed["access_token"]
            expires_in = int(refreshed.get("expires_in", 3600))
            token_data["access_token"] = access_token
            token_data["expiry"] = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
            store.save_token(token_data)

        return str(access_token)


def check_oauth_readiness() -> Tuple[bool, str]:
    """Check whether APP_SECRET_KEY, client secret file, and encrypted OAuth token are present."""
    if not settings.has_custom_secret_key():
        return (
            False,
            "Chưa cấu hình `APP_SECRET_KEY` riêng trong `.env`. Hệ thống đang sử dụng dữ liệu SNAPSHOT/DEMO.",
        )
    token_path = Path(settings.google_oauth_token_file)
    client_file = Path(settings.google_oauth_client_secrets_file)
    if token_path.exists():
        try:
            store = EncryptedTokenStore()
            token_data = store.load_token()
            if token_data and (token_data.get("refresh_token") or token_data.get("access_token")):
                return True, "Đã có OAuth Token mã hóa Fernet hợp lệ."
        except Exception as exc:
            return False, f"Lỗi giải mã OAuth Token: {exc}"
    if client_file.exists():
        return False, f"Đã tìm thấy `{client_file.name}`, cần bấm xác thực OAuth2 Desktop trên trình duyệt."
    return (
        False,
        "Chưa cấu hình `secrets/google_client_secret.json`. Đang ở chế độ SNAPSHOT/DEMO an toàn.",
    )
