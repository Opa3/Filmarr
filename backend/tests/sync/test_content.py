"""An audiobook in a category of Radarr is no film: the sync looks into what a torrent holds."""

from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.sync.content import holds_only_audio_or_books
from filmarr.core.sync.downloads import CHECKS_PER_RUN
from filmarr.core.sync.foreign import foreign_entries
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import DownloadItem
from filmarr.db.models.titles import QueueItem as QueueRow
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.download_clients.base import (
    Download,
    DownloadProtocol,
    DownloadState,
    TorrentDetails,
)
from filmarr.integrations.managers.base import (
    QueueItem,
    QueueStatus,
    StatusMessage,
    TrackedDownloadState,
    TrackedDownloadStatus,
)
from tests.sync.support import SyncWorld, sync_world

MISMATCH = "Movie title mismatch, automatic import is not possible. Manual Import required."
BOOK = "ab" * 20
"""An audiobook someone put in the category ``radarr`` of qBittorrent."""
OLD_FILM = "cd" * 20
"""A film nobody told Radarr about, in the same category."""


# ------------------------------------------------------------------------------ the rule


@pytest.mark.parametrize(
    "names",
    [
        ["Book/01.m4b", "Book/cover.jpg"],
        ["a.MP3", "b.mp3"],
        ["Der verwundete Krieger.m4b"],
        ["Book.epub"],
        ["Folder\\Track 01.flac", "Folder\\notes.txt"],
    ],
)
def test_audio_and_books_are_no_film(names: list[str]) -> None:
    assert holds_only_audio_or_books(names)


@pytest.mark.parametrize(
    "names",
    [
        [],
        ["Film/Film.mkv", "Film/Film.srt"],
        ["Film.2024.1080p.mp4"],
        ["Show.S01E01.avi", "soundtrack.mp3"],  # one video file is enough to keep it
        ["Disc/VIDEO_TS/VTS_01_1.VOB", "Disc/VIDEO_TS/VIDEO_TS.IFO"],
        ["Disc/BDMV/STREAM/00000.m2ts"],
        ["film.part1.rar", "film.part2.rar"],  # nothing that says audio: it may be a film
        ["readme.txt", "cover.jpg"],
        ["noextension"],
    ],
)
def test_anything_that_may_be_a_film_is_kept(names: list[str]) -> None:
    assert not holds_only_audio_or_books(names)


# ------------------------------------------------------------------------------ the sync


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    return await sync_world(session_factory, tmp_path)


def _torrent(info_hash: str, name: str) -> Download:
    return Download(
        download_id=info_hash,
        protocol=DownloadProtocol.TORRENT,
        name=name,
        category="radarr",
        state=DownloadState.SEEDING,
        client_state="uploading",
        progress=1.0,
        size_bytes=1024**3,
        remaining_bytes=0,
        torrent=TorrentDetails(ratio=1.2),
    )


def _unknown(queue_id: int, info_hash: str, release: str, **extra: int) -> QueueItem:
    """What Radarr lists for a finished torrent it cannot match to a film."""
    return QueueItem(
        id=queue_id,
        download_id=info_hash.upper(),
        title=release,
        status=QueueStatus.COMPLETED,
        tracked_state=TrackedDownloadState.IMPORT_BLOCKED,
        tracked_status=TrackedDownloadStatus.WARNING,
        status_messages=(StatusMessage(title=release, messages=(MISMATCH,)),),
        protocol=DownloadProtocol.TORRENT,
        download_client="qBittorrent",
        **extra,
    )


class Looked:
    """The torrents the sync asked qBittorrent for the files of."""

    def __init__(self) -> None:
        self.hashes: list[str] = []


def _put_in_radarrs_category(demo: SyncWorld, monkeypatch: pytest.MonkeyPatch) -> Looked:
    """An audiobook and an old film in a category of Radarr, both listed by it as unknown."""
    book = _torrent(BOOK, "Rick Riordan - Percy Jackson")
    film = _torrent(OLD_FILM, "Old.Film.1999")
    queue, torrents = demo.world.radarr_queue, demo.world.qbittorrent
    files = demo.world.torrent_files
    looked = Looked()

    def radarr_queue() -> list[QueueItem]:
        return [*queue(), _unknown(397, BOOK, book.name), _unknown(398, OLD_FILM, film.name)]

    def files_of(torrent: Download) -> list[str]:
        looked.hashes.append(torrent.download_id)
        if torrent.download_id == BOOK:
            return ["Percy Jackson/01 Der Dieb im Olymp.m4b", "Percy Jackson/cover.jpg"]
        return files(torrent)

    monkeypatch.setattr(demo.world, "radarr_queue", radarr_queue)
    monkeypatch.setattr(demo.world, "qbittorrent", lambda: [*torrents(), book, film])
    monkeypatch.setattr(demo.world, "torrent_files", files_of)
    return looked


async def _step(demo: SyncWorld, minutes: float = 1) -> None:
    demo.clock.advance(minutes=minutes)
    await demo.make_all_due()
    await demo.all_beats()


async def _releases(demo: SyncWorld) -> set[str]:
    async with demo.session_factory() as session:
        return set((await session.scalars(select(QueueRow.release))).all())


async def _downloads(demo: SyncWorld) -> set[str]:
    async with demo.session_factory() as session:
        return set((await session.scalars(select(DownloadItem.download_id))).all())


async def test_an_audiobook_in_a_category_of_radarr_is_not_shown(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    _put_in_radarrs_category(demo, monkeypatch)

    await demo.all_beats()
    # The first beat has not looked into the torrents yet: Radarr's list is stored as it is.
    assert {"Rick Riordan - Percy Jackson", "Old.Film.1999"} <= await _releases(demo)

    await _step(demo)

    releases = await _releases(demo)
    assert "Rick Riordan - Percy Jackson" not in releases
    assert BOOK not in await _downloads(demo)
    # An unknown film in the category of Radarr is still a problem for a person.
    assert "Old.Film.1999" in releases
    assert OLD_FILM in await _downloads(demo)


async def test_each_torrent_is_looked_into_once(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    looked = _put_in_radarrs_category(demo, monkeypatch)

    for _ in range(4):
        await _step(demo)

    assert looked.hashes.count(BOOK) == 1
    assert looked.hashes.count(OLD_FILM) == 1
    # Torrents a film is known for are not looked into at all.
    assert "a3f5c2d19e7b44a0b1c2d3e4f5061728394a5b6c" not in looked.hashes


async def test_the_word_stays_when_the_client_cannot_be_read(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    _put_in_radarrs_category(demo, monkeypatch)
    await _step(demo)
    await _step(demo)
    assert "Rick Riordan - Percy Jackson" not in await _releases(demo)

    # What a torrent holds does not change: an outage does not bring the card back.
    demo.services.down.add(ServiceKind.QBITTORRENT)
    for _ in range(3):
        await _step(demo, minutes=15)

    assert "Rick Riordan - Percy Jackson" not in await _releases(demo)


async def test_a_backlog_is_looked_into_a_few_at_a_time(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    many = [f"{number:040x}" for number in range(1, CHECKS_PER_RUN + 11)]
    torrents = demo.world.qbittorrent
    looked = Looked()

    def files_of(torrent: Download) -> list[str]:
        looked.hashes.append(torrent.download_id)
        return ["Book/01.m4b"]

    monkeypatch.setattr(
        demo.world, "qbittorrent", lambda: [*torrents(), *(_torrent(h, f"Book {h}") for h in many)]
    )
    monkeypatch.setattr(demo.world, "torrent_files", files_of)

    seen = 0
    for _ in range(4):
        await _step(demo)
        assert len(looked.hashes) - seen <= CHECKS_PER_RUN
        seen = len(looked.hashes)

    assert set(looked.hashes) >= set(many)
    assert len(looked.hashes) == len(set(looked.hashes))  # never twice


# ------------------------------------------------------------------- what the queue sync reads


async def _rule(demo: SyncWorld, *items: QueueItem) -> set[int]:
    async with demo.session_factory() as session:
        return await foreign_entries(session, items, demo.clock.now)


async def test_an_audiobook_is_foreign_even_without_certainty_about_the_categories(
    demo: SyncWorld,
) -> None:
    await demo.all_beats()
    entry = _unknown(2, BOOK, "A book")
    film = _unknown(3, OLD_FILM, "A film")
    async with demo.session_factory() as session:
        await session.execute(
            update(SyncState)
            .where(SyncState.source == "qbittorrent.downloads")
            .values(cursor={"scoped": False, "files": {"audio": [BOOK], "other": [OLD_FILM]}})
        )
        await session.commit()

    assert await _rule(demo, entry, film) == {2}


async def test_a_matched_entry_is_never_foreign_for_what_it_holds(demo: SyncWorld) -> None:
    await demo.all_beats()
    async with demo.session_factory() as session:
        await session.execute(
            update(SyncState)
            .where(SyncState.source == "qbittorrent.downloads")
            .values(cursor={"files": {"audio": [BOOK]}})
        )
        await session.commit()
    matched = _unknown(2, BOOK, "A film Radarr knows", movie_id=5)

    assert await _rule(demo, matched) == set()
