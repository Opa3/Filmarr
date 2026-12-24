"""Reports about films and series the agent follows, from the events of the sync (FP-11).

| kind | event |
| --- | --- |
| ``available`` | the film, or every requested season, is in Jellyfin (``title.available``) |
| ``partially_available`` | new episodes of a series are in Jellyfin, more are missing |
| ``declined`` | the request was declined in Seerr (``request.declined``) |
| ``problem`` | the download failed (``download.failed``), or Seerr could not hand the request
  to Radarr or Sonarr (``request.failed``) |

Without a Jellyfin connection the import (``title.imported``) counts as the arrival instead.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select

from filmarr.core.connections.store import list_connections
from filmarr.core.hermes.base import compact
from filmarr.core.hermes.reports import Report, ReportContext, ReportSpec
from filmarr.core.hermes.texts import seasons_scope
from filmarr.core.hermes.words import quoted
from filmarr.core.titles import events
from filmarr.core.titles.queries import title_view
from filmarr.core.titles.track import SeasonTrack
from filmarr.db.models.events import Event
from filmarr.db.models.titles import TitleKind, TitleRequest
from filmarr.integrations.base import ServiceKind

AVAILABLE = "available"
PARTIALLY_AVAILABLE = "partially_available"
DECLINED = "declined"
PROBLEM = "problem"

MANAGERS = {TitleKind.MOVIE: "Radarr", TitleKind.SERIES: "Sonarr"}


def _ints(value: object) -> list[int]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, int) and not isinstance(item, bool)]


def _season_counts(value: object) -> dict[int, int]:
    """``{"1": 10}`` of ``title.available`` as numbers."""
    if not isinstance(value, dict):
        return {}
    return {
        int(key): count
        for key, count in value.items()
        if str(key).isdigit() and isinstance(count, int)
    }


def _request_view(request: TitleRequest | None) -> dict[str, Any] | None:
    if request is None:
        return None
    return compact(
        {
            "request_id": request.service_id,
            "status": request.status,
            "seasons": list(request.seasons) or None,
            "requested_by": request.requested_by_name,
        }
    )


async def _jellyfin_connected(context: ReportContext) -> bool:
    return any(
        row.kind is ServiceKind.JELLYFIN and row.enabled
        for row in await list_connections(context.session)
    )


async def _seen_before(context: ReportContext) -> dict[int, int]:
    """Episodes per season Jellyfin had at the arrival reported before this one."""
    if context.title is None:
        return {}
    earlier = await context.session.scalar(
        select(Event)
        .where(
            Event.event_type == events.TITLE_AVAILABLE,
            Event.title_id == context.title.id,
            Event.id < context.event.id,
        )
        .order_by(Event.id.desc())
        .limit(1)
    )
    return _season_counts(earlier.data.get("seasons")) if earlier is not None else {}


def _wanted_seasons(requests: Sequence[TitleRequest], seasons: Sequence[SeasonTrack]) -> list[int]:
    """The seasons that were asked for, else every season that counts."""
    asked = sorted(
        {
            number
            for request in requests
            if request.status != "declined"
            for number in request.seasons
        }
    )
    if asked:
        return asked
    return [season.season_number for season in seasons if season.monitored or season.files]


async def _arrived(context: ReportContext) -> Report | None:
    title, event = context.title, context.event
    if title is None:
        return None
    in_jellyfin = event.event_type == events.TITLE_AVAILABLE
    if not in_jellyfin and await _jellyfin_connected(context):
        return None  # the arrival in Jellyfin is reported, not the import before it
    requests = await context.requests()
    request = next(
        (r for r in requests if r.status != "declined"), requests[0] if requests else None
    )
    url = event.data.get("url") if in_jellyfin else None
    jellyfin_url = url if isinstance(url, str) and url else None
    facts: dict[str, Any] = {
        "request": _request_view(request),
        "jellyfin_url": jellyfin_url,
        "in_jellyfin": in_jellyfin,
    }
    name = context.label()
    if title.kind is TitleKind.MOVIE:
        text = context.say("report.available" if in_jellyfin else "report.imported", title=name)
        return context.report(AVAILABLE, _with_link(text, jellyfin_url), **facts)

    view = await title_view(
        context.session, title.id, now=context.now, subtitles_known=False, timeline_limit=0
    )
    seasons = view.track.seasons if view is not None else ()
    wanted = _wanted_seasons(requests, seasons)
    by_number = {season.season_number: season for season in seasons}

    def there(season: SeasonTrack) -> int:
        return season.in_library if in_jellyfin else season.files

    complete = bool(wanted) and all(
        number in by_number
        and by_number[number].episodes > 0
        and there(by_number[number]) >= by_number[number].episodes
        for number in wanted
    )
    if in_jellyfin:
        grown = _ints(event.data.get("new_seasons"))
        if not grown:  # written before the sync named the seasons
            before = await _seen_before(context)
            counts = _season_counts(event.data.get("seasons"))
            grown = [number for number, count in counts.items() if count > before.get(number, 0)]
        new = event.data.get("new_episodes")
        new_episodes = new if isinstance(new, int) else 0
    else:
        grown = _ints(event.data.get("seasons"))
        listed = event.data.get("episodes")
        new_episodes = len(listed) if isinstance(listed, list) else 0
    counted = [by_number[number] for number in wanted if number in by_number]
    facts |= {
        "seasons": wanted or None,
        "new_episodes": new_episodes or None,
        "new_in_seasons": sorted(grown) or None,
        "episodes": sum(season.episodes for season in counted) or None,
        "episodes_there": sum(there(season) for season in counted) or None,
    }
    if complete:
        every = [s.season_number for s in seasons if s.monitored or s.files]
        scope = "" if sorted(wanted) == sorted(every) else seasons_scope(context.language, wanted)
        prefix = "report.available" if in_jellyfin else "report.imported"
        key = f"{prefix}_seasons" if scope else prefix
        text = context.say(key, title=name, scope=scope)
        return context.report(AVAILABLE, _with_link(text, jellyfin_url), **facts)
    key = "report.new_episode" if new_episodes == 1 else "report.new_episodes"
    if not in_jellyfin:
        key += "_imported"
    text = context.say(
        key, title=name, count=new_episodes, scope=seasons_scope(context.language, grown)
    )
    if counted:
        text += " " + context.say(
            "episodes.there",
            files=facts["episodes_there"] or 0,
            episodes=facts["episodes"] or 0,
        )
    return context.report(PARTIALLY_AVAILABLE, _with_link(text, jellyfin_url), **facts)


def _with_link(text: str, link: str | None) -> str:
    return f"{text} {link}" if link else text


async def _declined(context: ReportContext) -> Report | None:
    data = context.event.data
    person = data.get("decided_by")
    name = context.label()
    if isinstance(person, str) and person:
        text = context.say("report.declined_by", title=name, person=quoted(person))
    else:
        text = context.say("report.declined", title=name)
    return context.report(
        DECLINED,
        text,
        request=compact(
            {
                "request_id": data.get("request_id"),
                "status": data.get("status"),
                "seasons": _ints(data.get("seasons")) or None,
                "requested_by": data.get("requested_by"),
            }
        ),
        decided_by=person if isinstance(person, str) and person else None,
    )


async def _problem(context: ReportContext) -> Report | None:
    event, name = context.event, context.label()
    data = event.data
    link = context.link(f"/titles/{context.title.id}") if context.title is not None else None
    if event.event_type == events.REQUEST_FAILED:
        kind = context.title.kind if context.title is not None else TitleKind.MOVIE
        text = context.say("report.request_failed", title=name, manager=MANAGERS[kind])
        problem = "request_failed"
        reason = None
    else:
        reason_value = data.get("reason")
        reason = reason_value.strip() if isinstance(reason_value, str) else ""
        scope = seasons_scope(context.language, _ints(data.get("seasons")))
        if reason:
            reason = reason if reason.endswith((".", "!", "?")) else f"{reason}."
            text = context.say("report.download_failed", title=name, scope=scope, reason=reason)
        else:
            text = context.say("report.download_failed_plain", title=name, scope=scope)
        problem = "download_failed"
    return context.report(PROBLEM, _with_link(text, link), problem=problem, reason=reason or None)


REPORTS = (
    ReportSpec((events.TITLE_AVAILABLE, events.TITLE_IMPORTED), _arrived),
    ReportSpec((events.REQUEST_DECLINED,), _declined),
    ReportSpec((events.DOWNLOAD_FAILED, events.REQUEST_FAILED), _problem),
)
