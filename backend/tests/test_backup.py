"""Backup and the way back: archive, restore, daily job, CLI, API."""

import io
import json
import sqlite3
import tarfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from pathlib import Path

import httpx
import pytest
from alembic import command
from fastapi import FastAPI
from sqlalchemy import select

from filmarr import __main__ as cli
from filmarr.backup import (
    FULL_PREFIX,
    KEEP_DAILY,
    AlreadyRunningError,
    BackupError,
    InstanceLock,
    check_restorable,
    create_backup,
    list_backups,
    prune_backups,
    read_backup,
    restore_backup,
)
from filmarr.config import Settings
from filmarr.core.settings.sections.auth import OidcSettings
from filmarr.db.migrate import (
    alembic_config,
    backup_database,
    current_revision,
    head_revision,
    upgrade_database,
)
from filmarr.db.models.events import Event
from filmarr.main import create_app
from tests.support import job_done


@asynccontextmanager
async def _running(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


async def _set_url(app: FastAPI, url: str) -> None:
    """Something to tell states apart, and a secret that needs the key file."""
    await app.state.settings_store.update("general", {"public_url": url})
    await app.state.settings_store.update("oidc", {"client_secret": "geheim"})


def _url(database: Path) -> str:
    with closing(sqlite3.connect(database)) as connection:
        [value] = connection.execute(
            "SELECT value FROM settings WHERE key = 'general.public_url'"
        ).fetchone()
    return str(json.loads(value))


async def _events(app: FastAPI, prefix: str) -> list[Event]:
    async with app.state.session_factory() as session:
        return list(
            await session.scalars(
                select(Event).where(Event.event_type.startswith(prefix)).order_by(Event.id)
            )
        )


def _archive(path: Path, members: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w") as archive:
        for name, data in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return path


async def test_a_full_backup_holds_database_key_and_manifest(settings: Settings) -> None:
    async with _running(settings) as app:
        await _set_url(app, "http://filmarr.test")
        backup = create_backup(settings, label="manual")

    assert backup.name.startswith(FULL_PREFIX) and backup.name.endswith("-manual.tar")
    assert (backup.kind, backup.has_key, backup.revision) == ("full", True, head_revision())
    assert backup.path.stat().st_mode & 0o777 == 0o600
    with tarfile.open(backup.path) as archive:
        assert sorted(archive.getnames()) == ["filmarr.db", "manifest.json", "secret.key"]
        key = archive.extractfile("secret.key")
        assert key is not None and key.read() == settings.secret_key_path.read_bytes()
    assert [entry.name for entry in list_backups(settings)] == [backup.name]


def test_there_is_nothing_to_back_up_before_the_first_start(settings: Settings) -> None:
    with pytest.raises(BackupError, match="noch keine Datenbank"):
        create_backup(settings)
    assert list_backups(settings) == []


def _wal(settings: Settings) -> Path:
    return Path(f"{settings.database_path}-wal")


def _break_key_and_leave_a_wal(settings: Settings) -> bytes:
    """Damage the key and leave a write-ahead log of the current database behind, which must
    never be applied to the restored one. Returns the good key."""
    key = settings.secret_key_path.read_bytes()
    settings.secret_key_path.write_bytes(b"x" * 44)
    _wal(settings).write_bytes(b"junk")
    return key


async def test_restore_brings_back_the_old_state_and_keeps_the_current_one(
    settings: Settings,
) -> None:
    async with _running(settings) as app:
        await _set_url(app, "http://old.test")
        backup = create_backup(settings, label="manual")
        await _set_url(app, "http://new.test")
    old_key = _break_key_and_leave_a_wal(settings)

    outcome = restore_backup(settings, backup.path)

    assert _url(settings.database_path) == "http://old.test"
    assert settings.secret_key_path.read_bytes() == old_key
    assert not _wal(settings).exists()
    assert outcome.restored.name == backup.name
    assert outcome.safety_backup is not None
    assert outcome.safety_backup.label == "before-restore"
    async with _running(settings) as app:
        # Secrets can be decrypted again: the key came back with the database.
        secret = app.state.settings_store.get(OidcSettings).client_secret
        assert secret is not None and secret.get_secret_value() == "geheim"
    # The way back from the restore: the safety backup holds the newer state.
    restore_backup(settings, outcome.safety_backup.path)
    assert _url(settings.database_path) == "http://new.test"


def test_an_older_backup_is_migrated_at_the_next_start(tmp_path: Path) -> None:
    settings = Settings(config_dir=tmp_path / "config")
    settings.config_dir.mkdir()
    old = tmp_path / "old.db"
    command.upgrade(alembic_config(old), "0001")
    copy = backup_database(old, settings.backup_dir, "before-0002")
    assert read_backup(copy).label == "before-0002"
    upgrade_database(settings.database_path, settings.backup_dir)

    outcome = restore_backup(settings, copy)

    assert outcome.restored.kind == "database"
    assert current_revision(settings.database_path) == "0001"
    upgrade_database(settings.database_path, settings.backup_dir)
    assert current_revision(settings.database_path) == head_revision()


def test_a_backup_from_a_newer_version_is_refused(settings: Settings) -> None:
    settings.backup_dir.mkdir(parents=True)
    database = settings.backup_dir / "newer.db"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        connection.execute("INSERT INTO alembic_version VALUES ('9999')")
        connection.commit()
    path = _archive(
        settings.backup_dir / f"{FULL_PREFIX}20990101-000000-manual.tar",
        {
            "manifest.json": json.dumps({"format": 1, "revision": "9999"}).encode(),
            "filmarr.db": database.read_bytes(),
        },
    )

    with pytest.raises(BackupError, match="neueren Filmarr-Version"):
        check_restorable(path)
    with pytest.raises(BackupError, match="neueren"):
        restore_backup(settings, path)
    assert not settings.database_path.exists()
    # A manifest that lies about the revision does not get the database in either.
    lying = _archive(
        settings.backup_dir / f"{FULL_PREFIX}20990101-000001-manual.tar",
        {
            "manifest.json": json.dumps({"format": 1, "revision": head_revision()}).encode(),
            "filmarr.db": database.read_bytes(),
        },
    )
    check_restorable(lying)
    with pytest.raises(BackupError, match="Revision 9999"):
        restore_backup(settings, lying)
    assert not settings.database_path.exists()


@pytest.mark.parametrize(
    "members",
    [
        {"manifest.json": b'{"format": 1}', "filmarr.db": b"", "../evil": b"x"},
        {"manifest.json": b'{"format": 1}'},
        {"manifest.json": b'{"format": 99}', "filmarr.db": b""},
        {"manifest.json": b"kein json", "filmarr.db": b""},
    ],
    ids=["foreign file", "no database", "unknown format", "broken manifest"],
)
def test_odd_archives_are_refused(settings: Settings, members: dict[str, bytes]) -> None:
    settings.backup_dir.mkdir(parents=True)
    path = _archive(settings.backup_dir / f"{FULL_PREFIX}odd.tar", members)

    with pytest.raises(BackupError):
        check_restorable(path)
    assert list_backups(settings) == []


async def test_a_damaged_database_in_a_backup_is_not_restored(settings: Settings) -> None:
    async with _running(settings) as app:
        await _set_url(app, "http://current.test")
        backup = create_backup(settings, label="manual")
    damaged = _archive(
        settings.backup_dir / f"{FULL_PREFIX}20990101-000000-manual.tar",
        {
            "manifest.json": json.dumps({"format": 1, "revision": head_revision()}).encode(),
            "filmarr.db": b"this is not a database at all" * 100,
        },
    )

    with pytest.raises(BackupError):
        restore_backup(settings, damaged)

    assert _url(settings.database_path) == "http://current.test"
    assert backup.path.exists()


async def test_only_the_last_daily_backups_are_kept(settings: Settings) -> None:
    async with _running(settings):
        pass
    daily = [create_backup(settings, label="daily") for _ in range(KEEP_DAILY + 2)]
    manual = create_backup(settings, label="manual")

    deleted = prune_backups(settings)

    assert len(deleted) == 2
    left = {backup.name for backup in list_backups(settings)}
    assert manual.name in left
    assert len(left) == KEEP_DAILY + 1
    assert {backup.name for backup in daily} - left == set(deleted)


async def test_the_daily_backup_is_a_recurring_job(
    settings: Settings, app: FastAPI, client: httpx.AsyncClient
) -> None:
    schedules = {
        item["name"]: item for item in (await client.get("/api/v1/system/schedules")).json()
    }
    assert schedules["system.backup"]["interval_seconds"] == 24 * 3600
    assert schedules["system.backup"]["enabled"] is True

    started = await client.post("/api/v1/system/schedules/system.backup/run")

    assert started.status_code == 202, started.text
    job = await job_done(app.state.jobs, started.json()["id"])
    [backup] = list_backups(settings)
    assert job.result == {"backup": backup.name, "size": backup.size, "deleted": []}
    assert (backup.kind, backup.label, backup.has_key) == ("full", "daily", True)


async def test_only_one_filmarr_per_config_directory(settings: Settings) -> None:
    async with _running(settings):
        with pytest.raises(AlreadyRunningError):
            InstanceLock(settings.config_dir).acquire()
        with pytest.raises(AlreadyRunningError):
            async with _running(settings):
                pass  # pragma: no cover
    with InstanceLock(settings.config_dir):
        pass


async def test_the_command_line_backs_up_lists_and_restores(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    async with _running(settings) as app:
        await _set_url(app, "http://old.test")
        cli.main(["backup"])
        [backup] = list_backups(settings)
        await _set_url(app, "http://new.test")
        # Not while Filmarr runs.
        with pytest.raises(SystemExit) as stopped:
            cli.main(["restore", backup.name])
        assert stopped.value.code == 1
        assert "läuft bereits" in capsys.readouterr().err

    cli.main(["backups"])
    listed = capsys.readouterr().out
    assert backup.name in listed and "mit Schlüssel" in listed
    cli.main(["restore", backup.name])

    out = capsys.readouterr().out
    assert "Eingespielt" in out and "Bisheriger Stand gesichert" in out
    assert _url(settings.database_path) == "http://old.test"
    with pytest.raises(SystemExit):
        cli.main(["restore", "filmarr-gibt-es-nicht.tar"])
    with pytest.raises(SystemExit):
        cli.main(["restore", str(settings.config_dir / "nowhere" / "file.tar")])
    assert "gibt es nicht" in capsys.readouterr().err


def test_the_command_line_restores_a_file_from_anywhere(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A backup copied over from another host, before the first start here.
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    elsewhere = Settings(config_dir=tmp_path / "old-host")
    upgrade_database(elsewhere.database_path, elsewhere.backup_dir)
    elsewhere.secret_key_path.write_bytes(b"k" * 44)
    backup = create_backup(elsewhere, label="manual")

    cli.main(["restore", str(backup.path)])

    assert current_revision(settings.database_path) == head_revision()
    assert settings.secret_key_path.read_bytes() == b"k" * 44
    assert settings.secret_key_path.stat().st_mode & 0o777 == 0o600


async def test_backups_over_the_api(app: FastAPI, signed_in: httpx.AsyncClient) -> None:
    client = signed_in
    created = await client.post("/api/v1/system/backups")

    assert created.status_code == 201, created.text
    backup = created.json()
    assert (backup["kind"], backup["label"], backup["has_key"]) == ("full", "manual", True)
    [listed] = (await client.get("/api/v1/system/backups")).json()
    assert listed["name"] == backup["name"]
    download = await client.get(f"/api/v1/system/backups/{backup['name']}")
    assert download.status_code == 200
    with tarfile.open(fileobj=io.BytesIO(download.content)) as archive:
        assert "filmarr.db" in archive.getnames()
    assert (await client.get("/api/v1/system/backups/..%2Fsecret.key")).status_code == 404
    assert (await client.get("/api/v1/system/backups/filmarr-nope.tar")).status_code == 404

    assert (await client.delete(f"/api/v1/system/backups/{backup['name']}")).status_code == 204
    assert (await client.get("/api/v1/system/backups")).json() == []
    assert (await client.delete(f"/api/v1/system/backups/{backup['name']}")).status_code == 404
    events = await _events(app, "system.")
    assert [(event.event_type, event.actor) for event in events] == [
        ("system.backup", "user:admin"),
        ("system.backup_deleted", "user:admin"),
    ]
    assert events[0].data == {"backup": backup["name"]}
