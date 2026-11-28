"""Safe logging utilities with automatic secret redaction for HTD SEO AI Command Center."""
import logging
import re
from pathlib import Path
from core.config import settings

SECRET_PATTERNS = [
    re.compile(r"(gsk_[A-Za-z0-9_-]{12,})"),
    re.compile(r"((?:api_key|apikey)=)[^&\s]+", re.IGNORECASE),
    re.compile(r"(AIza[0-9A-Za-z\-_]{25,})", re.IGNORECASE),
    re.compile(r"(Bearer\s+[A-Za-z0-9\-._~+/]+=*)", re.IGNORECASE),
    re.compile(r"(Basic\s+[A-Za-z0-9+/=]{10,})", re.IGNORECASE),
    re.compile(r"(ya29\.[0-9A-Za-z\-_]+)", re.IGNORECASE),
    re.compile(r"(1//[0-9A-Za-z\-_]+)", re.IGNORECASE),
]


class SecretRedactingFilter(logging.Filter):
    """Filter that scrubs API keys, OAuth tokens, and passwords from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pat in SECRET_PATTERNS:
            msg = pat.sub("[REDACTED_SECRET]", msg)
        for secret_val in [settings.gemini_api_key, settings.wp_app_password, settings.pagespeed_api_key, settings.qa_reviewer_api_key, settings.groq_api_key, settings.serpapi_api_key]:
            if secret_val and len(secret_val) > 4 and secret_val in msg:
                msg = msg.replace(secret_val, "[REDACTED_SECRET]")
        record.msg = msg
        record.args = ()
        return True


def get_logger(name: str = "htd_seo") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    redact_filter = SecretRedactingFilter()

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter("[%(asctime)s] %(levelname)s [%(name)s]: %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    console_handler.addFilter(redact_filter)
    logger.addHandler(console_handler)

    try:
        settings.logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(settings.logs_dir / "htd_seo_app.log", encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s [%(name)s]: %(message)s", "%Y-%m-%d %H:%M:%S")
        )
        file_handler.addFilter(redact_filter)
        logger.addHandler(file_handler)
    except OSError:
        pass

    return logger
