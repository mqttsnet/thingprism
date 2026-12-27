"""Forwarding the title of a notification: what each service is sent, and what its refusals mean."""

import base64
import hashlib
import hmac
import json
import socket
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from thingprism.integrations.forwarding import (
    PLACES,
    ForwardFailed,
    Notice,
    Target,
    check_address,
    dingtalk,
    feishu,
    hint_of,
    send,
    webhook,
)
from thingprism.integrations.web import AddressRule, Outbound

KEY = "canary-key-0123456789"
PUBLIC, PRIVATE = "93.184.215.14", "192.168.1.20"
NOTICE = Notice("Codex 在等你批准", "waiting", datetime(2026, 12, 27, 12, tzinfo=UTC))
ADDRESSES = {
    "wecom": f"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={KEY}",
    "feishu": f"https://open.feishu.cn/open-apis/bot/v2/hook/{KEY}",
    "dingtalk": f"https://oapi.dingtalk.com/robot/send?access_token={KEY}",
    "bark": f"https://api.day.app/{KEY}/",
    "ntfy": f"https://ntfy.sh/{KEY}",
    "webhook": f"https://hooks.example/in/{KEY}",
}


class Receiver:
    """Every service at once."""

    def __init__(
        self, status: int = 200, answer: Any = None, *, address: str = PUBLIC, own_network: bool = True
    ) -> None:
        self.status, self.answer, self.address, self.own_network = status, answer, address, own_network
        self.got: list[httpx2.Request] = []

    def outbound(self) -> Outbound:
        def resolver(host: str, port: int, **_: Any) -> list[tuple[Any, ...]]:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (self.address, port))]

        def handle(request: httpx2.Request) -> httpx2.Response:
            self.got.append(request)
            if isinstance(self.answer, Exception):
                raise self.answer
            return httpx2.Response(self.status, json=self.answer)

        rule = AddressRule(own_network=self.own_network, resolver=resolver)
        return Outbound(transport=httpx2.MockTransport(handle), addresses=rule)

    def send(self, place: str, address: str | None = None, *, secret: str = "") -> Any:
        send(PLACES[place], Target(address or ADDRESSES[place], secret), NOTICE, outbound=self.outbound())
        return json.loads(self.got[-1].content)


def _code(work: Callable[[], object]) -> str:
    with pytest.raises(ForwardFailed) as caught:
        work()
    assert KEY not in str(caught.value) and caught.value.__cause__ is None
    return caught.value.code


# ------------------------------------------------------------------ what is sent


def test_each_service_gets_the_title_in_its_own_form() -> None:
    assert ADDRESSES.keys() == PLACES.keys()
    text = f"ThingPrism：{NOTICE.title}"
    receiver = Receiver()
    assert receiver.send("wecom") == {"msgtype": "text", "text": {"content": text}}
    assert receiver.send("feishu") == {"msg_type": "text", "content": {"text": text}}
    assert receiver.send("dingtalk") == {"msgtype": "text", "text": {"content": text}}
    bark = receiver.send("bark")
    assert bark == {"device_key": KEY, "title": "ThingPrism", "body": NOTICE.title, "group": "ThingPrism"}
    assert receiver.got[-1].url.path == "/push"
    ntfy = receiver.send("ntfy", secret="tk_1")
    assert ntfy == {"topic": KEY, "title": "ThingPrism", "message": NOTICE.title}
    assert receiver.got[-1].url.path == "/" and receiver.got[-1].headers["authorization"] == "Bearer tk_1"
    hook = receiver.send("webhook")
    assert hook == {
        "source": "thingprism",
        "kind": "waiting",
        "title": NOTICE.title,
        "at": "2026-12-27T12:00:00+00:00",
    }


@pytest.mark.parametrize("place", ["feishu", "wecom", "dingtalk"])
def test_a_name_calls_nobody_in_a_group(place: str) -> None:
    title = '窗口「<at user_id="all">所有人</at>」在等你\n第二行'
    body = json.dumps(
        PLACES[place].post(Target(ADDRESSES[place]), Notice(title, "k", NOTICE.at)).body, ensure_ascii=False
    )
    assert "<" not in body and "\\n" not in body and "所有人" in body


def test_servers_of_ones_own_below_a_path() -> None:
    receiver = Receiver()
    assert receiver.send("ntfy", "https://home.example/push/alerts")["topic"] == "alerts"
    assert receiver.got[-1].url.path == "/push/"
    assert _code(lambda: receiver.send("ntfy", "https://ntfy.sh/")) == "forward_bad_address"
    assert _code(lambda: receiver.send("bark", "https://api.day.app")) == "forward_bad_address"


def test_signatures() -> None:
    """Worked out here once more from the description, not with the code that is tested."""
    stamp, secret = "1599360473", "SECdemo"
    expected = hmac.new(f"{stamp}\n{secret}".encode(), b"", hashlib.sha256).digest()
    assert feishu.signature(secret, stamp)["sign"] == base64.b64encode(expected).decode()
    expected = hmac.new(secret.encode(), f"{stamp}\n{secret}".encode(), hashlib.sha256).digest()
    assert dingtalk.signature(secret, stamp)["sign"] == base64.b64encode(expected).decode()

    receiver = Receiver()
    assert receiver.send("feishu", secret=secret).keys() == {"timestamp", "sign", "msg_type", "content"}
    receiver.send("dingtalk", secret=secret)
    query = parse_qs(receiver.got[-1].url.query.decode())
    assert query["access_token"] == [KEY] and len(query["timestamp"][0]) == 13 and query["sign"]
    receiver.send("webhook", secret=secret)
    request = receiver.got[-1]
    seconds, given = (part.split("=")[1] for part in request.headers["x-thingprism-signature"].split(","))
    signed = f"{seconds}.".encode() + request.content  # the very bytes that arrived
    assert given == hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    other = webhook.signature("other", json.loads(request.content), int(seconds))
    assert other["X-ThingPrism-Signature"] != request.headers["x-thingprism-signature"]


# ------------------------------------------------------------------ what comes back


@pytest.mark.parametrize(
    ("place", "status", "answer", "code"),
    [
        ("wecom", 200, {"errcode": 45009, "errmsg": "api freq out of limit"}, "forward_too_often"),
        ("wecom", 200, {"errcode": 93000, "errmsg": "invalid webhook url"}, "forward_gone"),
        ("wecom", 200, {"errcode": 40008}, "forward_refused"),
        ("feishu", 200, {"code": 19021, "msg": "sign match fail"}, "forward_wrong_secret"),
        ("feishu", 200, {"code": 19022}, "forward_wrong_sender"),
        ("feishu", 200, {"code": 19024, "msg": "Key Words Not Found"}, "forward_key_word"),
        ("feishu", 400, {"code": 11232}, "forward_too_often"),
        ("dingtalk", 200, {"errcode": 310000, "errmsg": "sign not match"}, "forward_wrong_secret"),
        ("dingtalk", 200, {"errcode": 310000, "errmsg": "keywords not in content"}, "forward_key_word"),
        (
            "dingtalk",
            200,
            {"errcode": 310000, "errmsg": "ip 1.2.3.4 not in whitelist"},
            "forward_wrong_sender",
        ),
        ("dingtalk", 200, {"errcode": 130101}, "forward_too_often"),
        ("dingtalk", 200, {"errcode": 300005, "errmsg": "token is not exist"}, "forward_gone"),
        ("ntfy", 403, {"code": 40301}, "forward_wrong_secret"),
        ("ntfy", 429, {}, "forward_too_often"),
        ("bark", 404, None, "forward_gone"),
        ("webhook", 500, None, "forward_refused"),
        ("webhook", 302, None, "forward_refused"),  # not followed: the address is the password
        ("webhook", 200, httpx2.ConnectError("no"), "forward_unreachable"),
        ("webhook", 200, httpx2.ReadTimeout("no"), "forward_unreachable"),
    ],
)
def test_refusals_are_told_apart(place: str, status: int, answer: Any, code: str) -> None:
    receiver = Receiver(status, answer)
    assert _code(lambda: receiver.send(place)) == code and len(receiver.got) == 1


@pytest.mark.parametrize("answer", [{"errcode": 0, "errmsg": "ok"}, {"code": 0}, {"code": 200}, [], None])
def test_what_was_taken(answer: Any) -> None:
    for place in PLACES:
        if (place, answer) != (
            "feishu",
            {"code": 200},
        ):  # there it is an error; Bark says it when all is well
            Receiver(200, answer).send(place)


# ------------------------------------------------------------------ where it may go


def test_a_key_is_not_given_to_somebody_else() -> None:
    receiver = Receiver()
    for address in (
        "https://evil.example/robot?key=x",
        "https://qyapi.weixin.qq.com.evil.example/",
        "ftp://x",
    ):
        assert _code(lambda address=address: receiver.send("wecom", address)).startswith("forward_")
    assert not receiver.got
    with pytest.raises(ForwardFailed) as caught:
        check_address(PLACES["feishu"], ADDRESSES["wecom"])
    assert caught.value.params == {"service": "飞书"}
    for address in ("", "hooks.example", "https://", "https://[", "https://x.example/" + "a" * 2100):
        assert (
            _code(lambda address=address: check_address(PLACES["webhook"], address)) == "forward_bad_address"
        )
    assert (
        KEY not in hint_of(ADDRESSES["wecom"]) and hint_of(ADDRESSES["wecom"]) == "qyapi.weixin.qq.com…6789"
    )
    assert KEY not in repr(Target(ADDRESSES["wecom"], KEY))


def test_public_addresses_need_https_and_the_own_network_is_the_installations_choice() -> None:
    assert _code(lambda: Receiver().send("webhook", "http://hooks.example/x")) == "forward_not_secure"
    home = Receiver(address=PRIVATE)
    home.send("webhook", "http://nas.lan/x")
    assert len(home.got) == 1
    shared = Receiver(address=PRIVATE, own_network=False)
    assert _code(lambda: shared.send("webhook", "http://nas.lan/x")) == "address_private" and not shared.got


def test_some_addresses_are_never_right() -> None:
    for address in ("169.254.169.254", "::ffff:169.254.169.254", "fd00:ec2::254"):
        receiver = Receiver(address=address)
        assert _code(lambda receiver=receiver: receiver.send("webhook")) == "address_never"
        assert not receiver.got
