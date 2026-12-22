"""The token the agent shows at ``/mcp``, and the secret Filmarr signs its reports with.

A token of its own, not the API key of the admins: whoever holds it can use the agent's tools
and nothing else, and the API key is no token at ``/mcp``. Only its SHA-256 is stored
(settings section ``hermes_access``), so it is shown once when it is created.

The secret of the reports is the other way round: Filmarr signs with it, so it is stored
(encrypted, ``hermes_reports.webhook_secret``) and shown once, to be entered in Hermes.
"""

import hashlib
import hmac
import logging
import secrets

from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.hermes import HermesAccessSettings, HermesReportSettings
from filmarr.logging import register_secret

logger = logging.getLogger(__name__)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_set(store: SettingsStore) -> bool:
    return store.get(HermesAccessSettings).token_hash is not None


def check_token(store: SettingsStore, token: str) -> bool:
    """Whether ``token`` is the one that was created last."""
    stored = store.get(HermesAccessSettings).token_hash
    if stored is None or not token:
        return False
    if not hmac.compare_digest(_hash(token), stored.get_secret_value()):
        return False
    register_secret(token)
    return True


async def create_token(store: SettingsStore) -> str:
    """A new token, returned only this once. The old one stops working."""
    token = secrets.token_urlsafe(32)
    register_secret(token)
    await store.update(HermesAccessSettings, {"token_hash": _hash(token)})
    logger.info("New token for the chat agent created")
    return token


async def delete_token(store: SettingsStore) -> None:
    await store.update(HermesAccessSettings, {"token_hash": None})
    logger.info("Token of the chat agent deleted")


async def create_report_secret(store: SettingsStore) -> str:
    """A new secret for the webhook route of the reports (``hermes_reports``), returned only
    this once and stored encrypted. Hermes refuses reports signed with the old one."""
    secret = secrets.token_urlsafe(32)
    register_secret(secret)
    await store.update(HermesReportSettings, {"webhook_secret": secret})
    logger.info("New secret for the reports to the chat agent created")
    return secret
