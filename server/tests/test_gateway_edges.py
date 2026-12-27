"""What somebody could try at the gateway who has a key, shares an address with one, or is a vendor."""

import json
import uuid
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from thingprism.modules.accounts import service as accounts

from .conftest import login_owner
from .llm_fakes import CHAT_USAGE, Script, chat_stream
from .served import served
from .test_gateway import DEEPSEEK, OPENAI, Desk, desk, vendors
from .test_gateway_stopping import _pausing
from .test_gateway_team import Team, team

__all__ = ["DEEPSEEK", "desk", "team", "vendors"]

PLAIN = "0f3c9a52-7d1e-4b86-9c55-2ad7f0b1c9e4"  # some vendors' keys look like any other ID
SAID = {"model": "gpt-5.5", "messages": [{"role": "user", "content": "x"}]}


@pytest.fixture
def ready(desk: Desk) -> tuple[Desk, dict[str, Any]]:
    desk.account("openai")
    desk.read_lists()
    return desk, desk.app()


def keep(desk: Desk, account: uuid.UUID, key: str) -> None:
    with desk.hub.session() as session:
        accounts.keep_key(desk.hub.app.state.secret_box, session.get_one(accounts.Account, account), key)


# ------------------------------------------------------------------ whose key it is


def test_a_dissolved_pool_does_not_open_every_key(team: Team) -> None:
    login_owner(team.hub.client)
    app = team.desk.app(name="Only the pool", pool_id=team.pool)
    everything = team.desk.app(name="All")
    team.hub.call("DELETE", f"/pools/{team.pool}", status=204)
    team.desk.vendors.asked.clear()
    after = team.desk.ask(app["key"], model="deepseek-flash")
    assert (after.status_code, after.json()["error"]["code"]) == (403, "gateway_pool_gone")
    assert team.desk.vendors.asked == []
    shown = {a["name"]: (a["pool_id"], a["pool_gone"]) for a in team.hub.call("GET", "/gateway/apps")}
    assert shown["Only the pool"] == (None, True) and shown["All"] == (None, False)
    assert team.desk.ask(everything["key"], model="deepseek-flash").status_code == 200
    # Every key again, but only because somebody has said so.
    team.hub.call("PATCH", f"/gateway/apps/{app['id']}", json={"name": "Renamed"})
    assert team.desk.ask(app["key"], model="deepseek-flash").status_code == 403
    team.hub.call("PATCH", f"/gateway/apps/{app['id']}", json={"pool_id": None})
    assert team.desk.ask(app["key"], model="deepseek-flash").status_code == 200


def test_who_was_disabled_is_not_answered_until_they_are_let_in_again(team: Team) -> None:
    app = team.app()
    login_owner(team.hub.client)

    def become(status: str) -> int:
        path = f"/api/admin/users/{team.member}"
        assert team.hub.client.patch(path, json={"status": status}).status_code == 200
        answer = team.desk.ask(app["key"])
        if answer.status_code != 200:
            assert answer.json()["error"]["code"] == "gateway_person_disabled"
        return answer.status_code

    assert [become("disabled"), become("active")] == [403, 200]


def test_an_answer_ends_when_its_person_is_disabled(team: Team) -> None:
    app = team.app()
    login_owner(team.hub.client)
    team.desk.vendors.script(OPENAI, _pausing("chat"))
    with served(team.hub.app) as port:
        headers = {"x-api-key": app["key"]}
        with httpx2.stream(
            "POST", f"http://127.0.0.1:{port}/v1/chat/completions", json={**SAID, "stream": True},
            headers=headers, timeout=20, trust_env=False,
        ) as answer:  # fmt: skip
            lines = answer.iter_lines()
            assert "data:" in next(lines)
            path = f"/api/admin/users/{team.member}"
            assert team.hub.client.patch(path, json={"status": "disabled"}).status_code == 200
            assert "gateway_person_disabled" in "\n".join(lines)


def test_wrong_keys_of_others_lock_nobody_out(ready: tuple[Desk, dict[str, Any]]) -> None:
    """A web page can send requests to this computer from the user's own browser. Behind a proxy of the
    server's own everybody has the same address."""
    desk, app = ready
    page = TestClient(desk.hub.app)
    for _ in range(25):
        assert page.post("/v1/chat/completions", content="x").status_code == 401  # no key is no guess
    guesses = [page.post("/v1/messages", headers={"x-api-key": f"tpg_{i}"}).status_code for i in range(25)]
    assert guesses[0] == 401 and guesses[-1] == 429
    assert desk.ask(app["key"]).status_code == 200


# ------------------------------------------------------------------ what a vendor says and sets


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("key", [PLAIN, "hello-kitty-9", "a1b2c3d4e5f60718.QwErTyUiOp12"])
def test_an_error_does_not_carry_the_accounts_key(
    desk: Desk, caplog: pytest.LogCaptureFixture, key: str, stream: bool
) -> None:
    caplog.set_level("DEBUG", logger="thingprism")
    keep(desk, desk.account("openai"), key)
    desk.read_lists()
    app = desk.app()
    for words in (f"Invalid request for {key}: temperature is out of range", "x" * 480 + f" {key}"):
        said = {"error": {"message": words, "type": "invalid_request_error"}}
        desk.vendors.script(OPENAI, Script(body=said, status=400))
        answer = desk.ask(app["key"], stream=stream)
        assert answer.status_code == 400
        for part in (key, key[:8]):
            assert part not in answer.text and part not in caplog.text
        assert "x" * 100 in answer.text or "temperature is out of range" in answer.text


def test_a_cookie_of_one_account_does_not_go_out_with_another(desk: Desk) -> None:
    first, second = desk.account("openai"), desk.account("openai")
    keep(desk, first, "sk-first-000000000001")
    keep(desk, second, "sk-second-00000000002")
    desk.read_lists()
    app = desk.app()
    cookie = {"set-cookie": "session=of-the-first-account; Path=/"}
    with served(desk.hub.app) as port, httpx2.Client(
        base_url=f"http://127.0.0.1:{port}", headers={"x-api-key": app["key"]}, trust_env=False
    ) as client:  # fmt: skip
        script = Script(chat_stream({"content": "x"}, usage=CHAT_USAGE), headers=cookie)
        desk.vendors.script(OPENAI, script)
        client.post("/v1/chat/completions", json=SAID)
        used = desk.vendors.asked[0][1].headers["authorization"]
        with desk.hub.session() as session:
            gone = first if used.endswith("0001") else second
            session.execute(update(accounts.Account).where(accounts.Account.id == gone).values(paused=True))
        client.post("/v1/chat/completions", json=SAID)
    sent = [
        (request.headers["authorization"], request.headers.get("cookie")) for _, request in desk.vendors.asked
    ]
    assert len({key for key, _ in sent}) == 2 and [cookie for _, cookie in sent] == [None, None]
    assert json.dumps(sent)
