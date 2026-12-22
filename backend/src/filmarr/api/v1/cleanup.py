"""Cleanup suggestions (FP-21.1, ``docs/aufraeumen.md``): what could go to free room, and why.

Nothing here deletes anything. The page deletes through ``POST /deletions/plan`` and
``POST /deletions`` (FP-14), only after the confirmation that says what goes.
"""

from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from filmarr.api.deps import CurrentUserDep, SessionDep, SettingsStoreDep
from filmarr.core.cleanup.suggestions import (
    NotSuggestedError,
    Rule,
    Rules,
    Suggestion,
    dismiss,
    find_suggestions,
    restore,
)
from filmarr.core.playback.watcher import STATES
from filmarr.core.settings.sections.cleanup import CleanupSettings
from filmarr.core.settings.sections.playback import PlaybackSettings
from filmarr.db.base import utcnow
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import TitleKind

from ._titles import TitleOut, titles_out_by_id

router = APIRouter(prefix="/cleanup", tags=["cleanup"])

STALE_AFTER = timedelta(days=2)
"""Watched states older than this are no ground for deleting anything (they are read every
six hours)."""


class SuggestionOut(BaseModel):
    title: TitleOut
    season_number: int | None
    """A season of the series; ``None``: the whole film or series."""
    rule: Rule
    """Why: ``never`` (never watched), ``long_ago`` (watched long ago), ``large`` (big and not
    watched for a while)."""
    size_bytes: int | None
    """What deleting frees; ``None``: not known yet (before the next sync)."""
    episodes: int | None
    """Episodes with a file, of the series or the season."""
    added_at: datetime | None
    watched: bool
    last_watched_at: datetime | None
    """``None`` with ``watched``: Jellyfin did not say when."""
    last_watched_by: str | None
    requested_by: list[str]
    """Who asked for it in Seerr."""
    only_in_jellyfin: bool
    """Neither Radarr nor Sonarr have a file of it, so it can only be deleted in Jellyfin
    (``title.jellyfin_url``)."""
    dismissed_at: datetime | None
    """Passed over then, and nothing changed since."""


class RulesOut(BaseModel):
    """The thresholds the suggestions were made with (settings section ``cleanup``)."""

    watched_months: int
    never_months: int
    large_bytes: int
    large_months: int
    seasons: bool


class CheckedOut(BaseModel):
    """What the rules looked at (of the ``kind`` asked for), and why the rest stays."""

    titles: int
    """Films and series with files."""
    watched_lately: int
    """Watched within ``watched_months``."""
    too_new: int
    """Never watched, but not there for ``never_months`` yet."""
    unknown: int
    """Not found in Jellyfin, so whether anybody watched them is unknown."""


class SuggestionPageOut(BaseModel):
    items: list[SuggestionOut]
    total: int
    total_size_bytes: int
    """What all matches take together, not only this page."""
    dismissed: int
    """Matches passed over and unchanged since; listed with ``dismissed=true``."""
    rules: RulesOut
    checked: CheckedOut
    paused: Literal["off", "stale"] | None = None
    """Why nothing is suggested: the playbacks are not written down (``off``), or what the
    accounts have watched was not read for two days (``stale``). Suggesting from old data
    could offer what was watched yesterday."""
    watched_read_at: datetime | None = None
    """When Jellyfin's watched states were read last."""
    limit: int
    offset: int


class SuggestionKey(BaseModel):
    title_id: int = Field(ge=1)
    season_number: int | None = Field(default=None, ge=0)
    """A season of the series; leave out for the whole film or series."""


class _Failure(BaseModel):
    code: str
    message: str


class _Error(BaseModel):
    detail: _Failure


_NOT_SUGGESTED: dict[int | str, dict[str, Any]] = {
    404: {"model": _Error, "description": "Not suggested (any more): ``not_suggested``."}
}


def _rules(store: SettingsStoreDep) -> Rules:
    return Rules.from_settings(store.get(CleanupSettings))


def _out(item: Suggestion, titles: dict[int, TitleOut]) -> SuggestionOut:
    entry = item.entry
    return SuggestionOut(
        title=titles[entry.title.id],
        season_number=entry.season_number,
        rule=item.rule,
        size_bytes=entry.size_bytes,
        episodes=entry.episodes,
        added_at=entry.added_at,
        watched=entry.watched,
        last_watched_at=entry.last_watched_at,
        last_watched_by=entry.last_watched_by,
        requested_by=list(entry.requested_by),
        only_in_jellyfin=entry.only_in_jellyfin,
        dismissed_at=item.dismissed_at,
    )


@router.get("")
async def list_suggestions(
    session: SessionDep,
    store: SettingsStoreDep,
    kind: TitleKind | None = None,
    rule: Rule | None = None,
    dismissed: Annotated[
        bool, Query(description="Only the suggestions passed over, instead of the others.")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SuggestionPageOut:
    """What could go, the biggest first, each with its reason and the room it frees. Nothing
    while the watched states are not current (``paused``)."""
    rules = _rules(store)
    rules_out = RulesOut(
        watched_months=rules.watched_months,
        never_months=rules.never_months,
        large_bytes=rules.large_bytes,
        large_months=rules.large_months,
        seasons=rules.seasons,
    )
    now = utcnow()
    state = await session.get(SyncState, STATES)
    read_at = state.last_ok_at if state is not None else None
    paused: Literal["off", "stale"] | None = None
    if not store.get(PlaybackSettings).enabled:
        paused = "off"
    elif read_at is None or now - read_at > STALE_AFTER:
        paused = "stale"
    if paused is not None:
        return SuggestionPageOut(
            items=[],
            total=0,
            total_size_bytes=0,
            dismissed=0,
            rules=rules_out,
            checked=CheckedOut(titles=0, watched_lately=0, too_new=0, unknown=0),
            paused=paused,
            watched_read_at=read_at,
            limit=limit,
            offset=offset,
        )
    page = await find_suggestions(
        session,
        rules,
        now=now,
        kind=kind,
        rule=rule,
        dismissed=dismissed,
        limit=limit,
        offset=offset,
    )
    titles = await titles_out_by_id(session, {item.entry.title.id for item in page.items})
    return SuggestionPageOut(
        items=[_out(item, titles) for item in page.items],
        total=page.total,
        total_size_bytes=page.total_size_bytes,
        dismissed=page.dismissed,
        rules=rules_out,
        checked=CheckedOut(
            titles=page.checked.titles,
            watched_lately=page.checked.watched_lately,
            too_new=page.checked.too_new,
            unknown=page.checked.unknown,
        ),
        watched_read_at=read_at,
        limit=limit,
        offset=offset,
    )


@router.post("/dismiss", status_code=status.HTTP_204_NO_CONTENT, responses=_NOT_SUGGESTED)
async def dismiss_suggestion(
    body: SuggestionKey, session: SessionDep, store: SettingsStoreDep, user: CurrentUserDep
) -> None:
    """Pass a suggestion over: it stays away until its size, its episodes or its watching
    change."""
    try:
        await dismiss(
            session,
            _rules(store),
            now=utcnow(),
            title_id=body.title_id,
            season_number=body.season_number,
            actor=user.actor,
        )
    except NotSuggestedError as exc:
        failure = _Failure(code="not_suggested", message=str(exc))
        raise HTTPException(status.HTTP_404_NOT_FOUND, failure.model_dump()) from exc


@router.post("/restore", status_code=status.HTTP_204_NO_CONTENT)
async def restore_suggestion(body: SuggestionKey, session: SessionDep) -> None:
    """Suggest something passed over again (if it still meets a rule)."""
    await restore(session, title_id=body.title_id, season_number=body.season_number)
