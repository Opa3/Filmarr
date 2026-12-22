"""Finding interventions: jobs ``problems.detect`` and ``problems.services`` (FP-14).

``problems.detect`` reads Filmarr's own copy of the services. It runs after every run of the
sync (``jobs/handlers/sync.py`` asks for it with ``detect_soon``) and every five minutes, in
case the sync is switched off. With "Hängende Downloads selbst ersetzen" on it then lets go of
the stuck downloads that are due (``core/problems/heal.py``). ``problems.services`` asks Radarr,
Sonarr, Prowlarr and Bazarr for their health, the free space and blocked indexers, every ten
minutes. It also reads the free space of SABnzbd and qBittorrent and keeps the whole round for
the page "System" (``core/system/readings.py``), so that page asks no service itself.

``get_actions(context)`` is the one ``Actions`` of the application: it keeps the releases and
subtitles that were offered. ``get_deletions(context)`` keeps the plans of deletions waiting for
their confirmation; ``get_download_switch(context)`` stops and starts the downloads of films and
series in the download clients.
"""

from datetime import timedelta
from typing import Any

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.hermes.decisions import AfterAction
from filmarr.core.problems.actions import Actions
from filmarr.core.problems.deletion import Deletions
from filmarr.core.problems.downloads import DownloadSwitch
from filmarr.core.problems.heal import heal_stalled
from filmarr.core.problems.run import detect_rows, detect_services
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import get_readings, read_services
from filmarr.db.base import utcnow
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

DETECT = "problems.detect"
SERVICES = "problems.services"

DETECT_EVERY = timedelta(minutes=5)
SERVICES_EVERY = timedelta(minutes=10)


def build_actions(context: AppContext) -> Actions:
    return Actions(context.session_factory, get_connections(context))


def get_actions(context: AppContext) -> Actions:
    """The actions of this application (one instance)."""
    return context.service(build_actions)


def build_deletions(context: AppContext) -> Deletions:
    return Deletions(context.session_factory, get_connections(context))


def get_deletions(context: AppContext) -> Deletions:
    """The deletions of this application (one instance: it keeps the plans)."""
    return context.service(build_deletions)


def get_download_switch(context: AppContext) -> DownloadSwitch:
    # Imported here: the sync asks for ``detect_soon`` of this module after every run.
    from filmarr.jobs.handlers.sync import get_syncer

    return DownloadSwitch(
        context.session_factory, get_connections(context), get_syncer(context).categories
    )


async def detect_soon(context: AppContext) -> None:
    """Queue ``problems.detect``. Several calls in a row make one job."""
    await context.jobs.enqueue(DETECT, dedupe_key=DETECT)


async def ask_services_soon(context: AppContext) -> None:
    """Queue ``problems.services``. Several calls in a row make one job."""
    await context.jobs.enqueue(SERVICES, dedupe_key=SERVICES)


async def follow_up(context: AppContext, outcome: AfterAction) -> None:
    """What follows an option that was carried out (or a deletion, or a pause): the sync looks
    at what it changed, the detection at the interventions. For the API and Hermes."""
    # Imported here: the sync asks for ``detect_soon`` of this module after every run.
    from filmarr.jobs.handlers.sync import get_syncer, sync_soon

    if outcome.sources or outcome.items:
        get_syncer(context).nudge(outcome.sources, outcome.items)
        await sync_soon(context)
    await detect_soon(context)
    if outcome.ask_services:
        await ask_services_soon(context)


def register(registry: JobRegistry, context: AppContext) -> None:
    async def detect(job: JobContext) -> JobResult:
        settings = context.settings_store.get(ProblemSettings)
        changes = await detect_rows(context.session_factory, settings, now=utcnow())
        summary: dict[str, Any] = dict(changes.summary())
        if settings.heal_stalled:
            healed = await heal_stalled(
                context.session_factory,
                get_actions(context),
                get_readings(context),
                settings,
                now=utcnow(),
            )
            for outcome in healed.outcomes:
                await follow_up(context, outcome)
            summary |= healed.summary()
        return summary

    async def services(job: JobContext) -> JobResult:
        settings = context.settings_store.get(ProblemSettings)
        readings = await read_services(get_connections(context), now=utcnow())
        get_readings(context).keep(readings)
        changes, errors = await detect_services(
            context.session_factory, readings, settings, now=readings.at
        )
        return {**changes.summary(), "not_asked": sorted(errors)}

    # One run of each at a time; the next one comes anyway, so a failed run is not repeated.
    registry.register(DETECT, detect, max_attempts=1, concurrency=1, timeout=timedelta(minutes=5))
    registry.register(
        SERVICES, services, max_attempts=1, concurrency=1, timeout=timedelta(minutes=10)
    )
    registry.add_recurring(DETECT, DETECT, every=DETECT_EVERY, run_at_start=True)
    registry.add_recurring(SERVICES, SERVICES, every=SERVICES_EVERY, run_at_start=True)
