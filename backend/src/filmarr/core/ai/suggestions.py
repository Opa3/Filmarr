"""Suggestions of films and series for a person or the household (FP-23.1, ``docs/ki.md``).

Two questions, both answered by the language model and both only a suggestion:

- **Something new**: what the people watched goes to the model as their taste (the titles
  watched last, with how far they got), and a sentence of the person if there is one ("wir
  haben einen geselligen Abend"). The model names films and series; Filmarr looks each one up
  in Seerr and keeps only hits whose title and year fit. What Seerr shows as there or asked for
  is left out, and so is what the people already watched. Each suggestion is a real entry with
  its TMDB id, so a click can request it.
- **From the library**: the model chooses from a list of what is in Jellyfin and what the
  people have not watched yet. It answers with the numbers of the list, so it cannot invent a
  title.

The history is read from Filmarr's copy of Jellyfin's watch states (``core/playback``). It
reaches the model as data, without the names of the accounts. With the switch ``audioarr``
→ ``audiobooks_in_suggestions`` on, the audiobooks the person listened to in AudioARR go with it
(``docs/vorschlaege-gemeinsam.md``).
"""

import logging
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.ai.guard import Data
from filmarr.core.ai.service import AiError, AiRequest, AiService
from filmarr.core.companion.taste import Audiobooks, Entry, lines
from filmarr.core.people.accounts import AccountRef
from filmarr.core.people.store import get_person, owners
from filmarr.core.playback.queries import watched_titles
from filmarr.core.requests.create import Seerr
from filmarr.db.models.people import AccountKind, PersonAccount
from filmarr.db.models.playback import MediaAccount
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.base import IntegrationError
from filmarr.integrations.portal.base import MediaStatus, RequestPortal, SearchResult

logger = logging.getLogger(__name__)

FEATURE = "suggestions"
MAX_WISH = 500
"""Characters of the sentence a person may add."""
MAX_ASKED = 20
"""Most suggestions the model is asked for in one call."""
LIBRARY_CHOICES = 150
"""Titles of the library the model chooses from, picked at random for variety."""
MAX_REASON = 300
MAX_AUDIOBOOKS = 40
"""Audiobooks of AudioARR the model sees, the newest first."""
IN_LIBRARY = (TitleStatus.AVAILABLE, TitleStatus.COMPLETE, TitleStatus.PARTIAL)

TASK = """\
Suggest films and series for {audience}.

- <data kind="watch_history"> lists what they watched, the latest first: how far they got \
("finished", "N episodes seen") and when. Finished titles and titles they watched often say \
most about their taste. Everything they watched is in this list, so never suggest it again.
- <data kind="audiobooks_heard">, if present, lists audiobooks they listened to, the latest \
first. It is no list of films: use it as a hint for the stories, genres and tone they like, and \
suggest films or series that follow from it (an adaptation of a book they heard, the same \
world or the same mood). Never suggest an audiobook.
- <data kind="user_request"> is a sentence they wrote about this evening or what they would \
like. It matters more than the history. Follow it, also when it asks for something the history \
does not show (a comedy for a party, something for children, a short film).
{scope}
For each suggestion give the reason in German, one or two sentences, at most 250 characters, \
and name in based_on up to three titles of the history it follows from (or none, if the reason \
is the sentence they wrote). Best fit first, no two suggestions that are the same title. \
understood: one sentence in German saying what you took the request to be."""

SCOPE_NEW = """\
Suggest {count} films or series that they do not know yet and that fit. Mix well-known and \
lesser-known titles. Give the title as it is known in German-speaking countries or the original \
title, and the year of the first showing. Only real titles; if you are not sure that one exists, \
leave it out.
{kind}"""

SCOPE_LIBRARY = """\
- <data kind="library"> lists what they can watch right now and have not watched, one entry \
each with a ref. Choose {count} of them that fit best. Answer with the ref exactly as given; \
choose nothing that is not in the list.
{kind}"""

KIND_NOTE = {
    TitleKind.MOVIE: "Only films.",
    TitleKind.SERIES: "Only series.",
    None: "Films and series are both fine.",
}


class Scope(StrEnum):
    NEW = "new"
    """Something they could ask for."""
    LIBRARY = "library"
    """Something that is already in Jellyfin."""


class SuggestionError(AiError):
    """A suggestion cannot be made, and why: no history and no sentence, a person without an
    account in Jellyfin, Seerr not reachable. Shown in the web UI."""


@dataclass(frozen=True)
class SuggestionQuery:
    scope: Scope = Scope.NEW
    person_id: int | None = None
    """Whose taste: a person of ``people``. ``None``: everyone's."""
    user_id: str | None = None
    """Or whose taste as an account of Jellyfin, which needs no person to be set up first.
    One of the two at most."""
    kind: TitleKind | None = None
    wish: str = ""
    count: int = 6
    history_titles: int = 60
    actor: str = "system"


class Pick(BaseModel):
    """One suggestion as the model gives it."""

    title: str = ""
    year: int | None = None
    kind: Literal["movie", "series"] = "movie"
    ref: str | None = None
    """Library: the ref of the entry that was chosen."""
    reason: str = ""
    based_on: list[str] = Field(default_factory=list)


class Picks(BaseModel):
    """What the model has to answer."""

    understood: str = ""
    picks: list[Pick] = Field(default_factory=list)


class Suggestion(BaseModel):
    """One suggestion as it is shown."""

    kind: TitleKind
    tmdb_id: int | None
    title: str
    year: int | None
    overview: str
    reason: str
    based_on: list[str]
    title_id: int | None = None
    """The title in Filmarr, if the library has it: the link and the poster."""
    state: Literal["new", "available"]


class SuggestionRun(BaseModel):
    """The result of one run, as the job returns it."""

    scope: Scope
    person: str | None
    """Whose taste, ``None``: everyone's."""
    person_id: int | None = None
    """The person in Filmarr the taste belongs to, if there is one: a request from this run
    goes out in their name."""
    wish: str
    understood: str
    history: int
    """How many watched titles the model saw."""
    audiobooks: int = 0
    """How many audiobooks of AudioARR the model saw as well (0 while that is off)."""
    items: list[Suggestion]
    left_out: int
    """What the model named and Filmarr did not show: not found in Seerr, there or asked for
    already, watched, or twice."""


def _label(title: Title) -> str:
    kind = "Film" if title.kind is TitleKind.MOVIE else "Serie"
    name = title.name or f"{kind} {title.tmdb_id or title.id}"
    return f"{name} ({title.year}), {kind}" if title.year else f"{name}, {kind}"


def _how_far(items: int, finished: int, kind: TitleKind) -> str:
    if kind is TitleKind.MOVIE:
        return "finished" if finished else "started"
    if finished == items:
        return f"{items} episodes seen"
    return f"{items} episodes seen, {finished} finished"


def normalized(text: str) -> str:
    """A title for comparing: lower case, no accents, no punctuation, no leading article."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(char for char in folded if not unicodedata.combining(char))
    words = re.sub(r"[^a-z0-9ß]+", " ", letters.replace("&", " and ")).split()
    if words and words[0] in ("the", "der", "die", "das", "a", "an", "ein", "eine"):
        words = words[1:]
    return " ".join(words)


def same_title(pick: Pick, hit: SearchResult) -> bool:
    """Whether a hit of Seerr is the title the model named: same kind, the same title in the
    title or the original title, and the year within one."""
    if hit.kind.value != pick.kind:
        return False
    wanted = normalized(pick.title)
    if not wanted or wanted not in {
        normalized(name) for name in (hit.title, hit.original_title or "") if name
    }:
        return False
    return pick.year is None or hit.year is None or abs(pick.year - hit.year) <= 1


@dataclass(frozen=True)
class Audience:
    """Whose taste a run goes by."""

    name: str
    user_ids: list[str]
    """The accounts in Jellyfin whose history counts."""
    person_id: int | None
    logins: list[str] = field(default_factory=list)
    """The logins of the person: AudioARR knows them by it."""


async def _audience(session: AsyncSession, query: SuggestionQuery) -> Audience | None:
    """The person or account of the query, ``None`` for everyone. Raises ``SuggestionError``."""
    if query.user_id is not None:
        return await _account(session, query.user_id)
    if query.person_id is None:
        return None
    row = await get_person(session, query.person_id)
    if row is None:
        raise SuggestionError("Diese Person gibt es nicht (mehr)")
    keys = [account.key for account in row.accounts if account.kind is AccountKind.JELLYFIN]
    if not keys:
        raise SuggestionError(
            f"Für {row.person.name} ist kein Jellyfin-Konto eingetragen "
            "(Einstellungen, Personen), ohne das gibt es keinen Verlauf"
        )
    return Audience(row.person.name, keys, row.person.id, _logins(row.accounts))


async def _account(session: AsyncSession, user_id: str) -> Audience:
    """An account of Jellyfin as the audience: under the name of the person who owns it, if one
    does (then a request goes out in their name), else under the name of the account."""
    account = await session.scalar(select(MediaAccount).where(MediaAccount.user_id == user_id))
    if account is None:
        raise SuggestionError("Dieses Konto kennt Filmarr nicht (mehr)")
    owner = (await owners(session)).get(AccountRef(AccountKind.JELLYFIN, account.user_id))
    row = await get_person(session, owner) if owner is not None else None
    if row is not None:
        return Audience(row.person.name, [account.user_id], row.person.id, _logins(row.accounts))
    return Audience(account.name, [account.user_id], None)


def _logins(accounts: Sequence[PersonAccount]) -> list[str]:
    return [account.key for account in accounts if account.kind is AccountKind.LOGIN]


async def _titles(session: AsyncSession, ids: Sequence[int]) -> dict[int, Title]:
    if not ids:
        return {}
    rows = await session.scalars(select(Title).where(Title.id.in_(list(ids))))
    return {title.id: title for title in rows}


def _when(moment: datetime | None) -> str:
    return f", last on {moment:%Y-%m-%d}" if moment else ""


async def suggest(
    session: AsyncSession,
    ai: AiService,
    services: Seerr,
    query: SuggestionQuery,
    *,
    audiobooks: Audiobooks | None = None,
) -> SuggestionRun:
    """Ask the model, check what it names, and return what is left. Raises ``AiError``
    (``SuggestionError`` among them) with a sentence for the web UI.

    ``audiobooks`` asks AudioARR what the person listened to (only for a person with a login,
    never for everyone's taste); the job passes it while the switch for it is on."""
    wish = " ".join(query.wish.split())[:MAX_WISH]
    audience = await _audience(session, query)
    person = audience.name if audience else None

    watched = await watched_titles(session, user_ids=audience.user_ids if audience else None)
    titles = await _titles(session, [entry.title_id for entry in watched])
    history = [entry for entry in watched if entry.title_id in titles][: query.history_titles]
    heard: list[Entry] = []
    if audiobooks is not None and audience is not None and audience.logins:
        heard = list(await audiobooks(audience.logins))[:MAX_AUDIOBOOKS]
    if not history and not wish and not heard:
        raise SuggestionError(
            "Es gibt noch keinen Verlauf, aus dem sich etwas vorschlagen ließe. Schreib "
            "dazu, wonach euch ist, oder warte, bis Jellyfin etwas gemeldet hat"
        )

    asked = min(query.count * 2, MAX_ASKED) if query.scope is Scope.NEW else query.count
    data = [
        Data(
            "watch_history",
            "; ".join(
                f"{_label(titles[entry.title_id])}: "
                f"{_how_far(entry.items, entry.finished, titles[entry.title_id].kind)}"
                f"{_when(entry.last_at)}"
                for entry in history
            )
            or "(nothing watched yet)",
        )
    ]
    if heard:
        data.append(Data("audiobooks_heard", lines(heard)))
    if wish:
        data.append(Data("user_request", wish))

    candidates: dict[str, Title] = {}
    if query.scope is Scope.LIBRARY:
        candidates = await _candidates(session, query.kind, {entry.title_id for entry in watched})
        if not candidates:
            raise SuggestionError("In Jellyfin liegt nichts, das ihr noch nicht gesehen habt")
        data.extend(Data("library", _label(title), ref=ref) for ref, title in candidates.items())
        scope = SCOPE_LIBRARY.format(count=asked, kind=KIND_NOTE[query.kind])
    else:
        scope = SCOPE_NEW.format(count=asked, kind=KIND_NOTE[query.kind])
    who = "one person of the household" if person else "a household that watches together"
    result = await ai.ask(
        AiRequest(
            feature=FEATURE,
            task=TASK.format(audience=who, scope=scope),
            data=data,
            output=Picks,
            actor=query.actor,
        )
    )
    answer = result.value

    if query.scope is Scope.LIBRARY:
        items, left_out = _from_library(answer, candidates, query)
    else:
        items, left_out = await _from_seerr(services, answer, titles, query)
    return SuggestionRun(
        scope=query.scope,
        person=person,
        person_id=audience.person_id if audience else None,
        wish=wish,
        understood=answer.understood.strip()[:MAX_REASON],
        history=len(history),
        audiobooks=len(heard),
        items=items,
        left_out=left_out,
    )


async def _candidates(
    session: AsyncSession, kind: TitleKind | None, watched: set[int]
) -> dict[str, Title]:
    """Titles in Jellyfin nobody of the audience watched, a different pick each time."""
    stmt = select(Title).where(Title.status.in_(IN_LIBRARY), Title.name != "")
    if kind is not None:
        stmt = stmt.where(Title.kind == kind)
    if watched:
        stmt = stmt.where(Title.id.not_in(watched))
    rows = await session.scalars(stmt.order_by(func.random()).limit(LIBRARY_CHOICES))
    return {f"t{title.id}": title for title in rows}


def _from_library(
    answer: Picks, candidates: dict[str, Title], query: SuggestionQuery
) -> tuple[list[Suggestion], int]:
    items: list[Suggestion] = []
    seen: set[int] = set()
    for pick in answer.picks:
        title = candidates.get(pick.ref or "")
        if title is None or title.id in seen:
            continue
        seen.add(title.id)
        items.append(
            Suggestion(
                kind=title.kind,
                tmdb_id=title.tmdb_id,
                title=title.name,
                year=title.year,
                overview="",
                reason=pick.reason.strip()[:MAX_REASON],
                based_on=_based_on(pick),
                title_id=title.id,
                state="available",
            )
        )
    return items[: query.count], max(0, len(answer.picks) - len(items[: query.count]))


def _based_on(pick: Pick) -> list[str]:
    return [name.strip()[:120] for name in pick.based_on if name.strip()][:3]


async def _from_seerr(
    services: Seerr, answer: Picks, titles: dict[int, Title], query: SuggestionQuery
) -> tuple[list[Suggestion], int]:
    known_tmdb = {
        (title.kind, title.tmdb_id) for title in titles.values() if title.tmdb_id is not None
    }
    items: list[Suggestion] = []
    seen: set[tuple[TitleKind, int]] = set()
    try:
        async with services.seerr() as seerr:
            for pick in answer.picks:
                if len(items) >= query.count:
                    break
                hit = await _lookup(seerr, pick)
                if hit is None or (query.kind is not None and hit.kind.value != query.kind.value):
                    continue
                kind = TitleKind(hit.kind.value)
                key = (kind, hit.tmdb_id)
                if key in seen or key in known_tmdb:
                    continue
                status = hit.status()
                if status.in_library or status.requested or status is MediaStatus.BLOCKLISTED:
                    continue
                seen.add(key)
                items.append(
                    Suggestion(
                        kind=kind,
                        tmdb_id=hit.tmdb_id,
                        title=hit.title,
                        year=hit.year,
                        overview=hit.overview.strip()[:400],
                        reason=pick.reason.strip()[:MAX_REASON],
                        based_on=_based_on(pick),
                        state="new",
                    )
                )
    except LookupError as exc:  # no connection to Seerr
        raise SuggestionError(
            "Seerr ist nicht verbunden: Filmarr prüft die Vorschläge dort (Einstellungen, "
            "Verbindungen)"
        ) from exc
    except IntegrationError as exc:
        raise SuggestionError(f"Seerr antwortet nicht: {exc}") from exc
    return items, max(0, len(answer.picks) - len(items))


async def _lookup(seerr: RequestPortal, pick: Pick) -> SearchResult | None:
    """The hit of Seerr for what the model named, or ``None``."""
    if not pick.title.strip():
        return None
    page = await seerr.search(pick.title.strip())
    return next((hit for hit in page.items if same_title(pick, hit)), None)
