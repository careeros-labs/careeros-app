import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, PositiveInt, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All config comes from environment variables (prefix CAREEROS_), never from code."""

    model_config = SettingsConfigDict(env_prefix="CAREEROS_", env_file=".env", extra="ignore")

    # Anything other than "dev" is treated as a real server: secrets and a real mailer are required.
    env: str = "production"
    # Each database role logs in separately. A URL or a libpq "key=value" string.
    database_url: str = "postgresql://careeros_app@localhost:5433/careeros"
    migrate_database_url: str = "postgresql://careeros_migrator@localhost:5433/careeros"
    queue_database_url: str = "postgresql://careeros_queue@localhost:5433/careeros"
    ingest_database_url: str = "postgresql://careeros_ingest@localhost:5433/careeros"
    relay_database_url: str = "postgresql://careeros_relay@localhost:5433/careeros"
    # The built web app (apps/web/build/client), served at /. Unset in dev, where Vite serves it.
    web_dir: Path | None = None
    # The embedding model's files (platform/embed.py), put there by `worker_main fetch-model`.
    # Without them the worker makes no job vectors, and everything else works as before.
    embed_model_dir: Path = Path(__file__).resolve().parents[2] / ".models"
    # Signs CSRF tokens. Required outside dev; dev falls back to a random key per process.
    secret_key: SecretStr | None = None
    # The master key (KEK) that locks each person's data key: 32 random bytes, base64. Required,
    # dev too; changing it makes stored resumes and work status unreadable (platform/crypto.py).
    data_key: SecretStr | None = None
    # The legal log's own key (32 random bytes, base64), never the same as data_key: it seals the
    # caller's IP address in each legal-log row. Required outside dev (platform/legal_log.py).
    legal_log_key: SecretStr | None = None
    # Public address of the web app, used in emailed links.
    public_url: str = "http://localhost:5173"
    # Public address of this API, used where a mail program calls it (one-click unsubscribe).
    api_url: str = "http://localhost:8000"
    # While only the founders use the app: comma-separated emails that may sign in. Empty = nobody.
    allowed_emails: str = ""
    # Outgoing mail (sign-in links). Unset outside dev means the app refuses to start.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    mail_from: str = "CareerOS <no-reply@careeros.example>"
    # Browser-extension sign-in: comma-separated redirect addresses, matched exactly, e.g.
    # https://<extension-id>.chromiumapp.org/cb. Empty = the extension cannot sign in.
    extension_redirects: str = ""
    # true = the extension must sign in with DPoP (RFC 9449): plain Bearer grants are refused.
    # false = a sign-in with a DPoP proof is key-bound, one without stays Bearer (older extensions).
    oauth_require_dpop: bool = False
    # Sign in with Google (web app). Both unset = the button's start address answers 503.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Who may connect Gmail (comma list). Empty = nobody. For now only the founders.
    gmail_allowed_emails: str = ""
    # Who may turn on automatic simple replies (comma list). Empty = nobody. Founders only until a
    # lawyer and Google have reviewed sending.
    auto_reply_allowed_emails: str = ""
    # The terms and privacy notice people accept at sign-up. A new version asks everyone again.
    terms_version: str = "draft-2026-12"
    privacy_version: str = "draft-2026-12"
    # Proxies in front of the API whose X-Forwarded-For we believe: comma-separated addresses or
    # networks, e.g. 10.0.0.0/8. Empty = the header is ignored; the connection's address counts.
    trusted_proxies: str = ""
    # Rate limits: calls allowed per window (one minute; one hour for job capture; one day for
    # account exports). Reads are GET and HEAD; writes are every other method. Both per signed-in
    # person.
    limit_reads_per_user: PositiveInt = 120
    limit_writes_per_user: PositiveInt = 30
    limit_email_start_per_ip: PositiveInt = 10
    limit_email_verify_per_ip: PositiveInt = 10
    limit_google_callback_per_ip: PositiveInt = 10
    limit_oauth_token_per_ip: PositiveInt = 30
    limit_job_capture_per_user: PositiveInt = 30
    # Tailored resumes a person may start per day (UTC). Each one costs AI money.
    limit_tailorings_per_day: PositiveInt = 5
    # AI runs (tailorings) a person may start per calendar month (UTC).
    limit_ai_runs_per_month: PositiveInt = 100
    # Tailoring with Claude. Unset = tailoring answers 503 not_configured. Never logged.
    anthropic_api_key: SecretStr | None = None
    # Which brain does the AI work: Claude, or a free model on this Mac (Ollama's /v1 endpoint).
    # "local" needs no key. The local address must be this Mac (see check_local_url).
    ai_provider: Literal["anthropic", "local"] = "anthropic"
    local_ai_url: str = "http://127.0.0.1:11434"
    local_ai_model: str = "qwen3.5:9b"
    # The writer, and a different, cheaper checker: a model should not judge its own text.
    tailor_draft_model: str = "claude-sonnet-5-5"
    tailor_check_model: str = "claude-haiku-4-5-20251001"
    limit_account_export_per_user: PositiveInt = 3
    # "Sync now" presses per person a minute.
    limit_mail_sync_per_user: PositiveInt = 1
    limit_gmail_drafts_per_user: PositiveInt = 50  # a day
    # How often the scheduler syncs each connected mailbox, in minutes.
    mail_sync_minutes: PositiveInt = 15
    # How often the scheduler asks Gmail's history whether each mailbox has new mail, in seconds.
    # At least a minute: a typo like 1 would check every mailbox every round and burn Gmail quota.
    mail_quick_check_seconds: int = Field(default=120, ge=60)
    # How far back the first read of a mailbox, and "Read older mail again", look.
    mail_window_months: PositiveInt = 24
    # After this many syncs in a row left out a mail they could not read, log mail.skips_repeat
    # (an error) and warn the person in Settings; the log repeats every 10 runs after that.
    mail_skip_alert_runs: PositiveInt = 3

    @field_validator("local_ai_url")
    @classmethod
    def check_local_url(cls, value: str) -> str:
        # Nothing leaves the Mac: "local" means a loopback address only.
        parts = urlsplit(value)
        loopback = parts.hostname in ("127.0.0.1", "localhost", "::1")
        if parts.scheme not in ("http", "https") or not loopback:
            raise ValueError("CAREEROS_LOCAL_AI_URL must be on this Mac (127.0.0.1 or localhost)")
        return value.rstrip("/")

    @field_validator("trusted_proxies")
    @classmethod
    def _proxies_are_networks(cls, value: str) -> str:
        try:
            _networks(value)
        except ValueError as exc:
            raise ValueError(f"trusted_proxies: {exc}") from exc
        return value

    @property
    def allowed_email_set(self) -> frozenset[str]:
        return _emails(self.allowed_emails)

    @property
    def gmail_allowed_set(self) -> frozenset[str]:
        return _emails(self.gmail_allowed_emails)

    @property
    def auto_reply_allowed_set(self) -> frozenset[str]:
        return _emails(self.auto_reply_allowed_emails)

    @property
    def google_sign_in(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def extension_redirect_set(self) -> frozenset[str]:
        return frozenset(u.strip() for u in self.extension_redirects.split(",") if u.strip())

    @property
    def trusted_proxy_networks(self) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        return _networks(self.trusted_proxies)


def _networks(value: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    return tuple(
        ipaddress.ip_network(n.strip(), strict=False) for n in value.split(",") if n.strip()
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def _emails(value: str) -> frozenset[str]:
    return frozenset(e.strip().lower() for e in value.split(",") if e.strip())
