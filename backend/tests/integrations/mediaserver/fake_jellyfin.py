"""A Jellyfin for tests: answers from the files in ``fixtures/`` and remembers every request.

The files were written by hand after Jellyfin's API description (version 12.4.0), with invented
ids, accounts and paths. Nothing in them was recorded from a real server. The fake does what
the adapter relies on: it filters, sorts and pages ``GET /Items`` by the parameters it is given
and leaves out what ``fields`` did not ask for. Where the description says nothing, it follows
what is written under "Für den Probebetrieb offen" in ``docs/jellyfin.md``.

A test of another package can use it the same way::

    fake = FakeJellyfin()
    server = jellyfin.build(connection, transport=httpx.MockTransport(fake))
"""

import json
import re
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

import httpx

FIXTURES = Path(__file__).parent / "fixtures"

API_KEY = "jellyfin-api-key-0123456789"
SERVER_ID = "5e7fe7000000000000000000000000aa"

LIBRARY_MOVIES = "11b00000000000000000000000000001"
LIBRARY_SERIES = "11b00000000000000000000000000002"
LIBRARY_MIXED = "11b00000000000000000000000000003"
LIBRARY_MUSIC = "11b00000000000000000000000000004"
LIBRARY_PODCASTS = "11b00000000000000000000000000005"

MOVIE_DUNE_2 = "f1000000000000000000000000000001"
MOVIE_OPPENHEIMER = "f1000000000000000000000000000002"
MOVIE_DAS_BOOT = "f1000000000000000000000000000003"
MOVIE_HOLIDAY = "f1000000000000000000000000000004"
MOVIE_DUNE_2_COPY = "f1000000000000000000000000000005"
"""The same film a second time, in the mixed library."""
MOVIE_DUNE = "f1000000000000000000000000000006"

SERIES_SEVERANCE = "5e000000000000000000000000000001"
SERIES_DARK = "5e000000000000000000000000000002"

EPISODE_SEVERANCE_SPECIAL = "e9000000000000000000000000000001"
EPISODE_SEVERANCE_S01E01 = "e9000000000000000000000000000101"
EPISODE_SEVERANCE_S01E02 = "e9000000000000000000000000000102"
EPISODE_SEVERANCE_S01E03 = "e9000000000000000000000000000103"
"""One file with the episodes 3 and 4."""
EPISODE_SEVERANCE_S02E01 = "e9000000000000000000000000000201"
"""Known from the metadata only: Jellyfin has no file for it."""
EPISODE_DARK_S01E01 = "e9000000000000000000000000001101"

USER_MARA = "a5e00000000000000000000000000001"
USER_JONAS = "a5e00000000000000000000000000002"
USER_FORMER = "a5e00000000000000000000000000003"
USER_NEW = "a5e00000000000000000000000000004"

UNKNOWN_ID = "dead0000000000000000000000000000"
"""Has the shape of an id, but the fake has nothing under it."""

_ON_REQUEST = ("ProviderIds", "DateCreated", "Path", "MediaSources")
"""Jellyfin sends these only if ``fields`` names them."""
_EPISODES = re.compile(r"/Shows/([^/]+)/Episodes")
_REFRESH = re.compile(r"/Items/([^/]+)/Refresh")

type Json = dict[str, Any]


def load(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value)


class FakeJellyfin:
    """Pass it to ``httpx.MockTransport``. Change its lists to change what Jellyfin "has"."""

    def __init__(self, *, api_key: str = API_KEY, prefix: str = "") -> None:
        self.api_key = api_key
        self.prefix = prefix
        """Path in front of the API, for a Jellyfin that is reached below a sub-path."""
        self.requests: list[httpx.Request] = []
        self.overrides: dict[tuple[str, str], httpx.Response] = {}
        """Fixed answers by method and path, for what the fake does not play by itself."""
        self.forgets_unknown_accounts = False
        """Answer for nobody instead of with HTTP 404 if ``userId`` is not known."""
        self.pages_episodes = True
        """``False``: ``/Shows/{id}/Episodes`` ignores ``startIndex`` and ``limit``."""

        self.system_info: Json = load("system_info")
        self.libraries: list[Json] = load("virtual_folders")
        self.items: list[Json] = [
            *load("items_movies")["Items"],
            *load("items_series")["Items"],
            *load("items_episodes")["Items"],
        ]
        self.users: list[Json] = load("users")
        self.user_data: dict[str, dict[str, Json]] = load("user_data")
        self.sessions: list[Json] = load("sessions")
        self.activity: list[Json] = load("activity_log")["Items"]
        self.collections: dict[str, list[str]] = {}
        """Collections by name, each with the ids of its films and series."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("authorization") != f'MediaBrowser Token="{self.api_key}"':
            return httpx.Response(401)
        path = request.url.path.removeprefix(self.prefix)
        route = (request.method, path)
        if route in self.overrides:
            return self.overrides[route]
        query = request.url.params
        match route:
            case ("GET", "/System/Info"):
                return httpx.Response(200, json=self.system_info)
            case ("GET", "/Library/VirtualFolders"):
                return httpx.Response(200, json=self.libraries)
            case ("GET", "/Items"):
                return self._items(query)
            case ("GET", "/Sessions"):
                return httpx.Response(200, json=self.sessions)
            case ("GET", "/Users"):
                return httpx.Response(200, json=self.users)
            case ("GET", "/System/ActivityLog/Entries"):
                return self._activity(query)
            case ("POST", "/Library/Refresh"):
                return httpx.Response(204)
        if request.method == "GET" and (found := _EPISODES.fullmatch(path)):
            return self._episodes(found[1], query)
        if request.method == "POST" and (found := _REFRESH.fullmatch(path)):
            return self._refresh(found[1])
        return httpx.Response(404)

    # ------------------------------------------------------------------ for the tests

    def queries(self, path: str, method: str = "GET") -> list[dict[str, str]]:
        """The parameters of every request to this path, oldest first."""
        return [
            dict(request.url.params)
            for request in self.requests
            if request.method == method and request.url.path == self.prefix + path
        ]

    def item(self, item_id: str) -> Json:
        return next(entry for entry in self.items if entry["Id"] == item_id)

    def remove(self, item_id: str) -> None:
        self.items = [entry for entry in self.items if entry["Id"] != item_id]

    # ----------------------------------------------------------------------- answers

    def _items(self, query: httpx.QueryParams) -> httpx.Response:
        user = query.get("userId")
        if user is not None and all(account["Id"] != user for account in self.users):
            if not self.forgets_unknown_accounts:
                return httpx.Response(404)
            user = None

        entries = self.items
        parent = query.get("parentId")
        ids = query.get("ids")
        if parent is not None:
            below = self._below(parent)
            if below is None:
                return httpx.Response(400)
            entries = below
        elif ids is None and query.get("recursive") != "true":
            # Without "recursive" Jellyfin answers with the libraries themselves.
            entries = []
        if ids is not None:
            entries = [entry for entry in entries if entry["Id"] in ids.split(",")]
        if kinds := query.get("includeItemTypes"):
            entries = [entry for entry in entries if entry["Type"] in kinds.split(",")]
        if query.get("isMissing") == "false":
            entries = [entry for entry in entries if entry["LocationType"] != "Virtual"]
        if term := query.get("searchTerm"):
            entries = [entry for entry in entries if term.casefold() in entry["Name"].casefold()]
        if query.get("isPlayed") == "true" and user is not None:
            entries = [entry for entry in entries if self._state(user, entry)["Played"]]
        if "IsResumable" in (query.get("filters") or "").split(",") and user is not None:
            entries = [
                entry
                for entry in entries
                if self._state(user, entry)["PlaybackPositionTicks"] > 0
                and not self._state(user, entry)["Played"]
            ]
        if self._collapses(query, user):
            entries = self._collapsed(entries)
        return self._page(self._sorted(entries, query, user), query, user)

    def _collapses(self, query: httpx.QueryParams, user: str | None) -> bool:
        """As Jellyfin 12.4: a listing without an account shows collections, not their films."""
        kinds = (query.get("includeItemTypes") or "").split(",")
        return (
            user is None
            and query.get("collapseBoxSetItems") != "false"
            and query.get("ids") is None
            and not query.get("searchTerm")
            and ("Movie" in kinds or "Series" in kinds)
        )

    def _collapsed(self, entries: list[Json]) -> list[Json]:
        for number, (name, members) in enumerate(self.collections.items(), start=1):
            inside = [entry for entry in entries if entry["Id"] in members]
            if not inside:
                continue
            entries = [entry for entry in entries if entry["Id"] not in members]
            entries.append(
                {
                    "Id": f"b0c5{number:028d}",
                    "Name": name,
                    "Type": "BoxSet",
                    "LocationType": "FileSystem",
                    "DateCreated": max(entry["DateCreated"] for entry in inside),
                }
            )
        return entries

    def _activity(self, query: httpx.QueryParams) -> httpx.Response:
        """The activity log, newest first, as Jellyfin returns it without ``sortBy``."""
        lines = sorted(self.activity, key=lambda line: str(line["Date"]), reverse=True)
        if since := query.get("minDate"):
            lines = [line for line in lines if _moment(line["Date"]) >= _moment(since)]
        if query.get("hasUserId") == "true":
            lines = [line for line in lines if (line.get("UserId") or "").strip("0-")]
        start = int(query.get("startIndex", "0"))
        limit = query.get("limit")
        page = lines[start:] if limit is None else lines[start : start + int(limit)]
        return httpx.Response(
            200, json={"Items": page, "TotalRecordCount": len(lines), "StartIndex": start}
        )

    def _episodes(self, series_id: str, query: httpx.QueryParams) -> httpx.Response:
        if all(entry["Id"] != series_id or entry["Type"] != "Series" for entry in self.items):
            return httpx.Response(404, text="Series not found")
        entries = [
            entry
            for entry in self.items
            if entry["Type"] == "Episode" and entry["SeriesId"] == series_id
        ]
        if query.get("isMissing") == "false":
            entries = [entry for entry in entries if entry["LocationType"] != "Virtual"]
        entries.sort(key=lambda entry: (entry["ParentIndexNumber"], entry["IndexNumber"]))
        if not self.pages_episodes:
            query = query.remove("startIndex").remove("limit")
        return self._page(entries, query.remove("enableTotalRecordCount"), None)

    def _refresh(self, item_id: str) -> httpx.Response:
        known = {entry["Id"] for entry in self.items}
        known |= {folder.get("ItemId") for folder in self.libraries}
        return httpx.Response(204 if item_id in known else 404)

    # ----------------------------------------------------------------------- helpers

    def _below(self, parent: str) -> list[Json] | None:
        """Everything in a library or in a series. ``None`` if there is no such parent."""
        for folder in self.libraries:
            if folder.get("ItemId") == parent:
                roots = tuple(f"{location}/" for location in folder["Locations"])
                return [entry for entry in self.items if self._path(entry).startswith(roots)]
        if any(entry["Id"] == parent for entry in self.items):
            return [entry for entry in self.items if entry.get("SeriesId") == parent]
        return None

    def _path(self, entry: Json) -> str:
        if "Path" in entry:
            return str(entry["Path"])
        # An episode without a file belongs where its series is.
        return str(self.item(entry["SeriesId"])["Path"]) + "/"

    def _present_episodes(self, series_id: str) -> list[Json]:
        return [
            entry
            for entry in self.items
            if entry.get("SeriesId") == series_id and entry["LocationType"] != "Virtual"
        ]

    def _state(self, user: str, entry: Json) -> Json:
        """``UserData`` as Jellyfin attaches it for an account: always there, also for "never"."""
        state: Json = {
            "PlaybackPositionTicks": 0,
            "PlayCount": 0,
            "IsFavorite": False,
            "Played": False,
            "Key": entry["Id"],
            "ItemId": entry["Id"],
        }
        if entry["Type"] == "Series":
            episodes = self._present_episodes(entry["Id"])
            unplayed = sum(1 for episode in episodes if not self._state(user, episode)["Played"])
            # Jellyfin calls a series played as soon as nothing is left to play, also an empty one.
            return state | {"UnplayedItemCount": unplayed, "Played": unplayed == 0}
        return state | self.user_data.get(user, {}).get(entry["Id"], {})

    def _sort_value(self, entry: Json, *, key: str, user: str | None) -> str:
        if key == "DateCreated":
            return str(entry["DateCreated"])
        if key == "DatePlayed":
            return str(self._state(user, entry).get("LastPlayedDate", "")) if user else ""
        return str(entry["Name"]).casefold()

    def _sorted(
        self, entries: list[Json], query: httpx.QueryParams, user: str | None
    ) -> list[Json]:
        keys = (query.get("sortBy") or "SortName").split(",")
        orders = (query.get("sortOrder") or "Ascending").split(",")
        for index in reversed(range(len(keys))):
            # A key without an order of its own takes the first one.
            order = orders[index] if index < len(orders) else orders[0]
            entries = sorted(
                entries,
                key=partial(self._sort_value, key=keys[index], user=user),
                reverse=order == "Descending",
            )
        return entries

    def _page(
        self, entries: list[Json], query: httpx.QueryParams, user: str | None
    ) -> httpx.Response:
        start = int(query.get("startIndex", "0"))
        limit = query.get("limit")
        page = entries[start:] if limit is None else entries[start : start + int(limit)]
        counted = query.get("enableTotalRecordCount") != "false"
        return httpx.Response(
            200,
            json={
                "Items": [self._dto(entry, query, user) for entry in page],
                "TotalRecordCount": len(entries) if counted else 0,
                "StartIndex": start,
            },
        )

    def _dto(self, entry: Json, query: httpx.QueryParams, user: str | None) -> Json:
        fields = (query.get("fields") or "").split(",")
        dto = {
            name: value
            for name, value in entry.items()
            if name not in _ON_REQUEST or name in fields
        }
        if user is not None and query.get("enableUserData") != "false":
            dto["UserData"] = self._state(user, entry)
            if entry["Type"] == "Series" and "RecursiveItemCount" in fields:
                dto["RecursiveItemCount"] = len(self._present_episodes(entry["Id"]))
        return dto
