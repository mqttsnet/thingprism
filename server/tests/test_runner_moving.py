"""Moving a sign-in between two computers (runner/moving.py), with fake official tools on both."""

import base64
import json
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations import bundle
from thingprism.integrations.providers.base import Movable, ToolFailed
from thingprism.integrations.providers.common.links import OWN
from thingprism.integrations.providers.registry import registry
from thingprism.runner.host import Host
from thingprism.runner.instances.profiles import SET_ASIDE, being_moved
from thingprism.runner.moving import about
from thingprism.runner.protocol import AccountSpec, Command, Kind, ToolSpec
from thingprism.runner.sealing import seal

from .computer import Computer
from .fake_tools import SECRET

TOOL = "codex"


@pytest.fixture
def home(tmp_path: Path) -> Iterator[Computer]:
    computer = Computer(tmp_path / "home")
    yield computer
    computer.close()


@pytest.fixture
def office(tmp_path: Path) -> Iterator[Computer]:
    computer = Computer(tmp_path / "office")
    yield computer
    computer.close()


def do(computer: Computer, kind: Kind, payload: dict[str, Any], host: Host | None = None) -> dict[str, Any]:
    """The last answer to a command, as the server gets it."""
    told: list[dict[str, Any]] = []
    host = host or Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)

    def reply(result: dict[str, Any], *, final: bool = True, ok: bool = True, reason: Any = None) -> None:
        told.append({"answer_ok": ok, "why": reason.code if reason else None, **result})

    host.handle(Command(id=uuid.uuid4(), kind=kind, payload=payload), reply)
    return told[-1]


def signed_in(computer: Computer, email: str = "me@example.com") -> tuple[AccountSpec, Path]:
    account = computer.account(TOOL)
    done = computer.sign_in(account, email)
    folder = computer.homes(account).account
    assert folder is not None and done.identity is not None
    computer.profiles.remember_identity(folder, done.identity)
    return account, folder


def pack(computer: Computer, account: AccountSpec, public: bytes, **more: Any) -> dict[str, Any]:
    spec = {"provider": account.provider, "account_id": str(account.id)}
    return do(computer, Kind.SIGN_IN_PACK, {**spec, "public": base64.b64encode(public).decode(), **more})


def which(account: AccountSpec) -> dict[str, Any]:
    return {"provider": account.provider, "account_id": str(account.id)}


def unpack(computer: Computer, account: AccountSpec, private: bytes, sealed: str) -> dict[str, Any]:
    host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)
    return do(computer, Kind.SIGN_IN_UNPACK, for_door(computer, host, account, private, sealed), host)


def for_door(
    computer: Computer, host: Host, account: AccountSpec, private: bytes, sealed: str
) -> dict[str, Any]:
    """What the server sends, once the computer has made a key for it."""
    number = str(uuid.uuid4())
    door = do(computer, Kind.SIGN_IN_KEY, {"numbers": [number]}, host)["keys"][number]
    key = seal(base64.b64decode(door), private, about(account.provider, account.id))
    spec = ToolSpec(account=account).model_dump(mode="json")
    return {**spec, "number": number, "key": base64.b64encode(key).decode(), "sealed": sealed}


def quota(computer: Computer, account: AccountSpec) -> dict[str, Any]:
    return do(computer, Kind.QUOTA, ToolSpec(account=account).model_dump(mode="json"))


def test_a_sign_in_moves_and_is_in_one_place_all_the_time(home: Computer, office: Computer) -> None:
    account, folder = signed_in(home)
    made_here = (folder / "installation_id").read_text()
    before = (folder / "auth.json").read_bytes()
    private, public = bundle.new_pair()

    packed = pack(home, account, public)
    assert packed["answer_ok"] and SECRET not in json.dumps(packed)
    assert not (folder / "auth.json").exists()
    assert quota(home, account)["why"] == "sign_in_moving", "nothing may renew it any more"

    there = office.account(TOOL)
    done = unpack(office, there, private, packed["sealed"])
    assert done["answer_ok"], done
    assert done["identity"]["email"] == "me@example.com"
    other = office.homes(there).account
    assert other is not None and (other / "auth.json").read_bytes() == before
    assert (other / "auth.json").stat().st_mode & 0o777 == 0o600
    assert (other / "installation_id").read_text() != made_here, "every computer has an id of its own"
    assert office.profiles.known_identity(other) == home.profiles.known_identity(folder)

    assert do(home, Kind.SIGN_IN_DROP, which(account))["ok"]
    assert not being_moved(folder) and SECRET not in "".join(
        p.read_text(errors="replace") for p in folder.rglob("*") if p.is_file()
    )
    assert home.profiles.known_identity(folder) is None
    assert do(home, Kind.SIGN_IN_DROP, which(account))["ok"], "told twice, done once"


def test_the_same_for_a_tool_that_does_not_say_who_is_signed_in(
    home: Computer, office: Computer, caplog: pytest.LogCaptureFixture
) -> None:
    """Grok Build. Nobody can compare the person there, and everything else holds."""
    account, there = home.account("grok"), office.account("grok")
    for computer in (home, office):
        computer.tools.install("grok")
    home.sign_in(account, "")
    folder = home.homes(account).account
    assert folder is not None
    before = (folder / "auth.json").read_bytes()
    private, public = bundle.new_pair()

    packed = pack(home, account, public)
    assert packed["answer_ok"] and not (folder / "auth.json").exists() and being_moved(folder)
    assert (folder / OWN / SET_ASIDE / "auth.json").read_bytes() == before, "nothing is deleted yet"
    with pytest.raises(ToolFailed, match="搬"):
        home.call(account)
    done = unpack(office, there, private, packed["sealed"])
    other = office.homes(there).account
    assert done["answer_ok"] and other is not None and (other / "auth.json").read_bytes() == before
    assert (other / "auth.json").stat().st_mode & 0o777 == 0o600
    again = unpack(office, there, private, packed["sealed"])
    assert again["why"] == "move_signed_in_here"
    assert do(home, Kind.SIGN_IN_DROP, which(account))["ok"]
    assert not list(folder.rglob("auth.json"))
    assert SECRET not in json.dumps([packed, done, again]) + caplog.text


def test_put_back_as_it_was(home: Computer) -> None:
    account, folder = signed_in(home)
    before = (folder / "auth.json").read_bytes()
    assert pack(home, account, bundle.new_pair()[1])["answer_ok"]
    for _ in range(2):
        assert do(home, Kind.SIGN_IN_BACK, which(account))["ok"]
        assert (folder / "auth.json").read_bytes() == before and not being_moved(folder)
    assert quota(home, account)["answer_ok"]


def test_who_signed_in_anew_meanwhile_keeps_that(home: Computer) -> None:
    account, folder = signed_in(home)
    assert pack(home, account, bundle.new_pair()[1])["answer_ok"]
    (folder / "auth.json").write_text("newer")
    assert do(home, Kind.SIGN_IN_BACK, which(account))["ok"]
    assert (folder / "auth.json").read_text() == "newer"


def test_asked_twice_the_answer_is_the_same_sign_in(home: Computer) -> None:
    """The first answer was lost on its way."""
    account, _ = signed_in(home)
    private, public = bundle.new_pair()
    answers = [pack(home, account, public)["sealed"] for _ in range(2)]
    assert len({bundle.unseal(private, base64.b64decode(a)) for a in answers}) == 1


def test_it_survives_a_restart(home: Computer) -> None:
    account, folder = signed_in(home)
    assert pack(home, account, bundle.new_pair()[1])["answer_ok"]
    home.supervisor = home.new_supervisor()
    assert quota(home, account)["why"] == "sign_in_moving"
    assert do(home, Kind.SIGN_IN_BACK, which(account))["ok"]
    assert (folder / "auth.json").exists()


def test_not_while_somebody_uses_it(home: Computer, monkeypatch: pytest.MonkeyPatch) -> None:
    account, folder = signed_in(home)
    monkeypatch.setattr(home.supervisor, "in_use", lambda path: path == folder)
    assert pack(home, account, bundle.new_pair()[1])["why"] == "account_in_use"
    assert (folder / "auth.json").exists() and not being_moved(folder)


def test_a_window_that_opens_in_the_same_moment_keeps_its_sign_in(
    home: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not in use when it was looked at, in use a moment later: everything goes back."""
    account, folder = signed_in(home)
    answers = iter([False, True])
    monkeypatch.setattr(home.supervisor, "in_use", lambda _path: next(answers))
    assert pack(home, account, bundle.new_pair()[1])["why"] == "account_in_use"
    assert (folder / "auth.json").exists() and not being_moved(folder)


def test_it_waits_for_a_question_that_is_being_asked(home: Computer) -> None:
    """Reading a quota may renew the sign-in: what is taken along has to be the renewed one."""
    account, folder = signed_in(home)
    private, public = bundle.new_pair()
    answer: dict[str, Any] = {}
    with home.supervisor.preparer.calling(ToolSpec(account=account), in_use=home.supervisor.in_use):
        moving = threading.Thread(target=lambda: answer.update(pack(home, account, public)))
        moving.start()
        moving.join(0.3)
        assert moving.is_alive() and (folder / "auth.json").exists()
        (folder / "auth.json").write_text("renewed")
    moving.join(10)
    packed = json.loads(bundle.unseal(private, base64.b64decode(answer["sealed"])))
    assert base64.b64decode(packed["files"]["auth.json"]) == b"renewed"


def test_what_cannot_be_moved_says_so(home: Computer) -> None:
    public = bundle.new_pair()[1]
    nobody = home.account(TOOL)
    assert pack(home, nobody, public)["why"] == "sign_in_missing"
    home.homes(nobody)
    assert pack(home, nobody, public)["why"] == "sign_in_missing"
    account, folder = signed_in(home)
    assert pack(home, account, public, existing=True)["why"] == "move_original"
    assert (folder / "auth.json").exists()
    assert pack(home, home.account("claude"), public)["why"] == "move_not_offered"
    (folder / "auth.json").write_bytes(b"x" * (1024 * 1024 + 1))
    assert pack(home, account, public)["why"] == "move_too_large"
    assert (folder / "auth.json").exists() and not being_moved(folder)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda p: p["files"].update({"../../evil": "eA=="}), "move_unreadable"),
        (lambda p: p["files"].update({"config.toml": "eA=="}), "move_unreadable"),
        (lambda p: p.update(files={}), "move_unreadable"),
        (lambda p: p.update(provider="claude"), "move_unreadable"),
        (lambda p: p.update(version=2), "move_unreadable"),
        (lambda p: p["files"].update({"auth.json": "no base64!"}), "move_unreadable"),
        (lambda p: p.update(person="somebody-else"), "move_other_person"),
        (lambda p: p["files"].update({"auth.json": "e30="}), "move_not_accepted"),
    ],
)
def test_nothing_of_a_bad_one_stays(home: Computer, office: Computer, change: Any, why: str) -> None:
    account, _ = signed_in(home)
    private, public = bundle.new_pair()
    packed = json.loads(bundle.unseal(private, base64.b64decode(pack(home, account, public)["sealed"])))
    change(packed)
    sealed = base64.b64encode(bundle.seal(public, json.dumps(packed).encode())).decode()
    there = office.account(TOOL)
    assert unpack(office, there, private, sealed)["why"] == why
    folder = office.homes(there).account
    assert folder is not None and not (folder / "auth.json").exists()
    assert not (office.root / "evil").exists() and not (folder / "config.toml").is_file()


def test_only_for_the_one_it_was_sealed_for_and_never_over_another(home: Computer, office: Computer) -> None:
    account, _ = signed_in(home)
    private, public = bundle.new_pair()
    sealed = pack(home, account, public)["sealed"]
    assert unpack(office, office.account(TOOL), bundle.new_pair()[0], sealed)["why"] == "move_unreadable"
    there, folder = signed_in(office, "somebody@example.com")
    before = (folder / "auth.json").read_bytes()
    assert unpack(office, there, private, sealed)["why"] == "move_signed_in_here"
    assert (folder / "auth.json").read_bytes() == before


def test_after_a_restart_the_door_is_closed(home: Computer, office: Computer) -> None:
    """The key was only in memory: what still waits for it can be opened by nobody."""
    account, _ = signed_in(home)
    private, public = bundle.new_pair()
    sealed = pack(home, account, public)["sealed"]
    before = Host(office.profiles, machine=office.machine, supervisor=office.supervisor)
    payload = for_door(office, before, office.account(TOOL), private, sealed)
    assert do(office, Kind.SIGN_IN_UNPACK, payload)["why"] == "move_unreadable"


def test_what_is_taken_along_is_private_to_the_account() -> None:
    """A shared file would take the other accounts' things along, too."""
    from fnmatch import fnmatch

    for provider in registry.all():
        if provider.movable is None:
            continue
        assert isinstance(provider.movable, Movable) and provider.isolation is not None
        for name in provider.movable.files:
            assert Path(name).name == name and name != OWN
            assert any(fnmatch(name, pattern) for pattern in provider.isolation.private), name
            assert "move" in provider.supports
    assert SET_ASIDE not in {s.name for p in registry.all() if p.isolation for s in p.isolation.shared}
