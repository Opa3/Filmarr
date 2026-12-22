"""Deciding about several interventions at once: each one on its own, one that cannot be decided
does not stop the others."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems import bulk, store
from filmarr.core.problems.actions import Actions
from filmarr.core.problems.options import Option
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.managers.base import QueueItem
from tests.problems.fakes import NOW, FakeServices


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def actions(session_factory: async_sessionmaker[AsyncSession], services: FakeServices) -> Actions:
    return Actions(session_factory, services, clock=lambda: NOW)


async def add_problem(
    session_factory: async_sessionmaker[AsyncSession],
    kind: ProblemKind,
    data: dict[str, Any],
    *,
    title: str | None = None,
    download_id: str | None = None,
    state: ProblemState = ProblemState.OPEN,
) -> int:
    async with session_factory() as session:
        title_id = None
        if title is not None:
            row = Title(
                kind=TitleKind.MOVIE,
                name=title,
                sort_name=title.lower(),
                year=2023,
                status=TitleStatus.DOWNLOADING,
            )
            session.add(row)
            await session.flush()
            title_id = row.id
        problem = Problem(
            key=f"{kind.value}:{download_id or title_id}",
            kind=kind,
            state=state,
            title_id=title_id,
            download_id=download_id,
            data=data,
            since=NOW,
            opened_at=NOW,
            seen_at=NOW,
        )
        session.add(problem)
        await session.commit()
        return problem.id


async def blocked(
    session_factory: async_sessionmaker[AsyncSession], download_id: str, title: str | None = None
) -> int:
    """A finished download Radarr cannot import; with no title it is one it cannot match."""
    return await add_problem(
        session_factory,
        ProblemKind.IMPORT_BLOCKED,
        {"service": "radarr", "release": f"{download_id}.2023.1080p"},
        title=title,
        download_id=download_id,
    )


async def state_of(session_factory: async_sessionmaker[AsyncSession], problem_id: int) -> Problem:
    async with session_factory() as session:
        row = await session.get(Problem, problem_id)
        assert row is not None
        return row


# ----------------------------------------------------------------------- what is allowed


def test_the_actions_that_can_be_applied_to_many() -> None:
    assert bulk.parse("dismiss") is bulk.Quiet.DISMISS
    assert bulk.parse("snooze") is bulk.Quiet.SNOOZE
    assert bulk.parse("reopen") is bulk.Quiet.REOPEN
    assert bulk.parse("retry_import") is Option.RETRY_IMPORT
    assert bulk.parse("remove") is Option.REMOVE
    # What needs a choice of its own stays with the single card.
    for option in ("import", "other_release", "pick_release", "pick_subtitles", "decline"):
        with pytest.raises(ValueError, match="cannot be applied"):
            bulk.parse(option)
    with pytest.raises(ValueError, match="cannot be applied"):
        bulk.parse("explode")


def test_only_taking_downloads_away_needs_a_confirmation() -> None:
    needing = [
        action for action in (*bulk.Quiet, *bulk.BULK_OPTIONS) if bulk.needs_confirmation(action)
    ]

    assert set(needing) == {Option.REMOVE, Option.BLOCKLIST_SEARCH}


# -------------------------------------------------------------------- carrying out options


async def test_one_option_goes_to_each_intervention_as_if_chosen_alone(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    films = [
        await blocked(session_factory, "one", "Anatomy of a Fall"),
        await blocked(session_factory, "two", "Perfect Days"),
        await blocked(session_factory, "three"),  # no title: Radarr cannot match it
    ]

    result = await bulk.carry_out(
        actions, films, Option.RETRY_IMPORT, actor="user:alex", who="alex"
    )

    assert [done.problem_id for done in result.done] == films
    assert result.failed == []
    assert services.radarr_fake.made("refresh") == [None, None, None]
    for done in result.done:
        assert done.outcome is not None and done.outcome.sources == (
            "radarr.queue",
            "radarr.history",
        )
    async with session_factory() as session:
        events = (
            await session.scalars(select(Event).where(Event.event_type == "action.import_retried"))
        ).all()
    assert [event.actor for event in events] == ["user:alex"] * 3
    for problem_id in films:
        row = await state_of(session_factory, problem_id)
        assert (row.action, row.decided_by) == ("retry_import", "user:alex")


async def test_what_cannot_be_decided_is_reported_and_the_rest_goes_on(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fine = await blocked(session_factory, "fine", "Anatomy of a Fall")
    resolved = await blocked(session_factory, "gone", "Perfect Days")
    async with session_factory() as session:
        row = await session.get(Problem, resolved)
        assert row is not None
        row.state, row.closed_at = ProblemState.RESOLVED, NOW
        await session.commit()
    stalled = await add_problem(
        session_factory,
        ProblemKind.STALLED,
        {"service": "radarr", "item_id": 9},
        title="Past Lives",
        download_id="slow",
    )

    result = await bulk.carry_out(
        actions,
        [fine, resolved, 4711, stalled, fine],
        Option.RETRY_IMPORT,
        actor="user:alex",
        who="alex",
    )

    # Named twice, carried out once.
    assert [done.problem_id for done in result.done] == [fine]
    assert services.radarr_fake.made("refresh") == [None]
    assert {failed.problem_id: failed.code for failed in result.failed} == {
        resolved: "closed",
        4711: "unknown_problem",
        stalled: "not_offered",
    }


async def test_an_option_that_is_not_one_of_the_intervention_is_refused(
    actions: Actions,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    approval = await add_problem(
        session_factory, ProblemKind.APPROVAL, {"requested_by": "Mara"}, title="Past Lives"
    )

    result = await bulk.carry_out(
        actions, [approval], Option.RETRY_IMPORT, actor="user:alex", who="alex"
    )

    assert result.done == []
    assert [(failed.problem_id, failed.code) for failed in result.failed] == [
        (approval, "not_offered")
    ]


async def test_an_option_that_needs_a_choice_is_not_carried_out_for_many(
    actions: Actions,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await blocked(session_factory, "one", "Anatomy of a Fall")

    with pytest.raises(ValueError, match="cannot be applied"):
        await bulk.carry_out(
            actions, [problem_id], Option.PICK_RELEASE, actor="user:alex", who="alex"
        )


async def test_downloads_are_removed_with_their_files_for_each_intervention(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.radarr_fake.entries = [
        QueueItem(id=1, download_id="One", title="One.2023"),
        QueueItem(id=2, download_id="Two", title="Two.2023"),
    ]
    first = await blocked(session_factory, "one")
    second = await blocked(session_factory, "two")

    result = await bulk.carry_out(
        actions, [first, second], Option.REMOVE, actor="user:alex", who="alex"
    )

    assert len(result.done) == 2
    # (queue entry, from the client, blocklist, skip redownload)
    assert services.radarr_fake.made("remove") == [(1, True, False, True), (2, True, False, True)]


# ------------------------------------------------------------------ putting off and leaving


async def test_putting_off_leaving_and_opening_again_for_many(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = [
        await blocked(session_factory, "one", "Anatomy of a Fall"),
        await blocked(session_factory, "two", "Perfect Days"),
    ]

    snoozed = await bulk.decide_quietly(
        session_factory, ids, bulk.Quiet.SNOOZE, actor="user:alex", now=NOW, hours=6
    )
    assert [done.problem_id for done in snoozed.done] == ids
    for problem_id in ids:
        row = await state_of(session_factory, problem_id)
        assert (row.state, row.snoozed_until) == (ProblemState.SNOOZED, NOW + timedelta(hours=6))

    reopened = await bulk.decide_quietly(
        session_factory, ids, bulk.Quiet.REOPEN, actor="user:alex", now=NOW
    )
    assert len(reopened.done) == 2

    dismissed = await bulk.decide_quietly(
        session_factory, [*ids, 4711], bulk.Quiet.DISMISS, actor="user:alex", now=NOW
    )
    assert [done.problem_id for done in dismissed.done] == ids
    assert [(failed.problem_id, failed.code) for failed in dismissed.failed] == [
        (4711, "unknown_problem")
    ]
    for problem_id in ids:
        assert (await state_of(session_factory, problem_id)).state is ProblemState.DISMISSED


async def test_a_day_is_the_default_for_putting_off(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await blocked(session_factory, "one", "Anatomy of a Fall")

    await bulk.decide_quietly(
        session_factory, [problem_id], bulk.Quiet.SNOOZE, actor="user:alex", now=NOW
    )

    row = await state_of(session_factory, problem_id)
    assert row.snoozed_until == NOW + timedelta(hours=24)


# ------------------------------------------------------------------- downloads unknown


async def test_downloads_no_title_belongs_to_can_be_asked_for(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    unknown = await blocked(session_factory, "audiobook")
    await blocked(session_factory, "film", "Anatomy of a Fall")
    await add_problem(session_factory, ProblemKind.SERVICE, {"service": "radarr"})
    snoozed = await blocked(session_factory, "other-book")
    async with session_factory() as session:
        row = await session.get(Problem, snoozed)
        assert row is not None
        row.state = ProblemState.SNOOZED
        await session.commit()

    async with session_factory() as session:
        found, total = await store.find(session, store.ProblemQuery(unmatched=True))
        found_open, total_open = await store.find(
            session, store.ProblemQuery(unmatched=True, states=(ProblemState.OPEN,))
        )
        counts = await store.counts(session)

    assert (total, {row.id for row in found}) == (2, {unknown, snoozed})
    assert (total_open, [row.id for row in found_open]) == (1, [unknown])
    assert counts.unmatched == 1
    assert counts.open == 3
