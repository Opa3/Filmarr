"""Problems people reported in Seerr ("Problem melden") as interventions (kind ``report``).

Filmarr keeps no copy of them: the job ``problems.reports`` asks Seerr every ten minutes, and
at once when Seerr's webhook says a report was made, commented on, resolved or reopened. A
report that is resolved in Seerr closes its intervention.
"""

import logging
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.db.models.problems import ProblemKind
from filmarr.db.models.titles import Title, TitleInstance, TitleKind
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.portal.base import Issue, IssueFilter, RequestPortal
from filmarr.integrations.portal.base import TitleKind as PortalKind

from .detect import Candidate, Findings
from .store import Changes, apply

logger = logging.getLogger(__name__)

SCOPE = "report:"
PAGE = 50
PAGES = 4
"""Open reports read at most: ``PAGE * PAGES``, newest first."""


class ReportSource(Protocol):
    """What reading the reports needs: ``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]: ...


async def detect_reports(
    session_factory: async_sessionmaker[AsyncSession],
    services: ReportSource,
    *,
    now: datetime,
) -> tuple[Changes, str | None]:
    """Read the open reports and bring the interventions in step with them. The second value:
    why Seerr could not be asked (then nothing changes)."""
    try:
        config = await services.config(ServiceKind.SEERR)
        issues: list[Issue] = []
        names: dict[int, str] = {}
        if config is not None:
            async with services.seerr() as seerr:
                issues = await _open_reports(seerr)
                async with session_factory() as session:
                    unknown = [i for i in issues if await _title(session, i) is None]
                for issue in unknown:
                    name = await _name(seerr, issue)
                    if name:
                        names[issue.id] = name
    except (IntegrationError, UnreadableCredentialsError, TimeoutError) as exc:
        logger.info("The reported problems cannot be read: %s", exc)
        return Changes(), type(exc).__name__

    # Without a connection to Seerr there are no reports: what stood here goes.
    findings = Findings(scope={SCOPE})
    async with session_factory() as session:
        if config is not None:
            for issue in issues:
                findings.candidates.append(
                    await _candidate(session, issue, config.id, names.get(issue.id), now)
                )
        changes = await apply(session, findings, now=now)
        await session.commit()
    return changes, None


async def _open_reports(seerr: RequestPortal) -> list[Issue]:
    """The open reports, each with its comments (the first one is the report itself; the
    list leaves them out)."""
    found: list[Issue] = []
    for number in range(PAGES):
        page = await seerr.list_issues(only=IssueFilter.OPEN, take=PAGE, skip=number * PAGE)
        for entry in page.items:
            full = await seerr.get_issue(entry.id)
            if full is not None:  # deleted meanwhile
                found.append(full)
        if not page.has_more:
            break
    return found


async def _title(session: AsyncSession, issue: Issue) -> Title | None:
    media = issue.media
    kind = TitleKind.MOVIE if media.kind is PortalKind.MOVIE else TitleKind.SERIES
    keys = [Title.tmdb_id == media.tmdb_id]
    if kind is TitleKind.SERIES and media.tvdb_id:
        keys.append(Title.tvdb_id == media.tvdb_id)
    return await session.scalar(select(Title).where(Title.kind == kind, or_(*keys)).limit(1))


async def _name(seerr: RequestPortal, issue: Issue) -> str | None:
    """What a title Filmarr does not know is called, in Seerr's words."""
    try:
        if issue.media.kind is PortalKind.MOVIE:
            return (await seerr.get_movie(issue.media.tmdb_id, language="de")).title
        return (await seerr.get_series(issue.media.tmdb_id, language="de")).title
    except IntegrationError as exc:
        logger.info("The title of report %d cannot be read: %s", issue.id, exc)
        return None


def _words(issue: Issue) -> str | None:
    """The report and, if it was answered, the latest comment."""
    words = [c.message.strip() for c in issue.comments if c.message.strip()]
    if not words:
        return None
    return words[0] if len(words) == 1 else f"{words[0]} · {words[-1]}"


async def _candidate(
    session: AsyncSession,
    issue: Issue,
    connection_id: int,
    media_name: str | None,
    now: datetime,
) -> Candidate:
    title = await _title(session, issue)
    movie = issue.media.kind is PortalKind.MOVIE
    instance = (
        await session.scalar(
            select(TitleInstance).where(TitleInstance.title_id == title.id).limit(1)
        )
        if title is not None
        else None
    )
    facts: dict[str, Any] = {
        "service": ServiceKind.RADARR.value if movie else ServiceKind.SONARR.value,
        "item_id": instance.service_id if instance is not None else None,
        "issue": issue.id,
        "issue_type": issue.type.value,
        "reporter": issue.reported_by.display_name if issue.reported_by else None,
        "season": issue.season,
        "episode": issue.episode,
        "seasons": _seasons(issue),
        "title_kind": TitleKind.MOVIE.value if movie else TitleKind.SERIES.value,
        "has_file": instance.has_file if movie and instance is not None else None,
        "media_name": media_name,
    }
    return Candidate(
        f"{SCOPE}{connection_id}:{issue.id}",
        ProblemKind.REPORT,
        min(issue.created_at, now),
        title_id=title.id if title is not None else None,
        connection_id=connection_id,
        detail=_words(issue),
        data={key: value for key, value in facts.items() if value not in (None, [])},
    )


def _seasons(issue: Issue) -> Sequence[int]:
    return [issue.season] if issue.season is not None else []
