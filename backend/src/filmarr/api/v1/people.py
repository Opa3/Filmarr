"""People (FP-22): who is who across Seerr, Jellyfin, the logins and the chat.

One call gives the page all it needs: the people with their accounts, every account Filmarr
knows (to choose from) and the suggestions. Seerr's people are asked live; without Seerr the
page still works with Jellyfin and the logins. See ``docs/personen.md``.
"""

import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Response, status
from pydantic import BaseModel, Field

from filmarr.api.deps import ContextDep, SessionDep
from filmarr.connections import NoConnectionError, get_connections
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.people.accounts import (
    AccountRef,
    InvalidKeyError,
    KnownAccount,
    by_ref,
    seerr_accounts,
    seerr_people,
    stored_accounts,
)
from filmarr.core.people.store import (
    AccountTakenError,
    PersonRow,
    delete_person,
    get_person,
    list_people,
    owners,
    save_person,
)
from filmarr.core.people.suggest import Reason, suggest
from filmarr.core.settings.sections.hermes import HermesSettings
from filmarr.db.models.people import AccountKind, HermesAccess, PersonAccount
from filmarr.integrations.base import IntegrationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/people", tags=["people"])


class AccountOut(BaseModel):
    kind: AccountKind
    key: str
    """Seerr: the id; Jellyfin: the account id; login: the login name; chat: the name in the
    chat, in lower case."""
    label: str
    """The name the service shows now, else the one saved with the person."""
    person_id: int | None = None
    admin: bool = False
    """Admin in its service (Seerr, Jellyfin) or in Filmarr (login)."""
    gone: bool = False
    """The service does not list it (any more). Seerr's people only while Seerr answered."""
    method: str | None = None
    """Logins: ``local`` or ``oidc``."""
    jellyfin_username: str | None = None
    """Seerr: the Jellyfin account Seerr knows the person by."""


class PersonOut(BaseModel):
    id: int
    name: str
    hermes: HermesAccess
    """What the person may do through the chat agent while it tells people apart
    (``hermes.people``): ``none``, ``request`` (search, request, own requests) or ``admin``
    (everything the agent can do for the operator)."""
    accounts: list[AccountOut]


class SuggestionOut(BaseModel):
    person_id: int | None
    """Add the accounts to this person; ``None``: make a new one."""
    name: str
    accounts: list[AccountOut]
    """Only accounts that belong to nobody yet."""
    reasons: list[Reason]
    """``seerr_jellyfin``: Seerr names the Jellyfin account. ``email``: Seerr and the login have
    the same e-mail address. ``name``: login and Jellyfin account have the same name."""


class SeerrState(BaseModel):
    state: Literal["ok", "no_connection", "error"]
    message: str = ""


class PeoplePage(BaseModel):
    people: list[PersonOut]
    accounts: list[AccountOut]
    """Every account Filmarr knows of, assigned or not; chat names only where assigned."""
    suggestions: list[SuggestionOut]
    seerr: SeerrState
    hermes_people: bool
    """Whether the chat agent tells people apart (Einstellungen → Hermes). Off, ``hermes`` of a
    person changes nothing."""


class AccountIn(BaseModel):
    kind: AccountKind
    key: str = Field(min_length=1, max_length=255)


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=255, pattern=r"\S")
    hermes: HermesAccess = HermesAccess.NONE
    accounts: list[AccountIn] = Field(default_factory=list, max_length=50)


class PersonPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255, pattern=r"\S")
    hermes: HermesAccess | None = None
    accounts: list[AccountIn] | None = Field(default=None, max_length=50)


_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such person."},
    409: {"description": "``account_taken``: an account belongs to another person."},
    422: {"description": "``invalid_account``: a key does not fit its kind."},
}

PersonId = Annotated[int, Path(ge=1)]


@router.get("")
async def people_page(session: SessionDep, context: ContextDep) -> PeoplePage:
    """The people, every known account and the suggestions."""
    known, seerr = await _known(session, context)
    rows = await list_people(session)
    assigned = await owners(session)
    found = by_ref(known)
    accounts = [_account_out(account, assigned.get(account.ref)) for account in known]
    accounts += [
        _stored_out(
            row, person.person.id, gone=seerr.state == "ok" or row.kind is not AccountKind.SEERR
        )
        for person in rows
        for row in person.accounts
        if AccountRef(row.kind, row.key) not in found
    ]
    names = {row.person.id: row.person.name for row in rows}
    suggestions = suggest(known, assigned, names)
    return PeoplePage(
        people=[_person_out(row, found, seerr) for row in rows],
        accounts=accounts,
        suggestions=[
            SuggestionOut(
                person_id=item.person_id,
                name=item.name,
                accounts=[_account_out(account, None) for account in item.accounts],
                reasons=item.reasons,
            )
            for item in suggestions
        ],
        seerr=seerr,
        hermes_people=context.settings_store.get(HermesSettings).people,
    )


@router.post("", status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def create_person(body: PersonIn, session: SessionDep, context: ContextDep) -> PersonOut:
    """A new person with these accounts (a suggestion confirmed, or made by hand)."""
    known, seerr = await _known(session, context)
    row = await _save(session, None, body.name, body.hermes, body.accounts, known)
    await session.commit()
    return _person_out(row, by_ref(known), seerr)


@router.patch("/{person_id}", responses=_ERRORS)
async def change_person(
    person_id: PersonId, body: PersonPatch, session: SessionDep, context: ContextDep
) -> PersonOut:
    """Rename a person or replace their accounts. Only what is sent changes."""
    current = await get_person(session, person_id)
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "not_found"})
    known, seerr = await _known(session, context)
    row = await _save(session, current, body.name, body.hermes, body.accounts, known)
    await session.commit()
    return _person_out(row, by_ref(known), seerr)


@router.delete("/{person_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def remove_person(person_id: PersonId, session: SessionDep) -> Response:
    """Forget a person. Their accounts in Seerr, Jellyfin and Keycloak stay as they are."""
    if not await delete_person(session, person_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "not_found"})
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------ helpers


async def _known(session: SessionDep, context: ContextDep) -> tuple[list[KnownAccount], SeerrState]:
    """Seerr's people (live) and the accounts of Jellyfin and the logins."""
    seerr: list[KnownAccount] = []
    try:
        async with get_connections(context).seerr() as portal:
            seerr = seerr_accounts(await seerr_people(portal))
    except NoConnectionError:
        state = SeerrState(state="no_connection")
    except (IntegrationError, UnreadableCredentialsError) as exc:
        logger.info("Seerr's people could not be read: %s", exc)
        state = SeerrState(state="error", message=str(exc))
    else:
        state = SeerrState(state="ok")
    return seerr + await stored_accounts(session), state


async def _save(
    session: SessionDep,
    current: PersonRow | None,
    name: str | None,
    hermes: HermesAccess | None,
    accounts: list[AccountIn] | None,
    known: list[KnownAccount],
) -> PersonRow:
    refs = [AccountRef(item.kind, item.key) for item in accounts] if accounts is not None else None
    try:
        return await save_person(
            session,
            person=current.person if current else None,
            name=name,
            hermes=hermes,
            accounts=refs,
            known=by_ref(known),
        )
    except InvalidKeyError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": "invalid_account", "message": str(exc)}
        ) from None
    except AccountTakenError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "account_taken",
                "kind": exc.ref.kind.value,
                "key": exc.ref.key,
                "person": exc.person.name,
                "person_id": exc.person.id,
            },
        ) from None


def _account_out(account: KnownAccount, person_id: int | None) -> AccountOut:
    return AccountOut(
        kind=account.kind,
        key=account.key,
        label=account.label,
        person_id=person_id,
        admin=account.admin,
        gone=account.gone,
        method=account.method,
        jellyfin_username=account.jellyfin_username,
    )


def _stored_out(row: PersonAccount, person_id: int, *, gone: bool) -> AccountOut:
    return AccountOut(
        kind=row.kind,
        key=row.key,
        label=row.label or row.key,
        person_id=person_id,
        gone=gone and row.kind is not AccountKind.CHAT,
    )


def _person_out(
    row: PersonRow, known: dict[AccountRef, KnownAccount], seerr: SeerrState
) -> PersonOut:
    accounts: list[AccountOut] = []
    for account in row.accounts:
        found = known.get(AccountRef(account.kind, account.key))
        if found is not None:
            accounts.append(_account_out(found, row.person.id))
        else:
            # Not listed: gone, unless it is a chat name or Seerr did not answer.
            listed = seerr.state == "ok" or account.kind is not AccountKind.SEERR
            accounts.append(_stored_out(account, row.person.id, gone=listed))
    return PersonOut(
        id=row.person.id, name=row.person.name, hermes=row.person.hermes, accounts=accounts
    )
