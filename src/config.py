"""Settings read from the environment / .env file (never hard-code secrets).
They are functions, not constants, so a test can change the environment and see the effect."""
import os

from dotenv import load_dotenv

load_dotenv()


def _get(name: str) -> str:
    return os.environ.get(name, "").strip()


def wolt_client_secret() -> str:
    """The secret Wolt uses to sign its webhooks."""
    return _get("WOLT_CLIENT_SECRET")


def wolt_api_base_url() -> str:
    """Where we fetch the full order from, e.g. the Wolt API (or the local fake one in the demo)."""
    return _get("WOLT_API_BASE_URL").rstrip("/")


def wolt_api_token() -> str:
    return _get("WOLT_API_TOKEN")


def bolt_webhook_secret() -> str:
    return _get("BOLT_WEBHOOK_SECRET")
