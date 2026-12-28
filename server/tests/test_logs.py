"""The platform's log (modules/logs): what happened stays even when the action rolled back, one action
is one trace, repeats are counted, secrets never get in, and everybody sees only what they may."""

import io
import json
import logging
import os
import time
import uuid
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.core.reasons import reason
from thingprism.core.trace import LogEvent, deliver, event, trace
from thingprism.modules.devices import service as devices
from thingprism.modules.logs import files, keeper
from thingprism.modules.logs.models import LogEventRow, LogRef
from thingprism.runner.protocol import Happened

from .conftest import add_member, login_as
from .hub import Hub

CANARIES = {
    "api key": "sk-canary0123456789abcdef",
    "bearer": "canaryBearer0123456789",
    "proxy password": "canary-proxy-pw",
    "sign-in code": "canary-code-9x8y",
    "cookie": "canary-cookie-value",
    "password": "canary-password",
    "device code": "K7QD-M2XP",
    "home": "canaryhome",
}
SPOKEN = (
    f"key {CANARIES['api key']}, Authorization: Bearer {CANARIES['bearer']}\n"
    f"socks5://u:{CANARIES['proxy password']}@proxy.example:1080 refused\n"
    f"http://localhost:1455/auth/callback?code={CANARIES['sign-in code']}&state=s\n"
    f"Cookie: sid={CANARIES['cookie']}\n"
    f"--password {CANARIES['password']}\n"
    f"Enter code {CANARIES['device code']}\n"
    f"reading /Users/{CANARIES['home']}/.tool/auth.json"
)


def logs(hub: Hub, **params: Any) -> list[dict[str, Any]]:
    return hub.call("GET", "/logs", params={"limit": 200, **params})["items"]


def say(hub: Hub, code: str = "proxy.exit_changed", text: str = "出口变了", **more: Any) -> str:
    return event(code, text, workspace_id=hub.ws, **more)


def test_a_failed_action_is_in_the_log_although_it_was_rolled_back(hub: Hub) -> None:
    account = uuid.uuid4()
    what: Any = {"params": {"name": "商城"}, "workspace_id": hub.ws, "refs": {"account_id": account}}
    with (
        pytest.raises(Conflict) as error,
        hub.session(),
        trace("instance.start", "启动「商城」", **what) as t,
    ):
        t.step("proxy", "检查代理")
        raise Conflict.because(reason("used_up"))
    assert error.value.trace_id == t.id

    steps = hub.call("GET", f"/logs/traces/{t.id}")

    assert [(e["step"], e["state"]) for e in steps] == [
        (None, "started"),
        ("proxy", "started"),
        ("proxy", "failed"),
        (None, "failed"),
    ]
    last = steps[-1]
    assert (last["code"], last["params"]) == ("instance.start", {"name": "商城"})
    assert last["reason"]["code"] == "used_up"
    assert last["hint"]["text"] and last["action"] == "switch_account"
    assert [e["trace_id"] for e in logs(hub, ref=str(account))] == [t.id] * 4


def test_the_list_can_be_narrowed_and_paged(hub: Hub) -> None:
    say(hub, text="第一")
    say(hub, "account.resting", "第二", level="warn", reason=reason("rate_limited"))
    say(hub, "system.disk", "磁盘 100%_满", level="error")
    assert [e["text"] for e in logs(hub)] == ["磁盘 100%_满", "第二", "第一"]
    assert [e["text"] for e in logs(hub, level="warn")] == ["磁盘 100%_满", "第二"]
    assert [e["text"] for e in logs(hub, area="account")] == ["第二"]
    assert [e["text"] for e in logs(hub, q="100%_")] == ["磁盘 100%_满"], "searched literally"
    assert [e["text"] for e in logs(hub, q="rate_limited")] == ["第二"]
    page = hub.call("GET", "/logs", params={"limit": 2})
    rest = hub.call("GET", "/logs", params={"limit": 2, "before": page["before"]})
    assert [e["text"] for e in rest["items"]] == ["第一"] and rest["before"] is None


def test_the_same_thing_within_a_minute_is_counted(hub: Hub) -> None:
    for _ in range(5):
        say(hub, refs={"proxy_id": uuid.UUID(int=1)})
    say(hub, refs={"proxy_id": uuid.UUID(int=2)})
    assert [e["count"] for e in logs(hub)] == [1, 5]
    for _ in range(2):
        with trace("proxy.check", "检测代理", workspace_id=hub.ws):
            pass
    assert len(logs(hub, q="proxy.check")) == 4, "the steps of an action are never merged"


def test_no_secret_gets_in_through_any_door(hub: Hub) -> None:
    say(hub, text=SPOKEN[:290], detail={"output": SPOKEN.splitlines(), "password": CANARIES["password"]})
    with pytest.raises(RuntimeError), trace("sign_in.start", "登录", workspace_id=hub.ws):
        raise RuntimeError(SPOKEN)
    said: Any = {"workspace_id": hub.ws, "detail": {"lines": [SPOKEN]}}
    deliver(LogEvent(area="device", code="device.said", text="来自电脑", **said))
    log = logging.getLogger("thingprism.test")
    log.warning("said: %s", SPOKEN)
    in_a_local = CANARIES["password"]
    try:
        raise ValueError(f"bad {CANARIES['api key']}")
    except ValueError:
        log.exception("failed with %d characters", len(in_a_local))

    technical = hub.call("GET", "/logs/technical", params={"limit": 500})
    shown = json.dumps([logs(hub), technical], ensure_ascii=False)
    package = hub.call("POST", "/logs/export")
    archive = zipfile.ZipFile(io.BytesIO(package.content))
    packed = "\n".join(archive.read(n).decode() for n in archive.namelist())
    on_disk = "\n".join(p.read_text() for p in files.newest(hub.app.state.settings.data_dir))

    for what, value in CANARIES.items():
        for where, text in (("the pages", shown), ("the export", packed), ("the files", on_disk)):
            assert value not in text, f"{where} show the {what}"
    assert "proxy.example" in packed, "the address itself helps and stays"
    assert {"README.txt", "events.jsonl", "technical/server.jsonl"} <= set(archive.namelist())
    for line in archive.read("events.jsonl").decode().splitlines():
        json.loads(line)


def test_members_see_the_log_but_not_other_peoples_computers(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    add_member(hub.app, hub.workspace_id, "viewer@example.com", "viewer")
    people = {m["email"]: uuid.UUID(m["user_id"]) for m in hub.call("GET", "/members")}
    laptop = hub.computer("同事的电脑", owner_id=people["member@example.com"], embedded=False)
    say(hub, "device.said", "只和这台电脑有关", refs={"device_id": laptop.id})
    say(hub, text="和大家有关")
    assert [e["text"] for e in logs(hub)] == ["和大家有关"], "not even an admin looks into it"
    login_as(hub.client, "member@example.com")
    assert [e["text"] for e in logs(hub)] == ["和大家有关", "只和这台电脑有关"]
    for method, path in (("DELETE", "/logs"), ("POST", "/logs/export"), ("GET", "/logs/technical")):
        assert hub.refused(method, path)["code"] == "permission_denied"
    login_as(hub.client, "viewer@example.com")
    assert hub.refused("GET", "/logs")["code"] == "permission_denied"


def test_a_workspace_reads_only_its_own_log(hub: Hub) -> None:
    trace_id = event("system.start", "服务启动了")
    foreign = event("account.added", "别处", workspace_id=uuid.uuid4())
    assert logs(hub) == []
    assert hub.call("GET", f"/logs/traces/{trace_id}") == hub.call("GET", f"/logs/traces/{foreign}") == []


def test_what_is_kept_and_for_how_long(hub: Hub) -> None:
    now = utcnow()

    def old(days: int, level: str) -> None:
        with hub.session() as session:
            row = LogEventRow(workspace_id=hub.ws, trace_id="t", level=level, area="system", code="x")
            row.at, row.text = now - timedelta(days=days), f"{days} {level}"
            row.params, row.refs, row.detail = {}, {}, {}
            session.add(row)
            session.flush()
            session.add(LogRef(ref_id=uuid.uuid4(), event_id=row.id))

    for days, level in ((8, "info"), (8, "error"), (20, "error"), (22, "error"), (40, "info"), (5, "warn")):
        old(days, level)
    assert hub.call("GET", "/log-settings") == {"keep_days": 30, "technical": "normal"}

    def left() -> set[str]:
        with hub.session() as session:
            keeper.forget(session, now)
        with hub.session() as session:
            texts = session.scalars(select(LogEventRow.text)).all()
            assert len(session.scalars(select(LogRef)).all()) == len(texts), "what points at them goes too"
            return set(texts)

    assert left() == {"8 info", "8 error", "20 error", "22 error", "5 warn"}
    hub.call("PUT", "/log-settings", json={"keep_days": 7})
    assert left() == {"8 error", "20 error", "5 warn"}
    hub.call("DELETE", "/logs", status=204)
    assert logs(hub) == []


def test_detailed_logging_turns_itself_off(hub: Hub) -> None:
    logger = logging.getLogger("thingprism")
    try:
        assert hub.call("PUT", "/log-settings", json={"technical": "detailed"})["technical"] == "detailed"
        assert logger.level == logging.DEBUG
        with hub.session() as session:
            assert keeper.detailed(session, utcnow())
            assert not keeper.detailed(session, utcnow() + timedelta(hours=25))
    finally:
        hub.call("PUT", "/log-settings", json={"technical": "normal"})
    assert logger.level == logging.NOTSET


def test_technical_lines_are_read_back_newest_first(tmp_path: Path) -> None:
    handler = files.install(tmp_path, "server")
    log = logging.getLogger("thingprism.test")
    try:
        for n in range(5):
            log.info("line %d", n)
        with trace("system.test", "测试") as t:
            log.info("inside")
    finally:
        files.remove(handler)
    path = tmp_path / "logs" / "server.jsonl"
    path.write_text(path.read_text() + '{"at": "2026-12-27T1')  # cut off by a crash
    page = files.read(tmp_path, process="server", query="line", before=None, limit=3)
    assert [line.text for line in page.lines] == ["line 4", "line 3", "line 2"]
    assert files.read(tmp_path, process="runner", query="", before=None, limit=3).lines == []
    [inside] = files.read(tmp_path, process=None, query="inside", before=None, limit=3).lines
    assert (inside.trace_id, inside.process) == (t.id, "server")


def kept(hub: Hub) -> list[str]:
    hub.app.state.log_keeper.flush()
    with hub.session() as session:
        query = select(LogEventRow.text).where(LogEventRow.code == "x").order_by(LogEventRow.id)
        return list(session.scalars(query))


def test_one_event_that_cannot_be_written_takes_no_other_along(
    hub: Hub, caplog: pytest.LogCaptureFixture
) -> None:
    """It may come from one member's computer; the log of everybody else has nothing to do with it."""
    keeper_ = hub.app.state.log_keeper
    kept(hub)
    bad = LogEvent(area="device", code="x", text="bad", refs={"device_id": "computer-7"})
    unwritable = bad.model_copy(update={"detail": {"what": object()}})  # no database takes this
    for number in range(9):
        keeper_.take(unwritable if number == 4 else LogEvent(area="device", code="x", text=f"good {number}"))
    assert kept(hub) == [f"good {n}" for n in range(9) if n != 4]
    [said] = [r.getMessage() for r in caplog.records if "not kept" in r.getMessage()]
    assert "computer-7" in said and "'x'" in said

    keeper_.take(bad)
    assert "bad" in kept(hub), "the first was never written, so this one is not only counted on it"


def test_without_a_database_nothing_is_tried_one_by_one(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    keeper_ = hub.app.state.log_keeper
    kept(hub)
    tries: list[int] = []

    def away(session: Any, batch: list[Any]) -> None:
        tries.append(len(batch))
        raise OperationalError("INSERT", {}, Exception("the database is away"))

    with monkeypatch.context() as patch:
        patch.setattr(keeper_, "_write", away)
        for number in range(8):
            keeper_.take(LogEvent(area="device", code="x", text=f"lost {number}"))
        assert kept(hub) == [] and tries == [8]
    keeper_.take(LogEvent(area="device", code="x", text="after"))
    assert kept(hub) == ["after"]


def test_what_a_computer_writes_into_the_log_is_checked_first(hub: Hub) -> None:
    """The computer is a member's own, so a line may hold anything."""
    laptop = hub.computer()
    kept(hub)
    line = {"area": "device", "code": "x", "level": "info"}
    lines = [
        {**line, "text": "a\0b", "params": {"n\0": "c\0d"}, "detail": {"deep": ["e\0"]}},
        {**line, "text": "too long", "duration_ms": 2**40},
        {**line, "text": "long ago", "at": "0001-01-01T00:00:00+14:00"},
        {**line, "text": "far ahead", "at": "9999-12-31T23:59:59+00:00"},
        {**line, "text": "no zone", "at": "2026-01-01T00:00:00"},
        {"text": "no event"},
        {**line, "text": "good"},
    ]
    with hub.session() as session:
        devices.happened(session, laptop.id, Happened(log=lines))
    assert kept(hub) == ["ab", "too long", "long ago", "far ahead", "good"]
    with hub.session() as session:
        rows = {r.text: r for r in session.scalars(select(LogEventRow).where(LogEventRow.code == "x"))}
        assert (rows["ab"].params, rows["ab"].detail) == ({"n": "cd"}, {"deep": ["e"]})
        assert rows["too long"].duration_ms is None
        assert all(abs(rows[t].at - utcnow()) < timedelta(minutes=1) for t in ("long ago", "far ahead"))


def test_a_nul_in_a_text_is_a_wrong_request(hub: Hub) -> None:
    """PostgreSQL has no place for it and answered with a 500. SQLite takes it."""
    answer = hub.client.patch("/api/auth/me", json={"display_name": "a\0b"})
    if hub.app.state.engine.dialect.name == "sqlite":
        assert answer.status_code == 200
        return
    assert (answer.status_code, answer.json()["error"]["code"]) == (422, "validation_error")
    asked = hub.client.post("/api/auth/login", json={"email": "a\0@example.com", "password": "x" * 12})
    assert (asked.status_code, asked.json()["error"]["code"]) == (422, "validation_error")
    assert hub.client.get("/api/auth/me").json()["display_name"] != "a", "nothing was changed"


def test_the_file_that_is_written_to_is_never_taken_away(tmp_path: Path) -> None:
    """After a week without a line, or when the clock jumps, its lines went into a deleted file."""
    handler = files.install(tmp_path, "server")
    try:
        logging.getLogger("thingprism").warning("before the quiet week")
        old = tmp_path / files.FOLDER / "server.jsonl.1"
        old.write_text("{}\n")
        long_ago = time.time() - files.KEEP_SECONDS - 60
        for path in (old, tmp_path / files.FOLDER / "server.jsonl"):
            os.utime(path, (long_ago, long_ago))
        files.prune(tmp_path)
        logging.getLogger("thingprism").warning("after the quiet week")
    finally:
        files.remove(handler)
    assert not old.exists()
    page = files.read(tmp_path, process="server", query="quiet week", before=None, limit=5)
    assert [line.text for line in page.lines] == ["after the quiet week", "before the quiet week"]


def test_pages_lose_no_line_of_the_same_moment(tmp_path: Path) -> None:
    folder = tmp_path / "logs"
    folder.mkdir()
    at = "2026-12-27T12:00:00.000000+00:00"
    for process, lines in (("server", 5), ("runner", 4)):
        text = "".join(json.dumps({"at": at, "n": n, "text": f"{process} {n}"}) + "\n" for n in range(lines))
        (folder / f"{process}.jsonl").write_text(text)
    seen: list[str] = []
    before: str | None = None
    for _ in range(20):
        page = files.read(tmp_path, process=None, query="", before=before, limit=2)
        seen += [line.text for line in page.lines]
        before = page.before
        if before is None:
            break
    assert seen == [f"server {n}" for n in (4, 3, 2, 1, 0)] + [f"runner {n}" for n in (3, 2, 1, 0)]
    assert files.read(tmp_path, process=None, query="", before="nonsense", limit=2).lines, (
        "read from the start"
    )


def test_new_events_are_streamed(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    from thingprism.modules.logs import api

    monkeypatch.setattr(api, "STREAM_SECONDS", 1.5)
    monkeypatch.setattr(api, "LOOK_EVERY", 0.05)
    say(hub, text="之前")
    before = logs(hub)[0]["id"]
    say(hub, text="之后")
    hub.app.state.log_keeper.flush()
    client: TestClient = hub.client
    url = f"/api/workspaces/{hub.workspace_id}/logs/stream"
    with client.stream("GET", url, headers={"last-event-id": before}) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = [line for line in response.iter_lines() if line.startswith("data:")]
    assert [json.loads(line[5:])["text"] for line in lines] == ["之后"], "it goes on where the page was"
