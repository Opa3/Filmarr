"""What a person can answer to an intervention, per kind.

The first options of a kind are the ones a page shows as buttons (``PRIMARY``, at most three),
the rest are behind "more". Putting off (``snooze``) and leaving it (``dismiss``) go for every
intervention and are not options: they change nothing in a service.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from filmarr.db.models.problems import ProblemKind

PRIMARY = 3
"""How many options a card shows as buttons."""


class Option(StrEnum):
    IMPORT = "import"
    """Import the files of the finished download as Radarr or Sonarr recognise them, despite
    the reasons they gave (manual import)."""
    RETRY_IMPORT = "retry_import"
    """Have Radarr or Sonarr look at the finished downloads again now."""
    OTHER_RELEASE = "other_release"
    """Pick another release from the interactive search. A download of the title that is still
    in the queue is removed and its release blocked first."""
    BLOCKLIST_SEARCH = "blocklist_search"
    """Remove the download, block its release, and let Radarr or Sonarr search for another."""
    REMOVE = "remove"
    """Remove the download from the queue and the download client, nothing else."""
    WAIT = "wait"
    """Wait a while longer (puts the intervention off)."""
    SEARCH = "search"
    """Let Radarr or Sonarr search again."""
    REPLACE_FILE = "replace_file"
    """Delete the file of the film or episode, block the release it came from, and let Radarr or
    Sonarr search for another. The way out of a report: with a file in place a search finds
    nothing, because only an upgrade would be taken."""
    PICK_RELEASE = "pick_release"
    """See the hits of the interactive search, rejected ones too, and load one."""
    APPROVE = "approve"
    DECLINE = "decline"
    RETRY_REQUEST = "retry_request"
    """Have Seerr hand the request to Radarr or Sonarr again."""
    SCAN_LIBRARY = "scan_library"
    """Have Jellyfin scan its libraries."""
    SEARCH_SUBTITLES = "search_subtitles"
    """Have Bazarr search the missing subtitles again."""
    PICK_SUBTITLES = "pick_subtitles"
    """See what the subtitle providers have for a film and load one."""
    RESOLVE_ISSUE = "resolve_issue"
    """Mark the reported problem as resolved in Seerr."""
    COMMENT = "comment"
    """Answer the report in Seerr."""
    CHECK_SERVICE = "check_service"
    """Check the connection to the service again now."""
    TEST_INDEXER = "test_indexer"
    """Have Prowlarr test the blocked indexer now."""


CHANGES_NOTHING = frozenset({Option.WAIT, Option.CHECK_SERVICE, Option.COMMENT})
"""Options after which nothing is "being done": the card keeps its buttons. An answer to a
report changes Seerr (and stands in the history), but nothing follows from it. (The test of an
indexer is not one of them: a passed test lifts the block, a failed one makes it longer.)"""

_BY_KIND: dict[ProblemKind, tuple[Option, ...]] = {
    ProblemKind.IMPORT_BLOCKED: (
        Option.IMPORT,
        Option.OTHER_RELEASE,
        Option.REMOVE,
        Option.RETRY_IMPORT,
        Option.BLOCKLIST_SEARCH,
    ),
    ProblemKind.DOWNLOAD_FAILED: (
        Option.BLOCKLIST_SEARCH,
        Option.OTHER_RELEASE,
        Option.REMOVE,
    ),
    ProblemKind.STALLED: (
        Option.WAIT,
        Option.OTHER_RELEASE,
        Option.REMOVE,
        Option.BLOCKLIST_SEARCH,
    ),
    ProblemKind.NOT_FOUND: (Option.SEARCH, Option.PICK_RELEASE),
    ProblemKind.APPROVAL: (Option.APPROVE, Option.DECLINE),
    ProblemKind.REQUEST_FAILED: (Option.RETRY_REQUEST,),
    ProblemKind.NOT_IN_JELLYFIN: (Option.SCAN_LIBRARY,),
    ProblemKind.SUBTITLES_MISSING: (Option.SEARCH_SUBTITLES, Option.PICK_SUBTITLES),
    ProblemKind.REPORT: (
        Option.REPLACE_FILE,
        Option.PICK_RELEASE,
        Option.SEARCH_SUBTITLES,
        Option.PICK_SUBTITLES,
        Option.RESOLVE_ISSUE,
        Option.COMMENT,
        Option.SEARCH,
    ),
    ProblemKind.SERVICE: (Option.CHECK_SERVICE, Option.TEST_INDEXER),
}

_SUBTITLE_OPTIONS = frozenset({Option.SEARCH_SUBTITLES, Option.PICK_SUBTITLES})
_RELEASE_OPTIONS = frozenset({Option.REPLACE_FILE, Option.PICK_RELEASE, Option.SEARCH})

_NEEDS_TITLE = frozenset(
    {
        Option.IMPORT,
        Option.OTHER_RELEASE,
        Option.SEARCH,
        Option.REPLACE_FILE,
        Option.PICK_RELEASE,
        Option.SEARCH_SUBTITLES,
        Option.PICK_SUBTITLES,
    }
)
"""Options that need to know the film or series in Radarr or Sonarr (``item_id``)."""


def options_for(kind: ProblemKind, data: Mapping[str, Any]) -> tuple[Option, ...]:
    """The options of one intervention, in the order a page shows them.

    ``data`` is the intervention's: a download Radarr or Sonarr cannot match has no film to
    import it as, a series has no subtitles to pick by hand (that goes per episode, in Bazarr),
    a service problem has an option only if it is about a connection or an indexer. A report
    about subtitles offers Bazarr's options, any other one Radarr's or Sonarr's; a whole
    series has no release to pick (that goes per season). Deleting the file and searching
    another goes for one film or one episode; there it takes the place of a plain search.
    """
    matched = data.get("item_id") is not None
    subtitles = data.get("issue_type") == "subtitles"
    found: list[Option] = []
    for option in _BY_KIND[kind]:
        if option in _NEEDS_TITLE and not matched:
            continue
        if kind is ProblemKind.REPORT:
            if option in _SUBTITLE_OPTIONS and not subtitles:
                continue
            if option in _RELEASE_OPTIONS and subtitles:
                continue
            if option is (Option.SEARCH if _one_file(data) else Option.REPLACE_FILE):
                continue
            whole_series = data.get("title_kind") == "series" and not data.get("seasons")
            if option is Option.PICK_RELEASE and whole_series:
                continue
        if option is Option.PICK_SUBTITLES and data.get("title_kind") != "movie":
            continue
        if option is Option.CHECK_SERVICE and data.get("subject") != "connection":
            continue
        if option is Option.TEST_INDEXER and data.get("subject") != "indexer":
            continue
        found.append(option)
    return tuple(found)


def _one_file(data: Mapping[str, Any]) -> bool:
    """A report about one file: a film that has one (``has_file``), or one episode. Whether the
    episode has a file is looked up when it is asked for (``Actions.replacement``)."""
    if data.get("title_kind") == "series":
        return data.get("season") is not None and data.get("episode") is not None
    return data.get("has_file") is True
