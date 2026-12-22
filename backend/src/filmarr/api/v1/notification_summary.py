"""The weekly summary on the page of the notifications: when the next one goes out, over which
channels, and "Jetzt eine senden" (``core/notifications/summary.py``).

Weekday, time and the switch are the settings section ``summary`` (``/api/v1/settings/summary``).
"""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from filmarr.api.deps import ContextDep
from filmarr.channels import channel_set
from filmarr.context import AppContext
from filmarr.core.notifications.summary import render, summary_title
from filmarr.core.settings.sections.notifications import NotificationSettings
from filmarr.integrations.notify.base import Group
from filmarr.jobs.handlers.summary import weekly_summary

router = APIRouter(prefix="/notifications/summary", tags=["notifications"])


def _channels(context: AppContext) -> list[str]:
    """The channels that get the summary: switched on, with the group in their rules."""
    found = []
    for channel in context.service(channel_set).admin_channels():
        settings = channel.current()
        if settings.enabled and Group.SUMMARY in settings.groups:
            found.append(channel.name)
    return found


class PlanOut(BaseModel):
    enabled: bool
    next_at: datetime | None
    """When the next one goes out; ``null`` while it is off."""
    zone: str
    """Time zone weekday and time are meant in (``TZ`` of the server)."""
    last_at: datetime | None
    """When the last one was handed to the channels."""
    channels: list[str]
    """The channels that get it: on, and with "Wochenübersicht" in their rules."""
    demo: bool
    """The demo world: nothing goes out, "Jetzt eine senden" only shows it."""


@router.get("")
async def summary_plan(context: ContextDep) -> PlanOut:
    summary = context.service(weekly_summary)
    plan = await summary.plan()
    return PlanOut(
        enabled=plan.enabled,
        next_at=plan.next_at,
        zone=plan.zone,
        last_at=plan.last_at,
        channels=_channels(context),
        demo=summary.demo,
    )


class SentOut(BaseModel):
    sent: bool
    """Handed to the channels: they deliver it within a few seconds, the log shows how it went.
    ``false`` in the demo world and when no channel gets it."""
    channels: list[str]
    demo: bool
    title: str
    text: str
    """The summary as it goes out, in the language of the notifications."""


@router.post("/send")
async def send_summary(context: ContextDep) -> SentOut:
    """Send a summary now, even if it holds nothing. Without a channel that gets it, nothing is
    written; the answer still shows what it would say."""
    summary = context.service(weekly_summary)
    channels = _channels(context)
    language = context.settings_store.get(NotificationSettings).language
    if channels:
        written = await summary.send_now()
        content, sent = written.summary, written.event_id is not None
    else:
        content, sent = await summary.preview(), False
    return SentOut(
        sent=sent,
        channels=channels,
        demo=summary.demo,
        title=summary_title(language),
        text=render(content, language=language),
    )
