"""The module boundaries of ``docs/architektur.md``, checked on the imports.

Many hands build Filmarr at the same time and each part merges on its own once the checks are
green. So the few rules that keep the parts apart are checked here instead of only being
written down:

- ``core`` knows neither FastAPI nor HTTP. It gets adapters passed in.
- Adapters (``integrations``) know neither the database nor the rest of Filmarr. They get
  what they need as arguments.
- Everybody else talks to adapters through the interfaces in ``base.py``. Only
  ``connections.py``, the channels of the notifications (``channels/``) and ``main.py`` build
  adapters.

If one of these tests stops you, the import is the thing to change, not the rule. If the rule
itself no longer fits, that is a change to ``docs/architektur.md`` and to this file in a pull
request that says so.
"""

import ast
from pathlib import Path

import filmarr

SOURCE = Path(filmarr.__file__).parent

WEB_AND_HTTP = {"fastapi", "starlette", "uvicorn", "httpx"}
DATABASE = {"sqlalchemy", "alembic", "aiosqlite"}

ADAPTERS_MAY_USE = ("filmarr.integrations", "filmarr.logging", "filmarr.core.types")
"""Besides the version number in ``filmarr`` itself."""

ADAPTER_BUILDERS = ("filmarr.connections", "filmarr.channels", "filmarr.main")
"""The modules (and packages) that may import a concrete adapter instead of an interface. The
channels of the notifications build theirs from their settings sections, not from connections:
each channel is a module of its own there, so a new one (Hermes) adds a file and nothing else."""


def _module_name(file: Path) -> str:
    parts = file.relative_to(SOURCE.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _modules() -> dict[str, Path]:
    return {_module_name(file): file for file in sorted(SOURCE.rglob("*.py"))}


MODULES = _modules()


def imports_of(module: str, source: str, *, is_package: bool = False) -> set[str]:
    """Every module that ``source`` imports, anywhere in the file, as an absolute name.

    ``from a.b import c`` counts as ``a.b.c`` if that is a module of Filmarr, else as ``a.b``.
    """
    package = module if is_package else module.rpartition(".")[0]
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                base = ".".join([*anchor, base] if base else anchor)
            for alias in node.names:
                submodule = f"{base}.{alias.name}"
                found.add(submodule if submodule in MODULES else base)
    return found


def _imports(module: str) -> set[str]:
    file = MODULES[module]
    return imports_of(module, file.read_text(encoding="utf-8"), is_package=file.stem == "__init__")


def _within(name: str, *packages: str) -> bool:
    return any(name == package or name.startswith(f"{package}.") for package in packages)


def _modules_of(package: str) -> list[str]:
    return [module for module in MODULES if _within(module, package)]


def _is_interface(name: str) -> bool:
    """``integrations/base.py`` and the ``base.py`` of each adapter package."""
    return name.rpartition(".")[2] == "base"


def _report(broken: list[tuple[str, str]], rule: str) -> str:
    lines = "\n".join(f"  {module} imports {imported}" for module, imported in broken)
    return f"{rule} (docs/architektur.md):\n{lines}"


def test_core_knows_neither_fastapi_nor_http() -> None:
    forbidden = (*sorted(WEB_AND_HTTP), "filmarr.api", "filmarr.main")

    broken = [
        (module, imported)
        for module in _modules_of("filmarr.core")
        for imported in sorted(_imports(module))
        if _within(imported, *forbidden)
    ]

    assert not broken, _report(broken, "core knows neither FastAPI nor HTTP")


def test_adapters_know_neither_the_database_nor_the_rest_of_filmarr() -> None:
    broken = [
        (module, imported)
        for module in _modules_of("filmarr.integrations")
        for imported in sorted(_imports(module))
        if _within(imported, *DATABASE, "fastapi", "starlette")
        or (
            _within(imported, "filmarr")
            and imported != "filmarr"
            and not _within(imported, *ADAPTERS_MAY_USE)
        )
    ]

    assert not broken, _report(
        broken, "adapters get what they need as arguments and know only core.types"
    )


def test_only_the_builders_import_a_concrete_adapter() -> None:
    broken = [
        (module, imported)
        for module in MODULES
        if not _within(module, "filmarr.integrations", *ADAPTER_BUILDERS)
        for imported in sorted(_imports(module))
        if _within(imported, "filmarr.integrations") and not _is_interface(imported)
    ]

    assert not broken, _report(
        broken,
        "outside integrations/ only the interfaces in base.py are used; adapters are built "
        "in connections.py (and the notification channels in channels/)",
    )


# ------------------------------------------------------------ the check checks something


def test_the_whole_package_is_looked_at() -> None:
    assert {"filmarr.main", "filmarr.core.auth.service", "filmarr.integrations.registry"} <= set(
        MODULES
    )
    assert len(_modules_of("filmarr.core")) > 10
    # The login is the one place where core uses adapters today, through their interfaces.
    assert "filmarr.integrations.identity.base" in _imports("filmarr.core.auth.service")
    assert "filmarr.integrations.identity.oidc" in _imports("filmarr.main") | _imports(
        "filmarr.integrations.identity"
    )


def test_imports_are_found_wherever_they_stand() -> None:
    source = """
import httpx
import sqlalchemy.ext.asyncio as sa_async
from typing import TYPE_CHECKING

from filmarr import __version__
from filmarr.integrations import base, registry
from filmarr.integrations.base import ServiceKind
from . import oidc
from .base import IdentityProvider
from ..http import build_client
from .. import http

if TYPE_CHECKING:
    from fastapi import FastAPI


def late() -> None:
    from filmarr.core.settings import SettingsStore
"""

    found = imports_of("filmarr.integrations.identity.probe", source)

    assert found == {
        "httpx",
        "sqlalchemy.ext.asyncio",
        "typing",
        "filmarr",
        "filmarr.integrations.base",
        "filmarr.integrations.registry",
        "filmarr.integrations.identity.oidc",
        "filmarr.integrations.identity.base",
        "filmarr.integrations.http",
        "fastapi",
        "filmarr.core.settings",
    }


def test_relative_imports_of_a_package_start_at_the_package() -> None:
    found = imports_of(
        "filmarr.integrations.identity", "from .oidc import OidcProvider\n", is_package=True
    )

    assert found == {"filmarr.integrations.identity.oidc"}
