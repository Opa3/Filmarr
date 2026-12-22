"""Reports about interventions (core/hermes/reports/problems.py): not_found, downloading,
decision and approval, over the demo world."""

from datetime import timedelta
from typing import Any

from filmarr.core.events import record
from filmarr.core.problems import heal, store
from filmarr.core.titles import events
from filmarr.core.titles.events import title_data
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title
from tests.hermes import test_reports
from tests.hermes.test_reports import PUBLIC, Reports

reports = test_reports.reports
"""The fixture of the other reports: the demo world, a fake Hermes behind the webhook."""


async def opened(
    reports: Reports,
    kind: ProblemKind,
    title: Title | None,
    data: dict[str, Any],
    *,
    state: ProblemState = ProblemState.OPEN,
) -> int:
    """An intervention as the detection opens it: the row and ``problem.opened``."""
    now = reports.demo.clock()
    async with reports.app.state.session_factory() as session:
        row = Problem(
            key=f"{kind.value}:{title.id if title else data}",
            kind=kind,
            state=state,
            title_id=title.id if title is not None else None,
            data={**data, **({"title_kind": title.kind.value} if title is not None else {})},
            since=now - timedelta(hours=26),
            opened_at=now,
            seen_at=now,
        )
        session.add(row)
        await session.flush()
        record(
            session,
            store.OPENED,
            "(test)",
            title_id=row.title_id,
            data={
                "problem_id": row.id,
                "problem": kind.value,
                **(title_data(title) if title is not None else {}),
                **data,
            },
        )
        await session.commit()
        return row.id


async def decisions_on(reports: Reports) -> None:
    await reports.app.state.settings_store.update("hermes", {"enabled": True, "decisions": True})


def link(problem_id: int) -> str:
    return f"{PUBLIC}/problems#intervention-{problem_id}"


# ----------------------------------------------------------------------------- not found


async def test_nothing_found_for_a_followed_title_is_reported_with_a_link(
    reports: Reports,
) -> None:
    severance = await reports.title("Severance")
    problem_id = await opened(reports, ProblemKind.NOT_FOUND, severance, {"service": "sonarr"})

    [report] = await reports.deliver()

    assert report["kind"] == "not_found"
    assert report["event_type"] == "request.not_found"
    assert report["text"] == (
        "Für „Severance“ (Serie, 2022) hat Sonarr seit 26 Std. nichts gefunden. Sonarr sucht von "
        f"selbst weiter. {link(problem_id)}"
    )
    assert report["decision"]["decision_id"] == problem_id
    assert "options" not in report["decision"]
    assert report["decisions_allowed"] is False


async def test_with_decisions_allowed_the_options_come_along(reports: Reports) -> None:
    await decisions_on(reports)
    severance = await reports.title("Severance")
    problem_id = await opened(
        reports, ProblemKind.NOT_FOUND, severance, {"service": "sonarr", "item_id": 5}
    )

    [report] = await reports.deliver()

    assert report["text"] == (
        "Für „Severance“ (Serie, 2022) hat Sonarr seit 26 Std. nichts gefunden. Sonarr sucht von "
        "selbst weiter. Möglich: erneut suchen lassen oder die gefundenen Releases ansehen und "
        f"eins trotzdem laden. {link(problem_id)}"
    )
    assert [(o["option"], o["tool"]) for o in report["decision"]["options"]] == [
        ("search", "retry"),
        ("pick_release", "find_releases"),
    ]


async def test_found_after_all_is_reported_once(reports: Reports) -> None:
    severance = await reports.title("Severance")
    await opened(reports, ProblemKind.NOT_FOUND, severance, {"service": "sonarr"})
    await reports.deliver()

    await reports.record(events.RELEASE_GRABBED, severance, release="Severance.S02.1080p")
    [found] = await reports.deliver()
    await reports.record(events.RELEASE_GRABBED, severance, release="Severance.S02E09.1080p")
    again = await reports.deliver()

    assert found["kind"] == "downloading"
    assert (
        found["text"]
        == "„Severance“ (Serie, 2022) wurde doch noch gefunden und wird jetzt geladen."
    )
    assert found["release"] == "Severance.S02.1080p"
    assert again == []


async def test_a_grab_without_a_report_of_nothing_found_is_no_news(reports: Reports) -> None:
    severance = await reports.title("Severance")

    await reports.record(events.RELEASE_GRABBED, severance, release="Severance.S02.1080p")

    assert await reports.deliver() == []


# ------------------------------------------------------------------------------ decisions


async def test_a_followed_title_that_hangs_needs_a_decision_in_filmarr(reports: Reports) -> None:
    severance = await reports.title("Severance")
    blocked = await opened(
        reports, ProblemKind.IMPORT_BLOCKED, severance, {"service": "sonarr", "item_id": 5}
    )
    await opened(reports, ProblemKind.DOWNLOAD_FAILED, severance, {"service": "sonarr"})

    [report] = await reports.deliver()  # the failed download is told as "problem" already

    assert report["kind"] == "decision"
    assert report["text"] == (
        "Sonarr importiert „Severance“ (Serie, 2022) nicht von selbst. Das braucht eine "
        f"Entscheidung in Filmarr. {link(blocked)}"
    )


async def test_with_decisions_allowed_every_title_is_reported_not_only_followed_ones(
    reports: Reports,
) -> None:
    oppenheimer = await reports.title("Oppenheimer")  # Ben asked for it
    await opened(reports, ProblemKind.IMPORT_BLOCKED, oppenheimer, {"service": "radarr"})
    assert await reports.deliver() == []

    await decisions_on(reports)
    failed = await opened(
        reports, ProblemKind.DOWNLOAD_FAILED, oppenheimer, {"service": "radarr", "item_id": 3}
    )
    [report] = await reports.deliver()

    assert report["kind"] == "decision"
    assert report["decision"]["decision_id"] == failed
    assert report["text"].startswith(
        "Der Download von „Oppenheimer“ (Film, 2023) ist fehlgeschlagen. Möglich: das Release "
        "sperren, die geladenen Daten löschen und ein anderes suchen lassen, ein anderes Release "
        "laden oder den Download samt Daten entfernen."
    )


async def test_a_request_waiting_for_approval_only_while_the_agent_may_decide(
    reports: Reports,
) -> None:
    oppenheimer = await reports.title("Oppenheimer")
    await opened(reports, ProblemKind.APPROVAL, oppenheimer, {"requested_by": "Ben"})
    assert await reports.deliver() == []

    await decisions_on(reports)
    async with reports.app.state.session_factory() as session:
        await session.execute(
            Problem.__table__.update().values(state=ProblemState.RESOLVED.value)  # type: ignore[attr-defined]
        )
        await session.commit()
    waiting = await opened(reports, ProblemKind.APPROVAL, oppenheimer, {"requested_by": "Ben"})
    [report] = await reports.deliver()

    assert report["kind"] == "approval"
    assert report["event_type"] == "request.approval"
    assert report["text"] == (
        "Ben hat „Oppenheimer“ (Film, 2023) angefragt, die Anfrage wartet auf Freigabe. Möglich: "
        f"freigeben oder ablehnen. {link(waiting)}"
    )
    assert [o["arguments"] for o in report["decision"]["options"]] == [
        {"decision_id": waiting, "approve": True},
        {"decision_id": waiting, "approve": False},
    ]


async def test_what_was_decided_before_the_report_went_out_stays_quiet(reports: Reports) -> None:
    await decisions_on(reports)
    severance = await reports.title("Severance")
    await opened(
        reports,
        ProblemKind.STALLED,
        severance,
        {"service": "sonarr", "reason": "no_data"},
        state=ProblemState.SNOOZED,
    )

    assert await reports.deliver() == []


async def test_service_problems_without_a_title_while_the_agent_may_decide(
    reports: Reports,
) -> None:
    disk = {"subject": "disk", "service": "sonarr", "path": "/tv", "free_bytes": 38 * 1024**3}
    await opened(reports, ProblemKind.SERVICE, None, disk)
    assert await reports.deliver() == []

    await decisions_on(reports)
    await opened(reports, ProblemKind.SERVICE, None, {**disk, "path": "/tv2"})
    connection = {"subject": "connection", "service": "radarr", "name": "Radarr"}
    await opened(reports, ProblemKind.SERVICE, None, connection)
    [report] = await reports.deliver()  # a connection that is down is told as "service"

    assert report["kind"] == "decision"
    assert report["text"].startswith("In /tv2 (Sonarr) sind nur noch 38 GB frei.")
    assert "title" not in report


# ------------------------------------------------------------------ let go of by itself


def healed(title: Title, **data: Any) -> dict[str, Any]:
    return {
        **title_data(title),
        "problem": "stalled",
        "service": "sonarr",
        "release": "Severance.S02.1080p",
        "progress": 20,
        "hours": 50,
        "tries": 1,
        "max_tries": 3,
        **data,
    }


async def test_a_stuck_download_that_was_let_go_of_is_reported_for_a_followed_title(
    reports: Reports,
) -> None:
    severance = await reports.title("Severance")

    await reports.record(heal.HEALED, severance, **healed(severance))
    [report] = await reports.deliver()

    assert report["kind"] == "problem"
    assert report["event_type"] == "request.problem"  # as every report of this kind
    assert report["problem"] == "download_stuck"
    assert report["text"] == (
        "Der Download von „Severance“ (Serie, 2022) stand seit 2 Tagen still (20 % geladen). "
        "Filmarr hat ihn entfernt und das Release gesperrt, Sonarr sucht ein anderes "
        f"(Versuch 1 von 3). {PUBLIC}/titles/{severance.id}"
    )
    assert (report["hours"], report["progress_percent"]) == (50, 20)
    assert (report["attempt"], report["attempts_at_most"]) == (1, 3)
    assert report["release"] == "Severance.S02.1080p"
    assert report["title"]["name"] == "Severance"


async def test_another_persons_title_is_reported_only_while_the_agent_may_decide(
    reports: Reports,
) -> None:
    oppenheimer = await reports.title("Oppenheimer")  # Ben asked for it
    await reports.record(heal.HEALED, oppenheimer, **healed(oppenheimer, service="radarr"))
    assert await reports.deliver() == []

    await decisions_on(reports)
    await reports.record(heal.HEALED, oppenheimer, **healed(oppenheimer, service="radarr"))
    [report] = await reports.deliver()

    assert report["kind"] == "problem"
    assert report["problem"] == "download_stuck"
    assert report["text"].startswith("Der Download von „Oppenheimer“ (Film, 2023) stand seit")
    assert "Radarr sucht ein anderes" in report["text"]
