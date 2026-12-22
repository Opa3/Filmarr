"""What a webhook makes the sync look at (FP-11.11).

A webhook never changes Filmarr's rows itself and never writes an event: it only says which
sources of the sync to ask now instead of at their turn, and which films or series to fetch
one by one. The sync then notices the change as always, so a step reported by webhook and by
the regular sync is written once. Whatever a webhook misses, the next beat finds.
"""

from dataclasses import dataclass, field

from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import WebhookEvent as ManagerEvent
from filmarr.integrations.managers.base import WebhookEventKind
from filmarr.integrations.mediaserver.base import MediaEventKind, MediaServerEvent
from filmarr.integrations.portal.base import WebhookEvent as PortalEvent
from filmarr.integrations.portal.base import WebhookEventType

_DOWNLOADS = ("sabnzbd.downloads", "qbittorrent.downloads")

_LOADING = {WebhookEventKind.GRAB, WebhookEventKind.MANUAL_INTERACTION}
"""Something happened in the queue."""
_IMPORTED = {WebhookEventKind.IMPORT, WebhookEventKind.IMPORT_COMPLETE}
_TITLE = {
    WebhookEventKind.TITLE_ADDED,
    WebhookEventKind.TITLE_DELETED,
    WebhookEventKind.FILE_DELETED,
    WebhookEventKind.RENAME,
}
"""Only the film or series itself changed."""

_REQUESTS = {
    WebhookEventType.MEDIA_PENDING,
    WebhookEventType.MEDIA_APPROVED,
    WebhookEventType.MEDIA_AUTO_APPROVED,
    WebhookEventType.MEDIA_AUTO_REQUESTED,
    WebhookEventType.MEDIA_DECLINED,
    WebhookEventType.MEDIA_FAILED,
    WebhookEventType.MEDIA_AVAILABLE,
}
_REPORTS = {
    WebhookEventType.ISSUE_CREATED,
    WebhookEventType.ISSUE_COMMENT,
    WebhookEventType.ISSUE_RESOLVED,
    WebhookEventType.ISSUE_REOPENED,
}
"""Somebody reported a problem, or what became of a report (``problems.reports``)."""


@dataclass(frozen=True)
class Nudge:
    """Sources to ask now, and films (Radarr) or series (Sonarr) to fetch by their ID."""

    sources: frozenset[str] = frozenset()
    items: dict[ServiceKind, frozenset[int]] = field(default_factory=dict)
    reports: bool = False
    """Read the reported problems in Seerr again."""

    def __bool__(self) -> bool:
        return bool(self.sources or self.items or self.reports)


def nudge_for(message: IncomingWebhook) -> Nudge:
    """What the sync should look at because of this webhook. Empty for tests, health
    messages, playback and everything else the titles do not care about."""
    event = message.event
    match message.kind:
        case ServiceKind.RADARR | ServiceKind.SONARR if isinstance(event, ManagerEvent):
            return _manager(message.kind, event)
        case ServiceKind.SEERR if isinstance(event, PortalEvent):
            if event.type in _REPORTS:
                return Nudge(reports=True)
            if event.type not in _REQUESTS:
                return Nudge()
            sources = {"seerr.requests"}
            if event.type is WebhookEventType.MEDIA_AVAILABLE:
                sources.add("jellyfin.recent")
            return Nudge(frozenset(sources))
        case ServiceKind.JELLYFIN if isinstance(event, MediaServerEvent):
            if event.kind is not MediaEventKind.ITEM_ADDED:
                return Nudge()
            return Nudge(frozenset({"jellyfin.recent"}))
    return Nudge()


def _manager(kind: ServiceKind, event: ManagerEvent) -> Nudge:
    service = kind.value
    item = event.movie_id if kind is ServiceKind.RADARR else event.series_id
    items = {kind: frozenset({item})} if item is not None else {}
    if event.kind in _LOADING:
        return Nudge(frozenset({f"{service}.queue", f"{service}.history", *_DOWNLOADS}))
    if event.kind in _IMPORTED:
        return Nudge(frozenset({f"{service}.queue", f"{service}.history", *_DOWNLOADS}), items)
    if event.kind in _TITLE:
        return Nudge(frozenset(), items)
    return Nudge()
