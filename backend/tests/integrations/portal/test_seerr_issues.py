"""Seerr: the problems people report for a title."""

from datetime import UTC, datetime

import pytest

from filmarr.integrations.portal.base import (
    IssueFilter,
    IssueStatus,
    IssueType,
    MediaStatus,
    PortalNotFoundError,
    PortalRefusedError,
    RefusalReason,
    RequestSort,
    TitleKind,
)
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

ISSUE_PARAMS = {"take", "skip", "sort", "filter", "requestedBy"}


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/issue", fixture("issue_list"), params=ISSUE_PARAMS)
    fake.on("GET", "/issue/5", fixture("issue"))
    fake.on("GET", "/issue/6", refused(500, "Issue not found."))
    return fake


# ------------------------------------------------------------------------------- reading


async def test_the_open_problems(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        page = await portal.list_issues()

    assert (page.total, page.page, page.pages, page.page_size) == (2, 1, 1, 20)
    subtitles, video = page.items
    assert (subtitles.id, subtitles.type, subtitles.status) == (
        5,
        IssueType.SUBTITLES,
        IssueStatus.OPEN,
    )
    assert (subtitles.season, subtitles.episode) == (2, 4)
    assert (subtitles.media.kind, subtitles.media.tmdb_id) == (TitleKind.SERIES, 95396)
    assert subtitles.media.standard.status is MediaStatus.PARTIALLY_AVAILABLE
    assert subtitles.reported_by is not None
    assert subtitles.reported_by.display_name == "mara"
    assert subtitles.changed_by is None
    assert subtitles.created_at == datetime(2026, 12, 7, 21, 40, tzinfo=UTC)

    # Seerr writes 0 where the whole title is meant.
    assert (video.type, video.season, video.episode) == (IssueType.VIDEO, None, None)
    assert video.media.kind is TitleKind.MOVIE


async def test_without_a_filter_seerr_would_only_show_the_open_ones(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.list_issues()
        await portal.list_issues(only=IssueFilter.ALL, sort=RequestSort.MODIFIED, take=5, skip=10)
        await portal.list_issues(only=IssueFilter.RESOLVED)

    assert seerr.asked == [
        "GET /issue?take=50&skip=0&filter=open",
        "GET /issue?take=5&skip=10&filter=all&sort=modified",
        "GET /issue?take=50&skip=0&filter=resolved",
    ]


async def test_the_list_carries_comments_only_as_far_as_seerr_sends_them(
    seerr: FakeSeerr,
) -> None:
    async with seerr.portal() as portal:
        seerr_3 = (await portal.list_issues()).items[0]
        seerr.on("GET", "/issue", fixture("issue_list_jellyseerr"))
        jellyseerr_2 = (await portal.list_issues()).items[0]

    # Seerr 3 sends the comments without saying who wrote them ...
    assert [comment.message for comment in seerr_3.comments] == [
        "Die deutschen Untertitel fehlen ab Folge 4.",
        "Ich sehe es mir an.",
    ]
    assert {comment.author for comment in seerr_3.comments} == {None}
    # ... Jellyseerr 2 sends none.
    assert jellyseerr_2.comments == ()
    assert (jellyseerr_2.id, jellyseerr_2.type) == (5, IssueType.SUBTITLES)


async def test_one_problem_with_its_conversation(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        issue = await portal.get_issue(5)

    assert issue is not None
    # In the order they were written: the first comment is the report itself.
    assert [
        (comment.id, comment.author.display_name if comment.author else None, comment.message)
        for comment in issue.comments
    ] == [
        (11, "mara", "Die deutschen Untertitel fehlen ab Folge 4."),
        (12, "Admin", "Ich sehe es mir an."),
    ]
    assert issue.comments[0].created_at == datetime(2026, 12, 7, 21, 40, tzinfo=UTC)
    assert [season.season_number for season in issue.media.seasons] == [1, 2]


async def test_a_problem_that_does_not_exist_is_none(seerr: FakeSeerr) -> None:
    """Seerr answers HTTP 500 here, not 404."""
    async with seerr.portal() as portal:
        assert await portal.get_issue(6) is None


async def test_a_resolved_problem_names_who_resolved_it(seerr: FakeSeerr) -> None:
    resolved = fixture("issue")
    resolved["status"] = 2
    resolved["modifiedBy"] = fixture("user_list")["results"][0]
    seerr.on("GET", "/issue/5", resolved)

    async with seerr.portal() as portal:
        issue = await portal.get_issue(5)

    assert issue is not None
    assert issue.status is IssueStatus.RESOLVED
    assert issue.changed_by is not None
    assert issue.changed_by.display_name == "Admin"


# ------------------------------------------------------------------------------ changing


async def test_commenting_on_a_problem(seerr: FakeSeerr) -> None:
    seerr.on("POST", "/issue/5/comment", fixture("issue"))

    async with seerr.portal() as portal:
        issue = await portal.comment_issue(5, "  Ist jetzt behoben.\n", acting_user_id=8)

    post = seerr.called("POST", "/issue/5/comment")[0]
    assert post.body == {"message": "Ist jetzt behoben."}
    assert post.acting_user == "8"
    assert seerr.asked == ["POST /issue/5/comment", "GET /issue/5"]
    assert issue.id == 5


async def test_a_comment_needs_a_text(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        with pytest.raises(ValueError, match="a comment needs a text"):
            await portal.comment_issue(5, "  \n")

    assert seerr.asked == []


async def test_resolving_and_reopening_a_problem(seerr: FakeSeerr) -> None:
    seerr.on("POST", "/issue/5/resolved", fixture("issue"))
    seerr.on("POST", "/issue/5/open", fixture("issue"))

    async with seerr.portal() as portal:
        await portal.resolve_issue(5)
        await portal.reopen_issue(5, acting_user_id=7)

    assert seerr.asked == [
        "POST /issue/5/resolved",
        "GET /issue/5",
        "POST /issue/5/open",
        "GET /issue/5",
    ]
    assert seerr.called("POST", "/issue/5/resolved")[0].body is None
    assert seerr.called("POST", "/issue/5/resolved")[0].acting_user is None
    assert seerr.called("POST", "/issue/5/open")[0].acting_user == "7"


async def test_changing_a_problem_that_does_not_exist(seerr: FakeSeerr) -> None:
    seerr.on("POST", "/issue/6/comment", refused(500, "Issue not found."))
    seerr.on("POST", "/issue/6/resolved", refused(500, "Issue not found."))

    async with seerr.portal() as portal:
        with pytest.raises(PortalNotFoundError) as commenting:
            await portal.comment_issue(6, "Hallo?")
        with pytest.raises(PortalNotFoundError):
            await portal.resolve_issue(6)

    assert str(commenting.value) == "Seerr: problem 6 does not exist"


@pytest.mark.parametrize(
    ("action", "status", "said"),
    [
        ("comment", 403, "You do not have permission to comment on this issue."),
        ("resolved", 401, "You do not have permission to modify this issue."),
    ],
)
async def test_a_person_without_the_right_cannot_change_a_problem(
    seerr: FakeSeerr, action: str, status: int, said: str
) -> None:
    seerr.on("POST", f"/issue/5/{action}", refused(status, said))

    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            if action == "comment":
                await portal.comment_issue(5, "Hallo", acting_user_id=9)
            else:
                await portal.resolve_issue(5, acting_user_id=9)

    assert error.value.reason is RefusalReason.NO_PERMISSION
    assert error.value.detail == said
    assert error.value.status_code == status
