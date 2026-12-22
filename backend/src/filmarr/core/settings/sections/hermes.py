"""The chat agent Hermes: whether Filmarr serves it tools at ``/mcp``, in whose name, and
whether Filmarr reports back to it.

``hermes`` and ``hermes_reports`` are edited in the web UI (Einstellungen → Hermes) through the
general settings API; the secret of ``hermes_reports`` is made by ``/api/v1/hermes`` and never
shown again. ``hermes_access`` holds the hash of the agent's token and is managed only through
``/api/v1/hermes``: a hash is nothing to edit in a form. See ``docs/hermes.md``.
"""

from enum import StrEnum
from typing import ClassVar

from pydantic import Field, SecretStr

from filmarr.core.settings.base import BaseUrl, SettingsSection


class HermesLanguage(StrEnum):
    """Language of the sentences Filmarr gives the agent, and of the titles it searches."""

    DE = "de"
    EN = "en"


class HermesSettings(SettingsSection):
    """A chat agent (Hermes Agent, or any other MCP client) that finds and requests films and
    series for the person who writes to it, for example over Matrix.

    The agent calls Filmarr's tools at ``/mcp`` (``core/hermes/``). Its requests go to Seerr
    under one fixed Seerr account and need no approval. With ``people`` on,
    it tells apart who writes, and acts for that person instead (``core/hermes/caller.py``).
    """

    section: ClassVar[str] = "hermes"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Serve the tools at ``/mcp``. Needs a token as well (``/api/v1/hermes/token``)."""
    seerr_user_id: int | None = Field(default=None, ge=1)
    """The Seerr account the requests of the agent are made for. Chosen from Seerr's people
    in the web UI. ``None``: the agent can search, but not request."""
    language: HermesLanguage = HermesLanguage.DE
    decisions: bool = False
    """"Eingriffe über den Agenten erlauben": the tools that answer interventions
    (``core/hermes/decisions.py``) and the reports with their options. Off until an admin
    switches it on."""
    deletions: bool = False
    """"Löschen über den Agenten erlauben": the tool that deletes a film or a series
    (``delete_title``). A switch of its own, off until an admin switches it on."""
    people: bool = False
    """"Personen unterscheiden" (FP-22): every tool asks who wrote, and Filmarr acts for that
    person as Einstellungen → Personen allows it: requests under their own Seerr account, only
    their own requests in the lists, a clear no for anyone else. Off: every message counts as
    the operator's, and only ``seerr_user_id`` requests."""


class HermesReportSettings(SettingsSection):
    """Reports to the agent: Filmarr tells a webhook of Hermes what became of the titles the
    agent follows (``core/hermes/reports/``, sent by the channel ``channels/hermes.py``)."""

    section: ClassVar[str] = "hermes_reports"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """"Rückmeldungen senden". Off after the installation."""
    webhook_url: BaseUrl = ""
    """Route of the agent's webhook, for example ``http://hermes:8644/webhooks/filmarr``."""
    webhook_secret: SecretStr | None = None
    """Secret of that route. Every report is signed with it (HMAC-SHA256 over timestamp and
    body). Made by Filmarr and shown once (``POST /api/v1/hermes/reports/secret``)."""
    all_requests: bool = False
    """Report about every request in Seerr, not only those the agent follows."""

    def missing(self) -> list[str]:
        """What has to be filled in before a report can go out."""
        return [
            name
            for name, empty in (
                ("webhook_url", not self.webhook_url),
                ("webhook_secret", self.webhook_secret is None),
            )
            if empty
        ]


class HermesAccessSettings(SettingsSection):
    """The token of the agent."""

    section: ClassVar[str] = "hermes_access"

    token_hash: SecretStr | None = None
    """SHA-256 of the token. The token itself is shown once, when it is created."""
