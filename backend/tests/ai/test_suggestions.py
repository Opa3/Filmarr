"""Suggestions of films and series: the history, the model's picks checked against Seerr and
the library, and the request with one click (``core/ai/suggestions.py``,
``core/requests/create.py``, ``/api/v1/suggestions``)."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.connections import get_companions
from filmarr.core.ai import AiService
from filmarr.core.ai.suggestions import (
    Pick,
    Scope,
    SuggestionError,
    SuggestionQuery,
    normalized,
    same_title,
    suggest,
)
from filmarr.core.companion import Entry
from filmarr.core.people.accounts import AccountRef
from filmarr.core.people.store import save_person
from filmarr.core.playback.queries import watched_titles
from filmarr.core.requests.create import RequestError, request_title
from filmarr.core.settings.sections.ai import AiSettings
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.people import AccountKind, PersonAccount
from filmarr.db.models.playback import MediaAccount, WatchStateRow
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.ai.base import AiClient
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.portal import base as portal
from filmarr.integrations.portal.base import MediaStatus, QualityState, RequestPortal
from filmarr.jobs.handlers._ai import get_ai
from filmarr.jobs.handlers.suggestions import audiobooks_of
from tests.ai.fakes import FakeAiClient
from tests.companion.fake_audioarr import AUDIOARR_KEY, AUDIOARR_URL, FakeAudioarr

NOW = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)
MARA = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
JONAS = "b2c3d4e5f60718293a4b5c6d7e8f9001"


# ------------------------------------------------------------------------------ the world


class FakePortal:
    """Seerr as far as suggestions use it: a search, details, and a request."""

    def __init__(
        self,
        hits: list[portal.SearchResult] | None = None,
        *,
        status: MediaStatus = MediaStatus.UNKNOWN,
        refuse: portal.RefusalReason | None = None,
        created_status: portal.RequestStatus = portal.RequestStatus.APPROVED,
    ) -> None:
        self.hits = hits or []
        self.status = status
        self.refuse = refuse
        self.created_status = created_status
        self.searched: list[str] = []
        self.requested: list[portal.NewRequest] = []
        self.approved: list[int] = []

    async def search(
        self, query: str, *, language: str = "de", page: int = 1
    ) -> portal.Page[portal.SearchResult]:
        self.searched.append(query)
        return portal.Page(
            items=tuple(self.hits), total=len(self.hits), page=1, pages=1, page_size=50
        )

    def _details(self, tmdb_id: int) -> dict[str, Any]:
        media = (
            portal.PortalMedia(
                id=1,
                kind=portal.TitleKind.MOVIE,
                tmdb_id=tmdb_id,
                standard=QualityState(status=self.status),
            )
            if self.status is not MediaStatus.UNKNOWN
            else None
        )
        return {"tmdb_id": tmdb_id, "title": "Dune: Part Two", "year": 2024, "media": media}

    async def get_movie(self, tmdb_id: int, *, language: str = "de") -> portal.MovieDetails:
        return portal.MovieDetails(**self._details(tmdb_id))

    async def get_series(self, tmdb_id: int, *, language: str = "de") -> portal.SeriesDetails:
        return portal.SeriesDetails(**self._details(tmdb_id))

    async def create_request(self, new: portal.NewRequest) -> portal.MediaRequest:
        if self.refuse is not None:
            raise portal.PortalRefusedError("Seerr: no", reason=self.refuse)
        self.requested.append(new)
        return _request(11, new, self.created_status)

    async def approve_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> portal.MediaRequest:
        self.approved.append(request_id)
        return _request(request_id, self.requested[-1], portal.RequestStatus.APPROVED)


def _request(
    request_id: int, new: portal.NewRequest, status: portal.RequestStatus
) -> portal.MediaRequest:
    return portal.MediaRequest(
        id=request_id,
        kind=new.kind,
        status=status,
        media=portal.PortalMedia(id=1, kind=new.kind, tmdb_id=new.tmdb_id),
        created_at=NOW,
        updated_at=NOW,
    )


class Services:
    """``filmarr.connections.Connections`` as far as suggestions use it."""

    def __init__(self, fake: FakePortal | None) -> None:
        self.fake = fake

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]:
        return self._open()

    @asynccontextmanager
    async def _open(self) -> AsyncIterator[RequestPortal]:
        if self.fake is None:
            raise LookupError("no Seerr")
        yield cast(RequestPortal, self.fake)


def hit(
    tmdb_id: int,
    title: str,
    year: int,
    *,
    kind: portal.TitleKind = portal.TitleKind.MOVIE,
    status: MediaStatus = MediaStatus.UNKNOWN,
    original: str | None = None,
) -> portal.SearchResult:
    media = (
        portal.PortalMedia(
            id=tmdb_id, kind=kind, tmdb_id=tmdb_id, standard=QualityState(status=status)
        )
        if status is not MediaStatus.UNKNOWN
        else None
    )
    return portal.SearchResult(
        kind=kind,
        tmdb_id=tmdb_id,
        title=title,
        original_title=original,
        year=year,
        overview="Ein langer Überblick.",
        media=media,
    )


def pick(title: str, year: int, **kwargs: Any) -> dict[str, Any]:
    return {
        "title": title,
        "year": year,
        "kind": kwargs.pop("kind", "movie"),
        "reason": kwargs.pop("reason", "Passt zu euch."),
        "based_on": kwargs.pop("based_on", []),
        **kwargs,
    }


@pytest.fixture
async def world(session_factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """Two people. Mara watched Dune (finished) and Dark (3 of 4 episodes seen); Jonas
    watched Inception. Arrival and Heat lie in Jellyfin and nobody saw them."""
    return await build_world(session_factory)


@pytest.fixture
async def app_world(app: FastAPI) -> dict[str, int]:
    """The same world in the database of the running application, for the tests that go
    through the API."""
    return await build_world(app.state.session_factory)


async def build_world(session_factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    async with session_factory() as session:
        jellyfin = Connection(
            kind=ServiceKind.JELLYFIN, name="Jellyfin", base_url="http://jf", webhook_secret="x"
        )
        session.add(jellyfin)
        await session.flush()
        titles = {
            "dune": Title(
                kind=TitleKind.MOVIE,
                tmdb_id=438631,
                name="Dune",
                year=2021,
                status=TitleStatus.COMPLETE,
            ),
            "dark": Title(
                kind=TitleKind.SERIES,
                tmdb_id=70523,
                name="Dark",
                year=2017,
                status=TitleStatus.COMPLETE,
            ),
            "inception": Title(
                kind=TitleKind.MOVIE,
                tmdb_id=27205,
                name="Inception",
                year=2010,
                status=TitleStatus.COMPLETE,
            ),
            "arrival": Title(
                kind=TitleKind.MOVIE,
                tmdb_id=329865,
                name="Arrival",
                year=2016,
                status=TitleStatus.COMPLETE,
            ),
            "heat": Title(
                kind=TitleKind.MOVIE,
                tmdb_id=949,
                name="Heat",
                year=1995,
                status=TitleStatus.AVAILABLE,
            ),
            "gone": Title(
                kind=TitleKind.MOVIE, tmdb_id=1, name="Gone", year=2000, status=TitleStatus.REMOVED
            ),
        }
        session.add_all(titles.values())
        await session.flush()

        def state(
            title: str, user: str, item: str, *, played: bool, days: int | None
        ) -> WatchStateRow:
            return WatchStateRow(
                connection_id=jellyfin.id,
                title_id=titles[title].id,
                user_id=user,
                item_id=item,
                item_kind="movie" if titles[title].kind is TitleKind.MOVIE else "episode",
                played=played,
                play_count=1 if played else 0,
                position_seconds=None if played else 600,
                last_played_at=NOW - timedelta(days=days) if days is not None else None,
            )

        session.add_all(
            [
                state("dune", MARA, "m1", played=True, days=40),
                state("dark", MARA, "e1", played=True, days=3),
                state("dark", MARA, "e2", played=True, days=2),
                state("dark", MARA, "e3", played=True, days=1),
                state("dark", MARA, "e4", played=False, days=1),
                state("inception", JONAS, "m2", played=True, days=10),
            ]
        )
        session.add_all(
            [
                MediaAccount(connection_id=jellyfin.id, user_id=MARA, name="mara.k"),
                MediaAccount(connection_id=jellyfin.id, user_id=JONAS, name="Jonas"),
            ]
        )
        mara = await save_person(
            session,
            person=None,
            name="Mara",
            accounts=[AccountRef(AccountKind.JELLYFIN, MARA), AccountRef(AccountKind.SEERR, "7")],
        )
        lonely = await save_person(session, person=None, name="Gast")
        await session.commit()
        return {
            **{name: title.id for name, title in titles.items()},
            "mara": mara.person.id,
            "lonely": lonely.person.id,
        }


@pytest.fixture
async def ai(app: FastAPI) -> AiService:
    await app.state.job_worker.stop(grace=0)
    await app.state.settings_store.update(
        "ai", {"provider": "anthropic", "anthropic_api_key": "sk-ant-test-key-123456"}
    )
    return get_ai(app.state.context)


def play(ai: AiService, client: FakeAiClient) -> FakeAiClient:
    def build(_settings: AiSettings) -> AiClient:
        return client

    ai.client_factory = build
    return client


def prompt_of(client: FakeAiClient) -> str:
    return "\n".join(message.content for message in client.asked[0][0])


def answer(*picks: dict[str, Any], understood: str = "Ein Abend zu zweit.") -> FakeAiClient:
    return FakeAiClient.json({"understood": understood, "picks": list(picks)})


# --------------------------------------------------------------------------- the history


async def test_the_history_lists_what_the_accounts_watched_last_first(
    session: AsyncSession, world: dict[str, int]
) -> None:
    everyone = await watched_titles(session)
    mara = await watched_titles(session, user_ids=[MARA])
    nobody = await watched_titles(session, user_ids=[])
    one = await watched_titles(session, limit=1)

    assert [entry.title_id for entry in everyone] == [
        world["dark"],
        world["inception"],
        world["dune"],
    ]
    dark = everyone[0]
    assert (dark.items, dark.finished) == (4, 3), "three episodes to the end, one only started"
    assert [entry.title_id for entry in mara] == [world["dark"], world["dune"]]
    assert nobody == []
    assert [entry.title_id for entry in one] == [world["dark"]]


# ---------------------------------------------------------------------------- the picks


def test_a_title_is_compared_without_accents_punctuation_and_article() -> None:
    assert normalized("Léon: The Professional") == "leon the professional"
    assert normalized("The Dark Knight") == "dark knight"
    assert normalized("Fast & Furious") == normalized("Fast and Furious")


def test_a_hit_is_the_title_by_name_year_and_kind() -> None:
    dune = hit(693134, "Dune: Part Two", 2024, original="Dune: Part Two")

    assert same_title(Pick(title="Dune: Part Two", year=2024), dune)
    assert same_title(Pick(title="dune part two", year=2023), dune), "a year off is fine"
    assert not same_title(Pick(title="Dune: Part Two", year=2021), dune)
    assert not same_title(Pick(title="Dune", year=2024), dune), "a part of the name is not it"
    assert not same_title(Pick(title="Dune: Part Two", kind="series"), dune)
    assert same_title(Pick(title="Dune: Part Two"), dune), "no year named: the title decides"


async def test_something_new_is_what_seerr_knows_and_the_people_do_not(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    model = play(
        ai,
        answer(
            pick("Blade Runner 2049", 2017, based_on=["Dune"]),
            pick("Inception", 2010),  # watched by Jonas
            pick("Oppenheimer", 2023),  # in Jellyfin already
            pick("Barbie", 2023),  # asked for already
            pick("Gibt es nicht", 2020),  # Seerr does not know it
            pick("Blade Runner 2049", 2017),  # twice
            pick("Sicario", 2015, reason="Spannend " * 80),
        ),
    )
    seerr = FakePortal(
        [
            hit(335984, "Blade Runner 2049", 2017),
            hit(27205, "Inception", 2010),
            hit(872585, "Oppenheimer", 2023, status=MediaStatus.AVAILABLE),
            hit(346698, "Barbie", 2023, status=MediaStatus.PENDING),
            hit(273481, "Sicario", 2015),
        ]
    )

    run = await suggest(
        session,
        ai,
        Services(seerr),
        SuggestionQuery(wish="Wir haben einen geselligen Abend", count=6),
    )

    assert [item.title for item in run.items] == ["Blade Runner 2049", "Sicario"]
    first = run.items[0]
    assert (first.kind, first.tmdb_id, first.year, first.state) == (
        TitleKind.MOVIE,
        335984,
        2017,
        "new",
    )
    assert first.based_on == ["Dune"]
    assert first.overview == "Ein langer Überblick."
    assert len(run.items[1].reason) <= 300
    assert run.left_out == 5
    assert run.understood == "Ein Abend zu zweit."
    assert (run.scope, run.person, run.history) == (Scope.NEW, None, 3)
    # What the model saw: the history with how far they got, and the sentence as data.
    prompt = prompt_of(model)
    assert "Dark (2017), Serie: 4 episodes seen, 3 finished, last on 2026-12-13" in prompt
    assert "Dune (2021), Film: finished, last on 2026-11-04" in prompt
    assert '<data kind="user_request"' in prompt and "geselligen Abend" in prompt
    assert "Mara" not in prompt and MARA not in prompt, "no account names go to the model"
    assert "Gone" not in prompt, "what nobody watched is not history"
    # The model is asked for twice as many as are shown.
    assert "Suggest 12 films" in prompt


async def test_a_person_has_their_own_taste(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    model = play(ai, answer(pick("Sicario", 2015)))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(person_id=world["mara"], count=3),
    )

    assert run.person == "Mara"
    assert run.history == 2
    prompt = prompt_of(model)
    assert "Dark" in prompt and "Dune" in prompt
    assert "Inception" not in prompt, "Jonas's viewing is not Mara's taste"


async def test_an_account_of_jellyfin_is_a_taste_without_a_person(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    # Jonas is only an account of Jellyfin: no one set up a person for him.
    model = play(ai, answer(pick("Sicario", 2015)))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(user_id=JONAS, count=3),
    )

    assert run.person == "Jonas" and run.person_id is None
    assert run.history == 1
    prompt = prompt_of(model)
    assert "Inception" in prompt and "Dark" not in prompt
    assert "Jonas" not in prompt and JONAS not in prompt, "no account names go to the model"


async def test_an_account_that_belongs_to_a_person_goes_by_their_name(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    play(ai, answer(pick("Sicario", 2015)))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(user_id=MARA, count=3),
    )

    assert run.person == "Mara", "the name of the person, not of the account (mara.k)"
    assert run.person_id == world["mara"], "so a request goes out in their name"
    assert run.history == 2


async def test_an_account_that_is_not_known_is_refused(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    model = play(ai, answer())

    with pytest.raises(SuggestionError, match="kennt Filmarr nicht"):
        await suggest(session, ai, Services(FakePortal()), SuggestionQuery(user_id="nobody"))

    assert model.asked == []


async def test_only_films_or_only_series(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    model = play(
        ai,
        answer(pick("Sicario", 2015), pick("Severance", 2022, kind="series")),
    )
    seerr = FakePortal(
        [
            hit(273481, "Sicario", 2015),
            hit(95396, "Severance", 2022, kind=portal.TitleKind.SERIES),
        ]
    )

    run = await suggest(
        session, ai, Services(seerr), SuggestionQuery(kind=TitleKind.SERIES, count=3)
    )

    assert [item.title for item in run.items] == ["Severance"]
    assert "Only series." in prompt_of(model)


async def test_from_the_library_the_model_can_only_choose_what_is_listed(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    arrival = f"t{world['arrival']}"
    model = play(
        ai,
        answer(
            {"ref": arrival, "title": "x", "reason": "Ruhig und klug.", "based_on": ["Dune"]},
            {"ref": f"t{world['dune']}", "reason": "Schon gesehen."},
            {"ref": "t9999", "reason": "Erfunden."},
            {"ref": f"t{world['gone']}", "reason": "Nicht mehr da."},
            {"ref": arrival, "reason": "Doppelt."},
        ),
    )

    run = await suggest(
        session,
        ai,
        Services(None),
        SuggestionQuery(scope=Scope.LIBRARY, wish="ein ruhiger Abend", count=4),
    )

    assert [(item.title, item.state, item.title_id) for item in run.items] == [
        ("Arrival", "available", world["arrival"])
    ]
    assert run.items[0].reason == "Ruhig und klug."
    assert run.left_out == 4
    prompt = prompt_of(model)
    assert f'ref="{arrival}"' in prompt and "Heat (1995), Film" in prompt
    assert "Dune (2021)" in prompt, "the history is there, but not as a choice"
    assert f'ref="t{world["dune"]}"' not in prompt, "watched titles are no choice"
    assert f'ref="t{world["gone"]}"' not in prompt, "removed titles are no choice"


async def test_without_a_history_and_without_a_sentence_there_is_nothing_to_go_on(
    session: AsyncSession, ai: AiService
) -> None:
    model = play(ai, answer())

    with pytest.raises(SuggestionError, match="keinen Verlauf"):
        await suggest(session, ai, Services(FakePortal()), SuggestionQuery())

    assert model.asked == []


async def test_with_a_sentence_an_empty_history_is_fine(
    session: AsyncSession, ai: AiService
) -> None:
    model = play(ai, answer(pick("Sicario", 2015)))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(wish="Etwas Spannendes"),
    )

    assert [item.title for item in run.items] == ["Sicario"]
    assert "nothing watched yet" in prompt_of(model)


async def test_a_person_without_a_jellyfin_account_has_no_history(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    play(ai, answer())

    with pytest.raises(SuggestionError, match="kein Jellyfin-Konto"):
        await suggest(
            session, ai, Services(FakePortal()), SuggestionQuery(person_id=world["lonely"])
        )
    with pytest.raises(SuggestionError, match="gibt es nicht"):
        await suggest(session, ai, Services(FakePortal()), SuggestionQuery(person_id=999))


async def test_without_seerr_new_titles_cannot_be_checked(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    play(ai, answer(pick("Sicario", 2015)))

    with pytest.raises(SuggestionError, match="Seerr ist nicht verbunden"):
        await suggest(session, ai, Services(None), SuggestionQuery())


# ------------------------------------------------------------------------ the one click


async def test_a_request_goes_to_seerr_in_the_name_of_the_person(
    session: AsyncSession, world: dict[str, int]
) -> None:
    seerr = FakePortal()

    created = await request_title(
        session,
        Services(seerr),
        kind=portal.TitleKind.MOVIE,
        tmdb_id=693134,
        person_id=world["mara"],
        actor="user:alex",
        who="Alex",
    )

    assert (created.result, created.request_id, created.waiting) == ("requested", 11, None)
    assert seerr.requested[0].user_id == 7, "Mara's own account in Seerr"
    assert seerr.requested[0].approve is True
    event = (
        await session.scalars(select(Event).where(Event.event_type == "action.request_created"))
    ).one()
    assert event.actor == "user:alex"
    message = event.message or ""
    assert "Alex hat „Dune: Part Two“ (2024) aus einem Vorschlag der KI" in message
    assert message.endswith("in Seerr angefragt für Mara")


async def test_a_request_without_a_person_is_the_owner_of_the_key(
    session: AsyncSession,
) -> None:
    seerr = FakePortal(created_status=portal.RequestStatus.PENDING)

    created = await request_title(
        session,
        Services(seerr),
        kind=portal.TitleKind.MOVIE,
        tmdb_id=693134,
        person_id=None,
        actor="user:alex",
        who="Alex",
    )

    assert created.result == "requested"
    assert seerr.requested[0].user_id is None
    assert seerr.approved == [11], "waits in Seerr, so Filmarr approves it"


@pytest.mark.parametrize(
    ("seerr", "result"),
    [
        (FakePortal(status=MediaStatus.AVAILABLE), "available"),
        (FakePortal(status=MediaStatus.PENDING), "already_requested"),
        (FakePortal(refuse=portal.RefusalReason.ALREADY_REQUESTED), "already_requested"),
        (FakePortal(refuse=portal.RefusalReason.NOTHING_TO_REQUEST), "nothing_to_request"),
    ],
)
async def test_nothing_is_asked_that_is_there_or_asked_for_already(
    session: AsyncSession, seerr: FakePortal, result: str
) -> None:
    created = await request_title(
        session,
        Services(seerr),
        kind=portal.TitleKind.MOVIE,
        tmdb_id=693134,
        person_id=None,
        actor="user:alex",
        who="Alex",
    )

    assert created.result == result
    assert created.request_id is None
    assert (await session.scalars(select(Event))).all() == []


async def test_a_request_seerr_refuses_is_an_error_with_a_reason(session: AsyncSession) -> None:
    for seerr, code in [
        (FakePortal(status=MediaStatus.BLOCKLISTED), "blocklisted"),
        (FakePortal(refuse=portal.RefusalReason.QUOTA_EXCEEDED), "refused"),
    ]:
        with pytest.raises(RequestError) as raised:
            await request_title(
                session,
                Services(seerr),
                kind=portal.TitleKind.MOVIE,
                tmdb_id=1,
                person_id=None,
                actor="user:alex",
                who="Alex",
            )
        assert raised.value.code == code
    with pytest.raises(RequestError) as raised:
        await request_title(
            session,
            Services(None),
            kind=portal.TitleKind.MOVIE,
            tmdb_id=1,
            person_id=None,
            actor="user:alex",
            who="Alex",
        )
    assert raised.value.code == "no_seerr"


# --------------------------------------------------------------------------------- the API


@pytest.fixture
def seerr(monkeypatch: pytest.MonkeyPatch) -> FakePortal:
    fake = FakePortal([hit(273481, "Sicario", 2015)])
    for module in ("filmarr.api.v1.suggestions", "filmarr.jobs.handlers.suggestions"):
        monkeypatch.setattr(f"{module}.get_connections", lambda _context: Services(fake))
    return fake


async def test_the_page_is_off_until_it_is_switched_on(client: httpx.AsyncClient) -> None:
    shown = await client.get("/api/v1/settings/suggestions")
    asked = await client.post("/api/v1/suggestions", json={"wish": "Etwas Lustiges"})

    assert shown.json() == {"enabled": False, "count": 6, "history_titles": 60}
    assert asked.status_code == 409


async def test_a_run_goes_through_a_job_and_ends_as_a_task(
    client: httpx.AsyncClient, app: FastAPI, ai: AiService, world: dict[str, int], seerr: FakePortal
) -> None:
    await app.state.settings_store.update("suggestions", {"enabled": True, "count": 2})
    play(ai, answer(pick("Sicario", 2015, reason="Spannend.")))

    # Both ask before the worker runs: started first, it may finish the job in between.
    queued = await client.post(
        "/api/v1/suggestions", json={"scope": "new", "wish": "Etwas Spannendes"}
    )
    again = await client.post("/api/v1/suggestions", json={"wish": "Etwas Spannendes"})
    await app.state.job_worker.start()
    task = queued.json()
    async with asyncio.timeout(10):
        while task["ok"] is None:
            await asyncio.sleep(0.05)
            task = (await client.get(f"/api/v1/ai/tasks/{task['id']}")).json()

    assert queued.status_code == 202
    assert again.json()["id"] == queued.json()["id"], "asking again while it waits: the same task"
    assert task["kind"] == "ai.suggest"
    assert task["ok"] is True
    assert task["value"]["items"][0]["title"] == "Sicario"
    assert task["value"]["items"][0]["tmdb_id"] == 273481
    assert task["value"]["wish"] == "Etwas Spannendes"
    calls = (await client.get("/api/v1/ai/calls?feature=suggestions")).json()
    assert len(calls) == 1 and calls[0]["actor"].startswith("user:")


async def test_a_run_that_cannot_be_made_ends_with_a_sentence(
    client: httpx.AsyncClient, app: FastAPI, ai: AiService, seerr: FakePortal
) -> None:
    await app.state.settings_store.update("suggestions", {"enabled": True})
    play(ai, answer())
    await app.state.job_worker.start()

    task = (await client.post("/api/v1/suggestions", json={})).json()
    async with asyncio.timeout(10):
        while task["ok"] is None:
            await asyncio.sleep(0.05)
            task = (await client.get(f"/api/v1/ai/tasks/{task['id']}")).json()

    assert task["ok"] is False
    assert "keinen Verlauf" in task["error"]


async def test_the_request_over_the_api(
    client: httpx.AsyncClient, world: dict[str, int], seerr: FakePortal
) -> None:
    body = {"kind": "movie", "tmdb_id": 693134, "person_id": world["mara"]}

    done = await client.post("/api/v1/suggestions/request", json=body)
    seerr.status = MediaStatus.AVAILABLE
    there = await client.post("/api/v1/suggestions/request", json=body)
    seerr.status = MediaStatus.BLOCKLISTED
    blocked = await client.post("/api/v1/suggestions/request", json=body)

    assert done.status_code == 200
    assert done.json()["result"] == "requested"
    assert done.json()["title"] == "Dune: Part Two"
    assert there.json()["result"] == "available"
    assert blocked.status_code == 409
    assert (
        await client.post("/api/v1/suggestions/request", json={"kind": "movie", "tmdb_id": 0})
    ).status_code == 422


async def test_a_run_for_an_account_of_jellyfin_over_the_api(
    client: httpx.AsyncClient, app: FastAPI, ai: AiService, seerr: FakePortal
) -> None:
    await app.state.settings_store.update("suggestions", {"enabled": True, "count": 2})
    async with app.state.session_factory() as session:
        jellyfin = Connection(
            kind=ServiceKind.JELLYFIN, name="Jellyfin", base_url="http://jf", webhook_secret="x"
        )
        session.add(jellyfin)
        await session.flush()
        session.add(MediaAccount(connection_id=jellyfin.id, user_id=JONAS, name="Jonas"))
        await session.commit()
    play(ai, answer(pick("Sicario", 2015, reason="Spannend.")))
    await app.state.job_worker.start()

    both = await client.post(
        "/api/v1/suggestions", json={"person_id": 1, "user_id": JONAS, "wish": "Etwas Spannendes"}
    )
    queued = await client.post(
        "/api/v1/suggestions", json={"user_id": JONAS, "wish": "Etwas Spannendes"}
    )
    task = queued.json()
    async with asyncio.timeout(10):
        while task["ok"] is None:
            await asyncio.sleep(0.05)
            task = (await client.get(f"/api/v1/ai/tasks/{task['id']}")).json()

    assert both.status_code == 422, "a person and an account at once is no question"
    assert task["ok"] is True
    assert task["value"]["person"] == "Jonas" and task["value"]["person_id"] is None


async def test_the_routes_are_for_admins(anonymous_client: httpx.AsyncClient) -> None:
    assert (await anonymous_client.post("/api/v1/suggestions", json={})).status_code == 401
    assert (
        await anonymous_client.post(
            "/api/v1/suggestions/request", json={"kind": "movie", "tmdb_id": 1}
        )
    ).status_code == 401


# ------------------------------------------------- audiobooks of AudioARR, and Filmarr's own taste

TASTE = "/api/v1/companion/taste"
LOGIN = "mara.k"
"""How AudioARR knows Mara: the login of Keycloak, one of her accounts among the people."""


async def give_login(
    session_factory: async_sessionmaker[AsyncSession], person_id: int, login: str = LOGIN
) -> None:
    async with session_factory() as session:
        session.add(PersonAccount(person_id=person_id, kind=AccountKind.LOGIN, key=login))
        await session.commit()


def book(title: str, creator: str, state: str = "finished", **more: Any) -> Entry:
    return Entry(kind="audiobook", title=title, creator=creator, state=state, **more)


def offered(*items: dict[str, Any], person: str = "found", app: str = "audioarr") -> dict[str, Any]:
    return {"app": app, "version": "0.14.0", "person": person, "items": list(items)}


AUDIOBOOK = {
    "kind": "audiobook",
    "title": "Der Name des Windes",
    "creator": "Patrick Rothfuss",
    "state": "finished",
    "at": "2026-12-01T10:00:00Z",
}


class Heard:
    """What ``suggest`` asks for audiobooks with: it keeps the logins it was asked about."""

    def __init__(self, *entries: Entry) -> None:
        self.entries = entries
        self.asked: list[list[str]] = []

    async def __call__(self, logins: Sequence[str]) -> list[Entry]:
        self.asked.append(list(logins))
        return list(self.entries)


async def test_the_audiobooks_a_person_heard_go_to_the_model_as_their_own_kind_of_data(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    ai: AiService,
    world: dict[str, int],
) -> None:
    await give_login(session_factory, world["mara"])
    model = play(ai, answer(pick("Sicario", 2015)))
    heard = Heard(
        book("Der Name des Windes", "Patrick Rothfuss", at=NOW),
        book("Die Känguru-Chroniken", "Marc-Uwe Kling", "heard 40 %"),
    )

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(person_id=world["mara"], count=3),
        audiobooks=heard,
    )

    prompt = prompt_of(model)
    assert heard.asked == [[LOGIN]], "AudioARR knows Mara by her login"
    assert run.audiobooks == 2 and run.history == 2
    assert "Der Name des Windes" in prompt and "Patrick Rothfuss" in prompt
    assert "heard 40 %" in prompt and "2026-12-14" in prompt
    assert "Never suggest an audiobook" in prompt
    assert "Mara" not in prompt and LOGIN not in prompt, "the model never learns who it is"


async def test_without_a_login_audioarr_is_not_asked(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    model = play(ai, answer(pick("Sicario", 2015)))
    heard = Heard(book("Der Name des Windes", "Patrick Rothfuss"))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(person_id=world["mara"], count=3),
        audiobooks=heard,
    )

    assert heard.asked == [] and run.audiobooks == 0
    assert "Der Name des Windes" not in prompt_of(model)


async def test_everyones_taste_has_no_audiobooks(
    session: AsyncSession, ai: AiService, world: dict[str, int]
) -> None:
    model = play(ai, answer(pick("Sicario", 2015)))
    heard = Heard(book("Der Name des Windes", "Patrick Rothfuss"))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(count=3),
        audiobooks=heard,
    )

    assert heard.asked == [] and run.audiobooks == 0
    assert "Der Name des Windes" not in prompt_of(model)


async def test_an_account_that_belongs_to_a_person_with_a_login_counts_too(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    ai: AiService,
    world: dict[str, int],
) -> None:
    await give_login(session_factory, world["mara"])
    play(ai, answer(pick("Sicario", 2015)))
    heard = Heard(book("Der Name des Windes", "Patrick Rothfuss"))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(user_id=MARA, count=3),
        audiobooks=heard,
    )

    assert heard.asked == [[LOGIN]] and run.audiobooks == 1


async def test_the_audiobooks_alone_are_enough_to_go_on(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    ai: AiService,
    world: dict[str, int],
) -> None:
    # A person who has an account in Jellyfin but has not watched anything yet.
    async with session_factory() as session2:
        jellyfin = (await session2.scalars(select(Connection))).one()
        session2.add(
            MediaAccount(
                connection_id=jellyfin.id, user_id="c3d4e5f60718293a4b5c6d7e8f900112", name="N"
            )
        )
        newcomer = await save_person(
            session2,
            person=None,
            name="Neu",
            accounts=[
                AccountRef(AccountKind.JELLYFIN, "c3d4e5f60718293a4b5c6d7e8f900112"),
                AccountRef(AccountKind.LOGIN, "neu"),
            ],
        )
        await session2.commit()
        person_id = newcomer.person.id
    model = play(ai, answer(pick("Sicario", 2015)))
    heard = Heard(book("Der Name des Windes", "Patrick Rothfuss"))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(person_id=person_id, count=3),
        audiobooks=heard,
    )

    assert run.history == 0 and run.audiobooks == 1
    assert "(nothing watched yet)" in prompt_of(model)
    assert "Der Name des Windes" in prompt_of(model)


async def test_only_as_many_audiobooks_as_fit_go_to_the_model(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    ai: AiService,
    world: dict[str, int],
) -> None:
    await give_login(session_factory, world["mara"])
    play(ai, answer(pick("Sicario", 2015)))
    heard = Heard(*(book(f"Buch {number}", "Autor") for number in range(100)))

    run = await suggest(
        session,
        ai,
        Services(FakePortal([hit(273481, "Sicario", 2015)])),
        SuggestionQuery(person_id=world["mara"], count=3),
        audiobooks=heard,
    )

    assert run.audiobooks == 40


# ------------------------------------------------------- fetching them from AudioARR (the job)


async def connect_audioarr(app: FastAPI, fake: FakeAudioarr, *, on: bool = True) -> None:
    get_companions(app.state.context).use_audioarr_transport(fake.transport)
    await app.state.settings_store.update(
        "audioarr",
        {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY, "audiobooks_in_suggestions": on},
    )


async def test_the_switch_is_off_until_it_is_switched_on(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    await app.state.settings_store.update(
        "audioarr", {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY}
    )

    shown = (await client.get("/api/v1/settings/audioarr")).json()

    assert shown["audiobooks_in_suggestions"] is False
    assert audiobooks_of(app.state.context) is None


async def test_the_job_asks_audioarr_by_login_and_keeps_the_audiobooks(app: FastAPI) -> None:
    fake = FakeAudioarr(routes={TASTE: offered(AUDIOBOOK, {**AUDIOBOOK, "kind": "movie"})})
    await connect_audioarr(app, fake)
    heard = audiobooks_of(app.state.context)
    assert heard is not None

    found = await heard(["mara.k"])

    assert [entry.title for entry in found] == ["Der Name des Windes"]
    asked = fake.requests[-1]
    assert asked.url.params["login"] == "mara.k" and asked.headers["x-api-key"] == AUDIOARR_KEY


async def test_a_login_audioarr_does_not_know_goes_on_to_the_next_one(app: FastAPI) -> None:
    answers = iter([offered(person="unknown"), offered(AUDIOBOOK)])
    fake = FakeAudioarr()
    fake.routes = {}

    def respond(request: httpx.Request) -> httpx.Response:
        fake.requests.append(request)
        return httpx.Response(200, json=next(answers))

    get_companions(app.state.context).use_audioarr_transport(httpx.MockTransport(respond))
    await app.state.settings_store.update(
        "audioarr",
        {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY, "audiobooks_in_suggestions": True},
    )
    heard = audiobooks_of(app.state.context)
    assert heard is not None

    found = await heard(["old-login", "mara.k"])

    assert [entry.title for entry in found] == ["Der Name des Windes"]
    assert [r.url.params["login"] for r in fake.requests] == ["old-login", "mara.k"]


@pytest.mark.parametrize(
    "fake",
    [
        FakeAudioarr(down=True),
        FakeAudioarr(routes={}),  # an older AudioARR: 404
        FakeAudioarr(routes={TASTE: {"unexpected": True}}),
        FakeAudioarr(routes={TASTE: offered(AUDIOBOOK, app="filmarr")}),
        FakeAudioarr(routes={TASTE: offered(AUDIOBOOK, person="unknown")}),
    ],
    ids=["down", "outdated", "not the contract", "another app", "unknown person"],
)
async def test_an_audioarr_that_cannot_help_is_no_failure(app: FastAPI, fake: FakeAudioarr) -> None:
    await connect_audioarr(app, fake)
    heard = audiobooks_of(app.state.context)
    assert heard is not None

    assert await heard(["mara.k"]) == []


async def test_without_an_address_there_is_no_audioarr_to_ask(app: FastAPI) -> None:
    await app.state.settings_store.update("audioarr", {"audiobooks_in_suggestions": True})
    heard = audiobooks_of(app.state.context)
    assert heard is not None

    assert await heard(["mara.k"]) == []


async def test_a_run_over_the_api_goes_by_the_audiobooks_when_the_switch_is_on(
    client: httpx.AsyncClient,
    app: FastAPI,
    ai: AiService,
    app_world: dict[str, int],
    seerr: FakePortal,
) -> None:
    await give_login(app.state.session_factory, app_world["mara"])
    await connect_audioarr(app, FakeAudioarr(routes={TASTE: offered(AUDIOBOOK)}))
    await app.state.settings_store.update("suggestions", {"enabled": True, "count": 2})
    model = play(ai, answer(pick("Sicario", 2015, reason="Spannend.")))
    await app.state.job_worker.start()

    task = (await client.post("/api/v1/suggestions", json={"person_id": app_world["mara"]})).json()
    async with asyncio.timeout(10):
        while task["ok"] is None:
            await asyncio.sleep(0.05)
            task = (await client.get(f"/api/v1/ai/tasks/{task['id']}")).json()

    assert task["ok"] is True
    assert task["value"]["audiobooks"] == 1
    assert "Der Name des Windes" in prompt_of(model)


async def test_with_the_switch_off_nothing_is_asked_of_audioarr(
    client: httpx.AsyncClient,
    app: FastAPI,
    ai: AiService,
    app_world: dict[str, int],
    seerr: FakePortal,
) -> None:
    await give_login(app.state.session_factory, app_world["mara"])
    fake = FakeAudioarr(routes={TASTE: offered(AUDIOBOOK)})
    await connect_audioarr(app, fake, on=False)
    await app.state.settings_store.update("suggestions", {"enabled": True, "count": 2})
    model = play(ai, answer(pick("Sicario", 2015)))
    await app.state.job_worker.start()

    task = (await client.post("/api/v1/suggestions", json={"person_id": app_world["mara"]})).json()
    async with asyncio.timeout(10):
        while task["ok"] is None:
            await asyncio.sleep(0.05)
            task = (await client.get(f"/api/v1/ai/tasks/{task['id']}")).json()

    assert task["ok"] is True and task["value"]["audiobooks"] == 0
    assert fake.requests == []
    assert "Der Name des Windes" not in prompt_of(model)


# ------------------------------------------- what Filmarr hands out to AudioARR (the other way)


async def test_audioarr_gets_what_a_person_watched_by_their_login(
    client: httpx.AsyncClient,
    app: FastAPI,
    app_world: dict[str, int],
) -> None:
    await give_login(app.state.session_factory, app_world["mara"])

    answer_ = await client.get(TASTE, params={"login": LOGIN})

    body = answer_.json()
    assert answer_.status_code == 200
    assert (body["app"], body["person"]) == ("filmarr", "found")
    assert [(item["title"], item["kind"], item["state"]) for item in body["items"]] == [
        ("Dark", "series", "4 episodes seen, 3 finished"),
        ("Dune", "movie", "finished"),
    ], "the latest first, and only what Mara's accounts watched"
    assert body["items"][0]["year"] == 2017
    assert "Mara" not in answer_.text and MARA not in answer_.text, "no names, no account ids"


async def test_the_login_is_found_whatever_its_case(
    client: httpx.AsyncClient,
    app: FastAPI,
    app_world: dict[str, int],
) -> None:
    await give_login(app.state.session_factory, app_world["mara"], "Mara.K")

    body = (await client.get(TASTE, params={"login": "  mara.k "})).json()

    assert body["person"] == "found" and len(body["items"]) == 2


async def test_a_login_nobody_has_is_no_error(
    client: httpx.AsyncClient, app_world: dict[str, int]
) -> None:
    answer_ = await client.get(TASTE, params={"login": "nobody"})

    assert answer_.status_code == 200
    assert answer_.json()["person"] == "unknown" and answer_.json()["items"] == []


async def test_a_person_without_a_jellyfin_account_has_watched_nothing(
    client: httpx.AsyncClient,
    app: FastAPI,
    app_world: dict[str, int],
) -> None:
    await give_login(app.state.session_factory, app_world["lonely"], "gast")

    body = (await client.get(TASTE, params={"login": "gast"})).json()

    assert body["person"] == "found" and body["items"] == []


async def test_the_list_can_be_cut_short(
    client: httpx.AsyncClient,
    app: FastAPI,
    app_world: dict[str, int],
) -> None:
    await give_login(app.state.session_factory, app_world["mara"])

    body = (await client.get(TASTE, params={"login": LOGIN, "limit": 1})).json()

    assert [item["title"] for item in body["items"]] == ["Dark"]
    assert (await client.get(TASTE, params={"login": LOGIN, "limit": 0})).status_code == 422
    assert (await client.get(TASTE)).status_code == 422, "a login is needed"


async def test_only_the_api_key_may_read_it_not_a_browser(
    app: FastAPI,
    anonymous_client: httpx.AsyncClient,
    app_world: dict[str, int],
) -> None:
    await give_login(app.state.session_factory, app_world["mara"])
    assert (await anonymous_client.get(TASTE, params={"login": LOGIN})).status_code == 401
    code = app.state.auth._setup_code
    await app.state.auth.setup(
        code=code, username="admin", password="a-good-password-1", client="t"
    )
    login = await anonymous_client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "a-good-password-1"}
    )
    assert login.status_code == 200

    answer_ = await anonymous_client.get(TASTE, params={"login": LOGIN})

    assert answer_.status_code == 403
    assert "Dark" not in answer_.text
