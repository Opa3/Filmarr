"""The check of the whole set-up on one click (docs/betrieb.md#einrichtung-prüfen).

The connections page says whether a service answers. This looks at whether the pieces fit
together, which is where a first installation goes wrong: the connections, the categories in
the download clients and the folders. It only reads and never changes anything.

- **Connections**: every service is asked once more, all at once. Radarr or Sonarr and a
  download client are needed, the others are optional. A download client without network
  (VPN down) shows here too.
- **Download clients and categories**: Radarr and Sonarr each have a category in the client,
  they are not the same, and Filmarr is connected to the clients they use. The one that catches
  the most: downloads in the category of Radarr or Sonarr that they cannot match to a film or
  series. Those are nearly always downloads of another application in a shared client (the
  audiobooks of AudioARR in ``radarr``), and the options of an intervention on them (remove from
  the client, block and search again) would delete that application's files.
- **Folders**: Radarr and Sonarr reach their root folders, there is room left, and what they
  report about root folders, the folders of the download clients and remote path mappings is
  shown in their words.

Each line says ok, warning or error with a German sentence and, if it can, what to do. A part
that cannot be looked at is ``skipped`` with the reason. A part that fails by itself never
spoils the others. The result is the same shape in AudioARR, which does the same check there.
"""

import asyncio
import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from functools import partial
from typing import cast

from filmarr.core.connections.kinds import KINDS, kind_info
from filmarr.core.connections.state import CheckOutcome
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import (
    Readings,
    ServiceReading,
    ServiceSource,
    read_services,
    spaces,
)
from filmarr.db.base import utcnow
from filmarr.db.models.connections import ConnectionState
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.download_clients.base import ConnectionState as NetworkState
from filmarr.integrations.managers.base import (
    ManagerDownloadClient,
    MediaManager,
    QueueItem,
    collect_pages,
)

logger = logging.getLogger(__name__)

TIMEOUT = 20.0
"""Seconds a question to one service may take."""
READING_TIMEOUT = 90.0
"""Seconds the round of asking Radarr, Sonarr and the download clients may take."""
GiB = 1024**3
MOST_PAGES = 10
"""Pages of 200 entries of a queue that are read."""
MOST_EXAMPLES = 5

MANAGERS = (ServiceKind.RADARR, ServiceKind.SONARR)
CLIENTS = (ServiceKind.SABNZBD, ServiceKind.QBITTORRENT)
READ_KINDS = (*MANAGERS, *CLIENTS)

OTHER_APPS: dict[str, str] = {
    "audioarr": "AudioARR",
    "audiobooks": "AudioARR",
    "lidarr": "Lidarr",
    "music": "Lidarr",
    "readarr": "Readarr",
    "books": "Readarr",
    "whisparr": "Whisparr",
}
"""Category names of other applications. Radarr or Sonarr under such a name (or Filmarr
reading it) is a slip. Compared in lower case."""

PATH_SOURCES = frozenset(
    {
        "RootFolderCheck",
        "DownloadClientRootFolderCheck",
        "RemotePathMappingCheck",
        "MountCheck",
        "DownloadClientSortingCheck",
    }
)
"""The health checks of Radarr and Sonarr about folders and path mappings."""
CLIENT_SOURCES = frozenset(
    {
        "DownloadClientCheck",
        "DownloadClientStatusCheck",
        "DownloadClientRemovesCompletedDownloadsCheck",
    }
)
"""Their health checks about the download clients."""

_NOUN = {
    ServiceKind.RADARR: ("keinem Film", "Filmen", "einem Film"),
    ServiceKind.SONARR: ("keiner Serie", "Serien", "einer Serie"),
}
"""For "kann keinem Film zuordnen", "gehören zu Filmen" and "gehört zu einem Film"."""
_MISSING: dict[ServiceKind, str] = {
    ServiceKind.RADARR: "Nicht eingerichtet. Dann verwaltet Filmarr keine Filme.",
    ServiceKind.SONARR: "Nicht eingerichtet. Dann verwaltet Filmarr keine Serien.",
    ServiceKind.SABNZBD: "Nicht eingerichtet.",
    ServiceKind.QBITTORRENT: "Nicht eingerichtet.",
    ServiceKind.SEERR: "Nicht eingerichtet. Ohne Seerr zeigt Filmarr keine Anfragen.",
    ServiceKind.JELLYFIN: (
        "Nicht eingerichtet. Ohne Jellyfin fehlen die Wiedergaben und die Prüfung, ob ein "
        "Titel dort erscheint."
    ),
    ServiceKind.BAZARR: "Nicht eingerichtet. Ohne Bazarr gibt es keine Seite für Untertitel.",
    ServiceKind.PROWLARR: "Nicht eingerichtet. Ohne Prowlarr fehlen dessen Meldungen.",
}
"""What a kind that is not connected means, for the lines of the optional ones."""

CONNECTIONS_LINK = "/settings/connections"


class Area(StrEnum):
    CONNECTIONS = "connections"
    CATEGORIES = "categories"
    PATHS = "paths"


class CheckStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    SKIPPED = "skipped"
    """Not set up, or not reachable: nothing to check."""


@dataclass(frozen=True)
class Finding:
    id: str
    """Stable, for tests and the web UI: ``connection.radarr``,
    ``category.radarr.qbittorrent.unmatched``, ``path.root.radarr``."""
    area: Area
    subject: str
    """What the line is about: ``Radarr``, ``Radarr → qBittorrent``, ``Radarr: Stammordner``."""
    status: CheckStatus
    message: str
    """German sentence, shown as it is."""
    hint: str | None = None
    """What to do about it, if there is something."""
    link: str | None = None
    """Page of the web UI where it can be fixed."""
    examples: tuple[str, ...] = ()
    """Names of some of the downloads or folders concerned."""


_SEVERITY = {
    CheckStatus.SKIPPED: 0,
    CheckStatus.OK: 0,
    CheckStatus.WARNING: 1,
    CheckStatus.ERROR: 2,
}


@dataclass(frozen=True)
class SetupReport:
    checked_at: datetime
    findings: tuple[Finding, ...]

    @property
    def status(self) -> CheckStatus:
        worst = max((_SEVERITY[finding.status] for finding in self.findings), default=0)
        return {0: CheckStatus.OK, 1: CheckStatus.WARNING, 2: CheckStatus.ERROR}[worst]


@dataclass(frozen=True)
class Probe:
    """One kind of service, asked once."""

    kind: ServiceKind
    config: ConnectionConfig | None
    """``None``: no active connection, or the stored credentials could not be read."""
    unreadable: bool = False
    outcome: CheckOutcome | None = None


@dataclass(frozen=True)
class ManagerView:
    """Radarr or Sonarr as the check needs it."""

    reading: ServiceReading
    config: ConnectionConfig
    clients: tuple[ManagerDownloadClient, ...] = ()
    queue: tuple[QueueItem, ...] | None = None
    """``None``: the queue could not be read."""
    error: str | None = None
    """Why the clients or the queue could not be read."""

    @property
    def kind(self) -> ServiceKind:
        return self.reading.kind

    @property
    def name(self) -> str:
        return self.config.name


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-") or "unbekannt"


def gigabytes(size: int) -> str:
    return f"{size / GiB:.1f}".replace(".", ",") + " GB"


class SetupChecker:
    """Runs the check and keeps the last result in memory (one per application)."""

    def __init__(
        self,
        source: ServiceSource,
        settings: SettingsStore,
        *,
        clock: Callable[[], datetime] = utcnow,
        timeout: float = TIMEOUT,
        reading_timeout: float = READING_TIMEOUT,
    ) -> None:
        self.source = source
        self.settings = settings
        self.clock = clock
        self.timeout = timeout
        self.reading_timeout = reading_timeout
        self._latest: SetupReport | None = None
        self._lock = asyncio.Lock()

    @property
    def latest(self) -> SetupReport | None:
        """The result of the last run since the start. Asks nobody."""
        return self._latest

    async def run(self) -> SetupReport:
        """Ask every service now and look at how the pieces fit. Changes nothing."""
        async with self._lock:
            readings = await self._read()
            low = self.settings.get(ProblemSettings).disk_free_min_gb * GiB
            findings = [
                *await self._guard(Area.CONNECTIONS, lambda: self._connections(readings)),
                *await self._guard(Area.CATEGORIES, lambda: self._categories(readings)),
                *await self._guard(Area.PATHS, lambda: _paths(readings, low)),
            ]
            self._latest = SetupReport(checked_at=self.clock(), findings=tuple(findings))
            return self._latest

    # ---------------------------------------------------------------------- asking

    async def _connections(self, readings: Readings | None) -> list[Finding]:
        return _connection_findings(await self._probe_all(), readings)

    async def _probe_all(self) -> list[Probe]:
        probes: list[Probe] = []
        for info in KINDS:
            try:
                config = await self.source.config(info.kind)
            except Exception:  # the stored credentials do not belong to the current key
                probes.append(Probe(info.kind, None, unreadable=True))
                continue
            if config is None and info.add_on:
                continue
            probes.append(Probe(info.kind, config))
        outcomes = await asyncio.gather(
            *(self._status(probe.config) for probe in probes if probe.config is not None)
        )
        asked = iter(outcomes)
        return [
            Probe(probe.kind, probe.config, outcome=next(asked))
            if probe.config is not None
            else probe
            for probe in probes
        ]

    async def _status(self, config: ConnectionConfig) -> CheckOutcome:
        try:
            async with asyncio.timeout(self.timeout):
                async with self.source.build(config) as adapter:
                    status = await adapter.status()
        except TimeoutError:
            return CheckOutcome(
                ConnectionState.DOWN, f"keine Antwort innerhalb von {int(self.timeout)} Sekunden"
            )
        except Exception as error:
            logger.exception("The set-up check could not ask %s", config.name)
            return CheckOutcome(
                ConnectionState.DOWN, f"die Prüfung schlug fehl ({type(error).__name__})"
            )
        return CheckOutcome.of_status(status)

    async def _read(self) -> Readings | None:
        """Radarr, Sonarr and the download clients, once, for the categories and folders."""
        try:
            async with asyncio.timeout(self.reading_timeout):
                return await read_services(self.source, now=self.clock(), kinds=READ_KINDS)
        except Exception:
            logger.exception("The set-up check could not read the services")
            return None

    async def _manager(self, reading: ServiceReading, config: ConnectionConfig) -> ManagerView:
        """The download clients Radarr or Sonarr know, and what is in their queue."""
        try:
            async with asyncio.timeout(self.timeout * 3):
                async with self.source.build(config) as adapter:
                    manager = cast(MediaManager, adapter)
                    clients = tuple(await manager.download_clients())
                    try:
                        queue: tuple[QueueItem, ...] | None = tuple(
                            await collect_pages(
                                lambda number: manager.queue(page=number, page_size=200),
                                max_pages=MOST_PAGES,
                            )
                        )
                    except (IntegrationError, TimeoutError) as error:
                        return ManagerView(reading, config, clients, None, str(error))
                    return ManagerView(reading, config, clients, queue)
        except (IntegrationError, TimeoutError) as error:
            return ManagerView(reading, config, (), None, str(error) or "keine Antwort")

    async def _categories(self, readings: Readings | None) -> list[Finding]:
        if readings is None:
            return [_not_checked(Area.CATEGORIES, "Die Dienste ließen sich nicht lesen.")]
        views: list[ManagerView] = []
        for kind in MANAGERS:
            reading = readings.of(kind)
            if reading is not None and reading.ok and reading.config is not None:
                views.append(await self._manager(reading, reading.config))
        clients = {
            reading.kind: reading.config
            for kind in CLIENTS
            if (reading := readings.of(kind)) is not None and reading.config is not None
        }
        found: list[Finding] = []
        for kind in MANAGERS:
            reading = readings.of(kind)
            if reading is not None and not reading.ok and reading.config is not None:
                found.append(
                    _not_checked(
                        Area.CATEGORIES,
                        f"{reading.config.name} wurde nicht erreicht.",
                        id=f"category.{kind.value}",
                        subject=reading.config.name,
                    )
                )
        found += _category_findings(views, clients)
        found += _client_health(views)
        return found

    # --------------------------------------------------------------------- guarding

    async def _guard(
        self, area: Area, part: Callable[[], Awaitable[list[Finding]]]
    ) -> list[Finding]:
        """One part of the check. If it fails by itself the others still run."""
        try:
            return await part()
        except Exception:
            logger.exception("The set-up check of %s failed", area.value)
            return [_failed(area)]


def _failed(area: Area) -> Finding:
    return Finding(
        f"{area.value}.failed",
        area,
        subject=_AREA_NAMES[area],
        status=CheckStatus.WARNING,
        message="Die Prüfung ist fehlgeschlagen, Näheres steht im Protokoll.",
    )


_AREA_NAMES = {
    Area.CONNECTIONS: "Verbindungen",
    Area.CATEGORIES: "Download-Clients",
    Area.PATHS: "Ordner",
}


def _not_checked(
    area: Area, reason: str, *, id: str | None = None, subject: str | None = None
) -> Finding:
    return Finding(
        id or f"{area.value}.skipped",
        area,
        subject=subject or _AREA_NAMES[area],
        status=CheckStatus.SKIPPED,
        message=f"Nicht geprüft: {reason}",
    )


# ------------------------------------------------------------------------ connections

_NEEDED: tuple[tuple[str, tuple[ServiceKind, ...], CheckStatus, str, str, str], ...] = (
    (
        "connection.managers",
        MANAGERS,
        CheckStatus.ERROR,
        "Weder Radarr noch Sonarr ist verbunden.",
        "Ohne einen von beiden hat Filmarr nichts zu steuern. Mindestens einen eintragen.",
        "Radarr oder Sonarr",
    ),
    (
        "connection.download_client",
        CLIENTS,
        CheckStatus.WARNING,
        "Weder SABnzbd noch qBittorrent ist verbunden.",
        "Ohne Download-Client sieht Filmarr keinen Fortschritt und erkennt keine hängenden "
        "Downloads.",
        "Download-Client",
    ),
)
"""Groups of which at least one is needed: id, kinds, how bad it is when none is there,
message, hint, subject."""


def _connection_findings(probes: Sequence[Probe], readings: Readings | None) -> list[Finding]:
    found: list[Finding] = []
    present = {probe.kind for probe in probes if probe.config is not None or probe.unreadable}
    missing_group: set[ServiceKind] = set()
    for id, kinds, status, message, hint, subject in _NEEDED:
        if not present.intersection(kinds):
            missing_group.update(kinds)
            found.append(
                Finding(id, Area.CONNECTIONS, subject, status, message, hint, link=CONNECTIONS_LINK)
            )
    for probe in probes:
        if probe.kind in missing_group:
            continue
        found.append(_connection_finding(probe))
    found += _client_networks(readings)
    return found


def _connection_finding(probe: Probe) -> Finding:
    label = kind_info(probe.kind).label
    id = f"connection.{probe.kind.value}"
    if probe.unreadable:
        return Finding(
            id,
            Area.CONNECTIONS,
            label,
            CheckStatus.ERROR,
            "Die gespeicherten Zugangsdaten lassen sich nicht entschlüsseln.",
            "Die Zugangsdaten noch einmal eintragen: der Schlüssel in /config/secret.key passt "
            "nicht mehr zu den gespeicherten Werten.",
            link=CONNECTIONS_LINK,
        )
    config, outcome = probe.config, probe.outcome
    if config is None or outcome is None:
        return Finding(id, Area.CONNECTIONS, label, CheckStatus.SKIPPED, _MISSING[probe.kind])
    if outcome.ok:
        version = f", Version {outcome.version}" if outcome.version else ""
        return Finding(id, Area.CONNECTIONS, config.name, CheckStatus.OK, f"Erreichbar{version}.")
    if outcome.state is ConnectionState.AUTH_FAILED:
        return Finding(
            id,
            Area.CONNECTIONS,
            config.name,
            CheckStatus.ERROR,
            f"Der Dienst lässt Filmarr nicht herein. {outcome.message}".strip(),
            "API-Key prüfen. Bei qBittorrent: Benutzername und Passwort, oder die Adresse von "
            "Filmarr in dessen Liste erlaubter Adressen eintragen.",
            link=CONNECTIONS_LINK,
        )
    return Finding(
        id,
        Area.CONNECTIONS,
        config.name,
        CheckStatus.ERROR,
        f"Nicht erreichbar: {outcome.message}".strip(": "),
        "Adresse und Port prüfen. Im selben Docker-Netz heißt der Dienst wie sein Container, "
        f"zum Beispiel http://{probe.kind.value}:{kind_info(probe.kind).default_port}.",
        link=CONNECTIONS_LINK,
    )


def _client_networks(readings: Readings | None) -> list[Finding]:
    """A download client that is there but has no network: its downloads stand still."""
    found: list[Finding] = []
    if readings is None:
        return found
    for kind in CLIENTS:
        reading = readings.of(kind)
        if reading is None or not reading.ok or reading.client is None or reading.config is None:
            continue
        if reading.client.connection is NetworkState.DISCONNECTED:
            found.append(
                Finding(
                    f"connection.network.{kind.value}",
                    Area.CONNECTIONS,
                    f"{reading.config.name}: Netz",
                    CheckStatus.WARNING,
                    f"{reading.config.name} hat kein Netz, die Downloads stehen still.",
                    "Meist ist das VPN vor dem Client unten oder der Newsserver nicht erreichbar.",
                )
            )
    return found


# ------------------------------------------------------------------------- categories


def _category_findings(
    views: Sequence[ManagerView], clients: Mapping[ServiceKind, ConnectionConfig | None]
) -> list[Finding]:
    entered: dict[tuple[ServiceKind, str], set[str]] = defaultdict(set)
    """(client, category in lower case) -> the managers that use it."""
    for view in views:
        for entry in view.clients:
            if entry.enabled and entry.kind is not None and (entry.category or "").strip():
                entered[(entry.kind, (entry.category or "").strip().casefold())].add(view.name)

    found: list[Finding] = []
    for view in views:
        if view.error is not None and not view.clients:
            found.append(
                _not_checked(
                    Area.CATEGORIES,
                    f"{view.name} ließ sich nicht fragen ({view.error}).",
                    id=f"category.{view.kind.value}",
                    subject=view.name,
                )
            )
            continue
        found += _entries(view, clients, entered)
        found += _unmatched(view)
    used = {
        entry.kind
        for view in views
        for entry in view.clients
        if entry.enabled and entry.kind is not None
    }
    found += _options(clients, entered, used)
    return found


def _entries(
    view: ManagerView,
    clients: Mapping[ServiceKind, ConnectionConfig | None],
    entered: Mapping[tuple[ServiceKind, str], set[str]],
) -> list[Finding]:
    found: list[Finding] = []
    enabled = [entry for entry in view.clients if entry.enabled]
    if not enabled:
        found.append(
            Finding(
                f"category.{view.kind.value}.none",
                Area.CATEGORIES,
                view.name,
                CheckStatus.WARNING,
                f"{view.name} hat keinen Download-Client eingetragen.",
                f"In {view.name} unter Einstellungen → Download-Clients SABnzbd oder qBittorrent "
                "eintragen, sonst lädt es nichts.",
            )
        )
    for entry in enabled:
        base = f"category.{view.kind.value}.{slug(entry.name)}"
        subject = f"{view.name} → {entry.name}"
        category = (entry.category or "").strip()
        problems: list[Finding] = []
        problem = partial(_problem, problems, base, subject)

        if entry.kind is None:
            problem(
                "unknown",
                CheckStatus.WARNING,
                f"Filmarr kann {entry.implementation} nicht lesen.",
                "Filmarr liest SABnzbd und qBittorrent. Downloads dieses Clients erscheinen bei "
                "Filmarr ohne Fortschritt.",
            )
        elif clients.get(entry.kind) is None:
            label = kind_info(entry.kind).label
            problem(
                "unconnected",
                CheckStatus.WARNING,
                f"{entry.name} ist in {view.name} eingetragen, bei Filmarr aber nicht verbunden.",
                f"Unter Einstellungen → Verbindungen {label} eintragen, sonst fehlen Fortschritt "
                "und die Erkennung hängender Downloads.",
            )
        if not category:
            problem(
                "empty",
                CheckStatus.WARNING,
                f"{entry.name} hat bei {view.name} keine Kategorie: {view.name} sieht dann alle "
                "Downloads im Client, auch die anderer Anwendungen.",
                f"In {view.name} unter Einstellungen → Download-Clients bei {entry.name} eine "
                f"eigene Kategorie eintragen, zum Beispiel {_usual(view.kind)}.",
            )
        elif category.casefold() in OTHER_APPS:
            other = OTHER_APPS[category.casefold()]
            problem(
                "foreign",
                CheckStatus.WARNING,
                f"{view.name} benutzt bei {entry.name} die Kategorie „{category}“, die sonst "
                f"{other} gehört.",
                f"Eine eigene Kategorie wählen, zum Beispiel {_usual(view.kind)}.",
            )
        elif entry.kind is not None:
            sharing = entered[(entry.kind, category.casefold())] - {view.name}
            if sharing:
                problem(
                    "shared",
                    CheckStatus.ERROR,
                    f"{view.name} und {', '.join(sorted(sharing))} benutzen beide die Kategorie "
                    f"„{category}“ in {entry.name}.",
                    "Jede Anwendung braucht ihre eigene Kategorie, sonst sieht jede die Downloads "
                    "der anderen als unbekannt. Üblich sind radarr und tv-sonarr.",
                )
        if problems:
            found += problems
        else:
            found.append(
                Finding(
                    f"{base}.category",
                    Area.CATEGORIES,
                    subject,
                    CheckStatus.OK,
                    f"Kategorie „{category}“, eigene für {view.name}.",
                )
            )
    return found


def _problem(
    problems: list[Finding],
    base: str,
    subject: str,
    suffix: str,
    status: CheckStatus,
    message: str,
    hint: str,
) -> None:
    problems.append(Finding(f"{base}.{suffix}", Area.CATEGORIES, subject, status, message, hint))


def _usual(kind: ServiceKind) -> str:
    return "radarr" if kind is ServiceKind.RADARR else "tv-sonarr"


def _unmatched(view: ManagerView) -> list[Finding]:
    """Downloads in the queue that the service cannot match to a film or series."""
    if view.queue is None:
        return [
            _not_checked(
                Area.CATEGORIES,
                f"Die Warteschlange von {view.name} ließ sich nicht lesen"
                + (f" ({view.error})." if view.error else "."),
                id=f"category.{view.kind.value}.queue",
                subject=f"{view.name}: Downloads",
            )
        ]
    none_of, plural, one_of = _NOUN[view.kind]
    by_client: dict[str, dict[str, QueueItem]] = defaultdict(dict)
    """Client name -> download id -> one entry of it (Sonarr lists a season pack per episode)."""
    for item in view.queue:
        if item.download_id:
            by_client[item.download_client or ""].setdefault(item.download_id.casefold(), item)
    if not by_client:
        return [
            Finding(
                f"category.{view.kind.value}.queue",
                Area.CATEGORIES,
                f"{view.name}: Downloads",
                CheckStatus.OK,
                f"Die Warteschlange von {view.name} ist leer, nichts zu vergleichen.",
            )
        ]
    found: list[Finding] = []
    entries = {entry.name.casefold(): entry for entry in view.clients}
    for client_name in sorted(by_client):
        downloads = by_client[client_name]
        entry = entries.get(client_name.casefold())
        label = entry.name if entry else (client_name or "dem Download-Client")
        category = ((entry.category if entry else None) or "").strip()
        unknown = [
            item
            for item in downloads.values()
            if (
                item.movie_id is None if view.kind is ServiceKind.RADARR else item.series_id is None
            )
        ]
        id = f"category.{view.kind.value}.{slug(client_name)}.unmatched"
        subject = f"{view.name} → {label}: Downloads"
        if not unknown:
            text = (
                f"Der Download gehört zu {one_of} von {view.name}."
                if len(downloads) == 1
                else f"Alle {len(downloads)} Downloads gehören zu {plural} von {view.name}."
            )
            found.append(Finding(id, Area.CATEGORIES, subject, CheckStatus.OK, text))
            continue
        where = f"In der Kategorie „{category}“ von {label}" if category else f"In {label}"
        count, total = len(unknown), len(downloads)
        if count == 1:
            what = (
                "liegt ein Download, den" if total == 1 else f"liegt 1 von {total} Downloads, den"
            )
        else:
            what = f"liegen {count} von {total} Downloads, die"
        found.append(
            Finding(
                id,
                Area.CATEGORIES,
                subject,
                CheckStatus.ERROR,
                f"{where} {what} {view.name} {none_of} zuordnen kann.",
                "Meist stammen die Downloads von einer anderen Anwendung im selben Client (etwa "
                "Hörbücher von AudioARR) oder wurden von Hand hinzugefügt. Im Client in eine "
                "eigene Kategorie verschieben; Filmarr verschiebt oder löscht davon nichts. Bei "
                "den Eingriffen nicht „Download entfernen“ wählen, das löscht die Dateien.",
                link=None,
                examples=tuple(_distinct(item.title for item in unknown))[:MOST_EXAMPLES],
            )
        )
    return found


def _distinct(names: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(names))


def _options(
    clients: Mapping[ServiceKind, ConnectionConfig | None],
    entered: Mapping[tuple[ServiceKind, str], set[str]],
    used: set[ServiceKind],
) -> list[Finding]:
    """What Filmarr itself is allowed to touch in each download client."""
    found: list[Finding] = []
    for kind in CLIENTS:
        config = clients.get(kind)
        if config is None:
            continue
        chosen = [str(name) for name in config.options.get("categories") or []]
        known = {category for (client, category) in entered if client is kind}
        id = f"category.{kind.value}.filmarr"
        subject = f"{config.name}: Filmarr"
        if not chosen and kind not in used:
            found.append(
                Finding(
                    id,
                    Area.CATEGORIES,
                    subject,
                    CheckStatus.SKIPPED,
                    f"Weder Radarr noch Sonarr benutzen {config.name}, Filmarr liest dort nichts.",
                )
            )
            continue
        if not chosen and not known:
            found.append(
                Finding(
                    id,
                    Area.CATEGORIES,
                    subject,
                    CheckStatus.WARNING,
                    f"Radarr und Sonarr haben für {config.name} keine Kategorie eingetragen und "
                    "Filmarr hat keine gewählt: Filmarr kann die Downloads anderer Anwendungen "
                    "nicht von den eigenen trennen.",
                    "In Radarr und Sonarr je eine eigene Kategorie eintragen. Filmarr übernimmt "
                    "sie von dort.",
                    link=CONNECTIONS_LINK,
                )
            )
            continue
        problems: list[Finding] = []
        for name in chosen:
            if name.casefold() in OTHER_APPS:
                problems.append(
                    Finding(
                        f"{id}.{slug(name)}",
                        Area.CATEGORIES,
                        subject,
                        CheckStatus.ERROR,
                        f"Filmarr ist bei {config.name} auf die Kategorie „{name}“ eingestellt, "
                        f"die sonst {OTHER_APPS[name.casefold()]} gehört.",
                        "Unter Einstellungen → Verbindungen die Kategorien leer lassen oder die "
                        "von Radarr und Sonarr eintragen, sonst fasst Filmarr dessen Downloads an.",
                        link=CONNECTIONS_LINK,
                    )
                )
            elif name.casefold() not in known:
                problems.append(
                    Finding(
                        f"{id}.{slug(name)}",
                        Area.CATEGORIES,
                        subject,
                        CheckStatus.WARNING,
                        f"Filmarr ist bei {config.name} auf die Kategorie „{name}“ eingestellt, "
                        "die weder Radarr noch Sonarr benutzen.",
                        "Unter Einstellungen → Verbindungen die Kategorien leer lassen, dann "
                        "gelten die von Radarr und Sonarr.",
                        link=CONNECTIONS_LINK,
                    )
                )
        if problems:
            found += problems
            continue
        names = chosen or sorted(known)
        found.append(
            Finding(
                id,
                Area.CATEGORIES,
                subject,
                CheckStatus.OK,
                "Filmarr fasst nur die Kategorien "
                + ", ".join(f"„{name}“" for name in names)
                + " an.",
            )
        )
    return found


def _client_health(views: Sequence[ManagerView]) -> list[Finding]:
    """What Radarr and Sonarr report about their download clients, in their words."""
    found: list[Finding] = []
    for view in views:
        for line in view.reading.health:
            if line.source in CLIENT_SOURCES and line.level.value in ("warning", "error"):
                found.append(
                    Finding(
                        f"category.{view.kind.value}.health.{slug(line.source)}",
                        Area.CATEGORIES,
                        f"{view.name}: {line.source}",
                        CheckStatus.ERROR if line.level.value == "error" else CheckStatus.WARNING,
                        f"{view.name} meldet: {line.message}",
                    )
                )
    return found


# ------------------------------------------------------------------------------ paths


async def _paths(readings: Readings | None, low_bytes: int) -> list[Finding]:
    if readings is None:
        return [_not_checked(Area.PATHS, "Die Dienste ließen sich nicht lesen.")]
    found: list[Finding] = []
    for kind in READ_KINDS:
        reading = readings.of(kind)
        if reading is None or reading.config is None:
            continue
        name = reading.config.name
        if not reading.ok:
            found.append(
                _not_checked(
                    Area.PATHS,
                    f"{name} wurde nicht erreicht.",
                    id=f"path.{kind.value}",
                    subject=name,
                )
            )
        elif kind in MANAGERS:
            found += _manager_paths(reading, reading.config, low_bytes)
        else:
            found += _client_paths(reading, reading.config, low_bytes)
    return found


def _manager_paths(
    reading: ServiceReading, config: ConnectionConfig, low_bytes: int
) -> list[Finding]:
    kind = reading.kind
    name = config.name
    found: list[Finding] = []
    folders = reading.root_folders
    subject = f"{name}: Stammordner"
    blocked = [folder.path for folder in folders if not folder.accessible]
    room = [space for space in spaces(reading) if space.path and space.free_bytes is not None]
    if not folders:
        found.append(
            Finding(
                f"path.root.{kind.value}",
                Area.PATHS,
                subject,
                CheckStatus.WARNING,
                f"{name} hat keinen Stammordner eingetragen.",
                f"In {name} unter Einstellungen → Medienverwaltung einen Stammordner eintragen, "
                "sonst kann nichts hinzugefügt werden.",
            )
        )
    elif blocked:
        found.append(
            Finding(
                f"path.root.{kind.value}",
                Area.PATHS,
                subject,
                CheckStatus.ERROR,
                f"{name} erreicht {len(blocked)} von {len(folders)} Stammordnern nicht.",
                "Der Ordner muss im Container von "
                f"{name} eingehängt sein und dem Benutzer gehören, unter dem der Dienst läuft "
                "(PUID und PGID).",
                examples=tuple(blocked[:MOST_EXAMPLES]),
            )
        )
    else:
        least = min((space.free_bytes or 0 for space in room), default=None)
        extra = f" Am wenigsten frei: {gigabytes(least)}." if least is not None else ""
        found.append(
            Finding(
                f"path.root.{kind.value}",
                Area.PATHS,
                subject,
                CheckStatus.OK,
                f"{len(folders)} Stammordner, alle erreichbar.{extra}",
            )
        )
    tight = [space for space in room if low_bytes and (space.free_bytes or 0) < low_bytes]
    if tight:
        found.append(
            Finding(
                f"path.space.{kind.value}",
                Area.PATHS,
                f"{name}: Platz",
                CheckStatus.WARNING,
                f"Weniger als {gigabytes(low_bytes)} frei.",
                "Die Grenze steht unter Einstellungen → Eingriffe.",
                examples=tuple(
                    f"{space.path}: {gigabytes(space.free_bytes or 0)} frei"
                    for space in tight[:MOST_EXAMPLES]
                ),
            )
        )
    lines = [
        line
        for line in reading.health
        if line.source in PATH_SOURCES and line.level.value in ("warning", "error")
    ]
    for line in lines:
        found.append(
            Finding(
                f"path.health.{kind.value}.{slug(line.source)}",
                Area.PATHS,
                f"{name}: {line.source}",
                CheckStatus.ERROR if line.level.value == "error" else CheckStatus.WARNING,
                f"{name} meldet: {line.message}",
            )
        )
    if not lines:
        found.append(
            Finding(
                f"path.health.{kind.value}",
                Area.PATHS,
                f"{name}: Pfade der Download-Clients",
                CheckStatus.OK,
                f"{name} meldet keine Probleme mit Ordnern oder der Zuordnung der Pfade.",
            )
        )
    return found


def _client_paths(
    reading: ServiceReading, config: ConnectionConfig, low_bytes: int
) -> list[Finding]:
    client = reading.client
    if client is None or client.free_space_bytes is None:
        return []
    free = client.free_space_bytes
    tight = bool(low_bytes) and free < low_bytes
    return [
        Finding(
            f"path.space.{reading.kind.value}",
            Area.PATHS,
            f"{config.name}: Platz",
            CheckStatus.WARNING if tight else CheckStatus.OK,
            f"Nur noch {gigabytes(free)} frei, wo der Client lädt."
            if tight
            else f"{gigabytes(free)} frei, wo der Client lädt.",
            "Die Grenze steht unter Einstellungen → Eingriffe." if tight else None,
        )
    ]
