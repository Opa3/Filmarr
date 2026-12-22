"""A further channel is one more module in ``filmarr/channels/`` (the place for Hermes, FP-13)."""

import sys

import pytest

from filmarr import channels as channels_package
from filmarr.channels import channel_set
from filmarr.config import Settings
from filmarr.core.events import record
from filmarr.core.notifications.dispatch import SEND_KIND
from filmarr.db.models.jobs import JobStatus
from filmarr.jobs import JobQueue
from tests.support import DropIn, job_done, running

OWN_RULES = '''
"""Decides by itself: every change of a connection, to one recipient of its own."""

from collections.abc import Sequence
from typing import ClassVar

from filmarr.core.notifications.channel import Delivery, Look
from filmarr.db.models.events import Event

SENT: list[str] = []


class Probe:
    name: ClassVar[str] = "probe"

    async def wants(self, event: Event, look: Look) -> bool:
        return event.event_type.startswith("connection.")

    async def deliveries(self, event: Event, look: Look) -> Sequence[Delivery]:
        async def send() -> None:
            SENT.append(event.message)

        return [Delivery("hermes", event.event_type, send)]


def build(tools: object) -> Probe:
    return Probe()
'''


async def test_a_channel_with_rules_of_its_own_plugs_in(
    settings: Settings, drop_in: DropIn
) -> None:
    drop_in(channels_package, "probe", OWN_RULES)

    async with running(settings) as (app, client):
        names = [channel.name for channel in app.state.context.service(channel_set).all()]
        page = (await client.get("/api/v1/notifications/channels")).json()
        async with app.state.session_factory() as session:
            event = record(session, "connection.up", "Radarr ist wieder erreichbar")
            await session.commit()
        queue: JobQueue = app.state.jobs
        job = await queue.enqueue(SEND_KIND, {"event_id": event.id}, max_attempts=1)
        done = await job_done(queue, job.id)
        log = (await client.get("/api/v1/notifications/deliveries")).json()

    assert "probe" in names
    assert "probe" not in [channel["name"] for channel in page], "the page shows its own five"
    assert done.status == JobStatus.SUCCEEDED
    assert sys.modules[f"{channels_package.__name__}.probe"].SENT == [
        "Radarr ist wieder erreichbar"
    ]
    [row] = log
    assert (row["channel"], row["recipient"], row["status"]) == ("probe", "hermes", "sent")


async def test_a_module_without_build_is_refused(settings: Settings, drop_in: DropIn) -> None:
    drop_in(channels_package, "half", '"""Not finished."""\n')

    with pytest.raises(TypeError, match="offers no build"):
        async with running(settings) as (app, _client):
            app.state.context.service(channel_set)
