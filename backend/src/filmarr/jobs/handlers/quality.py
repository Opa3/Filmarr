"""Keeping the quality rules in Radarr, Sonarr and Bazarr: job ``quality.sync`` (FP-21.4).

Every six hours, and once after the start: writes the rules to the services if they are on
(``QualitySettings.enabled``) and anything differs. A person who changes the rules or edits the
profile by hand sees it put right at the latest after six hours; the page also has a button for
it. The job moves no title: that is ``QualityRules.apply``, asked for by a person.
"""

from datetime import timedelta

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.quality.service import QualityError, QualityRules
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

SYNC = "quality.sync"
SYNC_EVERY = timedelta(hours=6)


def build_quality(context: AppContext) -> QualityRules:
    return QualityRules(context.session_factory, get_connections(context))


def get_quality(context: AppContext) -> QualityRules:
    """The quality rules of this application (one instance: it keeps the last report)."""
    return context.service(build_quality)


def register(registry: JobRegistry, context: AppContext) -> None:
    async def sync(job: JobContext) -> JobResult:
        settings = context.settings_store.get(QualitySettings)
        if not settings.enabled:
            return {"skipped": "disabled"}
        try:
            report = await get_quality(context).sync(settings)
        except QualityError as exc:
            # "busy": a button press is writing right now (an apply writes the rules itself and
            # may run for many minutes), so this round is not needed. "disabled": the rules were
            # switched off a moment ago. The next round comes anyway.
            return {"skipped": exc.code}
        return {outcome.service.value: outcome.state for outcome in report.outcomes}

    # The next run comes anyway, so a failed one is not repeated.
    registry.register(SYNC, sync, max_attempts=1, concurrency=1, timeout=timedelta(minutes=10))
    registry.add_recurring(SYNC, SYNC, every=SYNC_EVERY, run_at_start=True)
