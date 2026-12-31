"""The contract of all service adapters and the registry that builds them."""

import sys
from dataclasses import FrozenInstanceError
from importlib.util import find_spec

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations import registry
from filmarr.integrations.base import ConnectionConfig, ServiceAdapter, ServiceKind
from filmarr.integrations.registry import (
    ADAPTER_MODULES,
    AdapterNotAvailableError,
    adapter_available,
    build_adapter,
)
from filmarr.logging import redact
from tests.integrations.fake_adapter import FakeRadarr

FAKE = "tests.integrations.fake_adapter"
API_KEY = "radarr-api-key-0123456789"


def config(kind: ServiceKind = ServiceKind.RADARR, **values: object) -> ConnectionConfig:
    defaults: dict[str, object] = {
        "id": 1,
        "kind": kind,
        "name": "Radarr 4K",
        "base_url": "http://radarr:7878",
        "api_key": SecretStr(API_KEY),
    }
    return ConnectionConfig(**{**defaults, **values})  # type: ignore[arg-type]


@pytest.fixture
def fake_radarr(monkeypatch: pytest.MonkeyPatch) -> None:
    """The kind ``radarr`` is served by the adapter of the tests."""
    monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.RADARR, FAKE)


def radarr_api(request: httpx.Request) -> httpx.Response:
    if request.headers.get("x-api-key") != API_KEY:
        return httpx.Response(401)
    assert request.url.path == "/api/v3/system/status"
    return httpx.Response(200, json={"version": "5.14.0", "instanceName": "Radarr 4K"})


# ------------------------------------------------------------------------- the contract


def test_the_nine_kinds_and_where_their_adapters_live() -> None:
    assert {kind.value: module for kind, module in ADAPTER_MODULES.items()} == {
        "radarr": "filmarr.integrations.managers.radarr",
        "sonarr": "filmarr.integrations.managers.sonarr",
        "seerr": "filmarr.integrations.portal.seerr",
        "jellyfin": "filmarr.integrations.mediaserver.jellyfin",
        "bazarr": "filmarr.integrations.subtitles.bazarr",
        "sabnzbd": "filmarr.integrations.download_clients.sabnzbd",
        "qbittorrent": "filmarr.integrations.download_clients.qbittorrent",
        "prowlarr": "filmarr.integrations.indexers.prowlarr",
        "tdarr": "filmarr.integrations.transcoder.tdarr",
    }
    assert set(ADAPTER_MODULES) == set(ServiceKind)


def test_a_connection_is_immutable_and_hides_its_secrets() -> None:
    connection = config(password=SecretStr("qbit-password-123"))

    with pytest.raises(FrozenInstanceError):
        connection.base_url = "http://elsewhere"  # type: ignore[misc]
    assert API_KEY not in repr(connection)
    assert "qbit-password-123" not in repr(connection)
    assert connection.options == {}


def test_links_for_people_prefer_the_public_address() -> None:
    assert config().link_url == "http://radarr:7878"
    assert config(base_url="http://radarr:7878/").link_url == "http://radarr:7878"
    assert config(public_url="https://radarr.example.org/").link_url == "https://radarr.example.org"
    assert config(public_url="").link_url == "http://radarr:7878"


# ------------------------------------------------------------------------- building


@pytest.mark.usefixtures("fake_radarr")
async def test_an_adapter_is_built_for_its_kind_and_answers() -> None:
    assert adapter_available(ServiceKind.RADARR)

    async with build_adapter(config(), transport=httpx.MockTransport(radarr_api)) as adapter:
        assert isinstance(adapter, FakeRadarr)
        assert adapter.kind is ServiceKind.RADARR
        status = await adapter.status()

    assert status.model_dump() == {
        "ok": True,
        "version": "5.14.0",
        "instance_name": "Radarr 4K",
        "message": "",
        "auth_failed": False,
    }
    assert adapter.closed, "leaving the block closes the connections of the adapter"


@pytest.mark.usefixtures("fake_radarr")
async def test_status_reports_problems_instead_of_raising() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    wrong_key = config(api_key=SecretStr("wrong-key-0123456789"))
    async with build_adapter(wrong_key, httpx.MockTransport(radarr_api)) as adapter:
        refused = await adapter.status()
    async with build_adapter(config(), httpx.MockTransport(down)) as adapter:
        unreachable = await adapter.status()

    assert (refused.ok, refused.message) == (False, "Radarr 4K: access denied (HTTP 401)")
    assert (unreachable.ok, unreachable.message) == (False, "Radarr 4K: not reachable")


@pytest.mark.usefixtures("fake_radarr")
def test_the_adapter_module_is_imported_only_when_an_adapter_is_built() -> None:
    saved = sys.modules.pop(FAKE)
    try:
        assert adapter_available(ServiceKind.RADARR)
        assert FAKE not in sys.modules

        adapter: ServiceAdapter = build_adapter(config())

        assert FAKE in sys.modules
        assert type(adapter).__name__ == "FakeRadarr"
    finally:
        sys.modules[FAKE] = saved


@pytest.mark.usefixtures("fake_radarr")
def test_credentials_of_a_built_adapter_are_masked_in_logs() -> None:
    build_adapter(
        config(
            api_key=SecretStr("key-only-this-test-knows"),
            password=SecretStr("pw-only-this-test-knows"),
        )
    )

    assert redact("GET /api?apikey=key-only-this-test-knows") == "GET /api?apikey=***"
    assert redact("login with pw-only-this-test-knows") == "login with ***"


# ------------------------------------------------------------------- not there (yet)


@pytest.mark.parametrize("kind", list(ServiceKind))
def test_a_kind_without_its_adapter_says_so(kind: ServiceKind) -> None:
    # Adapters arrive one by one. Whatever is missing must fail in this one, clear way, so the
    # page "Verbindungen" can say "adapter follows" instead of breaking.
    if find_spec("filmarr.integrations." + ADAPTER_MODULES[kind].split(".")[2]) is not None:
        pytest.skip(f"the package of the {kind.value} adapter has arrived")

    assert not adapter_available(kind)
    with pytest.raises(AdapterNotAvailableError) as caught:
        build_adapter(config(kind))

    assert caught.value.kind is kind
    assert str(caught.value) == f"no adapter for {kind.value} in this version of Filmarr"


@pytest.mark.parametrize(
    "module",
    [
        # Neither the package nor the module exists.
        "filmarr.integrations.no_such_package.radarr",
        # The package exists (another adapter of it has arrived), the module does not.
        "tests.integrations.no_such_module",
    ],
)
def test_a_missing_module_is_not_available(monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.SONARR, module)

    assert not adapter_available(ServiceKind.SONARR)
    with pytest.raises(AdapterNotAvailableError):
        build_adapter(config(ServiceKind.SONARR))


def test_a_module_without_build_is_a_mistake_of_the_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.BAZARR, "tests.integrations.test_http")

    with pytest.raises(TypeError, match="offers no build"):
        build_adapter(config(ServiceKind.BAZARR))


def test_the_registry_itself_imports_no_adapter() -> None:
    assert not [
        name
        for name in vars(registry)
        if name in {"radarr", "sonarr", "seerr", "jellyfin", "bazarr", "sabnzbd", "prowlarr"}
    ]
