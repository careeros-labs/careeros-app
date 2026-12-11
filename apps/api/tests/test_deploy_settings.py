import re
from pathlib import Path

from careeros_api.settings import Settings

INFRA = Path(__file__).parents[3] / "infra"

# Settings the server keeps at the app's default, or sets somewhere other than the shared app env.
KEPT_DEFAULT = {
    "CAREEROS_TERMS_VERSION",
    "CAREEROS_PRIVACY_VERSION",
    "CAREEROS_MAIL_SYNC_MINUTES",
    "CAREEROS_MAIL_QUICK_CHECK_SECONDS",
    "CAREEROS_AUTO_REPLY_ALLOWED_EMAILS",
    "CAREEROS_MAIL_WINDOW_MONTHS",
    "CAREEROS_MAIL_SKIP_ALERT_RUNS",
    "CAREEROS_LIMIT_READS_PER_USER",
    "CAREEROS_LIMIT_WRITES_PER_USER",
    "CAREEROS_LIMIT_EMAIL_START_PER_IP",
    "CAREEROS_LIMIT_EMAIL_VERIFY_PER_IP",
    "CAREEROS_LIMIT_GOOGLE_CALLBACK_PER_IP",
    "CAREEROS_LIMIT_OAUTH_TOKEN_PER_IP",
    "CAREEROS_LIMIT_JOB_CAPTURE_PER_USER",
    "CAREEROS_LIMIT_GMAIL_DRAFTS_PER_USER",
    "CAREEROS_LIMIT_ACCOUNT_EXPORT_PER_USER",
    "CAREEROS_LIMIT_MAIL_SYNC_PER_USER",
    "CAREEROS_LIMIT_TAILORINGS_PER_DAY",
    "CAREEROS_LIMIT_AI_RUNS_PER_MONTH",
    "CAREEROS_AI_PROVIDER",  # "local" is for a Mac with Ollama, never the cloud (docs/local-ai.md)
    "CAREEROS_LOCAL_AI_URL",
    "CAREEROS_LOCAL_AI_MODEL",
    "CAREEROS_TAILOR_DRAFT_MODEL",
    "CAREEROS_TAILOR_CHECK_MODEL",
    "CAREEROS_WEB_DIR",  # set in the image (infra/docker/api.Dockerfile)
    "CAREEROS_EMBED_MODEL_DIR",  # the image fetches the model into the default folder
    "CAREEROS_MIGRATE_DATABASE_URL",  # set on the migrate service only
}


def setting_names() -> set[str]:
    return {f"CAREEROS_{name.upper()}" for name in Settings.model_fields}


def compose_app_env() -> set[str]:
    text = (INFRA / "compose.yaml").read_text()
    block = text.split("x-app-env: &app-env\n", 1)[1]
    # The block ends at the next top-level key, so blank lines inside it do not cut it short.
    block = re.split(r"^\S", block, maxsplit=1, flags=re.MULTILINE)[0]
    return set(re.findall(r"^  (CAREEROS_[A-Z0-9_]+):", block, flags=re.MULTILINE))


def compose_variables() -> set[str]:
    return set(re.findall(r"\$\{([A-Z0-9_]+)", (INFRA / "compose.yaml").read_text()))


def example_names() -> set[str]:
    text = (INFRA / ".env.example").read_text()
    return set(re.findall(r"^([A-Z0-9_]+)=", text, flags=re.MULTILINE))


def test_every_setting_reaches_the_app_containers() -> None:
    missing = setting_names() - KEPT_DEFAULT - compose_app_env()
    assert missing == set(), f"add to x-app-env in compose.yaml, or to KEPT_DEFAULT: {missing}"


def test_kept_defaults_are_real_settings() -> None:
    assert KEPT_DEFAULT - setting_names() == set()


def test_every_compose_variable_is_in_the_example_settings() -> None:
    missing = compose_variables() - example_names()
    assert missing == set(), f"add to infra/.env.example: {missing}"
