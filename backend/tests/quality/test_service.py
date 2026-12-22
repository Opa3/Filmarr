"""Sync, status, plan and apply of the quality rules against fake services."""

import asyncio
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import SYSTEM
from filmarr.core.quality.service import (
    APPLIED,
    BAZARR_CHUNK,
    CHUNK,
    SYNCED,
    QualityError,
    QualityRules,
)
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.managers.base import CustomFormatDraft, Movie, Series
from tests.quality.fakes import FakeArr, FakeServices, server

RADARR, SONARR, BAZARR = ServiceKind.RADARR, ServiceKind.SONARR, ServiceKind.BAZARR


def rules(**values: Any) -> QualitySettings:
    return QualitySettings.model_validate({"enabled": True, **values})


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def quality(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices
) -> QualityRules:
    return QualityRules(session_factory, services)


def movie(number: int, profile: int | None) -> Movie:
    return Movie(id=number, title=f"Film {number}", quality_profile_id=profile, monitored=True)


def show(number: int, profile: int | None) -> Series:
    return Series(id=number, title=f"Serie {number}", quality_profile_id=profile)


async def events(
    session_factory: async_sessionmaker[AsyncSession], kind: str | None = None
) -> list[Event]:
    async with session_factory() as session:
        query = select(Event).order_by(Event.id)
        if kind is not None:
            query = query.where(Event.event_type == kind)
        return list((await session.scalars(query)).all())


# ------------------------------------------------------------------------------- sync


async def test_the_first_sync_writes_the_formats_the_profile_and_the_languages(
    quality: QualityRules, services: FakeServices
) -> None:
    report = await quality.sync(rules(), actor="user:alex")

    radarr, sonarr, bazarr = (report.outcome(kind) for kind in (RADARR, SONARR, BAZARR))
    assert radarr is not None and sonarr is not None and bazarr is not None
    assert (radarr.state, radarr.changed, radarr.profile_id) == ("done", ("formats", "profile"), 3)
    assert (sonarr.state, sonarr.changed, sonarr.profile_id) == ("done", ("formats", "profile"), 3)
    assert (bazarr.state, bazarr.changed, bazarr.profile_id) == (
        "done",
        ("languages", "default"),
        2,
    )
    assert report.actor == "user:alex"
    assert report.changed and not report.failed
    assert quality.last is report
    assert services.radarr_fake.format_names() == {
        "Filmarr: Audio de",
        "Filmarr: Audio en",
        "Filmarr: Audio Original",
        "Filmarr: Auflösung 1080p",
        "Filmarr: Film zu groß",
    }
    assert services.sonarr_fake.format_names() == {
        "Filmarr: Audio de",
        "Filmarr: Audio en",
        "Filmarr: Audio Original",
        "Filmarr: Auflösung 1080p",
        "Filmarr: Folge zu groß",
        "Filmarr: Staffel zu groß",
    }
    profile = services.radarr_fake.ours
    assert profile is not None and [step.name for step in profile.steps] == ["720p-1080p"]
    assert services.bazarr_fake.default == 2


async def test_a_sync_that_changed_something_is_written_to_the_history(
    quality: QualityRules, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await quality.sync(rules(), actor="user:alex")

    (event,) = await events(session_factory, SYNCED)
    assert event.actor == "user:alex"
    assert event.message == (
        "Die Qualitätsregeln wurden abgeglichen: Radarr (Formate, Profil), "
        "Sonarr (Formate, Profil), Bazarr (Sprachen, Standard für neue Titel)"
    )
    assert event.data == {
        "services": {
            "radarr": {"state": "done", "changed": ["formats", "profile"]},
            "sonarr": {"state": "done", "changed": ["formats", "profile"]},
            "bazarr": {"state": "done", "changed": ["languages", "default"]},
        }
    }


async def test_the_same_sync_again_sends_nothing_and_writes_no_history(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await quality.sync(rules())
    for fake in (services.radarr_fake, services.sonarr_fake, services.bazarr_fake):
        fake.calls.clear()

    report = await quality.sync(rules())

    assert [outcome.state for outcome in report.outcomes] == ["unchanged"] * 3
    assert not report.changed
    assert services.radarr_fake.calls == []
    assert services.sonarr_fake.calls == []
    assert services.bazarr_fake.calls == []
    assert len(await events(session_factory, SYNCED)) == 1
    assert (await events(session_factory, SYNCED))[0].actor == SYSTEM


async def test_while_the_rules_are_off_nothing_happens_at_all(
    quality: QualityRules, services: FakeServices
) -> None:
    with pytest.raises(QualityError) as caught:
        await quality.sync(QualitySettings())

    assert caught.value.code == "disabled"
    assert services.radarr_fake.calls == []
    assert services.bazarr_fake.calls == []


async def test_a_service_that_is_not_connected_is_skipped(
    quality: QualityRules, services: FakeServices
) -> None:
    services.missing = {BAZARR, SONARR}

    report = await quality.sync(rules())

    assert [(o.service, o.state, o.reason) for o in report.outcomes] == [
        (RADARR, "done", None),
        (SONARR, "skipped", "no_connection"),
        (BAZARR, "skipped", "no_connection"),
    ]
    assert services.sonarr_fake.calls == []


async def test_without_subtitle_languages_bazarr_is_left_alone(
    quality: QualityRules, services: FakeServices
) -> None:
    report = await quality.sync(rules(subtitle_languages=[]))

    outcome = report.outcome(BAZARR)
    assert outcome is not None
    assert (outcome.state, outcome.reason) == ("skipped", "no_languages")
    assert services.bazarr_fake.calls == []


async def test_a_service_that_cannot_be_reached_fails_alone(
    quality: QualityRules, services: FakeServices
) -> None:
    services.radarr_fake.down = True

    report = await quality.sync(rules())

    radarr = report.outcome(RADARR)
    assert radarr is not None
    assert (radarr.state, radarr.error) == ("failed", "Radarr: not reachable")
    assert [o.state for o in report.outcomes[1:]] == ["done", "done"]
    assert report.failed


async def test_a_language_the_service_does_not_know_fails_that_service_with_a_message(
    quality: QualityRules, services: FakeServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def without_german() -> list[Any]:
        return [language for language in await original() if language.name != "German"]

    original = services.sonarr_fake.languages
    monkeypatch.setattr(services.sonarr_fake, "languages", without_german)

    report = await quality.sync(rules())

    sonarr = report.outcome(SONARR)
    assert sonarr is not None
    assert (sonarr.state, sonarr.error) == ("failed", "Sonarr does not know the language German")
    assert services.sonarr_fake.ours is None
    assert services.sonarr_fake.format_names() == set()


async def test_a_service_that_refuses_is_reported_with_its_words(
    quality: QualityRules, services: FakeServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(draft: CustomFormatDraft) -> Any:
        raise IntegrationResponseError("Radarr: Name must be unique (HTTP 400)", status_code=400)

    monkeypatch.setattr(services.radarr_fake, "save_custom_format", refuse)

    report = await quality.sync(rules())

    radarr = report.outcome(RADARR)
    assert radarr is not None
    assert (radarr.state, radarr.error) == ("failed", "Radarr: Name must be unique (HTTP 400)")


async def test_a_sync_that_stops_half_way_still_says_what_it_wrote(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services.missing = {SONARR, BAZARR}
    save = services.radarr_fake.save_custom_format
    calls = 0

    async def stop_at_the_third(draft: CustomFormatDraft) -> Any:
        nonlocal calls
        calls += 1
        if calls == 3:
            raise IntegrationResponseError("Radarr: server error", status_code=500)
        return await save(draft)

    monkeypatch.setattr(services.radarr_fake, "save_custom_format", stop_at_the_third)

    report = await quality.sync(rules())

    radarr = report.outcome(RADARR)
    assert radarr is not None
    assert (radarr.state, radarr.changed) == ("failed", ("formats",))
    assert len(services.radarr_fake.format_names()) == 2
    assert report.changed
    (event,) = await events(session_factory, SYNCED)
    assert event.message == "Die Qualitätsregeln wurden abgeglichen: Radarr (Formate)"


async def test_a_refused_delete_of_an_old_format_keeps_what_was_written_before(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services.missing = {SONARR, BAZARR}
    await quality.sync(rules())

    async def refuse(format_id: int) -> None:
        raise IntegrationResponseError("Radarr: server error", status_code=500)

    monkeypatch.setattr(services.radarr_fake, "delete_custom_format", refuse)

    report = await quality.sync(rules(audio_original=False))

    radarr = report.outcome(RADARR)
    assert radarr is not None
    assert (radarr.state, radarr.changed) == ("failed", ("profile",))
    second = (await events(session_factory, SYNCED))[-1]
    assert second.message == "Die Qualitätsregeln wurden abgeglichen: Radarr (Profil)"


async def test_a_format_filmarr_does_not_want_any_more_is_deleted_and_no_other(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    mine = FakeArr(ServiceKind.RADARR, others={"Hand made": None, "Filmarrx": None})
    services = FakeServices(radarr_fake=mine)
    quality = QualityRules(session_factory, services)
    await quality.sync(rules())
    assert "Filmarr: Audio Original" in mine.format_names()

    report = await quality.sync(rules(audio_original=False))

    radarr = report.outcome(RADARR)
    assert radarr is not None
    assert radarr.changed == ("profile", "removed")
    assert mine.made("delete_format") == ["Filmarr: Audio Original"]
    assert {"Hand made", "Filmarrx"} <= mine.format_names()
    assert mine.format_names() - {"Hand made", "Filmarrx"} == {
        "Filmarr: Audio de",
        "Filmarr: Audio en",
        "Filmarr: Auflösung 1080p",
        "Filmarr: Film zu groß",
    }
    # The person's own profiles stay as they are.
    assert {1: "Any", 2: "HD-1080p"}.items() <= mine.profile_names().items()


async def test_a_profile_somebody_changed_by_hand_is_put_right(
    quality: QualityRules, services: FakeServices
) -> None:
    await quality.sync(rules())
    profile = services.radarr_fake.ours
    assert profile is not None
    services.radarr_fake._profiles[3] = profile.model_copy(update={"min_format_score": 0})

    report = await quality.sync(rules())

    radarr = report.outcome(RADARR)
    assert radarr is not None
    assert (radarr.state, radarr.changed) == ("done", ("profile",))
    assert services.radarr_fake.ours == profile


async def test_changed_rules_reach_the_profile(
    quality: QualityRules, services: FakeServices
) -> None:
    await quality.sync(rules())

    await quality.sync(rules(max_resolution=2160, max_movie_gb=0, audio_languages=["en"]))

    profile = services.radarr_fake.ours
    assert profile is not None
    assert [step.name for step in profile.steps] == ["720p-2160p"]
    assert profile.cutoff == "720p-2160p"
    assert "Filmarr: Film zu groß" not in services.radarr_fake.format_names()
    assert "Filmarr: Audio de" not in services.radarr_fake.format_names()
    assert profile.format_scores == {
        "Filmarr: Audio en": 200,
        "Filmarr: Audio Original": 100,
        "Filmarr: Auflösung 1080p": 10,
        "Filmarr: Auflösung 2160p": 20,
    }


# ----------------------------------------------------------------------------- status


async def add_titles(
    session_factory: async_sessionmaker[AsyncSession],
    profiles: dict[ServiceKind, list[str | None]],
) -> None:
    """A copy of the sync: titles of each service with the profile they are on."""
    async with session_factory() as session:
        for kind, names in profiles.items():
            connection = Connection(
                kind=kind, name=kind.value, base_url=f"http://{kind.value}", webhook_secret="x"
            )
            session.add(connection)
            await session.flush()
            for number, name in enumerate(names, start=1):
                title = Title(
                    kind=TitleKind.MOVIE if kind is RADARR else TitleKind.SERIES,
                    tmdb_id=1000 * connection.id + number,
                    name=f"{kind.value} {number}",
                    sort_name=f"{kind.value} {number}",
                    status=TitleStatus.AVAILABLE,
                )
                session.add(title)
                await session.flush()
                session.add(
                    TitleInstance(
                        title_id=title.id,
                        connection_id=connection.id,
                        service_id=number,
                        quality_profile=name,
                    )
                )
        await session.commit()


async def test_the_status_counts_the_titles_of_the_copy_by_profile(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await add_titles(
        session_factory,
        {
            RADARR: ["Filmarr", "Filmarr", "HD-1080p", None],
            SONARR: ["Filmarr"],
        },
    )
    await quality.sync(rules())

    status = await quality.status(rules())

    radarr, sonarr, bazarr = status.services
    assert status.enabled
    assert (radarr.service, radarr.connected, radarr.profile_id) == (RADARR, True, 3)
    assert radarr.counts is not None
    assert (radarr.counts.on_profile, radarr.counts.total, radarr.counts.to_move) == (2, 4, 2)
    assert radarr.counts.by_profile == {"HD-1080p": 1, "": 1}
    assert sonarr.counts is not None
    assert (sonarr.counts.on_profile, sonarr.counts.total, sonarr.counts.to_move) == (1, 1, 0)
    assert (bazarr.service, bazarr.profile_id) == (BAZARR, 2)
    assert status.last is quality.last


async def test_the_status_before_the_first_sync_has_no_profile_yet(
    quality: QualityRules,
) -> None:
    status = await quality.status(QualitySettings())

    assert not status.enabled
    assert [(c.service, c.connected, c.profile_id) for c in status.services] == [
        (RADARR, True, None),
        (SONARR, True, None),
        (BAZARR, True, None),
    ]
    assert status.last is None


async def test_a_service_that_is_not_connected_is_marked_so(
    quality: QualityRules, services: FakeServices
) -> None:
    services.missing = {RADARR, BAZARR, ServiceKind.SEERR}

    status = await quality.status(rules())

    assert [(c.service, c.connected) for c in status.services] == [
        (RADARR, False),
        (SONARR, True),
        (BAZARR, False),
    ]
    assert status.seerr == ()
    assert status.seerr_error is None


async def test_a_service_that_cannot_be_asked_shows_its_error_and_the_others_still_answer(
    quality: QualityRules, services: FakeServices
) -> None:
    services.sonarr_fake.down = True

    status = await quality.status(rules())

    sonarr = status.services[1]
    assert (sonarr.connected, sonarr.profile_id, sonarr.error) == (
        True,
        None,
        "Sonarr: not reachable",
    )
    assert status.services[0].error is None


async def test_the_status_counts_the_titles_in_bazarr(
    quality: QualityRules, services: FakeServices
) -> None:
    await quality.sync(rules())
    services.bazarr_fake.movies = {10: 2, 11: 1, 12: None}
    services.bazarr_fake.series = {5: 1}

    bazarr = (await quality.status(rules())).services[2]

    assert bazarr.counts is not None
    assert (bazarr.counts.on_profile, bazarr.counts.total) == (1, 4)


async def test_the_status_says_whether_seerr_gives_new_titles_the_profile(
    quality: QualityRules, services: FakeServices
) -> None:
    await quality.sync(rules())
    services.seerr_fake.servers = [
        server(RADARR, 3),
        server(SONARR, 2),
        server(RADARR, 1, id=1, is_default=False),
        server(SONARR, 1, id=2, is_4k=True),
    ]

    status = await quality.status(rules())

    assert [(c.service, c.default_profile_id, c.ok) for c in status.seerr] == [
        (RADARR, 3, True),
        (SONARR, 2, False),
    ]
    assert status.seerr_error is None


async def test_without_a_profile_in_the_service_seerr_cannot_be_right(
    quality: QualityRules, services: FakeServices
) -> None:
    services.seerr_fake.servers = [server(RADARR, 3)]

    status = await quality.status(rules())

    assert [(c.default_profile_id, c.ok) for c in status.seerr] == [(3, False)]


async def test_while_the_rules_are_off_the_status_does_not_ask_seerr(
    quality: QualityRules, services: FakeServices
) -> None:
    services.seerr_fake.servers = [server(RADARR, 7)]

    status = await quality.status(QualitySettings())

    assert status.enabled is False
    assert status.seerr == () and status.seerr_error is None
    assert len(status.services) == 3


async def test_seerr_not_answering_is_told_and_does_not_break_the_status(
    quality: QualityRules, services: FakeServices
) -> None:
    services.seerr_fake.down = True

    status = await quality.status(rules())

    assert status.seerr == ()
    assert status.seerr_error == "Seerr: not reachable"
    assert len(status.services) == 3


# ------------------------------------------------------------------------------- plan


async def test_the_plan_counts_the_titles_as_the_services_say_now(
    quality: QualityRules, services: FakeServices
) -> None:
    services.radarr_fake.titles = [movie(1, 2), movie(2, 1), movie(3, None)]
    services.sonarr_fake.titles = [show(1, 2)]
    services.bazarr_fake.movies = {10: 1, 11: None}

    before = await quality.plan(rules())
    await quality.sync(rules())
    services.radarr_fake.titles = [movie(1, 3), movie(2, 1), movie(3, None)]
    after = await quality.plan(rules())

    radarr = before[RADARR]
    assert (radarr.on_profile, radarr.total, radarr.to_move) == (0, 3, 3)
    assert radarr.by_profile == {"HD-1080p": 1, "Any": 1, "": 1}
    assert (before[SONARR].on_profile, before[SONARR].total) == (0, 1)
    assert (before[BAZARR].on_profile, before[BAZARR].total) == (0, 2)
    assert (after[RADARR].on_profile, after[RADARR].to_move) == (1, 2)
    assert after[RADARR].by_profile == {"Any": 1, "": 1}


async def test_the_plan_leaves_out_a_service_that_is_not_connected(
    quality: QualityRules, services: FakeServices
) -> None:
    services.missing = {BAZARR, SONARR}

    assert list(await quality.plan(rules())) == [RADARR]


async def test_the_plan_leaves_bazarr_out_without_a_subtitle_language(
    quality: QualityRules, services: FakeServices
) -> None:
    services.bazarr_fake.movies = {10: 1, 11: None}

    plan = await quality.plan(rules(subtitle_languages=[]))

    assert list(plan) == [RADARR, SONARR]


async def test_the_plan_needs_the_rules_on(quality: QualityRules) -> None:
    with pytest.raises(QualityError) as caught:
        await quality.plan(QualitySettings())

    assert caught.value.code == "disabled"


async def test_the_plan_names_the_service_that_cannot_be_asked(
    quality: QualityRules, services: FakeServices
) -> None:
    services.sonarr_fake.down = True

    with pytest.raises(QualityError, match=r"Sonarr: not reachable") as caught:
        await quality.plan(rules())

    assert caught.value.code == "unreachable"


# ------------------------------------------------------------------------------ apply


async def test_apply_writes_the_rules_and_puts_every_title_onto_the_profile(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.radarr_fake.titles = [movie(1, 2), movie(2, 1), movie(3, None)]
    services.sonarr_fake.titles = [show(7, 2)]
    services.bazarr_fake.movies = {10: 1, 11: None}
    services.bazarr_fake.series = {7: 1}

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved == {RADARR: 3, SONARR: 1, BAZARR: 3}
    assert applied.failed == {}
    assert applied.sources == ("radarr.titles", "sonarr.titles")
    assert services.radarr_fake.made("set_profile") == [([1, 2, 3], 3)]
    assert services.sonarr_fake.made("set_profile") == [([7], 3)]
    assert services.bazarr_fake.made("assign_movies") == [([10, 11], 2)]
    assert services.bazarr_fake.made("assign_series") == [([7], 2)]
    assert {title.quality_profile_id for title in services.radarr_fake.titles} == {3}
    # Nothing but the profile of a title changes.
    assert all(title.monitored for title in services.radarr_fake.titles)

    (event,) = await events(session_factory, APPLIED)
    assert event.actor == "user:alex"
    assert event.message == (
        "Das Profil „Filmarr“ wurde auf Titel angewendet: 3 in Radarr, 1 in Sonarr, 3 in Bazarr"
    )
    assert event.data == {
        "moved": {"radarr": 3, "sonarr": 1, "bazarr": 3},
        "from": {
            "radarr": {"HD-1080p": 1, "Any": 1, "": 1},
            "sonarr": {"HD-1080p": 1},
            "bazarr": {"Deutsch und Englisch": 2, "": 1},
        },
        "failed": [],
    }
    assert len(await events(session_factory, SYNCED)) == 1


async def test_apply_moves_titles_in_chunks(quality: QualityRules, services: FakeServices) -> None:
    services.radarr_fake.titles = [movie(number, 1) for number in range(1, 2 * CHUNK + 51)]

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved[RADARR] == 450
    sizes = [len(ids) for ids, _ in services.radarr_fake.made("set_profile")]
    assert sizes == [CHUNK, CHUNK, 50]


async def test_bazarr_gets_fewer_titles_at_a_time_because_it_scans_each_of_them(
    quality: QualityRules, services: FakeServices
) -> None:
    services.bazarr_fake.movies = dict.fromkeys(range(1, 2 * BAZARR_CHUNK + 11), 1)
    services.bazarr_fake.series = dict.fromkeys(range(1, BAZARR_CHUNK + 6), 1)

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved[BAZARR] == 2 * BAZARR_CHUNK + 10 + BAZARR_CHUNK + 5
    movies = [len(ids) for ids, _ in services.bazarr_fake.made("assign_movies")]
    series = [len(ids) for ids, _ in services.bazarr_fake.made("assign_series")]
    assert movies == [BAZARR_CHUNK, BAZARR_CHUNK, 10]
    assert series == [BAZARR_CHUNK, 5]
    assert BAZARR_CHUNK < CHUNK


async def test_apply_again_has_nothing_left_to_move(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.radarr_fake.titles = [movie(1, 1)]
    await quality.apply(rules(), actor="user:alex")
    services.radarr_fake.calls.clear()

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved == {RADARR: 0, SONARR: 0, BAZARR: 0}
    assert services.radarr_fake.made("set_profile") == []
    last = (await events(session_factory, APPLIED))[-1]
    assert last.message == "Alle Titel hatten das Profil „Filmarr“ schon"


async def test_a_service_that_cannot_move_its_titles_is_named_and_the_others_still_move(
    quality: QualityRules, services: FakeServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(ids: Any, profile_id: int) -> None:
        raise IntegrationResponseError("Sonarr: unexpected HTTP 400", status_code=400)

    services.radarr_fake.titles = [movie(1, 1)]
    services.sonarr_fake.titles = [show(1, 1)]
    monkeypatch.setattr(services.sonarr_fake, "set_quality_profile", refuse)

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved == {RADARR: 1, BAZARR: 0}
    assert applied.failed == {SONARR: "Sonarr: unexpected HTTP 400"}
    assert applied.sources == ("radarr.titles",)


async def test_a_service_whose_sync_failed_gets_no_titles_moved(
    quality: QualityRules, services: FakeServices
) -> None:
    services.radarr_fake.down = True
    services.sonarr_fake.titles = [show(1, 1)]

    applied = await quality.apply(rules(), actor="user:alex")

    assert RADARR not in applied.moved
    assert applied.moved[SONARR] == 1
    assert applied.report.failed
    assert applied.failed == {RADARR: "Radarr: not reachable"}


async def test_a_failed_sync_is_told_in_the_history_not_as_nothing_to_do(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.sonarr_fake.down = True

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.failed == {SONARR: "Sonarr: not reachable"}
    (event,) = await events(session_factory, APPLIED)
    assert event.message == (
        "Das Profil „Filmarr“ wurde auf keinen Titel angewendet; fehlgeschlagen: Sonarr"
    )
    assert event.data["failed"] == ["sonarr"]


async def test_a_move_that_stops_half_way_keeps_what_it_moved_and_says_so(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.radarr_fake.titles = [movie(number, 1) for number in range(1, 2 * CHUNK + 51)]
    services.radarr_fake.fail_move_after = 1

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved[RADARR] == CHUNK
    assert applied.failed == {RADARR: "Radarr: server error"}
    # The syncer is told to look again: 200 titles did change.
    assert applied.sources == ("radarr.titles",)
    (event,) = await events(session_factory, APPLIED)
    assert event.message == (
        f"Das Profil „Filmarr“ wurde auf Titel angewendet: {CHUNK} in Radarr; "
        "fehlgeschlagen: Radarr"
    )
    assert event.data["moved"] == {"radarr": CHUNK, "sonarr": 0, "bazarr": 0}
    assert event.data["from"]["radarr"] == {"Any": CHUNK}
    assert event.data["failed"] == ["radarr"]


async def test_bazarr_stopping_half_way_is_told_too(
    quality: QualityRules, services: FakeServices
) -> None:
    services.bazarr_fake.movies = dict.fromkeys(range(1, 2 * BAZARR_CHUNK + 1), None)
    services.bazarr_fake.fail_assign_after = 1

    applied = await quality.apply(rules(), actor="user:alex")

    assert applied.moved[BAZARR] == BAZARR_CHUNK
    assert applied.failed == {BAZARR: "Bazarr: server error"}
    assert applied.sources == ()


async def test_what_bazarr_titles_were_on_is_in_the_plan_and_the_history(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.bazarr_fake.movies = {10: 1, 11: None, 12: 1}
    services.bazarr_fake.series = {7: None}

    plan = await quality.plan(rules())
    await quality.apply(rules(), actor="user:alex")

    bazarr = plan[BAZARR]
    assert (bazarr.on_profile, bazarr.total) == (0, 4)
    assert bazarr.by_profile == {"Deutsch und Englisch": 2, "": 2}
    (event,) = await events(session_factory, APPLIED)
    assert event.data["from"]["bazarr"] == {"Deutsch und Englisch": 2, "": 2}


async def test_the_copy_shows_the_moved_titles_on_the_profile_at_once(
    quality: QualityRules,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await add_titles(session_factory, {RADARR: ["HD-1080p", None, "Filmarr"], SONARR: ["HD-1080p"]})
    services.radarr_fake.titles = [movie(1, 2), movie(2, None), movie(3, 3)]
    services.sonarr_fake.titles = [show(1, 2)]

    await quality.apply(rules(), actor="user:alex")

    status = await quality.status(rules())
    radarr, sonarr, _ = status.services
    assert radarr.counts is not None and sonarr.counts is not None
    assert (radarr.counts.on_profile, radarr.counts.total) == (3, 3)
    assert (sonarr.counts.on_profile, sonarr.counts.total) == (1, 1)


async def test_apply_while_another_one_runs_is_refused(
    quality: QualityRules, services: FakeServices
) -> None:
    gate = asyncio.Event()
    services.radarr_fake.gate = gate
    first = asyncio.create_task(quality.apply(rules(), actor="user:alex"))
    await services.radarr_fake.entered.wait()

    with pytest.raises(QualityError) as sync_caught:
        await quality.sync(rules(), actor="user:alex")
    with pytest.raises(QualityError) as apply_caught:
        await quality.apply(rules(), actor="user:alex")
    gate.set()
    applied = await first
    report = await quality.sync(rules())

    assert sync_caught.value.code == apply_caught.value.code == "busy"
    assert not applied.failed
    # The lock is free again afterwards.
    assert not report.failed


# ---------------------------------------------------------------------------- credentials


async def test_credentials_that_cannot_be_read_fail_one_service_not_the_whole_call(
    quality: QualityRules, services: FakeServices
) -> None:
    services.unreadable = {RADARR}

    report = await quality.sync(rules())
    status = await quality.status(rules())
    applied = await quality.apply(rules(), actor="user:alex")

    radarr = report.outcome(RADARR)
    assert radarr is not None and radarr.state == "failed"
    assert radarr.error is not None and radarr.error.startswith("Radarr: the stored credentials")
    assert [outcome.state for outcome in report.outcomes[1:]] == ["done", "done"]
    assert status.services[0].error is not None
    assert RADARR in applied.failed and RADARR not in applied.moved
    with pytest.raises(QualityError) as caught:
        await quality.plan(rules())
    assert caught.value.code == "unreachable"
    assert caught.value.args[0].startswith("Radarr: the stored credentials")


async def test_apply_needs_the_rules_on(quality: QualityRules, services: FakeServices) -> None:
    with pytest.raises(QualityError) as caught:
        await quality.apply(QualitySettings(), actor="user:alex")

    assert caught.value.code == "disabled"
    assert services.radarr_fake.calls == []
