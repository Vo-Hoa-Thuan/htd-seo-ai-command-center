"""Application configuration & secret management for HTD SEO AI Command Center."""
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

BASE_DIR = Path(__file__).resolve().parent.parent
_pilot_configuration = os.getenv("HTD_BACKLINK_PILOT_ISOLATED") == "1"
_test_workspace = None
if "pytest" in sys.modules or os.getenv("HTD_TEST_ISOLATION") == "1":
    from scripts.offline_guard import activate

    _test_workspace = activate(BASE_DIR)

PLACEHOLDER_SECRET_KEYS = {
    "",
    "replace_with_32_byte_fernet_or_random_secret_key",
    "htd-local-dev-secret-key-2026",
    "changeme",
}


def _skip_implicit_config():
    return _test_workspace is not None or _pilot_configuration or os.getenv('HTD_OFFLINE_TESTING') == '1'


def _load_dotenv_if_present() -> None:
    # Test children must remain isolated even when another module reloads config.
    if _skip_implicit_config():
        return
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_file, override=True, encoding='utf-8-sig')
    except ImportError:
        with open(env_file, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip()


_load_dotenv_if_present()


def reload_gemini_settings(env_file=None) -> bool:
    """Apply only Gemini key/model from an explicitly revisited configuration.

    Offline checks may supply a temporary file; they must never read real .env.
    Existing connector instances retain their credentials until their job ends.
    """
    if env_file is None and _skip_implicit_config():
        return False
    path=Path(env_file) if env_file is not None else BASE_DIR/'.env'
    if not path.is_file():return False
    from dotenv import dotenv_values
    try:values=dotenv_values(path,encoding='utf-8-sig')
    except (OSError,UnicodeError) as exc:raise ValueError('Không đọc được cấu hình Gemini từ .env.') from exc
    key=str(values.get('GEMINI_API_KEY',settings.gemini_api_key) or '').strip()
    model=str(values.get('GEMINI_MODEL_NAME',settings.gemini_model_name) or '').strip().removeprefix('models/')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',model):raise ValueError('GEMINI_MODEL_NAME phải là model ID, ví dụ gemini-2.5-flash.')
    changed=(key,model)!=(settings.gemini_api_key,settings.gemini_model_name)
    settings.gemini_api_key=key;settings.gemini_model_name=model
    return changed


def reload_writer_settings(env_file=None) -> bool:
    """Reload only explicit writer configuration; preserve all security flags."""
    if env_file is None and _skip_implicit_config():
        return False
    path = Path(env_file) if env_file is not None else BASE_DIR / '.env'
    if not path.is_file():
        return False
    from dotenv import dotenv_values
    try:
        values = dotenv_values(path, encoding='utf-8-sig')
        provider = str(values.get('WRITER_PROVIDER', settings.writer_provider)).strip().lower()
        model = str(values.get('OLLAMA_MODEL_NAME', settings.ollama_model_name)).strip()
        endpoint = str(values.get('OLLAMA_BASE_URL', settings.ollama_base_url)).strip()
        context = int(values.get('OLLAMA_CONTEXT_LENGTH', settings.ollama_context_length))
        output = int(values.get('OLLAMA_MAX_OUTPUT_TOKENS', settings.ollama_max_output_tokens))
        timeout = int(values.get('OLLAMA_TIMEOUT_SECONDS', settings.ollama_timeout_seconds))
        from connectors.ollama_llm import local_endpoint
        endpoint = local_endpoint(endpoint)
        if provider not in ('gemini', 'ollama') or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}', model) or 'cloud' in model.lower():
            raise ValueError()
        if not 2048 <= context <= 65536 or not 64 <= output <= 16384 or output >= context or not 10 <= timeout <= 900:
            raise ValueError()
    except (OSError, UnicodeError, ValueError, TypeError):
        raise ValueError('Cấu hình writer không hợp lệ: kiểm tra WRITER_PROVIDER và OLLAMA_*; Ollama chỉ dùng localhost.') from None
    changed = provider != settings.writer_provider
    if provider == 'gemini':
        changed = reload_gemini_settings(path) or changed
    for name, value in dict(writer_provider=provider, ollama_model_name=model, ollama_base_url=endpoint,
                            ollama_context_length=context, ollama_max_output_tokens=output, ollama_timeout_seconds=timeout).items():
        changed = changed or getattr(settings, name) != value
        setattr(settings, name, value)
    return changed


@dataclass
class AppConfig:
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    app_secret_key: str = field(default_factory=lambda: os.getenv("APP_SECRET_KEY", ""))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'data' / 'htd_seo.db').as_posix()}"
        )
    )
    sqlite_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("SQLITE_PATH", str(BASE_DIR / "data" / "htd_seo.db"))
        )
    )
    target_website_url: str = field(
        default_factory=lambda: os.getenv("TARGET_WEBSITE_URL", "https://htd.net.vn")
    )
    target_sitemap_url: str = field(
        default_factory=lambda: os.getenv("TARGET_SITEMAP_URL", "https://htd.net.vn/post-sitemap.xml")
    )

    # Crawler settings
    crawler_user_agent: str = field(
        default_factory=lambda: os.getenv(
            "CRAWLER_USER_AGENT", "HTD-SEO-CommandCenter-Auditor/1.0 (+https://htd.net.vn)"
        )
    )
    crawler_timeout_seconds: int = field(
        default_factory=lambda: int(os.getenv("CRAWLER_TIMEOUT_SECONDS", "15"))
    )
    crawler_rate_limit_seconds: float = field(
        default_factory=lambda: float(os.getenv("CRAWLER_RATE_LIMIT_SECONDS", "1.0"))
    )
    crawler_max_retries: int = field(
        default_factory=lambda: int(os.getenv("CRAWLER_MAX_RETRIES", "3"))
    )
    crawler_max_pages_per_run: int = field(
        default_factory=lambda: int(os.getenv("CRAWLER_MAX_PAGES_PER_RUN", "250"))
    )
    crawler_respect_robots_txt: bool = field(
        default_factory=lambda: os.getenv("CRAWLER_RESPECT_ROBOTS_TXT", "true").lower() == "true"
    )

    # Explicit local/cloud writer selection; never fall back automatically.
    writer_provider: str = field(default_factory=lambda: os.getenv('WRITER_PROVIDER', 'gemini').strip().lower())
    ollama_base_url: str = field(default_factory=lambda: os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434').strip())
    ollama_model_name: str = field(default_factory=lambda: os.getenv('OLLAMA_MODEL_NAME', 'qwen3:4b-instruct').strip())
    ollama_context_length: int = field(default_factory=lambda: int(os.getenv('OLLAMA_CONTEXT_LENGTH', '32768')))
    ollama_max_output_tokens: int = field(default_factory=lambda: int(os.getenv('OLLAMA_MAX_OUTPUT_TOKENS', '8192')))
    ollama_timeout_seconds: int = field(default_factory=lambda: int(os.getenv('OLLAMA_TIMEOUT_SECONDS', '600')))

    # Gemini AI (preserved when the local writer is selected)
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model_name: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash").strip().removeprefix('models/'))
    gemini_temperature: float = field(default_factory=lambda: float(os.getenv("GEMINI_TEMPERATURE", "0.2")))
    gemini_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "8192"))
    )
    allow_send_gsc_ga4_to_ai: bool = field(
        default_factory=lambda: os.getenv("ALLOW_SEND_GSC_GA4_TO_AI", "false").lower() == "true"
    )

    # Independent reviewer provider; Gemini remains the article writer.
    autonomous_mode: bool = field(default_factory=lambda: os.getenv("AUTONOMOUS_MODE", "false").lower() == "true")
    autonomous_daily_article_limit: int = field(default_factory=lambda: int(os.getenv("AUTONOMOUS_DAILY_ARTICLE_LIMIT", "3")))
    autonomous_serp_keywords_per_run: int = field(default_factory=lambda: int(os.getenv("AUTONOMOUS_SERP_KEYWORDS_PER_RUN", "3")))
    autonomous_plan_size: int = field(default_factory=lambda: int(os.getenv("AUTONOMOUS_PLAN_SIZE", "32")))
    allow_human_approved_wp_drafts: bool = field(default_factory=lambda: os.getenv("ALLOW_HUMAN_APPROVED_WP_DRAFTS", "false").lower() == "true")
    manual_review_only: bool = field(default_factory=lambda: os.getenv("HTD_MANUAL_REVIEW_ONLY", "false").lower() == "true")
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    groq_model_name: str = field(default_factory=lambda: os.getenv("GROQ_MODEL_NAME", "openai/gpt-oss-120b"))
    groq_free_review_mode: bool = field(default_factory=lambda: os.getenv('GROQ_FREE_REVIEW_MODE','false').lower()=='true')
    qa_reviewer_provider: str = field(default_factory=lambda: os.getenv("QA_REVIEWER_PROVIDER", "gemini").strip().lower())
    serp_provider: str = field(default_factory=lambda: os.getenv("SERP_PROVIDER", "custom").strip().lower())
    serpapi_api_key: str = field(default_factory=lambda: os.getenv("SERPAPI_API_KEY", ""))
    serpapi_gl: str = field(default_factory=lambda: os.getenv("SERPAPI_GL", "vn"))
    serpapi_hl: str = field(default_factory=lambda: os.getenv("SERPAPI_HL", "vi"))
    serpapi_location: str = field(default_factory=lambda: os.getenv("SERPAPI_LOCATION", ""))
    serpapi_cache_ttl_hours: int = field(default_factory=lambda: int(os.getenv("SERPAPI_CACHE_TTL_HOURS", "24")))
    serpapi_monthly_request_limit: int = field(default_factory=lambda: int(os.getenv("SERPAPI_MONTHLY_REQUEST_LIMIT", "250")))

    # Google OAuth / GSC / GA4
    qa_independent_review_required: bool = field(default_factory=lambda: os.getenv("QA_INDEPENDENT_REVIEW_REQUIRED", "true").lower() == "true")
    qa_independent_review_enabled: bool = field(default_factory=lambda: os.getenv("QA_INDEPENDENT_REVIEW_ENABLED", "true").lower() == "true")
    qa_reviewer_api_key: str = field(default_factory=lambda: os.getenv("QA_REVIEWER_API_KEY", ""))
    qa_reviewer_model: str = field(default_factory=lambda: os.getenv("QA_REVIEWER_MODEL", ""))
    qa_reviewer_timeout_seconds: int = field(default_factory=lambda: int(os.getenv("QA_REVIEWER_TIMEOUT_SECONDS", "20")))
    qa_reviewer_max_output_tokens: int = field(default_factory=lambda: int(os.getenv("QA_REVIEWER_MAX_OUTPUT_TOKENS", "2048")))
    qa_reviewer_call_cost_reserve_usd: float = field(default_factory=lambda: float(os.getenv("QA_REVIEWER_CALL_COST_RESERVE_USD", "0.05")))

    # Google OAuth / GSC / GA4
    google_oauth_client_secrets_file: str = field(
        default_factory=lambda: os.getenv(
            "GOOGLE_OAUTH_CLIENT_SECRETS_FILE", str(BASE_DIR / "secrets" / "google_client_secret.json")
        )
    )
    google_oauth_token_file: str = field(
        default_factory=lambda: os.getenv(
            "GOOGLE_OAUTH_TOKEN_FILE", str(BASE_DIR / "secrets" / "google_oauth_token.enc")
        )
    )
    gsc_site_url: str = field(default_factory=lambda: os.getenv("GSC_SITE_URL", "https://htd.net.vn/"))
    ga4_property_id: str = field(default_factory=lambda: os.getenv("GA4_PROPERTY_ID", ""))
    ga4_timezone: str = field(default_factory=lambda: os.getenv("GA4_TIMEZONE", "Asia/Ho_Chi_Minh"))
    ga4_key_events: List[str] = field(
        default_factory=lambda: [
            e.strip()
            for e in os.getenv("GA4_KEY_EVENTS", "generate_lead,click_zalo,click_hotline,purchase").split(",")
            if e.strip()
        ]
    )

    # PageSpeed
    pagespeed_api_key: str = field(default_factory=lambda: os.getenv("PAGESPEED_API_KEY", ""))
    pagespeed_cache_ttl_hours: int = field(
        default_factory=lambda: int(os.getenv("PAGESPEED_CACHE_TTL_HOURS", "24"))
    )

    # WordPress REST API (Draft-only by default, direct publish strictly disabled)
    wp_base_url: str = field(default_factory=lambda: os.getenv("WP_BASE_URL", "https://htd.net.vn"))
    wp_username: str = field(default_factory=lambda: os.getenv("WP_USERNAME", ""))
    wp_app_password: str = field(default_factory=lambda: os.getenv("WP_APP_PASSWORD", ""))
    wp_default_status: str = field(default_factory=lambda: os.getenv("WP_DEFAULT_STATUS", "draft"))
    wp_allow_direct_publish: bool = field(
        default_factory=lambda: os.getenv("WP_ALLOW_DIRECT_PUBLISH", "false").lower() == "true"
    )
    allow_autopublish: bool = field(
        default_factory=lambda: os.getenv("ALLOW_AUTOPUBLISH", "false").lower() == "true"
    )
    wp_read_only_mode: bool = field(
        default_factory=lambda: os.getenv("WP_READ_ONLY_MODE", "true").lower() == "true"
    )

    # Budget & Rate Limits (Master Prompt Section 11)
    daily_token_budget: int = field(
        default_factory=lambda: int(os.getenv("DAILY_TOKEN_BUDGET", "500000"))
    )
    daily_api_cost_limit_usd: float = field(
        default_factory=lambda: float(os.getenv("DAILY_API_COST_LIMIT", "5.0"))
    )
    max_concurrent_jobs: int = field(
        default_factory=lambda: int(os.getenv("MAX_CONCURRENT_JOBS", "3"))
    )
    max_qa_revisions: int = field(
        default_factory=lambda: int(os.getenv("MAX_QA_REVISIONS", "3"))
    )
    competitor_check_interval_hours: int = field(
        default_factory=lambda: int(os.getenv("COMPETITOR_CHECK_INTERVAL", "24"))
    )
    full_audit_interval_days: int = field(
        default_factory=lambda: int(os.getenv("FULL_AUDIT_INTERVAL", "7"))
    )
    cache_ttl_hours: int = field(
        default_factory=lambda: int(os.getenv("CACHE_TTL", "24"))
    )

    # Default paths
    sample_data_dir: Path = field(default_factory=lambda: BASE_DIR / "sample_data")
    prompts_dir: Path = field(default_factory=lambda: BASE_DIR / "prompts")
    exports_dir: Path = field(default_factory=lambda: (_test_workspace or BASE_DIR) / "exports")
    logs_dir: Path = field(default_factory=lambda: (_test_workspace or BASE_DIR) / "logs")
    secrets_dir: Path = field(default_factory=lambda: (_test_workspace or BASE_DIR) / "secrets")

    def has_custom_secret_key(self) -> bool:
        return bool(self.app_secret_key and self.app_secret_key.strip() not in PLACEHOLDER_SECRET_KEYS)

    def mask_secret(self, value: str) -> str:
        if not value:
            return "(Chưa cấu hình)"
        if len(value) <= 6:
            return "***"
        return f"{value[:3]}***{value[-3:]}"


settings = AppConfig()
