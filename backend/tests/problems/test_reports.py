"""Problems reported in Seerr as interventions (``core/problems/reports.py``), with the demo
world: Anna hears "Inception" out of sync."""

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems import store, texts
from filmarr.core.problems.actions import ISSUE_COMMENTED, ISSUE_RESOLVED, Actions, Choice
from filmarr.core.problems.options import Option, options_for
from filmarr.core.problems.reports import detect_reports
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.portal.base import RequestPortal
from tests.sync.support import DemoServices, SyncWorld, sync_world


@dataclass
class Seerr:
    """The demo services as the reports and the actions need them."""

    services: DemoServices

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        return await self.services.config(kind)

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]:
        config = self.services.configs[ServiceKind.SEERR]
        return cast(AbstractAsyncContextManager[RequestPortal], self.services.build(config))


@pytest.fixture
async def world(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    synced = await sync_world(session_factory, tmp_path)
    await synced.all_beats()
    return synced


async def read(world: SyncWorld) -> store.Changes:
    changes, error = await detect_reports(
        world.session_factory, Seerr(world.services), now=world.clock()
    )
    assert error is None
    return changes


async def reports(world: SyncWorld) -> list[Problem]:
    async with world.session_factory() as session:
        found = await session.scalars(select(Problem).where(Problem.kind == ProblemKind.REPORT))
        return list(found.all())


async def test_a_reported_problem_becomes_an_intervention(world: SyncWorld) -> None:
    changes = await read(world)

    (row,) = await reports(world)
    assert changes.opened == [row.id]
    assert row.state is ProblemState.OPEN
    film = await world.title("Inception")
    assert row.title_id == film.id
    assert row.data["issue"] == 1
    assert row.data["item_id"] == 8
    assert row.data["reporter"] == "Anna"
    assert row.data["has_file"] is True
    assert store.options(row) == (
        Option.REPLACE_FILE,
        Option.PICK_RELEASE,
        Option.RESOLVE_ISSUE,
        Option.COMMENT,
    )
    sentence = texts.reason(
        "de",
        row.kind,
        row.data,
        name=film.name,
        year=film.year,
        detail=row.detail,
        since=row.since,
        now=world.clock(),
    )
    assert sentence == (
        "Anna meldet ein Problem mit dem Ton von „Inception“ (Film, 2010): "
        "Der deutsche Ton läuft ab der Mitte nicht mehr synchron."
    )

    # Read again: the same report, nothing new.
    assert not (await read(world)).opened
    assert len(await reports(world)) == 1


async def test_an_answer_goes_to_seerr_and_the_card_stays(world: SyncWorld) -> None:
    await read(world)
    (row,) = await reports(world)
    actions = Actions(world.session_factory, Seerr(world.services), clock=world.clock)  # type: ignore[arg-type]

    outcome = await actions.run(
        row.id, Option.COMMENT, actor="user:alex", who="Alex", choice=Choice(comment="Kommt neu.")
    )
    assert outcome.ask_reports
    await read(world)

    assert world.world.report_answers == ["Kommt neu."]
    (row,) = await reports(world)
    assert row.action is None  # nothing is "being done"
    assert row.detail is not None and row.detail.endswith("· Kommt neu.")
    async with world.session_factory() as session:
        events = await session.scalars(select(Event).where(Event.event_type == ISSUE_COMMENTED))
        assert len(events.all()) == 1


async def test_a_resolved_report_closes_its_intervention(world: SyncWorld) -> None:
    await read(world)
    (row,) = await reports(world)
    actions = Actions(world.session_factory, Seerr(world.services), clock=world.clock)  # type: ignore[arg-type]

    await actions.run(row.id, Option.RESOLVE_ISSUE, actor="user:alex", who="Alex")
    changes = await read(world)

    assert world.world.report_resolved
    assert changes.resolved == [row.id]
    async with world.session_factory() as session:
        events = await session.scalars(select(Event).where(Event.event_type == ISSUE_RESOLVED))
        assert len(events.all()) == 1


async def test_nothing_changes_while_seerr_is_away(world: SyncWorld) -> None:
    await read(world)
    world.services.down.add(ServiceKind.SEERR)

    changes, error = await detect_reports(
        world.session_factory, Seerr(world.services), now=world.clock()
    )

    assert error == "IntegrationUnavailableError"
    assert not changes.resolved
    (row,) = await reports(world)
    assert row.state is ProblemState.OPEN

    # Without a connection to Seerr there are no reports any more.
    world.services.down.clear()
    world.services.off.add(ServiceKind.SEERR)
    assert (await read(world)).resolved == [row.id]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            {"item_id": 3, "issue_type": "subtitles", "title_kind": "movie"},
            (
                Option.SEARCH_SUBTITLES,
                Option.PICK_SUBTITLES,
                Option.RESOLVE_ISSUE,
                Option.COMMENT,
            ),
        ),
        (
            {"item_id": 3, "issue_type": "video", "title_kind": "series"},
            (Option.RESOLVE_ISSUE, Option.COMMENT, Option.SEARCH),
        ),
        (
            {"item_id": 3, "issue_type": "audio", "title_kind": "movie", "has_file": True},
            (
                Option.REPLACE_FILE,
                Option.PICK_RELEASE,
                Option.RESOLVE_ISSUE,
                Option.COMMENT,
            ),
        ),
        (
            {"item_id": 3, "issue_type": "audio", "title_kind": "movie", "has_file": False},
            (Option.PICK_RELEASE, Option.RESOLVE_ISSUE, Option.COMMENT, Option.SEARCH),
        ),
        (
            {
                "item_id": 3,
                "issue_type": "video",
                "title_kind": "series",
                "season": 2,
                "seasons": [2],
            },
            (Option.PICK_RELEASE, Option.RESOLVE_ISSUE, Option.COMMENT, Option.SEARCH),
        ),
        (
            {
                "item_id": 3,
                "issue_type": "video",
                "title_kind": "series",
                "season": 2,
                "seasons": [2],
                "episode": 5,
            },
            (
                Option.REPLACE_FILE,
                Option.PICK_RELEASE,
                Option.RESOLVE_ISSUE,
                Option.COMMENT,
            ),
        ),
        (
            {"issue_type": "other", "title_kind": "movie"},
            (Option.RESOLVE_ISSUE, Option.COMMENT),
        ),
    ],
)
def test_the_options_fit_the_report(data: dict[str, object], expected: tuple[Option, ...]) -> None:
    assert options_for(ProblemKind.REPORT, data) == expected


def test_a_season_is_named() -> None:
    sentence = texts.reason(
        "en",
        ProblemKind.REPORT,
        {"issue_type": "audio", "title_kind": "series", "season": 2, "episode": 5},
        name="Severance",
        year=2022,
    )
    assert sentence == (
        "Somebody reports a problem with the sound of “Severance” (series, 2022), "
        "season 2 episode 5."
    )
