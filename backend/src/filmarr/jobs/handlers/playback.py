"""Playbacks: jobs ``playback.watch``, ``playback.hook`` and ``playback.purge`` (FP-25).

``playback.watch`` is one job that lives as long as Filmarr runs: it asks Jellyfin what runs
now, reads the activity log and what the accounts last played, each when it is due, and comes
back in 30 seconds (``RetryLater``), so the table of jobs does not grow by a row every half
minute. Its schedule only brings it back if it ever ends (it failed, someone cancelled it, the
history is switched off); switching the schedule off on the system page stops it after its next
run.

``playback.hook`` writes down a start or a stop the webhook plugin of Jellyfin reported.
``playback.purge`` deletes old playbacks once a day. See ``docs/wiedergaben.md``.
"""

from datetime import datetime, timedelta

from sqlalchemy import select

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.core.playback.watcher import Watcher
from filmarr.core.settings.sections.playback import PlaybackSettings
from filmarr.db.models.jobs import JobSchedule
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.mediaserver.base import MediaEventKind, MediaServerEvent
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult, RetryLater

WATCH = "playback.watch"
HOOK = "playback.hook"
PURGE = "playback.purge"

WATCH_EVERY = timedelta(seconds=30)
"""How often ``playback.watch`` looks. Each source has its own pace on top (``watcher.py``)."""
WATCH_SCHEDULE = timedelta(minutes=2)
"""How soon the schedule brings ``playback.watch`` back if it ended."""
PURGE_EVERY = timedelta(days=1)


def build_watcher(context: AppContext) -> Watcher:
    return Watcher(context.session_factory, get_connections(context))


def get_watcher(context: AppContext) -> Watcher:
    """The watcher of this application (one instance)."""
    return context.service(build_watcher)


def register(registry: JobRegistry, context: AppContext) -> None:
    async def schedule_enabled() -> bool:
        async with context.session_factory() as session:
            enabled = await session.scalar(
                select(JobSchedule.enabled).where(JobSchedule.name == WATCH)
            )
        return enabled is not False

    async def watch(_job: JobContext) -> JobResult:
        if not context.settings_store.get(PlaybackSettings).enabled:
            return {"stopped": "history switched off"}
        result = await get_watcher(context).tick()
        if not await schedule_enabled():
            return {**result.summary(), "stopped": "schedule switched off"}
        raise RetryLater(WATCH_EVERY, "next look at Jellyfin")

    async def hook(job: JobContext) -> JobResult:
        if not context.settings_store.get(PlaybackSettings).enabled:
            return {"recorded": False, "reason": "history switched off"}
        event = MediaServerEvent.model_validate(job.payload["event"])
        received_at = datetime.fromisoformat(str(job.payload["received_at"]))
        recorded = await get_watcher(context).take(
            int(job.payload["connection_id"]), event, received_at
        )
        return {"recorded": recorded}

    async def purge(_job: JobContext) -> JobResult:
        keep_days = context.settings_store.get(PlaybackSettings).keep_days
        return {"deleted": await get_watcher(context).purge(keep_days)}

    registry.register(WATCH, watch, max_attempts=3, concurrency=1)
    registry.register(HOOK, hook, max_attempts=3, concurrency=1)
    registry.register(PURGE, purge, max_attempts=1, concurrency=1)
    registry.add_recurring(WATCH, WATCH, every=WATCH_SCHEDULE, run_at_start=True)
    registry.add_recurring(PURGE, PURGE, every=PURGE_EVERY)

    async def on_webhook(message: IncomingWebhook) -> None:
        event = message.event
        if not isinstance(event, MediaServerEvent):
            return
        if event.kind is MediaEventKind.ITEM_ADDED or event.user_id is None:
            return
        await context.jobs.enqueue(
            HOOK,
            {
                "connection_id": message.connection_id,
                "event": event.model_dump(mode="json"),
                "received_at": message.received_at.isoformat(),
            },
        )

    get_connections(context).webhooks.subscribe(on_webhook, ServiceKind.JELLYFIN)
