"""Redaction and traces (core/redact.py, core/trace.py): no secret gets through, a log still says
something, and an action's steps tell what failed and what helps."""

import time
from collections.abc import Iterator

import pytest

from thingprism.core import trace as tracing
from thingprism.core.errors import Conflict
from thingprism.core.redact import CUT, HIDDEN, LINE_MAX, TEXT_MAX, hiding, mask_email, redact, redact_data
from thingprism.core.schemas import Reason
from thingprism.core.trace import LogEvent, current_trace_id, event, register_hints, set_receiver, trace

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlLXZhbHVl"

SECRETS = [
    ("Authorization: Bearer abcDEF123456.xyz", "abcDEF123456.xyz"),
    ("proxy-authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA=="),
    ("using sk-proj-Abc123def456Ghi789 now", "Abc123def456Ghi789"),
    ("key sk-ant-api03-aaaBBB111222333", "aaaBBB111222333"),
    ("AIzaSyA1234567890abcdefg", "SyA1234567890abcdefg"),
    (f"id_token={JWT}", JWT),
    (f"got {JWT}", JWT),
    ("socks5://alice:p%40ss-word@proxy.example:1080 refused", "p%40ss-word"),
    ("open http://localhost:1455/auth/callback?code=ac_9x8y7z&state=s3cr3tstate", "ac_9x8y7z"),
    ("open http://localhost:1455/auth/callback?code=ac_9x8y7z&state=s3cr3tstate", "s3cr3tstate"),
    ("https://site.example/done#access_token=frag-secret", "frag-secret"),
    ("pasted code=ac_9x8y7z&state=s3cr3tstate", "ac_9x8y7z"),
    ("Cookie: sid=abc123; theme=dark", "abc123"),
    ("Set-Cookie: __Secure-next=zzz999; Path=/; HttpOnly", "zzz999"),
    ('{"password": "p@ss w0rd"}', "p@ss w0rd"),
    ("{'api_key': 'plainvalue'}", "plainvalue"),
    ("THINGPRISM_SECRET_KEY=hunter2hunter2", "hunter2hunter2"),
    ("refresh_token: rt_abcdefghij0123456789", "abcdefghij0123456789"),
    ("验证码是：123456", "123456"),
    ("Your code: 98765432", "98765432"),
    ("otp=654321", "654321"),
    ("user_code=K7QD-M2XP", "K7QD-M2XP"),
    ("token tpr_0123456789abcdefghij", "0123456789abcdefghij"),
    ("random Zx9Qw8Er7Ty6Ui5Op4As3Df2Gh1Jk0Lz9Xc8Vb7Nm", "Zx9Qw8Er7Ty6Ui5Op4As3Df2Gh1Jk0Lz9Xc8Vb7Nm"),
    ("reading /Users/alice/.tool/auth.json", "alice"),
    ("reading /home/bob/.tool/auth.json", "bob"),
    ("reading C:\\Users\\Carol\\AppData", "Carol"),
    ("signed in as chen.wei@example.com", "chen.wei@"),
    # Proxies as people paste them.
    ("proxy 1.2.3.4:1080:proxyuser:proxypass failed", "proxypass"),
    ("proxy 1.2.3.4:1080:proxyuser:proxypass failed", "proxyuser"),
    ("us1.proxy.example:8000:user-session-1:pa:ss", "pa:ss"),
    ("http://1.2.3.4:8000:user:pass123", "pass123"),
    ("socks5://1.2.3.4:8000:user:p/a@ss", "a@ss"),
    ("user:pass@1.2.3.4:1080", "pass"),
    ("using user:p@ss@1.2.3.4", "p@ss"),
    ("user:p@ss@proxy.example:1080", "ss@"),
    ("http://user:p@ss@1.2.3.4:8000/x", "p@ss"),
    ("http://user:p/ss@proxy.example:8000", "p/ss"),
    ("[2001:db8::1]:1080:user:hunter22", "hunter22"),
    # Commands, headers and sentences.
    ("curl --password hunter2 --retry 3", "hunter2"),
    ("tool --api-key abc123", "abc123"),
    ("tool --proxy-password=abc123", "abc123"),
    ('["--api-key", "abc123"]', "abc123"),
    ("密码：hunter2", "hunter2"),
    ("密码 hunter2", "hunter2"),
    ("代理密码是 hunter2，请检查", "hunter2"),
    ("password is hunter2", "hunter2"),
    ("Authorization: Digest username=bob, response=6629fae49393a053", "6629fae49393a053"),
    ("Enter code K7QD-M2XP", "K7QD-M2XP"),
    ("设备码 K7QD-M2XP", "K7QD-M2XP"),
    ("one-time code is 123456.", "123456"),
    ("4/0AbCdEfGhIjKlMnOp", "0AbCdEfGhIjKlMnOp"),
    ("AKIAIOSFODNN7EXAMPLE", "IOSFODNN7EXAMPLE"),
    ("x-api-key: plain-value", "plain-value"),
]


@pytest.mark.parametrize(("text", "secret"), SECRETS)
def test_secrets_are_taken_out(text: str, secret: str) -> None:
    clean = redact(text)
    assert secret not in clean
    assert redact(clean) == clean, "doing it twice changes nothing"


@pytest.mark.parametrize(
    "text",
    [
        "连接 api.example.com 超时，30 秒后重试",
        "input_tokens=1200 output_tokens=35",
        "instance 01a2b7a3-2c60-70ce-993b-6b0f8ab3d990 started, pid 4120",
        "sha256 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "code: rate_limited",
        "GET https://api.example.com/v1/models 401",
        "exit 203.0.113.24 (US)",
        "剩余 12%，低于 15%",
        "src/app.py:120:15: error",
        "main.ts:12:5:unexpected",
        "password is wrong",
        "compass: north, bypass: true",
        "token_type: bearer, key_hint: …a91f",
        "https://www.npmjs.com/package/@vue/runtime-core",
        "13:26:09 started, 2026-12-27T13:26:09Z",
        "exit code 1, status code 502",
        "密码不正确",
        "no proxy for localhost:8736",
    ],
)
def test_what_a_log_needs_stays(text: str) -> None:
    assert redact(text) == text


def test_an_address_keeps_its_host_and_path() -> None:
    assert redact("https://auth.example.com/authorize?client_id=x&state=y") == (
        f"https://auth.example.com/authorize?{HIDDEN}"
    )
    assert mask_email("chen.wei@example.com") == "ch•••@example.com"


HOSTILE = [
    "a.",
    "a.b",
    "pass-",
    "token",
    "a",
    "a@",
    "a:",
    "://",
    "a://",
    "sk-",
    "eyJ",
    "1.2.3.4:",
    "密码",
    "--",
    "\\",
    "/home/",
    "code ",
    "'",
    '"token":',
    "cookie:",
    "Aa1",
]


@pytest.mark.parametrize("piece", HOSTILE)
@pytest.mark.parametrize("lines", [1, 40])
def test_redaction_time_is_linear(piece: str, lines: int) -> None:
    """Text from outside goes through here: no input may take long, whatever it is made of."""
    whole = (piece * (40_000 // len(piece)))[:40_000]
    width = len(whole) // lines
    text = "\n".join(whole[i : i + width] for i in range(0, len(whole), width))
    best = min(_seconds(text) for _ in range(3))
    assert best < 0.1, f"{piece!r}: {best:.3f} s"


def _seconds(text: str) -> float:
    started = time.perf_counter()
    redact(text)
    return time.perf_counter() - started


def test_long_text_is_cut_visibly_and_never_let_through() -> None:
    secret = "sk-" + "a1B2" * 10
    long = redact("x" * (LINE_MAX - 20) + " " + secret + " tail\nnext line password=hunter2")
    assert "a1B2" not in long and "hunter2" not in long and CUT in long
    assert redact(long) == long
    huge = redact("line password=hunter2\n" * 20_000)
    assert "hunter2" not in huge and huge.endswith(CUT) and len(huge) <= TEXT_MAX + len(CUT)


def test_lists_of_arguments_and_headers() -> None:
    assert redact_data(["tool", "--api-key", "abc123", "--retry", "3"]) == [
        "tool",
        "--api-key",
        HIDDEN,
        "--retry",
        "3",
    ]
    assert redact_data([["Cookie", "a=b"], ["Accept", "text/html"]]) == [
        ["Cookie", HIDDEN],
        ["Accept", "text/html"],
    ]


def test_data_is_cleaned_by_name_and_by_shape() -> None:
    clean = redact_data(
        {
            "password": "x",
            "key_hint": "…a91f",
            "tokens": 1200,
            "nested": [{"api_key": "short", "url": "http://u:pw12345@h/"}],
            "code": "rate_limited",
            "cookies": {"sid": "abc"},
        }
    )
    assert clean == {
        "password": HIDDEN,
        "key_hint": "…a91f",
        "tokens": 1200,
        "nested": [{"api_key": HIDDEN, "url": f"http://{HIDDEN}@h/"}],
        "code": "rate_limited",
        "cookies": HIDDEN,
    }


def test_a_password_without_a_pattern_is_hidden_by_naming_it() -> None:
    with hiding("correct horse", None, "ab"):
        assert redact("the proxy said: correct horse is wrong") == f"the proxy said: {HIDDEN} is wrong"
        assert redact("ab") == "ab"
    assert redact("correct horse") == "correct horse"


# ---------------------------------------------------------------- traces


@pytest.fixture
def events() -> Iterator[list[LogEvent]]:
    seen: list[LogEvent] = []
    before = tracing._receiver
    set_receiver(seen.append)
    yield seen
    set_receiver(before)


def test_an_action_that_works_tells_its_steps(events: list[LogEvent]) -> None:
    with trace("instance.start", "启动「商城后端」", refs={"instance_id": "i1", "pool_id": None}) as t:
        assert current_trace_id() == t.id
        t.step("proxy", "检查代理", latency_ms=80)
        t.refer(account_id="a1")
        t.step("launch", "打开窗口")
    assert current_trace_id() is None
    assert [(e.step, e.state) for e in events] == [
        (None, "started"),
        ("proxy", "started"),
        ("proxy", "ok"),
        ("launch", "started"),
        ("launch", "ok"),
        (None, "ok"),
    ]
    assert {e.trace_id for e in events} == {t.id} and {e.area for e in events} == {"instance"}
    assert events[1].refs == {"instance_id": "i1"} and events[1].detail == {"latency_ms": 80}
    assert events[-1].refs == {"instance_id": "i1", "account_id": "a1"}
    assert events[-1].duration_ms is not None and events[-1].level == "info"


def test_a_failure_names_the_step_the_reason_and_what_helps(events: list[LogEvent]) -> None:
    register_hints({"test_proxy_down": ("换一个代理", "change_proxy")})
    with pytest.raises(Conflict), trace("instance.start", "启动「商城后端」") as t:
        t.step("proxy", "检查代理")
        raise Conflict("代理连不上", code="test_proxy_down")
    step, whole = events[-2:]
    assert (step.step, step.state, step.level, step.code) == ("proxy", "failed", "error", "instance.start")
    assert step.reason == whole.reason == Reason(code="test_proxy_down", text="代理连不上")
    assert whole.text == "启动「商城后端」" and whole.state == "failed"
    assert (
        whole.hint == Reason(code="hint/test_proxy_down", text="换一个代理")
        and whole.action == "change_proxy"
    )


def test_an_unexpected_error_keeps_its_words_out_of_the_sentence(events: list[LogEvent]) -> None:
    with pytest.raises(RuntimeError), trace("proxy.check", "检测代理"):
        raise RuntimeError("failed for http://bob:hunter22@proxy.example/")
    assert events[-1].reason is not None and events[-1].reason.code == "unexpected_error"
    assert events[-1].text == "检测代理"
    assert "hunter22" not in str(events[-1]) and events[-1].detail["type"] == "RuntimeError"


def test_a_lasting_action_is_continued_and_ended_by_someone_else(events: list[LogEvent]) -> None:
    with trace("sign_in.start", "登录", lasting=True) as t:
        t.step("open", "打开登录页")
    assert [(e.step, e.state) for e in events] == [(None, "started"), ("open", "started"), ("open", "ok")]
    event("sign_in.start", "登录成功", state="ok", trace_id=t.id)
    assert events[-1].trace_id == t.id and events[-1].area == "sign_in"


def test_a_trace_inside_a_trace_is_part_of_it(events: list[LogEvent]) -> None:
    with trace("instance.switch", "换号", refs={"instance_id": "i1"}) as outer:
        with trace("proxy.check", "检测代理", refs={"proxy_id": "p1"}) as inner:
            assert inner.id == outer.id
        event("pool.switched", "换好了")
    assert {e.trace_id for e in events} == {outer.id}
    assert events[1].refs == {"instance_id": "i1", "proxy_id": "p1"} and events[1].area == "proxy"
    assert events[3].area == "instance"


def test_a_receiver_that_fails_does_not_stop_the_action() -> None:
    before = tracing._receiver

    def broken(_: LogEvent) -> None:
        raise OSError("disk full")

    set_receiver(broken)
    try:
        with trace("system.test", "测试") as t:
            t.step("one", "第一步")
    finally:
        set_receiver(before)
