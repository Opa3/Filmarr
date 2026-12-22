"""Reading the history and sending its messages over the channels.

    events ──(every 10 s: new events after the cursor)──> notify.send per event ──> channels
    jobs   ──(failed since the last look, 30 s late)────> history ``job.failed``

``collect`` reads new events after its own cursor and queues one ``notify.send`` job per event
that some channel wants. ``send`` builds the messages with the settings as they are then and
delivers them. Each delivery is logged (``notification_deliveries``), so a retry only sends what
did not arrive yet.

``collect`` also turns failed jobs into history events (``job.failed``), which then take the
same way. Failures of ``notify.*`` jobs are left out, so a broken channel cannot report itself
forever.
"""

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import record
from filmarr.core.notifications.channel import Channel, Look, RecipientGoneError
from filmarr.core.notifications.messages import link_base, render
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.core.settings.sections.notifications import NotificationSettings
from filmarr.db.base import utcnow
from filmarr.db.models.events import Event
from filmarr.db.models.jobs import Job, JobStatus
from filmarr.db.models.notifications import NotificationCursor, NotificationDelivery
from filmarr.integrations.base import IntegrationError
from filmarr.logging import redact

logger = logging.getLogger(__name__)

SEND_KIND = "notify.send"
EVENTS_CURSOR = "events"
JOBS_CURSOR = "jobs"
JOB_FAILURE_LAG = timedelta(seconds=30)
"""Failed jobs are looked at once they are this old, so the worker has surely written them."""
EVENTS_PER_PASS = 500
SENT = "sent"
FAILED = "failed"
GONE = "gone"
"""The recipient no longer exists (a browser that left Web Push). Not tried again."""
MAX_ERROR = 500


class SendQueue(Protocol):
    """The part of the job queue (``filmarr.jobs.JobQueue``) the dispatcher needs."""

    async def enqueue(
        self,
        kind: str,
        payload: Mapping[str, Any] | None = None,
        *,
        dedupe_key: str | None = None,
        session: AsyncSession | None = None,
    ) -> object: ...


class NotificationFailedError(Exception):
    """Some messages of an event did not arrive. The job is tried again for those."""


class Dispatcher:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings: SettingsStore,
        queue: SendQueue,
        channels: Callable[[], Sequence[Channel]],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._queue = queue
        self._channels = channels
        self._clock = clock

    def look(self, session: AsyncSession, event: Event) -> Look:
        """What the channels get for ``event``, with the settings as they are now."""
        language = self._settings.get(NotificationSettings).language
        base_url = link_base(self._settings.get(GeneralSettings).public_url)
        return Look(
            session=session,
            settings=self._settings,
            now=self._clock(),
            language=language,
            base_url=base_url,
            message=render(event, language=language, base_url=base_url),
        )

    # --- Reading -------------------------------------------------------------------------

    async def collect(self) -> int:
        """Report failed jobs, then queue a ``notify.send`` per new event that is wanted.

        Returns how many were queued. The first run only remembers where the history ends, so
        switching a channel on never sends what happened before.
        """
        queued = 0
        async with self._session_factory() as session:
            await self._report_failed_jobs(session)
            await session.flush()
            cursor = await session.get(NotificationCursor, EVENTS_CURSOR)
            if cursor is None:
                last = await session.scalar(select(func.max(Event.id)))
                session.add(NotificationCursor(name=EVENTS_CURSOR, position=last or 0))
                await session.commit()
                return 0
            events = (
                await session.scalars(
                    select(Event)
                    .where(Event.id > cursor.position)
                    .order_by(Event.id)
                    .limit(EVENTS_PER_PASS)
                )
            ).all()
            for event in events:
                if await self._wanted(session, event):
                    await self._queue.enqueue(
                        SEND_KIND,
                        {"event_id": event.id},
                        dedupe_key=f"{SEND_KIND}:{event.id}",
                        session=session,
                    )
                    queued += 1
            if events:
                cursor.position = events[-1].id
            await session.commit()
        return queued

    async def _wanted(self, session: AsyncSession, event: Event) -> bool:
        look = self.look(session, event)
        for channel in self._channels():
            try:
                if await channel.wants(event, look):
                    return True
            except Exception:
                # One broken channel must not keep the others from their messages.
                logger.exception("Notifications: channel %s failed to decide", channel.name)
        return False

    async def _report_failed_jobs(self, session: AsyncSession) -> None:
        upto = self._clock() - JOB_FAILURE_LAG
        cursor = await session.get(NotificationCursor, JOBS_CURSOR)
        if cursor is None:
            session.add(NotificationCursor(name=JOBS_CURSOR, checked_at=upto))
            return
        since = cursor.checked_at
        if since is not None and since >= upto:
            return
        query = select(Job).where(
            Job.status == JobStatus.FAILED,
            Job.finished_at <= upto,
            ~Job.kind.startswith("notify."),
        )
        if since is not None:
            query = query.where(Job.finished_at > since)
        for job in await session.scalars(query.order_by(Job.finished_at, Job.id)):
            error = (job.last_error or "").strip()
            if len(error) > MAX_ERROR:
                error = error[: MAX_ERROR - 1] + "…"
            text = f"Aufgabe {job.kind} ist nach {job.attempts} Versuchen fehlgeschlagen"
            record(
                session,
                "job.failed",
                f"{text}: {error}" if error else text,
                data={
                    "job_id": job.id,
                    "kind": job.kind,
                    "attempts": job.attempts,
                    "error": error,
                },
            )
        cursor.checked_at = upto

    # --- Sending -------------------------------------------------------------------------

    async def send(self, event_id: int) -> dict[str, Any]:
        """Send what the channels want for the event and has not arrived yet.

        Raises ``NotificationFailedError`` if something did not arrive, so the job tries again.
        """
        sent = failed = 0
        async with self._session_factory() as session:
            event = await session.get(Event, event_id)
            if event is None:
                return {"skipped": "event gone"}
            look = self.look(session, event)
            done = {
                (row.channel, row.recipient): row
                for row in await session.scalars(
                    select(NotificationDelivery).where(NotificationDelivery.event_id == event_id)
                )
            }
            for channel in self._channels():
                try:
                    deliveries = await channel.deliveries(event, look)
                except Exception:
                    logger.exception("Notifications: channel %s failed to prepare", channel.name)
                    failed += 1
                    continue
                for delivery in deliveries:
                    row = done.get((channel.name, delivery.recipient))
                    if row is not None and row.status in (SENT, GONE):
                        continue
                    outcome, error = await _attempt(channel.name, delivery.send)
                    if row is None:
                        row = NotificationDelivery(
                            event_id=event.id,
                            event_type=event.event_type,
                            channel=channel.name,
                            recipient=delivery.recipient,
                            attempts=0,
                        )
                        session.add(row)
                        done[(channel.name, delivery.recipient)] = row
                    row.title = delivery.title[:255]
                    row.status = outcome
                    row.error = error
                    row.attempts = (row.attempts or 0) + 1
                    # Committed per message: a crash in between must not lose what arrived.
                    await session.commit()
                    if outcome == FAILED:
                        failed += 1
                    elif outcome == SENT:
                        sent += 1
        if failed:
            raise NotificationFailedError(f"{failed} of {sent + failed} messages not delivered")
        return {"sent": sent}


async def _attempt(channel: str, send: Callable[[], Awaitable[None]]) -> tuple[str, str | None]:
    try:
        await send()
    except RecipientGoneError as exc:
        return GONE, redact(str(exc))[:MAX_ERROR]
    except IntegrationError as exc:
        return FAILED, redact(str(exc))[:MAX_ERROR]
    except Exception:
        logger.exception("Notifications: %s failed", channel)
        return FAILED, "Unexpected error, details in the log"
    return SENT, None
