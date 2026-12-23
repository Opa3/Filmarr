"""Restoring from the web UI (FP-18.2): upload, mark, restore at the next start, and a start
that breaks off in the middle."""

import io
import json
import sqlite3
import tarfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, closing
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr import __main__ as cli
from filmarr import backup as backups
from filmarr import restart
from filmarr.backup import (
    FULL_PREFIX,
    KEEP_DAILY,
    PENDING_FILE,
    BackupError,
    BackupInUseError,
    UnknownRevisionError,
    apply_pending_restore,
    cancel_restore,
    create_backup,
    delete_backup,
    list_backups,
    pending_restore,
    prune_backups,
    schedule_restore,
    store_upload,
)
from filmarr.config import Settings
from filmarr.core.settings.sections.auth import OidcSettings
from filmarr.db.migrate import head_revision
from filmarr.db.models.events import Event
from filmarr.main import create_app


@asynccontextmanager
async def running(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


async def set_url(app: FastAPI, url: str) -> None:
    """Something to tell states apart, and a secret that needs the key file."""
    await app.state.settings_store.update("general", {"public_url": url})
    await app.state.settings_store.update("oidc", {"client_secret": "geheim"})


def url_in(database: Path) -> str:
    with closing(sqlite3.connect(database)) as connection:
        [value] = connection.execute(
            "SELECT value FROM settings WHERE key = 'general.public_url'"
        ).fetchone()
    return str(json.loads(value))


def archive(path: Path, members: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w") as opened:
        for name, data in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            opened.addfile(member, io.BytesIO(data))
    return path


async def events(app: FastAPI, prefix: str) -> list[Event]:
    async with app.state.session_factory() as session:
        return list(
            await session.scalars(
                select(Event).where(Event.event_type.startswith(prefix)).order_by(Event.id)
            )
        )


async def two_states(settings: Settings) -> Path:
    """A backup of the state "old" while the database holds "new". Returns the backup."""
    async with running(settings) as app:
        await set_url(app, "http://old.test")
        backup = create_backup(settings, label="manual")
        await set_url(app, "http://new.test")
    return backup.path


# ------------------------------------------------------------------------ at the next start


async def test_a_marked_restore_runs_at_the_next_start(settings: Settings) -> None:
    backup = await two_states(settings)

    marked = schedule_restore(settings, backup.name)

    assert marked.name == backup.name
    pending = pending_restore(settings)
    assert pending is not None and pending.backup == backup.name
    assert url_in(settings.database_path) == "http://new.test"  # nothing happens before the start
    async with running(settings) as app:
        assert url_in(settings.database_path) == "http://old.test"
        secret = app.state.settings_store.get(OidcSettings).client_secret
        assert secret is not None and secret.get_secret_value() == "geheim"
        outcome = app.state.restore_outcome
        assert (outcome.backup, outcome.error) == (backup.name, None)
        [restored] = await events(app, "system.restored")
        assert restored.data == {"backup": backup.name, "safety_backup": outcome.safety_backup}
    assert pending_restore(settings) is None
    # The state before is kept and leads back.
    [safety] = [entry for entry in list_backups(settings) if entry.label == "before-restore"]
    assert safety.name == outcome.safety_backup
    schedule_restore(settings, safety.name)
    async with running(settings) as app:
        assert url_in(settings.database_path) == "http://new.test"


async def test_a_start_that_breaks_off_in_the_middle_goes_on_at_the_next(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = await two_states(settings)
    good_key = settings.secret_key_path.read_bytes()
    schedule_restore(settings, backup.name)
    real_replace = Path.replace

    def power_cut(self: Path, target: str | Path) -> Path:
        # The database is in place, the key is not: as if the power went off in between.
        if Path(target) == settings.secret_key_path:
            raise OSError("power cut")
        return real_replace(self, target)

    settings.secret_key_path.write_bytes(b"y" * 44)
    monkeypatch.setattr(Path, "replace", power_cut)
    with pytest.raises(OSError, match="power cut"):
        apply_pending_restore(settings)
    monkeypatch.setattr(Path, "replace", real_replace)

    half = pending_restore(settings)
    assert half is not None and half.safety_backup is not None
    assert url_in(settings.database_path) == "http://old.test"
    assert settings.secret_key_path.read_bytes() == b"y" * 44
    # The next start finishes the restore and does not save the half-restored state.
    outcome = apply_pending_restore(settings)

    assert outcome is not None and outcome.error is None
    assert outcome.safety_backup == half.safety_backup
    assert settings.secret_key_path.read_bytes() == good_key
    assert pending_restore(settings) is None
    befores = [entry for entry in list_backups(settings) if entry.label == "before-restore"]
    assert [entry.name for entry in befores] == [half.safety_backup]
    with tarfile.open(befores[0].path) as opened:
        saved = opened.extractfile("filmarr.db")
        assert saved is not None
        copy = settings.config_dir / "saved.db"
        copy.write_bytes(saved.read())
    assert url_in(copy) == "http://new.test"
    assert not list(settings.config_dir.glob(".restore-*"))


async def test_an_unusable_backup_leaves_the_state_and_filmarr_starts(settings: Settings) -> None:
    await two_states(settings)
    damaged = archive(
        settings.backup_dir / f"{FULL_PREFIX}20990101-000000-manual.tar",
        {
            "manifest.json": json.dumps({"format": 1, "revision": head_revision()}).encode(),
            "filmarr.db": b"this is not a database at all" * 100,
        },
    )
    # Marked by hand: schedule_restore itself refuses it (below).
    (settings.config_dir / PENDING_FILE).write_text(json.dumps({"backup": damaged.name}))

    async with running(settings) as app:
        assert url_in(settings.database_path) == "http://new.test"
        outcome = app.state.restore_outcome
        assert outcome.backup == damaged.name and outcome.error
        [failed] = await events(app, "system.restore_failed")
        assert failed.data["backup"] == damaged.name
    assert pending_restore(settings) is None
    with pytest.raises(BackupError, match="beschädigt"):
        schedule_restore(settings, damaged.name)


async def test_a_marker_without_its_backup_is_dropped(settings: Settings) -> None:
    await two_states(settings)
    (settings.config_dir / PENDING_FILE).write_text("{not json")

    outcome = apply_pending_restore(settings)

    assert outcome is not None and outcome.error
    assert not (settings.config_dir / PENDING_FILE).exists()
    assert apply_pending_restore(settings) is None


async def test_the_marked_backup_is_neither_deleted_nor_pruned(settings: Settings) -> None:
    async with running(settings):
        daily = [create_backup(settings, label="daily") for _ in range(KEEP_DAILY + 1)]
    oldest = min(daily, key=lambda entry: entry.name)
    schedule_restore(settings, oldest.name)

    with pytest.raises(BackupInUseError):
        delete_backup(settings, oldest.name)
    assert oldest.name not in prune_backups(settings)
    assert oldest.path.exists()
    assert cancel_restore(settings) is True
    assert cancel_restore(settings) is False


async def test_the_command_line_drops_a_marked_restore(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    backup = await two_states(settings)
    schedule_restore(settings, backup.name)

    cli.main(["restore", backup.name])

    assert "vorgemerkte Wiederherstellung entfällt" in capsys.readouterr().out
    assert pending_restore(settings) is None


# --------------------------------------------------------------------------------- upload


async def foreign_backup(tmp_path: Path, url: str) -> Path:
    """A full backup of another Filmarr, as its system page lets one download it."""
    elsewhere = Settings(config_dir=tmp_path / "other-host")
    async with running(elsewhere) as app:
        await set_url(app, url)
        return create_backup(elsewhere, label="daily").path


async def test_an_upload_is_checked_and_kept_with_its_state(
    settings: Settings, tmp_path: Path
) -> None:
    source = await foreign_backup(tmp_path, "http://other.test")
    upload = tmp_path / "upload.bin"
    upload.write_bytes(source.read_bytes())

    stored = store_upload(settings, upload, filename="filmarr-backup-old.tar")

    assert stored.name.startswith(FULL_PREFIX) and stored.name.endswith("-uploaded.tar")
    assert (stored.label, stored.kind, stored.has_key) == ("uploaded", "full", True)
    assert stored.revision == head_revision()
    assert stored.path.stat().st_mode & 0o777 == 0o600
    with tarfile.open(stored.path) as opened:
        assert sorted(opened.getnames()) == ["filmarr.db", "manifest.json", "secret.key"]
        manifest_file = opened.extractfile("manifest.json")
        assert manifest_file is not None
        manifest = json.loads(manifest_file.read())
    assert manifest["original_label"] == "daily" and "uploaded_at" in manifest
    assert upload.exists()  # the caller removes it


@pytest.mark.parametrize(
    ("members", "match"),
    [
        (None, "keine Sicherung von Filmarr"),
        ({"manifest.json": b'{"format": 1}', "secret.key": b"k"}, "unvollständig"),
        ({"manifest.json": b'{"format": 1}', "filmarr.db": b"", "../evil": b"x"}, "Unerwartetes"),
        (
            {"manifest.json": b'{"format": 1, "revision": "0007"}', "filmarr.db": b"x" * 4096},
            "beschädigt|keine lesbare",
        ),
    ],
    ids=["not a tar", "no database", "foreign file", "damaged database"],
)
def test_an_upload_that_is_no_usable_backup_is_refused(
    settings: Settings, tmp_path: Path, members: dict[str, bytes] | None, match: str
) -> None:
    upload = tmp_path / "upload.bin"
    if members is None:
        upload.write_bytes(b"PK\x03\x04 a zip file, not a backup")
    else:
        archive(upload, members)

    with pytest.raises(BackupError, match=match) as refused:
        store_upload(settings, upload, filename="mein-backup.tar")

    assert "upload.bin" not in str(refused.value)
    assert not [entry for entry in list_backups(settings) if entry.label == "uploaded"]


def test_an_upload_of_a_newer_version_is_refused(settings: Settings, tmp_path: Path) -> None:
    database = tmp_path / "newer.db"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        connection.execute("INSERT INTO alembic_version VALUES ('9999')")
        connection.commit()
    upload = archive(
        tmp_path / "upload.bin",
        {
            "manifest.json": json.dumps({"format": 1, "revision": head_revision()}).encode(),
            "filmarr.db": database.read_bytes(),
        },
    )

    with pytest.raises(UnknownRevisionError, match="Revision 9999"):
        store_upload(settings, upload, filename="neu.tar")


# ------------------------------------------------------------------------------------ API


class _FakeServer:
    should_exit = False


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeServer]:
    fake = _FakeServer()
    monkeypatch.setattr(restart, "DELAY_SECONDS", 0)
    restart.attach(fake)
    yield fake
    restart.attach(None)


async def test_upload_mark_and_cancel_over_the_api(
    app: FastAPI, signed_in: httpx.AsyncClient, settings: Settings, tmp_path: Path
) -> None:
    client = signed_in
    source = await foreign_backup(tmp_path, "http://other.test")

    uploaded = await client.post(
        "/api/v1/system/backups/upload",
        content=source.read_bytes(),
        headers={
            "Content-Type": "application/octet-stream",
            "X-Backup-Filename": "filmarr%20alt.tar",
        },
    )

    assert uploaded.status_code == 201, uploaded.text
    backup = uploaded.json()
    assert (backup["label"], backup["has_key"]) == ("uploaded", True)
    assert not list(settings.backup_dir.glob(".upload-*"))
    status = (await client.get("/api/v1/system/status")).json()
    assert (status["pending_restore"], status["restored"]) == (None, None)

    marked = await client.post(f"/api/v1/system/backups/{backup['name']}/restore")

    assert marked.status_code == 202
    assert marked.json() == {"backup": backup["name"], "restarting": False}
    pending = (await client.get("/api/v1/system/status")).json()["pending_restore"]
    assert pending["backup"] == backup["name"]
    assert (await client.delete(f"/api/v1/system/backups/{backup['name']}")).status_code == 409
    assert (await client.delete("/api/v1/system/restore")).status_code == 204
    assert (await client.delete("/api/v1/system/restore")).status_code == 404
    assert (await client.get("/api/v1/system/status")).json()["pending_restore"] is None
    history = [(event.event_type, event.actor) for event in await events(app, "system.")]
    assert history == [
        ("system.backup_uploaded", "user:admin"),
        ("system.restore_planned", "user:admin"),
        ("system.restore_cancelled", "user:admin"),
    ]


async def test_marking_with_restart_restarts_filmarr(
    signed_in: httpx.AsyncClient, server: _FakeServer
) -> None:
    client = signed_in
    backup = (await client.post("/api/v1/system/backups")).json()

    marked = await client.post(
        f"/api/v1/system/backups/{backup['name']}/restore", params={"restart": "true"}
    )

    assert marked.json()["restarting"] is True
    assert restart.requested()


async def test_refused_uploads_and_restores_over_the_api(
    signed_in: httpx.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = signed_in
    empty = await client.post(
        "/api/v1/system/backups/upload",
        content=b"",
        headers={"Content-Type": "application/octet-stream"},
    )
    junk = await client.post(
        "/api/v1/system/backups/upload",
        content=b"not a tar" * 100,
        headers={"Content-Type": "application/octet-stream", "X-Backup-Filename": "x.tar"},
    )
    monkeypatch.setattr(backups, "MAX_UPLOAD_BYTES", 10)
    large = await client.post(
        "/api/v1/system/backups/upload",
        content=b"0123456789ABC",
        headers={"Content-Type": "application/octet-stream"},
    )

    assert (empty.status_code, junk.status_code, large.status_code) == (422, 422, 413)
    assert "x.tar" in junk.json()["detail"]
    assert not list(settings.backup_dir.glob(".upload-*"))
    missing = await client.post("/api/v1/system/backups/filmarr-nope.tar/restore")
    assert missing.status_code == 404
    damaged = archive(
        settings.backup_dir / f"{FULL_PREFIX}20990101-000000-manual.tar",
        {
            "manifest.json": json.dumps({"format": 1, "revision": head_revision()}).encode(),
            "filmarr.db": b"this is not a database at all" * 100,
        },
    )
    refused = await client.post(f"/api/v1/system/backups/{damaged.name}/restore")
    assert refused.status_code == 409
    assert pending_restore(settings) is None
