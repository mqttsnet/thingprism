"""Backups on the page (modules/backups) and the restore at the next start (restarting)."""

import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import time
from collections.abc import Callable, Iterator
from copy import copy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import insert

from thingprism import backup, restarting
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.migrate import upgrade
from thingprism.integrations import bundle
from thingprism.integrations.bundle import BundleError, Cost, stream
from thingprism.modules.backups import service
from thingprism.modules.identity.models import AuthSession, User
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.workspace.models import Workspace

from .conftest import OWNER, SECRET_KEY, add_member, login_as

PASSWORD = "correct horse"
ONLY_SQLITE = pytest.mark.skipif(
    bool(os.environ.get("THINGPRISM_TEST_DATABASE_URL")), reason="the page restores SQLite only"
)


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(bundle, "Cost", lambda *a: Cost(*a) if a else Cost(1024, 1, 1))
    yield
    restarting.on_restart(None)


@pytest.fixture
def clean(settings: Settings) -> Iterator[Path]:
    folder = settings.data_dir / "backups"
    shutil.rmtree(folder, ignore_errors=True)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)
    for name in (restarting.WANTED, restarting.RESULT):
        (settings.data_dir / name).unlink(missing_ok=True)


def show(client: TestClient) -> dict[str, Any]:
    return client.get("/api/backups").json()


def made(client: TestClient) -> str:
    response = client.post("/api/backups")
    assert response.status_code == 201, response.text
    return response.json()["name"]


# ---------------------------------------------------------------- made, listed, thrown away


def test_one_made_by_hand_is_whole_and_in_the_list(
    client: TestClient, workspace_id: str, clean: Path
) -> None:
    name = made(client)
    [item] = show(client)["items"]
    assert (item["name"], item["kind"]) == (name, "manual") and item["size"] > 1000
    found = client.post(f"/api/backups/{name}/look").json()
    assert (found["users"], found["workspaces"], found["accounts"]) == (1, 1, 0)
    assert client.delete(f"/api/backups/{name}").status_code == 204
    assert show(client)["items"] == []
    assert client.post(f"/api/backups/{name}/look").json()["error"]["code"] == "backup_gone"
    assert client.post("/api/backups/..%2F..%2Fsecret-key/look").status_code in (404, 405)


def test_todays_is_made_once_and_only_a_good_one_drives_out_the_old(
    app: FastAPI, owner: Any, settings: Settings, clean: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily = clean / "daily"
    daily.mkdir(parents=True)
    now = utcnow()
    for days in (1, 13, 15, 30):
        (daily / f"thingprism-{now - timedelta(days=days):%Y%m%dT%H%M%SZ}-0025.tar.gz").write_bytes(b"old")
    by_upgrades = ("20260101T000000Z-0024.sqlite3", "20260102T000000Z-0024.tar.gz")
    for name in by_upgrades:
        (clean / name).write_bytes(b"by an upgrade")
    engine = app.state.engine

    monkeypatch.setattr(
        backup, "inspect_archive", lambda _p: (_ for _ in ()).throw(backup.BackupError("坏的"))
    )
    problem = service.try_daily(settings, engine, now)
    assert problem is not None and problem.code == "backup_failed"
    assert len(list(daily.iterdir())) == 4, "the bad one is gone, and no other"
    monkeypatch.undo()

    assert service.try_daily(settings, engine, now) is None
    ages = [now - i.at for i, _ in service._files(settings) if i.kind == "daily"]
    kept = sorted(round(age / timedelta(days=1)) for age in ages)
    assert kept == [0, 1, 13]
    left = {i.name for i, _ in service._files(settings) if i.kind == "before_upgrade"}
    assert left == set(by_upgrades), "not counted among the fourteen"


def test_when_todays_is_due(app: FastAPI, owner: Any, settings: Settings, clean: Path) -> None:
    here = datetime.now().astimezone().tzinfo

    def due(hour: int, minute: int = 0, day: int = 28) -> bool:
        with app.state.session_factory.begin() as session:
            return service.due(session, settings, datetime(2026, 12, day, hour, minute, tzinfo=here))

    def last(day: int, hour: int) -> None:
        shutil.rmtree(clean, ignore_errors=True)
        (clean / "daily").mkdir(parents=True)
        at = datetime(2026, 12, day, hour, tzinfo=here).astimezone(UTC)
        (clean / "daily" / f"thingprism-{at:%Y%m%dT%H%M%SZ}-0025.tar.gz").write_bytes(b"x")

    assert due(3, 0), "never made one"
    last(27, 4)
    assert not due(3, 29) and due(3, 30)
    last(28, 4)
    assert not due(23) and not due(3, 0, day=29) and due(9, 0, day=29), "at the first start after it"
    last(28, 4)
    with app.state.session_factory.begin() as session:
        service.remember(session, datetime(2026, 12, 29, 4, tzinfo=here), service.reason("backup_running"))
    assert not due(4, 30, day=29) and due(5, 1, day=29), "once more after an hour"
    with app.state.session_factory.begin() as session:
        service._state(session).automatic = False
    assert not due(9, day=29)


def test_without_room_it_is_said_before_anything_is_written(
    app: FastAPI, client: TestClient, owner: Any, settings: Settings, clean: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    size = backup.database_size(app.state.engine)
    monkeypatch.setattr(service.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(1, 1, size * 2))  # type: ignore[attr-defined]
    monkeypatch.setattr(backup, "create", lambda *_a, **_k: pytest.fail("it was begun"))
    error = client.post("/api/backups").json()["error"]
    assert error["code"] == "backup_no_room" and error["params"]["needed"] >= 1


def test_only_super_admins(app: FastAPI, client: TestClient, workspace_id: str, clean: Path) -> None:
    name = made(client)
    add_member(app, workspace_id, "admin@example.com", "owner")
    login_as(client, "admin@example.com")
    for method, path in (
        ("GET", ""), ("POST", ""), ("PUT", "/settings"), ("POST", "/upload"), ("POST", f"/{name}/look"),
        ("POST", f"/{name}/download"), ("POST", f"/{name}/restore"), ("DELETE", f"/{name}"),
    ):  # fmt: skip
        assert client.request(method, f"/api/backups{path}", json={}).status_code == 403, path


# ---------------------------------------------------------------- away and back again


def test_taken_away_locked_and_brought_back(client: TestClient, workspace_id: str, clean: Path) -> None:
    name = made(client)
    path = f"/api/backups/{name}/download"
    wrong = client.post(path, json={"my_password": "not mine", "password": PASSWORD})
    assert wrong.json()["error"]["code"] == "wrong_password"
    short = client.post(path, json={"my_password": OWNER["password"], "password": "short"})
    assert short.json()["error"]["code"] == "bundle_password_length"
    response = client.post(path, json={"my_password": OWNER["password"], "password": PASSWORD})
    assert response.status_code == 200 and ".tpb" in response.headers["content-disposition"]
    assert SECRET_KEY.encode() not in response.content and b"manifest" not in response.content

    up = client.post("/api/backups/upload", content=response.content).json()
    assert up["locked"] is True
    bad = client.post(f"/api/backups/{up['name']}/unlock", json={"password": "wrong horse"})
    assert bad.json()["error"]["code"] == "bundle_password_wrong"
    opened = client.post(f"/api/backups/{up['name']}/unlock", json={"password": PASSWORD}).json()
    assert client.post(f"/api/backups/{opened['name']}/look").json()["users"] == 1
    assert (clean / "uploaded" / opened["name"]).read_bytes() == (clean / name).read_bytes()
    assert (
        client.post("/api/backups/upload", content=b"PK a zip").json()["error"]["code"] == "backup_not_ours"
    )
    assert not list((clean / "uploaded").glob(".*"))


@pytest.mark.parametrize("size", [0, 1, 1000, stream.PIECE, stream.PIECE + 1, 3 * stream.PIECE])
def test_a_locked_file_of_any_size(size: int) -> None:
    text = os.urandom(size)
    locked = b"".join(stream.lock(io.BytesIO(text), PASSWORD))
    out = io.BytesIO()
    stream.unlock(io.BytesIO(locked), out, PASSWORD)
    assert out.getvalue() == text
    piece = stream.PIECE + 16
    changes = [locked[:-1], locked + b"x", locked[:-5] + bytes([locked[-5] ^ 1]) + locked[-4:]]
    if size > 2 * stream.PIECE:
        head, body = locked[: bundle.head_size()], locked[bundle.head_size() :]
        changes += [locked[:-piece], head + body[piece : 2 * piece] + body[:piece] + body[2 * piece :]]
    for changed in changes:
        with pytest.raises(BundleError) as failed:
            stream.unlock(io.BytesIO(changed), io.BytesIO(), PASSWORD)
        assert failed.value.reason.code == "bundle_damaged"
    with pytest.raises(BundleError) as failed:
        stream.unlock(io.BytesIO(locked), io.BytesIO(), "wrong horse")
    assert failed.value.reason.code == "bundle_password_wrong"


@ONLY_SQLITE
def test_asking_for_a_restore_ends_the_server(
    client: TestClient, workspace_id: str, settings: Settings, clean: Path
) -> None:
    name = made(client)
    path = f"/api/backups/{name}/restore"
    body = {"my_password": OWNER["password"]}
    assert show(client)["restore_problem"]["code"] == "restore_cannot_restart"
    assert client.post(path, json=body).json()["error"]["code"] == "restore_cannot_restart"
    ended: list[bool] = []
    restarting.on_restart(lambda: ended.append((settings.data_dir / restarting.WANTED).is_file()))
    assert show(client)["can_restore"] is True
    assert client.post(path, json={"my_password": "not mine"}).status_code == 403
    assert not ended and not restarting.asked()
    assert client.post(path, json=body).status_code == 202
    assert ended == [True] and restarting.asked()


def test_on_postgresql_the_page_says_the_command(settings: Settings) -> None:
    def installed(deployment: Any, url: str | None = "postgresql+psycopg://a@b/c") -> Settings:
        return Settings(data_dir=settings.data_dir, database_url=url, deployment=deployment)

    stop, restore, start = service._by_command(installed("docker"))
    assert stop.endswith("stop thingprism") and start.endswith("up -d")
    assert restore.endswith("run --rm thingprism thingprism restore --replace {file}")
    assert service._by_command(installed("source")) == ["thingprism restore --replace {file}"]
    assert service._by_command(installed("docker", url=None)) == [], "the page does it"
    restarting.on_restart(lambda: None)
    assert service._why_not_here(installed("docker")) is None, "PostgreSQL restores in-UI when restartable"
    restarting.on_restart(None)
    assert service._why_not_here(installed("docker")) is not None


def test_what_an_upgrade_would_clear_is_not_restored_here(
    client: TestClient, workspace_id: str, settings: Settings, clean: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A backup of 0.0.x: this version would remove its works in the same moment."""
    name = made(client)
    found = backup.inspect_archive(clean / name)
    monkeypatch.setattr(backup, "inspect_archive", lambda _path: replace(found, revision="0023"))
    restarting.on_restart(lambda: pytest.fail("it must not restart"))
    looked = client.post(f"/api/backups/{name}/look")
    asked = client.post(f"/api/backups/{name}/restore", json={"my_password": OWNER["password"]})
    assert [a.status_code for a in (looked, asked)] == [409, 409]
    assert looked.json()["error"]["code"] == "backup_before_the_hub"
    here = service._why_not_here(settings)  # on PostgreSQL the page restores nothing at all
    assert asked.json()["error"]["code"] == (here.code if here else "backup_before_the_hub")


def _with(archive: Path, change: Callable[[str, list[str], bytes], bytes]) -> bytes:
    """The archive with other content. ``change`` hears a name, the columns of users and the bytes."""
    out = io.BytesIO()
    with tarfile.open(archive) as old, tarfile.open(fileobj=out, mode="w:gz") as new:

        def read(member: Any) -> bytes:
            stream = old.extractfile(member)
            assert stream is not None
            return stream.read()

        tables = json.loads(read("manifest.json"))["tables"]
        [columns] = [[name for name, _ in t["columns"]] for t in tables if t["name"] == "users"]
        for member in old.getmembers():
            data = change(member.name, columns, read(member))
            member.size = len(data)
            new.addfile(member, io.BytesIO(data))
    return out.getvalue()


def test_it_says_who_may_do_everything_afterwards(client: TestClient, workspace_id: str, clean: Path) -> None:
    """A file from somebody else may bring a super admin along, or the address of one here with another
    password: only the very same person counts as being here."""
    name = made(client)
    [me] = client.post(f"/api/backups/{name}/look").json()["superadmins"]
    assert (me["email"], me["here"]) == (OWNER["email"], True)

    def with_strangers(member: str, columns: list[str], data: bytes) -> bytes:
        if member == "database/users.jsonl":
            row = json.loads(data.splitlines()[0])
            for email in ("mallory@example.com", OWNER["email"]):
                row[columns.index("id")], row[columns.index("email")] = str(uuid7()), email
                data += json.dumps(row).encode() + b"\n"
        if member == "contents.json":
            contents = json.loads(data)
            contents["rows"]["users"] += 2
            data = json.dumps(contents).encode()
        return data

    sent = client.post("/api/backups/upload", content=_with(clean / name, with_strangers)).json()["name"]
    seen = client.post(f"/api/backups/{sent}/look").json()["superadmins"]
    assert [(a["email"], a["here"]) for a in seen] == [
        (OWNER["email"], True), ("mallory@example.com", False), (OWNER["email"], False),
    ]  # fmt: skip


def test_a_description_that_is_far_too_large_is_not_read(
    client: TestClient, workspace_id: str, clean: Path
) -> None:
    name = made(client)
    spaces = b" " * (17 * 2**20)
    large = _with(clean / name, lambda member, _, data: spaces + data if member == "manifest.json" else data)
    answer = client.post("/api/backups/upload", content=large)
    if answer.is_success:
        answer = client.post(f"/api/backups/{answer.json()['name']}/look")
    assert answer.json()["error"]["code"] == "backup_unreadable"


# ---------------------------------------------------------------- at the next start

NAMES = {"before": "备份时的工作区", "now": "现在的工作区"}


class Installation:
    """A small one of its own: a workspace whose name says which data it is, and a key."""

    def __init__(self, folder: Path, rows: int = 0) -> None:
        self.settings = Settings(data_dir=folder, embedded_runner=False, update_check=False)
        self.settings.ensure_data_dir()
        self.key = self.settings.load_secret_key()
        engine = create_db_engine(self.settings.resolved_database_url)
        upgrade(engine, None, build=self.settings.build)
        with engine.begin() as connection:
            connection.execute(insert(Workspace).values(name=NAMES["before"], created_at=utcnow()))
            who = uuid7()
            connection.execute(
                insert(User).values(id=who, email="a@example.com", display_name="A", password_hash="")
            )
            connection.execute(
                insert(AuthSession).values(user_id=who, token_digest="0" * 64, expires_at=utcnow())
            )
            some = [
                {
                    "at": utcnow(),
                    "trace_id": "t",
                    "level": "info",
                    "area": "system",
                    "code": "x",
                    "text": "x" * 200,
                }
                for _ in range(1000)
            ]
            for _ in range(rows // 1000):
                connection.execute(insert(LogEventRow), some)
        self.archive = folder / "backups" / "b.tar.gz"
        self.archive.parent.mkdir(exist_ok=True)
        backup.create(self.settings, self.archive)
        with engine.begin() as connection:
            connection.exec_driver_sql("UPDATE workspaces SET name = ?", (NAMES["now"],))
        engine.dispose()

    def moved_to(self, folder: Path) -> "Installation":
        """The same in a copy of its folder."""
        there = copy(self)
        there.settings = Settings(data_dir=folder, embedded_runner=False, update_check=False)
        there.archive = folder / "backups" / self.archive.name
        return there

    @property
    def which(self) -> str:
        path = self.settings.data_dir / "thingprism.db"
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            name = connection.execute("SELECT name FROM workspaces").fetchone()[0]
            sessions = connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0]
        which = next(k for k, v in NAMES.items() if v == name)
        assert sessions == (0 if which == "before" else 1), "restored: everybody signs in again"
        return which

    def want(self) -> None:
        restarting.want(self.settings, self.archive, utcnow())

    def start(self) -> None:
        restarting.restore_if_wanted(self.settings)


@ONLY_SQLITE
def test_it_is_restored_at_the_next_start_and_the_old_data_is_kept(tmp_path: Path) -> None:
    here = Installation(tmp_path)
    here.start()
    assert here.which == "now", "nobody asked for it"
    here.want()
    here.start()
    result = restarting.result(here.settings)
    assert here.which == "before" and result is not None and result["ok"] is True
    [aside] = (tmp_path / "backups").glob("before-restore-*")
    assert (aside / "thingprism.db").exists()
    assert here.settings.load_secret_key() == here.key
    here.start()
    assert here.which == "before" and not (tmp_path / restarting.WANTED).exists()


@ONLY_SQLITE
def test_one_that_cannot_be_read_changes_nothing_and_says_why(tmp_path: Path) -> None:
    here = Installation(tmp_path)
    here.archive.write_bytes(here.archive.read_bytes()[:-200])
    here.want()
    here.start()
    result = restarting.result(here.settings)
    assert here.which == "now" and result is not None and result["ok"] is False and result["text"]
    assert not (tmp_path / restarting.WANTED).exists()


class Killed(BaseException):
    """Not an ``Exception``: nobody catches it, as nobody catches the end of a process."""


def start_and_kill(here: Installation, at: int) -> bool:
    """Start, and die instead of moving the file number ``at``. True: it was done before that."""
    moved = 0
    real = Path.replace

    def replace(self: Path, target: Any) -> Path:
        nonlocal moved
        moved += 1
        if moved == at:
            raise Killed
        return real(self, target)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "replace", replace)
        try:
            here.start()
        except Killed:
            return False
    return True


@ONLY_SQLITE
@pytest.mark.parametrize("twice", [False, True])
def test_killed_at_every_step_it_ends_with_one_or_the_other(tmp_path: Path, twice: bool) -> None:
    """After that it is started again and either goes on, or, killed at the same place once more, gives up
    and has the data it had."""
    template = Installation(tmp_path / "whole")
    ends: list[str] = []
    for at in range(1, 40):
        folder = tmp_path / f"at{at}"
        shutil.copytree(template.settings.data_dir, folder)
        here = template.moved_to(folder)
        here.want()
        if start_and_kill(here, at):
            break
        if twice:
            start_and_kill(here, at)
        here.start()
        result = restarting.result(here.settings)
        assert result is not None and not (folder / restarting.WANTED).exists()
        assert here.which == ("before" if result["ok"] else "now"), at
        assert here.settings.load_secret_key() == template.key
        ends.append(here.which)
    else:
        pytest.fail("it never came to an end")
    assert "before" in ends and ("now" in ends) == twice


@ONLY_SQLITE
def test_a_real_server_that_is_killed_in_the_middle(tmp_path: Path) -> None:
    here = Installation(tmp_path, rows=60_000)
    here.want()
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("THINGPRISM_")},
        "THINGPRISM_DATA_DIR": str(tmp_path),
        "THINGPRISM_EMBEDDED_RUNNER": "false",
        "THINGPRISM_UPDATE_CHECK": "false",
    }
    command = [sys.executable, "-c", "from thingprism.cli import main; main()", "all", "--host", "127.0.0.1"]
    half = tmp_path / "thingprism.db.restoring"

    def run() -> "subprocess.Popen[bytes]":
        port = ["--port", "0"]
        return subprocess.Popen([*command, *port], env=env, stderr=subprocess.PIPE)  # noqa: S603

    first = run()
    deadline = time.monotonic() + 60
    while not (half.exists() and half.stat().st_size > 1_000_000):
        assert first.poll() is None and time.monotonic() < deadline
        time.sleep(0.005)
    first.send_signal(signal.SIGKILL)
    first.communicate()
    assert here.which == "now" and (tmp_path / restarting.WANTED).exists()

    second = run()
    try:
        while (tmp_path / restarting.WANTED).exists():
            assert second.poll() is None and time.monotonic() < deadline + 60
            time.sleep(0.05)
        assert here.which == "before"
        result = restarting.result(here.settings)
        assert result is not None and result["ok"] is True
    finally:
        second.terminate()
        _, said = second.communicate(timeout=30)
    assert b"Restoring" in said and not half.exists()


@ONLY_SQLITE
def test_the_process_ends_with_the_number_that_means_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thingprism import cli

    class Server:
        started, should_exit = True, False

        def __init__(self, _config: Any) -> None: ...

        def run(self) -> None:
            restarting.restart()
            assert self.should_exit

    monkeypatch.setenv("THINGPRISM_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    with pytest.raises(SystemExit) as ended:
        cli.main(["api"])
    assert ended.value.code == restarting.RESTART == 86


# ---------------------------------------------------------------- from 0.0.x, another product


def test_administrators_are_told_once_what_became_of_the_earlier_version(
    app: FastAPI, client: TestClient, workspace_id: str, clean: Path
) -> None:
    def told() -> Any:
        response = client.get("/api/backups/earlier-version")
        assert response.status_code == 200
        return response.json()

    def leave(name: str) -> str:
        clean.mkdir(parents=True, exist_ok=True)
        (clean / name).write_bytes(b"x")
        return str(clean / name)

    later = f"{datetime.now(UTC) + timedelta(minutes=1):%Y%m%dT%H%M%SZ}"
    assert told() is None, "a new installation"
    leave(f"{later}-0040.sqlite3")
    leave("20200101T000000Z-0023.sqlite3")
    assert told() is None, "of a later upgrade, and from before this administrator was here"
    path = leave(f"{later}-0023.sqlite3")
    seen = told()
    assert Path(seen["backup"]) == Path(path).absolute() and seen["deployment"] == "source"
    assert client.post("/api/backups/earlier-version/told").status_code == 204
    assert client.post("/api/backups/earlier-version/told").status_code == 204
    assert told() is None

    # Somebody went back and upgraded again: there is another copy now.
    again = f"{datetime.now(UTC) + timedelta(minutes=2):%Y%m%dT%H%M%SZ}"
    leave(f"{again}-0023.tar.gz")
    assert told()["backup"].endswith(f"{again}-0023.tar.gz")

    add_member(app, workspace_id, "member@example.com", "admin")
    login_as(client, "member@example.com")
    assert client.get("/api/backups/earlier-version").status_code == 403, "not a matter of a workspace"
