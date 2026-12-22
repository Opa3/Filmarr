from pathlib import Path

import pytest

from filmarr.config import Settings


def test_defaults_fit_the_container() -> None:
    settings = Settings()

    assert settings.port == 8586
    assert settings.config_dir == Path("/config")
    assert settings.database_path == Path("/config/filmarr.db")
    assert settings.backup_dir == Path("/config/backups")


def test_environment_uses_the_filmarr_prefix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FILMARR_PORT", "9000")
    monkeypatch.setenv("FILMARR_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("FILMARR_LOG_FORMAT", "json")

    settings = Settings()

    assert settings.port == 9000
    assert settings.database_path == tmp_path / "filmarr.db"
    assert settings.log_format == "json"
