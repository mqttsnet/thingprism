"""A restore from the page on PostgreSQL (``make test-pg``). The database is no file that is moved aside: the
data of the backup comes in one transaction, and what was there before is only in the copy made of it. So a
start that is killed after the transaction must neither do it all again nor say that nothing was changed."""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import insert, text

from thingprism import backup, restarting
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.migrate import upgrade
from thingprism.modules.workspace.models import Workspace

from .test_backup import new_database  # noqa: F401 - a fixture

pytestmark = pytest.mark.skipif(
    not os.environ.get("THINGPRISM_TEST_DATABASE_URL"), reason="needs a PostgreSQL server"
)
OTHER_KEY = "the-key-of-this-installation-now-0001"


class Killed(BaseException):
    """Not an ``Exception``: nobody catches it, as nobody catches the end of a process."""


class Installation:
    def __init__(self, folder: Path, url: str | None) -> None:
        self.settings = Settings(data_dir=folder, database_url=url, embedded_runner=False, update_check=False)
        self.settings.ensure_data_dir()
        self.key = self.settings.load_secret_key()
        self.engine = create_db_engine(self.settings.resolved_database_url)
        upgrade(self.engine, None, build=self.settings.build)
        with self.engine.begin() as connection:
            connection.execute(insert(Workspace).values(id=uuid7(), name="before", created_at=utcnow()))
        self.archive = folder / "backups" / "b.tar.gz"
        self.archive.parent.mkdir(exist_ok=True)
        backup.create(self.settings, self.archive)
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE workspaces SET name = 'now'"))
        (folder / "secret-key").write_text(OTHER_KEY + "\n")
        restarting.want(self.settings, self.archive, utcnow())

    @property
    def which(self) -> str:
        with self.engine.connect() as connection:
            return str(connection.execute(text("SELECT name FROM workspaces")).scalar_one())

    @property
    def copies(self) -> list[str]:
        """Whose data is in the copies of what was there before."""
        found = []
        for path in sorted((self.settings.data_dir / "backups").glob("before-restore-*.tar.gz")):
            with backup.tarfile.open(path) as tar:
                rows = tar.extractfile("database/workspaces.jsonl")
                assert rows is not None
                found.append("now" if b'"now"' in rows.read() else "before")
        return found

    def start(self) -> None:
        restarting.restore_if_wanted(self.settings)


@pytest.fixture
def here(tmp_path: Path, new_database: Callable[[], str | None]) -> Iterator[Installation]:  # noqa: F811
    installation = Installation(tmp_path, new_database())
    yield installation
    installation.engine.dispose()


def _ended_well(here: Installation) -> None:
    result = restarting.result(here.settings)
    assert result is not None and result["ok"] is True
    assert here.which == "before" and here.settings.load_secret_key() == here.key
    assert here.copies == ["now"], "what was there before the restore is still to be had"
    assert not (here.settings.data_dir / restarting.WANTED).exists()


def test_it_is_restored_at_the_next_start(here: Installation) -> None:
    here.start()
    _ended_well(here)


def test_killed_right_after_the_data_came_in(here: Installation, monkeypatch: pytest.MonkeyPatch) -> None:
    def die(_self: object) -> None:
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(backup._Restore, "_put_key_in_place", die)
        with pytest.raises(Killed):
            here.start()
    assert here.which == "before"
    here.start()
    _ended_well(here)


def test_killed_before_it_says_how_it_ended(here: Installation, monkeypatch: pytest.MonkeyPatch) -> None:
    def die(*_: object, **__: object) -> None:
        raise Killed

    for _ in range(3):  # however often
        with monkeypatch.context() as patch:
            patch.setattr(restarting, "_finish", die)
            with pytest.raises(Killed):
                here.start()
    here.start()
    _ended_well(here)


def test_killed_before_the_data_came_in(here: Installation, monkeypatch: pytest.MonkeyPatch) -> None:
    def die(*_: object) -> None:
        raise Killed

    for _ in range(2):
        with monkeypatch.context() as patch:
            patch.setattr(backup._Restore, "_verify", die)
            with pytest.raises(Killed):
                here.start()
        assert here.which == "now"
    here.start()
    result = restarting.result(here.settings)
    assert result is not None and result["ok"] is False
    assert here.which == "now" and here.settings.load_secret_key() == OTHER_KEY.encode()


def test_what_fails_after_the_data_came_in_is_not_called_unchanged(
    here: Installation, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(_self: object) -> None:
        raise OSError("no space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(backup._Restore, "_put_key_in_place", full)
        here.start()
    assert here.which == "before"
    result = restarting.result(here.settings)
    assert result is None or "已经恢复" in result["text"]
    here.start()
    _ended_well(here)
