"""Prowlarr adapter.

Written against the API of Prowlarr 1.x and 2.x (``/api/v1``, the key in the header
``X-Api-Key``, never in the address).

* ``system/status`` and ``health`` for Prowlarr itself.
* ``indexer`` lists the indexers, ``indexerstatus`` their blocks. After a failure Prowlarr does
  not use an indexer for 1 minute, then 5, 15, 30 minutes, 1, 3, 6, 12 and 24 hours, one step
  more per failure in a row. A successful search or test ends the series.
* Why an indexer failed is only in Prowlarr's log (``log``, warnings and errors). The adapter
  reads it only when an indexer is blocked, and takes the newest entry that names it.
* ``indexerstats`` counts queries, grabs and failures per indexer.
* ``indexer/test`` and ``indexer/testall`` let Prowlarr test indexers. A test that finds
  problems is answered with HTTP 400 and what Prowlarr found. ``integrations/http.py`` keeps
  only the status of such an answer, so the adapter notes its body on the way (an event hook of
  its own client).
* ``applications`` lists Radarr, Sonarr and the others. Whether Prowlarr reaches them is only in
  the health check (``ApplicationStatusCheck``).

Fields that hold secrets (API keys, passwords, cookies) come masked from Prowlarr and are never
read. A test sends the indexer back as Prowlarr gave it, masked fields included: Prowlarr then
uses what it has stored. Links in Prowlarr's messages are cut down to their host.
"""

import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from types import TracebackType
from typing import Any, ClassVar, Self
from urllib.parse import urlsplit, urlunsplit

import httpx

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.http import build_client, request
from filmarr.integrations.indexers.base import (
    ApplicationInfo,
    ApplicationSyncLevel,
    HealthLevel,
    HealthMessage,
    IndexerFailureKind,
    IndexerInfo,
    IndexerPrivacy,
    IndexerProtocol,
    IndexerStats,
    IndexerTestResult,
)
from filmarr.logging import redact, register_secret

API = "/api/v1"
TEST_TIMEOUT = httpx.Timeout(120.0, connect=10.0)
"""Testing an indexer waits for the indexer."""
TEST_ALL_TIMEOUT = httpx.Timeout(600.0, connect=10.0)
"""Prowlarr tests the indexers one after the other."""
LOG_ENTRIES = 100
"""Newest warnings and errors of Prowlarr's log that are searched for the reason of a block."""

_FAILURES = "filmarr.prowlarr.failures"
_TEXT_LIMIT = 300
_LINK = re.compile(r"\b(?:https?|ftp)://\S+", re.IGNORECASE)
_TRAILING = ".,;:!?)]}\"'"
_EXCEPTION = re.compile(r"(?:\[[^\]]*\]\s*)?[\w.`]+(?:Exception|Error)\b:?\s*(?P<detail>.*)")

_KINDS: tuple[tuple[re.Pattern[str], IndexerFailureKind], ...] = (
    (
        re.compile(r"IndexerAuthException|Invalid Credentials|Unauthori[sz]ed|\b401\b", re.I),
        IndexerFailureKind.AUTH,
    ),
    (
        re.compile(r"TooManyRequests|RequestLimitReached|Limit reached|\b429\b", re.I),
        IndexerFailureKind.RATE_LIMIT,
    ),
    (re.compile(r"Cloudflare|captcha|DDoS", re.I), IndexerFailureKind.PROTECTION),
    (
        re.compile(
            r"unavailable|Unable to connect|timed out|timeout|NameResolution|ConnectFailure"
            r"|No such host|refused|\b50[234]\b",
            re.I,
        ),
        IndexerFailureKind.UNREACHABLE,
    ),
)
"""How Prowlarr words a failure, by the class of its error and its message."""

_APPLICATION_CHECKS = frozenset({"ApplicationStatusCheck", "ApplicationLongTermStatusCheck"})


class Prowlarr:
    """``IndexerManager`` for Prowlarr."""

    kind: ClassVar[ServiceKind] = ServiceKind.PROWLARR

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self._system = config.name or "Prowlarr"
        api_key = config.api_key.get_secret_value() if config.api_key else ""
        register_secret(api_key)
        headers = {"X-Api-Key": api_key} if api_key else {}
        self._client = build_client(config.base_url, headers=headers, transport=transport)
        self._client.event_hooks = {"response": [_note_failures]}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    # --- ServiceAdapter ---------------------------------------------------------------------

    async def status(self) -> ServiceStatus:
        try:
            payload = await self._json("GET", "/system/status")
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        info = payload if isinstance(payload, dict) else {}
        app = _text(info.get("appName"))
        version = _text(info.get("version")) or None
        if app.lower() != "prowlarr":
            # Lidarr and Readarr answer on the same path.
            other = f" (it is {app})" if app else ""
            return ServiceStatus(
                ok=False,
                version=version,
                message=f"{self._system}: the address answers, but it is not Prowlarr{other}",
            )
        return ServiceStatus(
            ok=True, version=version, instance_name=_text(info.get("instanceName")) or None
        )

    # --- IndexerManager ---------------------------------------------------------------------

    async def health(self) -> list[HealthMessage]:
        return [_health(entry) for entry in await self._list("/health", "health")]

    async def indexers(self) -> list[IndexerInfo]:
        entries = await self._list("/indexer", "indexer list")
        statuses = await self._statuses()
        now = _now()
        found = [
            _indexer(entry, statuses.get(_whole(entry.get("id")) or 0), now)
            for entry in entries
            if _whole(entry.get("id")) is not None
        ]
        if entries and not found:
            raise self._unexpected("indexer list")
        if not any(indexer.blocked for indexer in found):
            return found
        reasons = await self._reasons(found)
        return [
            indexer.model_copy(
                update={
                    "failure_kind": reasons[indexer.id][0],
                    "failure_message": reasons[indexer.id][1],
                }
            )
            if indexer.blocked and indexer.id in reasons
            else indexer
            for indexer in found
        ]

    async def stats(
        self, *, since: datetime | None = None, until: datetime | None = None
    ) -> list[IndexerStats]:
        params = {}
        if since is not None:
            params["startDate"] = _iso(since)
        if until is not None:
            params["endDate"] = _iso(until)
        payload = await self._json("GET", "/indexerstats", params=params)
        entries = payload.get("indexers") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            raise self._unexpected("indexer stats")
        found = [
            stats
            for entry in entries
            if isinstance(entry, dict) and (stats := _stats(entry)) is not None
        ]
        if entries and not found:
            raise self._unexpected("indexer stats")
        return found

    async def test_indexer(self, indexer_id: int) -> IndexerTestResult | None:
        try:
            # The test wants the whole indexer, as the button in Prowlarr sends it.
            resource = await self._json("GET", f"/indexer/{int(indexer_id)}")
        except IntegrationResponseError as exc:
            if exc.status_code == 404:
                return None
            raise
        if not isinstance(resource, dict) or _whole(resource.get("id")) != indexer_id:
            raise self._unexpected("indexer")
        passed, failures = await self._test("/indexer/test", resource, TEST_TIMEOUT, read=False)
        return _test_result(indexer_id, None if passed else failures, passed=passed)

    async def test_all_indexers(self) -> list[IndexerTestResult]:
        passed, payload = await self._test("/indexer/testall", None, TEST_ALL_TIMEOUT, read=True)
        if not isinstance(payload, list):
            if passed:
                raise self._unexpected("indexer tests")
            raise IntegrationResponseError(
                f"{self._system}: the test failed (HTTP 400)", status_code=400
            )
        results = []
        for entry in payload:
            indexer_id = _whole(entry.get("id")) if isinstance(entry, dict) else None
            if indexer_id is not None:
                failures = entry.get("validationFailures")
                results.append(_test_result(indexer_id, failures, passed=passed or not failures))
        return results

    async def applications(self) -> list[ApplicationInfo]:
        entries = await self._list("/applications", "applications")
        found = [app for entry in entries if (app := _application(entry)) is not None]
        if entries and not found:
            raise self._unexpected("applications")
        if not found:
            return []
        problems = [
            message.message
            for message in await self.health()
            if message.source in _APPLICATION_CHECKS
        ]
        return [
            app.model_copy(update={"unavailable": True}) if _unavailable(app, problems) else app
            for app in found
        ]

    # --- internals --------------------------------------------------------------------------

    async def _statuses(self) -> dict[int, Mapping[str, Any]]:
        """The blocks by indexer. Prowlarr also puts them into the indexer list, but not every
        version does."""
        try:
            entries = await self._list("/indexerstatus", "indexer status")
        except IntegrationResponseError:
            return {}
        return {
            indexer_id: entry
            for entry in entries
            if (indexer_id := _whole(entry.get("indexerId"))) is not None
        }

    async def _reasons(
        self, indexers: list[IndexerInfo]
    ) -> dict[int, tuple[IndexerFailureKind, str]]:
        """Why the indexers failed, as far as the newest entries of Prowlarr's log say. A log
        that cannot be read leaves the reasons out, it breaks nothing."""
        params = {
            "page": "1",
            "pageSize": str(LOG_ENTRIES),
            "sortKey": "time",
            "sortDirection": "descending",
            "level": "warn",
        }
        try:
            payload = await self._json("GET", "/log", params=params)
        except IntegrationError:
            return {}
        records = payload.get("records") if isinstance(payload, dict) else None
        return failure_reasons(records if isinstance(records, list) else [], indexers)

    async def _test(
        self, path: str, body: object, wait: httpx.Timeout, *, read: bool
    ) -> tuple[bool, object]:
        """Whether Prowlarr found no problem, and what it answered: with a problem always, else
        only if ``read``."""
        notes: list[object] = []
        options: dict[str, Any] = {"timeout": wait, "extensions": {_FAILURES: notes}}
        if body is not None:
            options["json"] = body
        try:
            response = await self._call("POST", path, **options)
        except IntegrationResponseError as exc:
            if exc.status_code != 400:
                raise
            return False, notes[0] if notes else None
        if not read:
            return True, None
        try:
            return True, response.json()
        except ValueError as exc:
            raise IntegrationResponseError(
                f"{self._system}: response is not valid JSON", status_code=response.status_code
            ) from exc

    async def _list(self, path: str, what: str) -> list[Mapping[str, Any]]:
        payload = await self._json("GET", path)
        if not isinstance(payload, list):
            raise self._unexpected(what)
        return [entry for entry in payload if isinstance(entry, dict)]

    async def _json(self, method: str, path: str, **options: Any) -> Any:
        response = await self._call(method, path, **options)
        try:
            return response.json()
        except ValueError as exc:
            raise IntegrationResponseError(
                f"{self._system}: response is not valid JSON", status_code=response.status_code
            ) from exc

    async def _call(self, method: str, path: str, **options: Any) -> httpx.Response:
        return await request(self._client, method, f"{API}{path}", system=self._system, **options)

    def _unexpected(self, what: str) -> IntegrationResponseError:
        return IntegrationResponseError(f"{self._system}: unexpected answer ({what})")


def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> Prowlarr:
    return Prowlarr(config, transport=transport)


async def _note_failures(response: httpx.Response) -> None:
    """Keeps the body of an answer to a test that found problems (HTTP 400)."""
    notes = response.request.extensions.get(_FAILURES)
    if isinstance(notes, list) and response.status_code == 400:
        await response.aread()
        try:
            notes.append(response.json())
        except ValueError:
            notes.append(None)


def failure_reasons(
    records: Iterable[object], indexers: Iterable[IndexerInfo]
) -> dict[int, tuple[IndexerFailureKind, str]]:
    """The newest failure of each indexer in entries of Prowlarr's log, newest first.

    Prowlarr names the indexer in the message ("Invalid Credentials for <name> ...", "Request
    Limit reached for <name>. ..."). If several names fit ("Demo" and "Demo VIP"), the longest
    one wins.
    """
    names = [
        (re.compile(rf"(?<![\w-]){re.escape(indexer.name)}(?![\w-])"), indexer.id)
        for indexer in sorted(indexers, key=lambda indexer: -len(indexer.name))
        if indexer.name
    ]
    found: dict[int, tuple[IndexerFailureKind, str]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        message = _text(record.get("message"))
        indexer_id = next((found_id for name, found_id in names if name.search(message)), None)
        if indexer_id is not None and indexer_id not in found:
            found[indexer_id] = _reason(record)
    return found


# --- what Prowlarr says, as Filmarr's types --------------------------------------------------


def _health(entry: Mapping[str, Any]) -> HealthMessage:
    return HealthMessage(
        source=_text(entry.get("source")),
        level=_word(HealthLevel, entry.get("type")) or HealthLevel.WARNING,
        message=_clean(entry.get("message")),
        wiki_url=_text(entry.get("wikiUrl")) or None,
    )


def _indexer(
    entry: Mapping[str, Any], status: Mapping[str, Any] | None, now: datetime
) -> IndexerInfo:
    indexer_id = _whole(entry.get("id")) or 0
    if status is None:
        embedded = entry.get("status")
        status = embedded if isinstance(embedded, dict) else {}
    till = _moment(status.get("disabledTill"))
    return IndexerInfo(
        id=indexer_id,
        name=_text(entry.get("name")) or f"Indexer {indexer_id}",
        protocol=_word(IndexerProtocol, entry.get("protocol")) or IndexerProtocol.UNKNOWN,
        privacy=_word(IndexerPrivacy, entry.get("privacy")),
        enabled=entry.get("enable") is not False,
        priority=_whole(entry.get("priority")),
        definition=_text(entry.get("definitionName")) or None,
        added_at=_moment(entry.get("added")),
        disabled_till=till if till is not None and till > now else None,
        first_failure_at=_moment(status.get("initialFailure")),
        last_failure_at=_moment(status.get("mostRecentFailure")),
    )


def _reason(record: Mapping[str, Any]) -> tuple[IndexerFailureKind, str]:
    message = _clean(record.get("message"))
    detail = _exception_detail(record.get("exception"))
    if detail and detail not in message:
        message = f"{message}: {detail}" if message else detail
    evidence = " ".join(_text(record.get(key)) for key in ("message", "exceptionType", "exception"))
    kind = next(
        (kind for pattern, kind in _KINDS if pattern.search(evidence)), IndexerFailureKind.OTHER
    )
    return kind, message[:_TEXT_LIMIT]


def _exception_detail(value: object) -> str:
    """What the first line of an exception says after the name of its class."""
    lines = _text(value).splitlines()
    if not lines:
        return ""
    first = lines[0].strip()
    match = _EXCEPTION.fullmatch(first)
    return _clean(match.group("detail") if match else first)


def _stats(entry: Mapping[str, Any]) -> IndexerStats | None:
    indexer_id = _whole(entry.get("indexerId"))
    if indexer_id is None:
        return None

    def count(key: str) -> int:
        return _whole(entry.get(key)) or 0

    return IndexerStats(
        indexer_id=indexer_id,
        indexer_name=_text(entry.get("indexerName")) or f"Indexer {indexer_id}",
        queries=count("numberOfQueries"),
        failed_queries=count("numberOfFailedQueries"),
        rss_queries=count("numberOfRssQueries"),
        failed_rss_queries=count("numberOfFailedRssQueries"),
        auth_queries=count("numberOfAuthQueries"),
        failed_auth_queries=count("numberOfFailedAuthQueries"),
        grabs=count("numberOfGrabs"),
        failed_grabs=count("numberOfFailedGrabs"),
        average_response_time=_milliseconds(entry.get("averageResponseTime")),
        average_grab_response_time=_milliseconds(entry.get("averageGrabResponseTime")),
    )


def _test_result(indexer_id: int, failures: object, *, passed: bool) -> IndexerTestResult:
    """What a test found. Only errors fail it, warnings are passed on as messages."""
    if isinstance(failures, dict):
        failures = [failures]
    items = (
        [item for item in failures if isinstance(item, dict)] if isinstance(failures, list) else []
    )
    messages: list[str] = []
    errors = 0
    for item in items:
        warning = item.get("isWarning") is True or _text(item.get("severity")).lower() in (
            "warning",
            "info",
        )
        errors += 0 if warning else 1
        text = _clean(item.get("errorMessage") or item.get("message"))
        if text and text not in messages:
            messages.append(text)
    ok = passed or (bool(items) and errors == 0)
    if not ok and not messages:
        messages.append("Prowlarr reports the test as failed without saying why")
    return IndexerTestResult(indexer_id=indexer_id, ok=ok, messages=tuple(messages))


def _application(entry: Mapping[str, Any]) -> ApplicationInfo | None:
    app_id = _whole(entry.get("id"))
    if app_id is None:
        return None
    fields = {
        _text(field.get("name")): field.get("value")
        for field in entry.get("fields") or []
        if isinstance(field, dict)
    }
    return ApplicationInfo(
        id=app_id,
        name=_text(entry.get("name")) or f"Application {app_id}",
        implementation=_text(entry.get("implementation")) or _text(entry.get("implementationName")),
        sync_level=_word(ApplicationSyncLevel, entry.get("syncLevel")),
        # Only the address. The API key of the application is never read.
        base_url=_address(fields.get("baseUrl")),
    )


def _unavailable(app: ApplicationInfo, problems: Iterable[str]) -> bool:
    """Whether a health message of Prowlarr says it cannot reach ``app``.

    The messages end with the names after a colon ("Applications unavailable due to failures:
    Radarr, Sonarr"), in any language. Without a colon they mean every application that syncs.
    """
    for message in problems:
        _, colon, names = message.rpartition(":")
        if not colon:
            if app.sync_level is not ApplicationSyncLevel.DISABLED:
                return True
            continue
        if app.name in (name.strip() for name in names.split(",")):
            return True
    return False


# --- small readers ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _whole(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _word[E: StrEnum](enum: type[E], value: object) -> E | None:
    wanted = _text(value).lower()
    return next((member for member in enum if member.value.lower() == wanted), None)


def _moment(value: object) -> datetime | None:
    """An ISO 8601 time. Prowlarr writes the year 1 where it has none."""
    text = _text(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    parsed = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    return parsed if parsed.year > 1970 else None


def _milliseconds(value: object) -> timedelta | None:
    number = _whole(value)
    return timedelta(milliseconds=number) if number is not None and number > 0 else None


def _iso(value: datetime) -> str:
    moment = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _address(value: object) -> str | None:
    """An address without user name and password."""
    text = _text(value)
    if not text:
        return None
    try:
        parts = urlsplit(text)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if not parts.scheme or not host:
        return None
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _clean(value: object) -> str:
    """Prowlarr's words for people: links cut down to their host, no known secret, bounded."""
    text = " ".join(_LINK.sub(_host_only, _text(value)).split())
    return redact(text)[:_TEXT_LIMIT]


def _host_only(match: re.Match[str]) -> str:
    link = match.group(0)
    tail = ""
    while link and link[-1] in _TRAILING:
        link, tail = link[:-1], link[-1] + tail
    try:
        parts = urlsplit(link)
        host = parts.hostname
    except ValueError:
        return f"[link]{tail}"
    return f"{parts.scheme}://{host}{tail}" if host else f"[link]{tail}"
