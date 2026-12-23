import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from filmarr.db.base import Base
from filmarr.db.migrate import (
    MIGRATIONS_DIR,
    UnknownRevisionError,
    alembic_config,
    current_revision,
    head_revision,
    upgrade_database,
)


def test_migrations_have_a_single_head() -> None:
    # Two heads mean two branches added migrations in parallel. Rebase one onto the other.
    assert len(ScriptDirectory(str(MIGRATIONS_DIR)).get_heads()) == 1


def test_fresh_database_is_migrated_to_head_without_backup(tmp_path: Path) -> None:
    database = tmp_path / "config" / "filmarr.db"

    result = upgrade_database(database, tmp_path / "backups")

    assert result.previous_revision is None
    assert result.backup_path is None
    assert current_revision(database) == head_revision()
    assert not (tmp_path / "backups").exists()


def test_only_the_owner_reads_the_database(tmp_path: Path) -> None:
    database = tmp_path / "filmarr.db"
    upgrade_database(database, tmp_path / "backups")
    database.chmod(0o644)

    upgrade_database(database, tmp_path / "backups")

    assert database.stat().st_mode & 0o777 == 0o600


def test_up_to_date_database_is_left_alone(tmp_path: Path) -> None:
    database = tmp_path / "filmarr.db"
    upgrade_database(database, tmp_path / "backups")

    result = upgrade_database(database, tmp_path / "backups")

    assert result.previous_revision == head_revision()
    assert result.backup_path is None


def test_outdated_database_is_backed_up_before_migration(tmp_path: Path) -> None:
    database = tmp_path / "filmarr.db"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        connection.execute("INSERT INTO alembic_version VALUES ('0000')")
        connection.execute("CREATE TABLE precious (value TEXT)")
        connection.execute("INSERT INTO precious VALUES ('keep me')")
        connection.commit()

    # Revision "0000" is unknown (as if a newer version wrote it), so the upgrade fails. The
    # backup must exist anyway, because it is taken before anything is changed.
    with pytest.raises(UnknownRevisionError, match="newer version"):
        upgrade_database(database, tmp_path / "backups")

    backups = list((tmp_path / "backups").glob("filmarr-*.db"))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as connection:
        assert connection.execute("SELECT value FROM precious").fetchall() == [("keep me",)]


def test_migrations_create_exactly_what_the_models_describe(tmp_path: Path) -> None:
    # A model change without a migration (or the other way round) shows up here as a diff.
    database = tmp_path / "filmarr.db"
    upgrade_database(database, tmp_path / "backups")

    engine = create_engine(f"sqlite:///{database}")
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()


def test_migrations_can_be_rolled_back_and_applied_again(tmp_path: Path) -> None:
    database = tmp_path / "filmarr.db"
    upgrade_database(database, tmp_path / "backups")

    command.downgrade(alembic_config(database), "0001")

    engine = create_engine(f"sqlite:///{database}")
    try:
        assert inspect(engine).get_table_names() == ["alembic_version"]
    finally:
        engine.dispose()

    upgrade_database(database, tmp_path / "backups")
    assert current_revision(database) == head_revision()
