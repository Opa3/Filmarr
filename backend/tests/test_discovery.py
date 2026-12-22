import sys
from collections.abc import Iterator
from importlib import import_module
from pathlib import Path

import pytest

from filmarr.db import models
from filmarr.discovery import submodules


@pytest.fixture
def package_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An importable package ``discovery_probe`` that the test fills with modules."""
    directory = tmp_path / "discovery_probe"
    directory.mkdir()
    (directory / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield directory
    for name in [name for name in sys.modules if name.startswith("discovery_probe")]:
        del sys.modules[name]


def test_modules_are_found_sorted_by_name(package_dir: Path) -> None:
    (package_dir / "zebra.py").write_text("NAME = 'zebra'\n")
    (package_dir / "apple.py").write_text("NAME = 'apple'\n")
    (package_dir / "nested").mkdir()
    (package_dir / "nested" / "__init__.py").write_text("NAME = 'nested'\n")

    found = submodules(import_module("discovery_probe"))

    assert [module.NAME for module in found] == ["apple", "nested", "zebra"]


def test_modules_with_an_underscore_are_left_out(package_dir: Path) -> None:
    (package_dir / "_helpers.py").write_text("raise RuntimeError('must not be imported')\n")
    (package_dir / "entry.py").write_text("")

    found = submodules(import_module("discovery_probe"))

    assert [module.__name__ for module in found] == ["discovery_probe.entry"]


def test_a_new_file_is_picked_up_without_any_list(package_dir: Path) -> None:
    (package_dir / "first.py").write_text("")
    package = import_module("discovery_probe")
    assert len(submodules(package)) == 1

    (package_dir / "second.py").write_text("")

    assert [module.__name__ for module in submodules(package)] == [
        "discovery_probe.first",
        "discovery_probe.second",
    ]


def test_a_new_model_module_is_loaded_by_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A file dropped into db/models is imported with the package, so its tables are known to
    # Alembic and to the application. The extra folder stands in for "a new file in there".
    (tmp_path / "probe_area.py").write_text("LOADED = True\n")
    monkeypatch.setattr(models, "__path__", [*models.__path__, str(tmp_path)])

    try:
        assert "filmarr.db.models.probe_area" in models.load_models()
        assert sys.modules["filmarr.db.models.probe_area"].LOADED is True
    finally:
        sys.modules.pop("filmarr.db.models.probe_area", None)
