"""Rows the subtitle tests need: the three connections, two titles and what Bazarr misses."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import SubtitleState, Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind
from tests.subtitles.fakes import NOW


@dataclass(frozen=True)
class Library:
    radarr: int
    sonarr: int
    bazarr: int
    film: int
    """"Fallen Leaves", film 41 in Radarr, misses German."""
    series: int
    """"Shōgun", series 3 in Sonarr, four episodes miss something."""

    @property
    def ids(self) -> dict[ServiceKind, int]:
        return {
            ServiceKind.RADARR: self.radarr,
            ServiceKind.SONARR: self.sonarr,
            ServiceKind.BAZARR: self.bazarr,
        }


async def add_library(session_factory: async_sessionmaker[AsyncSession]) -> Library:
    async with session_factory() as session:
        connections = {
            kind: Connection(
                kind=kind,
                name=kind.value.capitalize(),
                base_url=f"http://{kind.value}",
                webhook_secret="unused",
            )
            for kind in (ServiceKind.RADARR, ServiceKind.SONARR, ServiceKind.BAZARR)
        }
        session.add_all(connections.values())
        film = Title(
            kind=TitleKind.MOVIE,
            tmdb_id=986280,
            name="Fallen Leaves",
            sort_name="fallen leaves",
            year=2023,
            status=TitleStatus.AVAILABLE,
        )
        series = Title(
            kind=TitleKind.SERIES,
            tmdb_id=126308,
            name="Shōgun",
            sort_name="shogun",
            year=2024,
            status=TitleStatus.AVAILABLE,
        )
        session.add_all([film, series])
        await session.flush()
        radarr, sonarr, bazarr = (
            connections[ServiceKind.RADARR].id,
            connections[ServiceKind.SONARR].id,
            connections[ServiceKind.BAZARR].id,
        )
        session.add_all(
            [
                TitleInstance(title_id=film.id, connection_id=radarr, service_id=41),
                TitleInstance(title_id=series.id, connection_id=sonarr, service_id=3),
                SubtitleState(
                    title_id=film.id,
                    connection_id=bazarr,
                    kind=TitleKind.MOVIE,
                    service_id=41,
                    name="Fallen Leaves",
                    missing=["de"],
                    first_seen_at=NOW - timedelta(days=3),
                ),
                SubtitleState(
                    title_id=series.id,
                    connection_id=bazarr,
                    kind=TitleKind.SERIES,
                    service_id=3,
                    name="Shōgun",
                    missing=["en:forced", "de"],
                    episodes_missing=4,
                    seasons={"2": 1, "1": 3},
                    first_seen_at=NOW - timedelta(days=5),
                ),
                SubtitleState(
                    title_id=None,
                    connection_id=bazarr,
                    kind=TitleKind.MOVIE,
                    service_id=99,
                    name="Home Video",
                    missing=["en:hi"],
                    first_seen_at=NOW - timedelta(hours=1),
                ),
            ]
        )
        await session.commit()
        return Library(radarr, sonarr, bazarr, film.id, series.id)
