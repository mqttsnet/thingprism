"""Migration history rules (AGENTS.md) and what the server does with a database it does not know.

Rules: one head, revisions numbered 0001, 0002, … in file order, and the migrations listed in
``migrations/released.txt`` (shipped in a published image) never change. A database whose revision
this build lacks, or whose recorded migration under a number is not this build's (another name or
other contents), is refused before anything is written or backed up; a migration that keeps failing
leaves one backup, not one per try. Migrations are one transaction: a failure in the middle leaves
nothing behind, so the next start finds the database it knows.
"""

import hashlib
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

import thingprism.migrations
from thingprism.core import migrate
from thingprism.core.db import create_db_engine

MIGRATIONS = Path(thingprism.migrations.__file__).parent
VERSIONS = MIGRATIONS / "versions"
BUILD = "0.0.9, commit abc1234"


def _scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(migrate.alembic_config("sqlite://"))


def _released() -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in (MIGRATIONS / "released.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split()
            entries[name] = digest
    return entries


def test_one_head() -> None:
    heads = _scripts().get_heads()
    assert len(heads) == 1, (
        f"migrations have {len(heads)} heads {heads}: put yours after the newest migration on the "
        "target branch and renumber it (AGENTS.md)"
    )


def test_revisions_are_numbered_in_file_order() -> None:
    files = sorted(p.name for p in VERSIONS.glob("*.py"))
    expected = [f"{n:04d}" for n in range(1, len(files) + 1)]
    assert [name.split("_", 1)[0] for name in files] == expected, "one file per number, no gaps"
    chain = list(reversed(list(_scripts().walk_revisions())))
    assert [(s.revision, s.down_revision, Path(s.path).name) for s in chain] == [
        (number, expected[i - 1] if i else None, files[i]) for i, number in enumerate(expected)
    ]


def test_released_migrations_are_unchanged() -> None:
    released = _released()
    assert released, "released.txt lists the migrations of published images"
    for name, digest in released.items():
        path = VERSIONS / name
        assert path.exists(), f"{name} shipped in a release: never delete or rename it"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, (
            f"{name} shipped in a release and databases have run it: change the schema with a new "
            "migration instead of editing this one"
        )
    files = sorted(p.name for p in VERSIONS.glob("*.py"))
    assert sorted(released) == files[: len(released)], "released.txt lists the oldest migrations, no gaps"


@pytest.fixture
def at_head(tmp_path: Path) -> tuple[Engine, Path]:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'thingprism.db'}")
    migrate.upgrade(engine, tmp_path / "backups", build=BUILD)
    return engine, tmp_path / "backups"


def _history(engine: Engine) -> list[tuple[str, str, str, str | None]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT revision, name, sha256, recorded_by FROM thingprism_migrations ORDER BY revision")
        )
        return [tuple(row) for row in rows]  # type: ignore[misc]


def _set_revision(engine: Engine, revision: str) -> None:
    with engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": revision})


def test_each_migration_is_recorded_with_the_build(at_head: tuple[Engine, Path]) -> None:
    engine, backups = at_head

    ours = migrate.migrations(_scripts())
    assert _history(engine) == [(rev, m.name, m.sha256, BUILD) for rev, m in sorted(ours.items())]
    assert not backups.exists(), "a new database needs no backup"
    released = _released()
    for migration in ours.values():
        if f"{migration.name}.py" in released:
            assert migration.sha256 == released[f"{migration.name}.py"], "the digest released.txt lists"


def test_a_database_from_before_the_history_gets_it(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    assert not inspect(engine).has_table(migrate.HISTORY)

    assert migrate.upgrade(engine, tmp_path / "backups", build=BUILD) is None

    assert len(_history(engine)) == len(migrate.migrations(_scripts()))


@pytest.mark.parametrize(
    ("history", "origin"),
    [
        ("same", "a newer build"),
        ("none", "a different or newer build"),
        ("other", "a build from another line of development"),
    ],
)
def test_an_unknown_revision_is_refused_before_a_backup(
    at_head: tuple[Engine, Path], history: str, origin: str
) -> None:
    engine, backups = at_head
    with engine.begin() as connection:
        if history == "none":
            connection.execute(text("DROP TABLE thingprism_migrations"))
        else:
            if history == "other":  # its 0011 onwards are not ours
                connection.execute(text("DELETE FROM thingprism_migrations WHERE revision > '0010'"))
            connection.execute(
                text(
                    "INSERT INTO thingprism_migrations (revision, name, sha256, recorded_at, recorded_by) "
                    "VALUES ('0099', '0099_later', :digest, '2026-12-31', :by)"
                ),
                {"digest": "f" * 64, "by": "0.1.0, commit fff"},
            )
    _set_revision(engine, "0099")

    for _ in range(2):  # a container restarting in a loop
        with pytest.raises(migrate.SchemaMismatch):
            migrate.upgrade(engine, backups, build=BUILD)
    with pytest.raises(migrate.SchemaMismatch) as refused:
        migrate.upgrade(engine, backups, build=BUILD)

    message = str(refused.value)
    head = migrate.head_revision(engine.url.render_as_string(hide_password=False))
    assert f"revision '0099' is not part of this build's migration history (head {head})" in message
    assert f"was migrated by {origin}" in message
    assert "Downgrades are not supported" in message
    if history != "none":
        assert "ThingPrism 0.1.0, commit fff (the build that last migrated this database)" in message
    assert "no automatic backups found" in message
    assert not backups.exists(), "nothing is backed up before the revision is known"
    assert migrate.current_revision(engine) == "0099", "the database is left as it was"


@pytest.mark.parametrize(
    ("column", "value", "problem", "origin"),
    [
        (
            "name",
            "0008_post_metrics",
            "revision 0008 was applied as '0008_post_metrics', but this build's 0008 is '0008_login_checks'",
            "a build from another line of development",
        ),
        (
            "sha256",
            "0" * 64,
            "revision 0008 was applied from a different '0008_login_checks' than this build's",
            "a build with another version of that migration",
        ),
    ],
)
def test_the_same_number_from_another_branch_is_refused(
    at_head: tuple[Engine, Path], column: str, value: str, problem: str, origin: str
) -> None:
    """Two branches each added a 0008, by another name or with the same name and other SQL."""
    engine, backups = at_head
    with engine.begin() as connection:
        connection.execute(
            text(f"UPDATE thingprism_migrations SET {column} = :value WHERE revision = '0008'"),  # noqa: S608
            {"value": value},
        )

    with pytest.raises(migrate.SchemaMismatch) as refused:
        migrate.upgrade(engine, backups, build=BUILD)

    message = str(refused.value)
    assert problem in message
    assert f"was migrated by {origin}" in message
    assert not backups.exists()


def test_a_failing_migration_keeps_one_backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path / 'thingprism.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, "0012")
    backups = tmp_path / "backups"
    upgrade = command.upgrade

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("migration failed")

    monkeypatch.setattr(command, "upgrade", broken)
    for _ in range(3):
        with pytest.raises(RuntimeError, match="migration failed"):
            migrate.upgrade(engine, backups)
    assert len(list(backups.glob("*-0012.sqlite3"))) == 1

    with engine.begin() as connection:
        connection.execute(text("INSERT INTO workspaces VALUES ('w1', 'W', '2026-12-01 00:00:00')"))
    with pytest.raises(RuntimeError, match="migration failed"):
        migrate.upgrade(engine, backups)
    assert len(list(backups.glob("*-0012.sqlite3"))) == 2, "a changed database is backed up again"

    monkeypatch.setattr(command, "upgrade", upgrade)
    backup = migrate.upgrade(engine, backups)

    assert backup is not None and Path(backup).name.endswith("-0012.sqlite3")
    assert len(list(backups.glob("*.sqlite3"))) == 2
    assert not list(backups.glob(".*")), "no partial copies are left behind"
    assert migrate.current_revision(engine) == migrate.head_revision(url)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.parametrize("cli", [["migrate"], ["all", "--host", "127.0.0.1"]])
def test_the_server_explains_and_exits(at_head: tuple[Engine, Path], cli: list[str]) -> None:
    engine, _backups = at_head
    _set_revision(engine, "0099")
    env = {k: v for k, v in os.environ.items() if not k.startswith("THINGPRISM_")}
    env["THINGPRISM_DATA_DIR"] = str(Path(str(engine.url.database)).parent)
    if cli[0] == "all":
        cli = [*cli, "--port", str(_free_port())]

    done = subprocess.run(  # noqa: S603 - our own interpreter and module
        [sys.executable, "-m", "thingprism.cli", *cli], capture_output=True, text=True, env=env, timeout=120
    )

    assert done.returncode == 3, done.stderr
    assert "Database schema revision '0099' is not part of this build's migration history" in done.stderr
    assert "Traceback" not in done.stderr


@pytest.mark.parametrize("start", ["0017", "0023", "0024"])
def test_a_failure_in_the_middle_leaves_the_database_as_it_was(tmp_path: Path, start: str) -> None:
    """On SQLite the driver begins no transaction before a change of the schema: without one of ours the
    first steps would stay under the old revision number, and every later start would trip over them."""
    url = f"sqlite:///{tmp_path / 'thingprism.db'}"
    engine = create_db_engine(url)
    with engine.connect() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, start)
        connection.commit()
    with engine.begin() as connection:  # 0025 makes this table, after everything old has been dropped
        connection.execute(text("CREATE TABLE usage_records (in_the_way INTEGER)"))
    schema = "SELECT name, sql FROM sqlite_master ORDER BY name"
    with engine.connect() as connection:
        untouched = connection.execute(text(schema)).all()

    message = ""
    for _ in range(2):
        with pytest.raises(migrate.MigrationFailed) as failed:
            migrate.upgrade(engine, tmp_path / "backups", build=BUILD)
        message = str(failed.value)
        with engine.connect() as connection:
            assert connection.execute(text(schema)).all() == untouched
        assert migrate.current_revision(engine) == start
    [backup] = (tmp_path / "backups").glob("*.sqlite3")
    assert f"could not be upgraded from schema {start}" in message
    assert "table usage_records already exists" in message
    assert "The database is as it was before" in message
    assert str(backup) in message

    with engine.begin() as connection:
        connection.execute(text("DROP TABLE usage_records"))
    migrate.upgrade(engine, tmp_path / "backups", build=BUILD)
    assert migrate.current_revision(engine) == migrate.head_revision(url)
