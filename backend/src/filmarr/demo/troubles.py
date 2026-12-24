"""What the demo world answers when somebody looks into an intervention (FP-14).

The services of the demo report a little trouble of their own: Sonarr's root folder runs short
of space and one indexer of Prowlarr is blocked after failures. The interactive search finds a
handful of releases for every title, some of them rejected with the service's reason, and the
stuck import of "The Zone of Interest" holds a film and a sample. Loading, importing or
removing anything stays "not in the demo": the world does not change by a decision. Only the
blocklists do: a release that is lifted is gone from them.
"""

from datetime import timedelta

from filmarr.integrations.download_clients.base import ClientOverview, ConnectionState
from filmarr.integrations.indexers.base import (
    HealthMessage as IndexerHealthMessage,
)
from filmarr.integrations.indexers.base import (
    IndexerFailureKind,
    IndexerInfo,
    IndexerPrivacy,
    IndexerProtocol,
)
from filmarr.integrations.managers.base import (
    BlocklistEntry,
    DiskSpace,
    DownloadProtocol,
    HealthLevel,
    HealthMessage,
    HistoryEvent,
    HistoryRecord,
    ImportCandidate,
    Language,
    Quality,
    Rejection,
    Release,
    RootFolder,
)

from .world import BLURAY_1080, BLURAY_2160, GB, WEB_1080, DemoWorld

TB = 1024 * GB
GERMAN = Language(id=4, name="German")
ENGLISH = Language(id=1, name="English")
WEB_720 = Quality(id=5, name="WEBDL-720p", source="web", resolution=720)

ZONE_DOWNLOAD = "0B9E7D11C2A34F5E6D7C8B9A0F1E2D3C4B5A6978"
"""The stuck import of "The Zone of Interest" in Radarr's queue (``world.py``)."""


def health(*, series: bool = False) -> list[HealthMessage]:
    """Radarr and Sonarr have nothing to worry about beyond their root folders. Radarr has news
    of an update, which is no reason for an intervention but shows on the page "System"."""
    if series:
        return []
    return [
        HealthMessage(
            source="UpdateCheck",
            level=HealthLevel.NOTICE,
            message="New update is available",
            wiki_url="https://wiki.servarr.com/radarr/system#new-update-is-available",
        )
    ]


def disk_space(*, series: bool) -> list[DiskSpace]:
    """The disks Radarr and Sonarr see: the root folders lie on ``/movies`` and ``/tv``."""
    return [
        DiskSpace(path="/config", label="config", free_bytes=180 * GB, total_bytes=232 * GB),
        DiskSpace(path="/tv", free_bytes=38 * GB, total_bytes=4 * TB)
        if series
        else DiskSpace(path="/movies", free_bytes=int(1.4 * TB), total_bytes=6 * TB),
    ]


def client_overview(*, usenet: bool) -> ClientOverview:
    """SABnzbd writes to a small fast disk, qBittorrent to the big one."""
    if usenet:
        return ClientOverview(
            download_speed=42 * 1024**2,
            free_space_bytes=212 * GB,
            total_space_bytes=465 * GB,
            connection=ConnectionState.CONNECTED,
        )
    return ClientOverview(
        download_speed=6 * 1024**2,
        upload_speed=1024**2,
        free_space_bytes=int(1.4 * TB),
        connection=ConnectionState.CONNECTED,
    )


def root_folders(world: DemoWorld, *, series: bool) -> list[RootFolder]:
    """Radarr has room, Sonarr's root folder runs short (below the 50 GB of the defaults)."""
    del world
    if series:
        return [
            RootFolder(id=1, path="/tv", accessible=True, free_bytes=38 * GB, total_bytes=4 * TB)
        ]
    return [RootFolder(id=1, path="/movies", accessible=True, free_bytes=int(1.4 * TB))]


def indexers(world: DemoWorld) -> list[IndexerInfo]:
    """Two indexers that work and one Prowlarr has blocked for a few hours."""
    return [
        IndexerInfo(
            id=1,
            name="DemoIndexer",
            protocol=IndexerProtocol.USENET,
            privacy=IndexerPrivacy.PRIVATE,
            enabled=True,
            priority=10,
            definition="Newznab",
        ),
        IndexerInfo(
            id=2,
            name="DemoTracker",
            protocol=IndexerProtocol.TORRENT,
            privacy=IndexerPrivacy.PRIVATE,
            enabled=True,
            priority=25,
            definition="Torznab",
        ),
        IndexerInfo(
            id=3,
            name="SlowNews",
            protocol=IndexerProtocol.USENET,
            privacy=IndexerPrivacy.PRIVATE,
            enabled=True,
            priority=30,
            definition="Newznab",
            disabled_till=world.after(hours=3),
            first_failure_at=world.ago(hours=5),
            last_failure_at=world.ago(minutes=20),
            failure_kind=IndexerFailureKind.RATE_LIMIT,
            failure_message="HTTP request failed: [429:TooManyRequests]",
        ),
    ]


def prowlarr_health() -> list[IndexerHealthMessage]:
    """Prowlarr's own check names the blocked indexer, which the indexers above say better."""
    return []


def releases(world: DemoWorld, name: str, year: int, *, season: int | None = None) -> list[Release]:
    """What the interactive search finds for a title: some the service would take, some it
    rejects with a reason, one it does not load at all."""
    dotted = name.replace(" ", ".").replace(":", "").replace("'", "")
    tag = f"S{season:02d}" if season is not None else str(year)
    german_dl = ("German DL",)
    return [
        _release(
            world,
            1,
            f"{dotted}.{tag}.German.DL.1080p.WEB.h264-DEMO",
            usenet=True,
            size=7 * GB,
            age=timedelta(hours=30),
            quality=WEB_1080,
            languages=(GERMAN, ENGLISH),
            custom_formats=german_dl,
            score=1500,
            season=season,
        ),
        _release(
            world,
            2,
            f"{dotted}.{tag}.German.DL.1080p.BluRay.x264-DEMO",
            usenet=False,
            size=12 * GB,
            age=timedelta(days=12),
            quality=BLURAY_1080,
            languages=(GERMAN, ENGLISH),
            seeders=48,
            custom_formats=german_dl,
            score=1500,
            season=season,
        ),
        _release(
            world,
            3,
            f"{dotted}.{tag}.2160p.UHD.BluRay.x265-DEMO",
            usenet=False,
            size=58 * GB,
            age=timedelta(days=40),
            quality=BLURAY_2160,
            languages=(ENGLISH,),
            seeders=12,
            rejections=(
                "UHD-2160p is not wanted in profile HD-1080p",
                "Language English is not wanted, German is",
            ),
            season=season,
        ),
        _release(
            world,
            4,
            f"{dotted}.{tag}.720p.WEB.h264-DEMO",
            usenet=True,
            size=3 * GB,
            age=timedelta(hours=5),
            quality=WEB_720,
            languages=(ENGLISH,),
            rejections=("Language English is not wanted, German is",),
            season=season,
        ),
        _release(
            world,
            5,
            f"{dotted}.{tag}.German.1080p.WEB.h264-NUKED",
            usenet=False,
            size=6 * GB,
            age=timedelta(days=2),
            quality=WEB_1080,
            languages=(GERMAN,),
            seeders=0,
            rejections=("Release is blocklisted",),
            allowed=False,
            season=season,
        ),
    ]


def _release(
    world: DemoWorld,
    number: int,
    title: str,
    *,
    usenet: bool,
    size: int,
    age: timedelta,
    quality: Quality,
    languages: tuple[Language, ...],
    seeders: int | None = None,
    custom_formats: tuple[str, ...] = (),
    score: int = 0,
    rejections: tuple[str, ...] = (),
    allowed: bool = True,
    season: int | None = None,
) -> Release:
    return Release(
        guid=f"demo-release-{number}",
        indexer_id=1 if usenet else 2,
        indexer="DemoIndexer" if usenet else "DemoTracker",
        title=title,
        size_bytes=size,
        age=age,
        published_at=world.now - age,
        protocol=DownloadProtocol.USENET if usenet else DownloadProtocol.TORRENT,
        seeders=None if usenet else seeders,
        leechers=None if usenet else 0,
        quality=quality,
        languages=languages,
        custom_formats=custom_formats,
        custom_format_score=score,
        approved=not rejections,
        rejected=bool(rejections),
        rejections=rejections,
        download_allowed=allowed,
        season_number=season,
        full_season=season is not None,
    )


def import_candidates(world: DemoWorld, download_id: str) -> list[ImportCandidate]:
    """The files of the stuck import: the film, which Radarr did not take for a reason of its
    own, and a sample. Other downloads hold nothing to import."""
    if download_id.upper() != ZONE_DOWNLOAD:
        return []
    film = next((movie for movie in world.movies() if movie.id == 6), None)
    folder = "The.Zone.of.Interest.2023.1080p.BluRay.x264-DEMO"
    base = f"/downloads/complete/radarr/{folder}"
    return [
        ImportCandidate(
            id=1,
            path=f"{base}/the.zone.of.interest.2023.1080p.bluray.x264-demo.mkv",
            relative_path=f"{folder}/the.zone.of.interest.2023.1080p.bluray.x264-demo.mkv",
            folder_name=folder,
            size_bytes=int(8.6 * GB),
            download_id=ZONE_DOWNLOAD,
            quality=BLURAY_1080,
            languages=(GERMAN, ENGLISH),
            movie=film,
            rejections=(
                Rejection(reason="Movie title mismatch, automatic import is not possible"),
            ),
        ),
        ImportCandidate(
            id=2,
            path=f"{base}/sample/sample.mkv",
            relative_path=f"{folder}/sample/sample.mkv",
            folder_name=folder,
            size_bytes=60 * 1024**2,
            download_id=ZONE_DOWNLOAD,
            quality=BLURAY_1080,
            movie=film,
            rejections=(Rejection(reason="Sample"),),
        ),
    ]


def old_history(world: DemoWorld) -> list[HistoryRecord]:
    """What Radarr still knows of "Inception", the film with the reported problem. It is older
    than anything the sync reads, so only a look at the film itself brings it up."""
    release = "Inception.2010.German.DL.1080p.BluRay.x264-DEMO"
    download = "SABnzbd_nzo_inception"
    return [
        HistoryRecord(
            id=901 + number,
            event=event,
            date=world.ago(days=20, minutes=40 - 40 * number),
            movie_id=8,
            download_id=download,
            source_title=release,
            quality=BLURAY_1080,
            file_id=8 if event is HistoryEvent.IMPORTED else None,
        )
        for number, event in enumerate((HistoryEvent.GRABBED, HistoryEvent.IMPORTED))
    ]


def blocklist(world: DemoWorld, *, series: bool) -> list[BlocklistEntry]:
    """What Radarr and Sonarr do not load any more, newest first."""
    usenet, torrent = DownloadProtocol.USENET, DownloadProtocol.TORRENT
    entries = (
        [
            BlocklistEntry(
                id=1,
                source_title="Dark.S03E04.German.DL.1080p.NF.WEB.h264-NUKED",
                date=world.ago(days=9),
                series_id=2,
                episode_ids=(2304,),
                protocol=usenet,
                indexer="DemoIndexer",
                message="Unpacking failed, archive requires a password",
                quality=WEB_1080,
            )
        ]
        if series
        else [
            BlocklistEntry(
                id=3,
                source_title="Perfect.Days.2023.German.DL.1080p.WEB.h264-NUKED",
                date=world.ago(hours=5),
                movie_id=11,
                protocol=usenet,
                indexer="DemoIndexer",
                message="Aborted, cannot be completed - https://sabnzbd.org/not-complete",
                quality=WEB_1080,
            ),
            BlocklistEntry(
                id=2,
                source_title="Arrival.2016.MULTi.1080p.BluRay.x264-DEMO",
                date=world.ago(days=20),
                movie_id=1,
                protocol=torrent,
                indexer="DemoTracker",
                message="Manually marked as failed",
                quality=BLURAY_1080,
            ),
        ]
    )
    return [entry for entry in entries if (series, entry.id) not in world.unblocked]
