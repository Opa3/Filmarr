"""The chat agent (Hermes Agent), as the settings page needs it.

The switch, the Seerr account and the language are the settings section ``hermes``
(``/api/v1/settings/hermes``), the reports the section ``hermes_reports``. Here is what does not
fit there: the token the agent shows at ``/mcp`` and the secret of the reports, which are made
here and shown once, the people of Seerr to choose the account from, the list of tools the
agent gets, and a test report.
"""

import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, FreshLogin, SettingsStoreDep
from filmarr.api.mcp import PATH
from filmarr.channels import channel_set
from filmarr.channels.hermes import HermesChannel
from filmarr.connections import NoConnectionError, get_connections
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.hermes import ALL_TOOLS
from filmarr.core.hermes.access import create_report_secret, create_token, delete_token, token_set
from filmarr.core.settings import InvalidSettingError, UnknownSettingError
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.integrations.base import IntegrationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hermes", tags=["hermes"])

MAX_ACCOUNTS = 500
"""More people than that are not chosen from a list."""


class ToolView(BaseModel):
    name: str
    title: str
    description: str
    read_only: bool
    destructive: bool
    """Takes away something that cannot be brought back (a download, a title)."""
    switch: Literal["decisions", "deletions"] | None
    """Served only while this switch of the section ``hermes`` is on."""


class HermesStatus(BaseModel):
    mcp_url: str
    """Where the agent connects: the address of Filmarr from the settings, else the one of this
    request, with ``/mcp``."""
    token_set: bool
    tools: list[ToolView]


class TokenCreated(BaseModel):
    token: str
    """Shown only in this answer. Filmarr keeps a hash only."""


class SecretCreated(BaseModel):
    secret: str
    """Shown only in this answer, to be entered in Hermes. Filmarr keeps it encrypted."""


class ReportTest(BaseModel):
    ok: bool
    message: str
    """What happened, in English, as the agent's webhook or the network said it."""


_FORM = Body(description="Changes of the section hermes_reports, saved or not.")


class SeerrAccount(BaseModel):
    id: int
    display_name: str
    jellyfin_username: str | None = None
    is_admin: bool
    can_request: bool


class SeerrAccounts(BaseModel):
    state: str
    """``ok``; ``no_connection`` (Seerr is not connected or switched off); ``error`` (Seerr
    did not answer, ``message`` says why)."""
    message: str = ""
    accounts: list[SeerrAccount] = []


@router.get("")
async def hermes_status(request: Request, store: SettingsStoreDep) -> HermesStatus:
    base = store.get(GeneralSettings).public_url or str(request.base_url).rstrip("/")
    return HermesStatus(
        mcp_url=f"{base}{PATH}",
        token_set=token_set(store),
        tools=[
            ToolView(
                name=spec.name,
                title=spec.title,
                description=spec.description,
                read_only=spec.read_only,
                destructive=spec.destructive,
                switch=spec.switch,
            )
            for spec in ALL_TOOLS
        ],
    )


@router.post("/token", status_code=status.HTTP_201_CREATED, dependencies=[FreshLogin])
async def create_hermes_token(store: SettingsStoreDep) -> TokenCreated:
    """Create a new token for the agent. The old one stops working at once."""
    return TokenCreated(token=await create_token(store))


@router.delete("/token", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hermes_token(store: SettingsStoreDep) -> None:
    await delete_token(store)


@router.get("/seerr-accounts")
async def seerr_accounts(context: ContextDep) -> SeerrAccounts:
    """The people of Seerr, to choose the account the agent's requests are made for."""
    found: list[SeerrAccount] = []
    try:
        async with get_connections(context).seerr() as seerr:
            while len(found) < MAX_ACCOUNTS:
                page = await seerr.list_users(take=100, skip=len(found))
                found += [
                    SeerrAccount(
                        id=user.id,
                        display_name=user.display_name,
                        jellyfin_username=user.jellyfin_username,
                        is_admin=user.is_admin,
                        can_request=user.can_request,
                    )
                    for user in page.items
                ]
                if not page.has_more or not page.items:
                    break
    except NoConnectionError:
        return SeerrAccounts(state="no_connection")
    except (IntegrationError, UnreadableCredentialsError) as exc:
        logger.info("Seerr's people could not be read: %s", exc)
        return SeerrAccounts(state="error", message=str(exc))
    return SeerrAccounts(state="ok", accounts=found)


@router.post("/reports/secret", status_code=status.HTTP_201_CREATED)
async def create_hermes_report_secret(store: SettingsStoreDep) -> SecretCreated:
    """Create a new secret for the reports. Hermes refuses reports signed with the old one."""
    return SecretCreated(secret=await create_report_secret(store))


@router.post("/reports/test")
async def test_hermes_reports(
    context: ContextDep,
    changes: Annotated[dict[str, Any] | None, _FORM] = None,
) -> ReportTest:
    """Send a real, signed test report with the values of the form."""
    channel = next(
        (
            channel
            for channel in context.service(channel_set).all()
            if isinstance(channel, HermesChannel)
        ),
        None,
    )
    if channel is None:  # pragma: no cover - the module is part of Filmarr
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no channel hermes")
    try:
        settings = channel.preview(changes or {})
    except InvalidSettingError as error:
        raise RequestValidationError(
            [
                {"type": "value_error", "loc": ("body", *field.split(".")), "msg": reason}
                for field, reason in error.errors.items()
            ]
        ) from None
    except UnknownSettingError as error:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body",), "msg": str(error)}]
        ) from None
    result = await channel.test(settings)
    return ReportTest(ok=result.ok, message=result.message)
