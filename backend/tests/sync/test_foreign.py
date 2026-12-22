"""Downloads of other applications that Radarr lists as unknown are not shown."""

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.sync.foreign import FRESH, foreign_entries
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import QueueItem as QueueRow
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import (
    DownloadProtocol,
    QueueItem,
    QueueStatus,
    StatusMessage,
    TrackedDownloadState,
    TrackedDownloadStatus,
)
from tests.sync.support import SyncWorld, sync_world

MISMATCH = "Movie title mismatch, automatic import is not possible. Manual Import required."
AUDIOBOOK = "SABnzbd_nzo_audiobook"
"""In the demo world: a Usenet job of the category ``audiobooks``."""
ALBUM = "9A8B7C6D5E4F30211203F4E5D6C7B8A9F0E1D2C3"
"""In the demo world: a torrent of the category ``music``, written the way Radarr does."""


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    return await sync_world(session_factory, tmp_path)


def _unknown(
    queue_id: int, download_id: str, protocol: DownloadProtocol, **extra: object
) -> QueueItem:
    """What Radarr lists for a finished download it cannot match to a film."""
    client = "qBittorrent" if protocol is DownloadProtocol.TORRENT else "SABnzbd"
    return QueueItem(
        id=queue_id,
        download_id=download_id,
        title=f"Release {queue_id}",
        status=QueueStatus.COMPLETED,
        tracked_state=TrackedDownloadState.IMPORT_BLOCKED,
        tracked_status=TrackedDownloadStatus.WARNING,
        status_messages=(StatusMessage(title=f"Release {queue_id}", messages=(MISMATCH,)),),
        protocol=protocol,
        download_client=client,
        **extra,
    )


def _list_in_radarr(demo: SyncWorld, monkeypatch: pytest.MonkeyPatch, *extra: QueueItem) -> None:
    """Radarr's queue gets ``extra`` on top of the demo world's."""
    original = demo.world.radarr_queue

    def queue() -> list[QueueItem]:
        return [*original(), *extra]

    monkeypatch.setattr(demo.world, "radarr_queue", queue)


async def _releases(demo: SyncWorld) -> set[str]:
    async with demo.session_factory() as session:
        return set((await session.scalars(select(QueueRow.release))).all())


async def _step(demo: SyncWorld, minutes: float = 1) -> None:
    demo.clock.advance(minutes=minutes)
    await demo.make_all_due()
    await demo.all_beats()


# ------------------------------------------------------------------------------ the sync


async def test_an_audiobook_radarr_lists_as_unknown_is_not_shown(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    _list_in_radarr(
        demo,
        monkeypatch,
        _unknown(398, AUDIOBOOK, DownloadProtocol.USENET),
        _unknown(397, ALBUM, DownloadProtocol.TORRENT),
    )
    await demo.all_beats()
    # The first beat does not know yet what lies in the clients' categories.
    assert {"Release 397", "Release 398"} <= await _releases(demo)

    await _step(demo)

    releases = await _releases(demo)
    assert not {"Release 397", "Release 398"} & releases
    # An unknown download in a category of Radarr is still a problem for a person.
    assert "Some.Unknown.Film.2023.1080p.WEB.h264-DEMO" in releases


async def test_nothing_is_hidden_while_the_client_cannot_be_read(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    await demo.all_beats()
    demo.services.down.add(ServiceKind.SABNZBD)
    _list_in_radarr(demo, monkeypatch, _unknown(398, AUDIOBOOK, DownloadProtocol.USENET))

    # The last good read of SABnzbd is a minute old and still counts: the job is not in it.
    await _step(demo)
    assert "Release 398" not in await _releases(demo)

    # Once a read has failed, Filmarr cannot tell whose the job is: it shows it.
    await _step(demo)
    assert "Release 398" in await _releases(demo)

    # It is read again in this beat, after the queue; the next one has the word.
    demo.services.down.discard(ServiceKind.SABNZBD)
    await _step(demo, minutes=5)
    assert "Release 398" in await _releases(demo)
    await _step(demo)
    assert "Release 398" not in await _releases(demo)


async def test_an_entry_that_already_stands_goes_when_the_rule_applies(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What a Filmarr that was updated finds: the entry is stored, the client's state has
    # no word on categories yet.
    _list_in_radarr(demo, monkeypatch, _unknown(398, AUDIOBOOK, DownloadProtocol.USENET))
    await demo.all_beats()
    async with demo.session_factory() as session:
        for source in ("sabnzbd.downloads", "qbittorrent.downloads"):
            state = await session.get(SyncState, source)
            assert state is not None
            state.cursor = {}
        await session.commit()
    await _step(demo, minutes=0.5)
    assert "Release 398" in await _releases(demo)  # this run writes the word, the entry stays

    await _step(demo)

    assert "Release 398" not in await _releases(demo)


# ------------------------------------------------------------------------------- the rule


async def _rule(demo: SyncWorld, *items: QueueItem) -> set[int]:
    async with demo.session_factory() as session:
        return await foreign_entries(session, items, demo.clock.now)


async def _set_state(demo: SyncWorld, source: str, **values: object) -> None:
    async with demo.session_factory() as session:
        await session.execute(update(SyncState).where(SyncState.source == source).values(**values))
        await session.commit()


async def test_only_what_the_clients_lack_is_foreign(demo: SyncWorld) -> None:
    await demo.all_beats()
    mine = _unknown(1, "SABnzbd_nzo_unknown", DownloadProtocol.USENET)
    book = _unknown(2, AUDIOBOOK, DownloadProtocol.USENET)
    album = _unknown(3, ALBUM, DownloadProtocol.TORRENT)

    assert await _rule(demo, mine, book, album) == {2, 3}


async def test_a_matched_entry_is_never_foreign(demo: SyncWorld) -> None:
    await demo.all_beats()
    matched = _unknown(2, AUDIOBOOK, DownloadProtocol.USENET, movie_id=3)
    episode = _unknown(3, ALBUM, DownloadProtocol.TORRENT, series_id=4)

    assert await _rule(demo, matched, episode) == set()


async def test_an_entry_without_a_known_client_or_download_is_left_alone(demo: SyncWorld) -> None:
    await demo.all_beats()
    unknown_protocol = _unknown(2, AUDIOBOOK, DownloadProtocol.UNKNOWN)
    held_back = _unknown(3, "", DownloadProtocol.USENET)

    assert await _rule(demo, unknown_protocol, held_back) == set()


@pytest.mark.parametrize(
    "values",
    [
        {"cursor": {}},
        {"cursor": {"scoped": False}},
        {"failures": 1},
        {"last_ok_at": None},
        {"connection_id": None},
    ],
)
async def test_without_certainty_nothing_is_foreign(
    demo: SyncWorld, values: dict[str, object]
) -> None:
    await demo.all_beats()
    book = _unknown(2, AUDIOBOOK, DownloadProtocol.USENET)
    assert await _rule(demo, book) == {2}

    await _set_state(demo, "sabnzbd.downloads", **values)

    assert await _rule(demo, book) == set()


async def test_an_old_read_of_the_client_does_not_count(demo: SyncWorld) -> None:
    await demo.all_beats()
    book = _unknown(2, AUDIOBOOK, DownloadProtocol.USENET)

    demo.clock.advance(seconds=FRESH.total_seconds() - 1)
    assert await _rule(demo, book) == {2}
    demo.clock.advance(seconds=2)
    assert await _rule(demo, book) == set()
    assert timedelta(minutes=2) < FRESH  # longer than the fast beat's pause
