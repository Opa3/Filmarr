"""Process entry point: ``filmarr`` console script and ``python -m filmarr``.

Without arguments it runs the server. The other commands work on ``/config`` (see
``docs/betrieb.md``)::

    filmarr backup            full backup now, also while Filmarr runs
    filmarr backups           list the backups
    filmarr restore NAME      restore a backup; Filmarr must be stopped
"""

import argparse
import contextlib
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from filmarr import restart
from filmarr.backup import (
    BackupError,
    BackupInfo,
    InstanceLock,
    cancel_restore,
    create_backup,
    find_backup,
    list_backups,
    restore_backup,
)
from filmarr.config import Settings, get_settings


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="filmarr", description="Filmarr")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the server (default)")
    commands.add_parser("backup", help="full backup of database and key now")
    commands.add_parser("backups", help="list backups")
    restore = commands.add_parser("restore", help="restore a backup (Filmarr must be stopped)")
    restore.add_argument("backup", help="name in /config/backups, or a path to a backup file")
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.command in (None, "serve"):
        serve(settings)
        return
    try:
        if args.command == "backup":
            backup = create_backup(settings, label="manual")
            _match_owner(settings, settings.backup_dir, backup.path)
            print(f"Sicherung angelegt: {backup.path}")
        elif args.command == "backups":
            for backup in list_backups(settings):
                print(_line(backup))
        elif args.command == "restore":
            _restore(settings, args.backup)
    except BackupError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        sys.exit(1)


def serve(settings: Settings) -> None:
    config = uvicorn.Config(
        "filmarr.main:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        # Logging is configured by the application itself (see filmarr.logging).
        log_config=None,
        # The application applies X-Forwarded-For itself, for the proxies named in
        # FORWARDED_ALLOW_IPS (see filmarr.main).
        proxy_headers=False,
        # A stop must not wait for browsers that keep a connection open.
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    # The web UI can restart Filmarr: the server stops, then this process starts anew.
    restart.attach(server)
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(3)  # as uvicorn.run: the start failed
    if restart.requested():
        restart.replace_process()


def _restore(settings: Settings, backup: str) -> None:
    path = Path(backup) if "/" in backup else find_backup(settings, backup)
    if not path.is_file():
        raise BackupError(f"Die Datei {path} gibt es nicht")
    paths = [settings.database_path, settings.secret_key_path, settings.backup_dir]
    with InstanceLock(settings.config_dir):
        outcome = restore_backup(settings, path)
        if cancel_restore(settings):
            # Else the start would restore the backup marked on the page over this one.
            print("Die auf der Systemseite vorgemerkte Wiederherstellung entfällt.")
    if outcome.safety_backup is not None:
        paths.append(outcome.safety_backup.path)
        print(f"Bisheriger Stand gesichert: {outcome.safety_backup.path}")
    _match_owner(settings, *paths)
    print(f"Eingespielt: {path.name} (Datenbank-Revision {outcome.restored.revision or '?'})")
    print("Beim nächsten Start bringt Filmarr die Datenbank auf den Stand dieser Version.")


def _line(backup: BackupInfo) -> str:
    size = f"{backup.size / 1_000_000:.1f} MB"
    version = backup.version or "-"
    key = "mit Schlüssel" if backup.has_key else "ohne Schlüssel"
    return (
        f"{backup.name}  {backup.created_at:%Y-%m-%d %H:%M} UTC  {size}  Version {version}  "
        f"Revision {backup.revision or '?'}  {key}"
    )


def _match_owner(settings: Settings, *paths: Path) -> None:
    """Run as root (``docker exec``), new files would belong to root and Filmarr, running as
    PUID, could not read or prune them. Give them the owner of the config directory."""
    if os.geteuid() != 0:
        return
    owner = settings.config_dir.stat()
    for path in paths:
        if path.exists():
            os.chown(path, owner.st_uid, owner.st_gid)


if __name__ == "__main__":
    main()
