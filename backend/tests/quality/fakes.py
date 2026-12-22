"""Radarr, Sonarr, Bazarr and Seerr as plain objects for the quality rules.

``FakeArr`` keeps custom formats and profiles the way the services do: a format or profile with
the same name is updated, and one that is equal already is reported as unchanged.
"""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, cast

from pydantic import SecretStr

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
)
from filmarr.integrations.managers.base import (
    CustomFormat,
    CustomFormatDraft,
    Language,
    Movie,
    MovieManager,
    ProfileDraft,
    QualityOption,
    QualityProfile,
    Saved,
    Series,
    SeriesManager,
)
from filmarr.integrations.managers.profiles import schema_options
from filmarr.integrations.portal.base import PortalServer, RequestPortal
from filmarr.integrations.subtitles.base import (
    LanguageProfile,
    LanguageProfileDraft,
    LanguageProfileItem,
    SavedProfile,
    SubtitleLanguage,
    SubtitleManager,
)
from tests.integrations.managers.support import fixture

LANGUAGES = [
    Language(id=-1, name="Any"),
    Language(id=-2, name="Original"),
    Language(id=1, name="English"),
    Language(id=4, name="German"),
]


@dataclass
class FakeArr:
    """Radarr or Sonarr."""

    kind: ServiceKind
    other_profiles: dict[int, str] = field(default_factory=lambda: {1: "Any", 2: "HD-1080p"})
    """Profiles of the person, with their numbers. They are never touched."""
    others: dict[str, CustomFormatDraft | None] = field(default_factory=dict)
    """Custom formats of the person (name -> None): never touched."""
    titles: list[Movie | Series] = field(default_factory=list)
    calls: list[tuple[str, Any]] = field(default_factory=list)
    down: bool = False
    fail_move_after: int | None = None
    """``set_quality_profile`` fails from the call after this many succeeded ones."""
    gate: asyncio.Event | None = None
    """``save_quality_profile`` stops here until the test opens the gate."""
    entered: asyncio.Event = field(default_factory=asyncio.Event)
    _formats: dict[int, CustomFormatDraft | None] = field(default_factory=dict)
    _names: dict[int, str] = field(default_factory=dict)
    _profiles: dict[int, ProfileDraft] = field(default_factory=dict)
    _profile_names: dict[int, str] = field(default_factory=dict)
    _next: int = 100

    def __post_init__(self) -> None:
        for name, draft in self.others.items():
            self._add_format(name, draft)
        self._profile_names.update(self.other_profiles)

    def _add_format(self, name: str, draft: CustomFormatDraft | None) -> int:
        self._next += 1
        self._formats[self._next] = draft
        self._names[self._next] = name
        return self._next

    @property
    def ours(self) -> ProfileDraft | None:
        return next(iter(self._profiles.values()), None)

    @property
    def our_id(self) -> int | None:
        return next(iter(self._profiles), None)

    def format_names(self) -> set[str]:
        return set(self._names.values())

    def profile_names(self) -> dict[int, str]:
        return dict(self._profile_names)

    # ------------------------------------------------------------------- what is asked

    async def quality_options(self) -> list[QualityOption]:
        return schema_options(fixture(self.kind, "qualityprofile_schema"))

    async def languages(self) -> list[Language]:
        return list(LANGUAGES)

    async def custom_formats(self) -> list[CustomFormat]:
        return [CustomFormat(id=number, name=name) for number, name in self._names.items()]

    async def save_custom_format(self, draft: CustomFormatDraft) -> Saved:
        number = next((n for n, name in self._names.items() if name == draft.name), None)
        if number is None:
            number = self._add_format(draft.name, draft)
            self.calls.append(("create_format", draft.name))
            return Saved(id=number, created=True, changed=True)
        if self._formats[number] == draft:
            return Saved(id=number, created=False, changed=False)
        self._formats[number] = draft
        self.calls.append(("update_format", draft.name))
        return Saved(id=number, created=False, changed=True)

    async def delete_custom_format(self, format_id: int) -> None:
        self.calls.append(("delete_format", self._names[format_id]))
        del self._formats[format_id]
        del self._names[format_id]

    async def quality_profiles(self) -> list[QualityProfile]:
        return [
            QualityProfile(id=number, name=name) for number, name in self._profile_names.items()
        ]

    async def save_quality_profile(self, draft: ProfileDraft) -> Saved:
        if self.gate is not None:
            self.entered.set()
            await self.gate.wait()
        number = next((n for n, name in self._profile_names.items() if name == draft.name), None)
        if number is None:
            number = max(self._profile_names, default=0) + 1
            self._profile_names[number] = draft.name
            self._profiles[number] = draft
            self.calls.append(("create_profile", draft.name))
            return Saved(id=number, created=True, changed=True)
        if self._profiles.get(number) == draft:
            return Saved(id=number, created=False, changed=False)
        self._profiles[number] = draft
        self.calls.append(("update_profile", draft.name))
        return Saved(id=number, created=False, changed=True)

    async def movies(self) -> list[Movie]:
        return [title for title in self.titles if isinstance(title, Movie)]

    async def all_series(self) -> list[Series]:
        return [title for title in self.titles if isinstance(title, Series)]

    async def set_quality_profile(self, ids: Sequence[int], profile_id: int) -> None:
        if not ids:
            raise ValueError("no title")
        if (
            self.fail_move_after is not None
            and len(self.made("set_profile")) >= self.fail_move_after
        ):
            raise IntegrationResponseError(
                f"{self.kind.value.capitalize()}: server error", status_code=500
            )
        self.calls.append(("set_profile", (list(ids), profile_id)))
        self.titles = [
            title.model_copy(update={"quality_profile_id": profile_id})
            if title.id in ids
            else title
            for title in self.titles
        ]

    def made(self, call: str) -> list[Any]:
        return [args for name, args in self.calls if name == call]


@dataclass
class FakeBazarr:
    profiles: dict[int, tuple[str, LanguageProfileDraft | None]] = field(
        default_factory=lambda: {1: ("Deutsch und Englisch", None)}
    )
    default: int | None = None
    movies: dict[int, int | None] = field(default_factory=dict)
    series: dict[int, int | None] = field(default_factory=dict)
    calls: list[tuple[str, Any]] = field(default_factory=list)
    down: bool = False
    fail_assign_after: int | None = None
    """``assign_*_profile`` fails from the call after this many succeeded ones."""

    def _assigning(self) -> None:
        done = len(self.made("assign_movies")) + len(self.made("assign_series"))
        if self.fail_assign_after is not None and done >= self.fail_assign_after:
            raise IntegrationResponseError("Bazarr: server error", status_code=500)

    async def save_language_profile(self, draft: LanguageProfileDraft) -> SavedProfile:
        number = next((n for n, (name, _) in self.profiles.items() if name == draft.name), None)
        if number is None:
            number = max(self.profiles, default=0) + 1
            self.profiles[number] = (draft.name, draft)
            self.calls.append(("create_profile", draft))
            return SavedProfile(id=number, created=True, changed=True)
        if self.profiles[number][1] == draft:
            return SavedProfile(id=number, created=False, changed=False)
        self.profiles[number] = (draft.name, draft)
        self.calls.append(("update_profile", draft))
        return SavedProfile(id=number, created=False, changed=True)

    async def set_default_language_profile(self, profile_id: int) -> bool:
        if self.default == profile_id:
            return False
        self.default = profile_id
        self.calls.append(("default", profile_id))
        return True

    async def language_profiles(self) -> tuple[LanguageProfile, ...]:
        return tuple(
            LanguageProfile(
                id=number,
                name=name,
                items=tuple(
                    LanguageProfileItem(id=index, language=SubtitleLanguage(code=entry.code))
                    for index, entry in enumerate(draft.entries, start=1)
                )
                if draft
                else (),
            )
            for number, (name, draft) in self.profiles.items()
        )

    async def movie_profiles(self) -> dict[int, int | None]:
        return dict(self.movies)

    async def series_profiles(self) -> dict[int, int | None]:
        return dict(self.series)

    async def assign_movie_profile(self, radarr_ids: Sequence[int], profile_id: int) -> None:
        self._assigning()
        self.calls.append(("assign_movies", (list(radarr_ids), profile_id)))
        for number in radarr_ids:
            self.movies[number] = profile_id

    async def assign_series_profile(self, sonarr_ids: Sequence[int], profile_id: int) -> None:
        self._assigning()
        self.calls.append(("assign_series", (list(sonarr_ids), profile_id)))
        for number in sonarr_ids:
            self.series[number] = profile_id

    def made(self, call: str) -> list[Any]:
        return [args for name, args in self.calls if name == call]


@dataclass
class FakeSeerr:
    servers: list[PortalServer] = field(default_factory=list)
    down: bool = False

    async def list_servers(self) -> list[PortalServer]:
        if self.down:
            raise IntegrationUnavailableError("Seerr: not reachable")
        return list(self.servers)


def server(kind: ServiceKind, profile_id: int | None, **values: Any) -> PortalServer:
    return PortalServer(
        **{
            "id": 0,
            "kind": kind,
            "name": kind.value.capitalize(),
            "is_default": True,
            "base_url": f"http://{kind.value}",
            "default_profile_id": profile_id,
            **values,
        }
    )


def config(kind: ServiceKind) -> ConnectionConfig:
    return ConnectionConfig(
        id={ServiceKind.RADARR: 1, ServiceKind.SONARR: 2, ServiceKind.BAZARR: 3}.get(kind, 4),
        kind=kind,
        name=kind.value.capitalize(),
        base_url=f"http://{kind.value}",
        api_key=SecretStr("not-a-real-key"),
    )


@dataclass
class FakeServices:
    """What ``Connections`` is to the quality rules."""

    radarr_fake: FakeArr = field(default_factory=lambda: FakeArr(ServiceKind.RADARR))
    sonarr_fake: FakeArr = field(default_factory=lambda: FakeArr(ServiceKind.SONARR))
    bazarr_fake: FakeBazarr = field(default_factory=FakeBazarr)
    seerr_fake: FakeSeerr = field(default_factory=FakeSeerr)
    missing: set[ServiceKind] = field(default_factory=set)
    unreadable: set[ServiceKind] = field(default_factory=set)
    """Services whose stored credentials cannot be decrypted."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        if kind in self.unreadable:
            raise UnreadableCredentialsError(kind.value.capitalize())
        return None if kind in self.missing else config(kind)

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]:
        return self._manager(self.radarr_fake)

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]:
        return self._manager(self.sonarr_fake)

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]:
        @asynccontextmanager
        async def manager() -> AsyncIterator[SubtitleManager]:
            if self.bazarr_fake.down:
                raise IntegrationUnavailableError("Bazarr: not reachable")
            yield cast(SubtitleManager, self.bazarr_fake)

        return manager()

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]:
        return _yield(cast(RequestPortal, self.seerr_fake))

    @staticmethod
    def _manager[T](fake: FakeArr) -> AbstractAsyncContextManager[T]:
        @asynccontextmanager
        async def manager() -> AsyncIterator[T]:
            if fake.down:
                raise IntegrationUnavailableError(f"{fake.kind.value.capitalize()}: not reachable")
            yield cast(T, fake)

        return manager()


@asynccontextmanager
async def _yield[T](value: T) -> AsyncIterator[T]:
    yield value
