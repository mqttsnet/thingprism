"""Take secrets out of text before it is stored, sent or shown.

One place for the whole product: the log, the technical log files, exports, captured output of official
programs and unexpected errors all go through here. What is removed: API keys and tokens, everything
after ``?`` and ``#`` in an address, the user and password of a proxy however it is written, cookies,
one-time and device codes, the name of the home directory; e-mail addresses are masked. Hosts, paths and
IDs stay, or a log would say nothing. When in doubt, too much is hidden rather than too little.

A pattern cannot know a password that stands alone in a sentence. Code that handles one names it with
``hiding``; the value is then replaced wherever it turns up inside the block.

The text comes from anywhere, also from someone who wants to slow the server down. So every pattern has
a bounded length and a fixed place to start from, long lines and long texts are cut with a visible mark,
and the time grows with the length of the text and no faster (``test_redaction_time_is_linear``).
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

HIDDEN = "<已隐藏>"
CUT = "…（太长，已截断）"
LINE_MAX = 8_000
TEXT_MAX = 100_000

_known: ContextVar[tuple[str, ...]] = ContextVar("thingprism_known_secrets", default=())


def redact(text: str) -> str:
    """``text`` without secrets. Doing it twice changes nothing."""
    for value in _known.get():
        text = text.replace(value, HIDDEN)
    text = _cut(text, TEXT_MAX)
    return "".join(_line(line) for line in text.splitlines(keepends=True))


def redact_data(value: Any) -> Any:
    """The same for JSON-like data. Text under a name that means a secret goes, whatever it looks like;
    numbers stay (a count of tokens is not a token). In a list, a command's ``--password`` and a
    header's name hide what comes after them."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {
            str(k): HIDDEN if _names_a_secret(str(k)) and _has_text(v) else redact_data(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return _redact_list(list(value))
    if value is None or isinstance(value, bool | int | float):
        return value
    return redact(str(value))


@contextmanager
def hiding(*secrets: str | None) -> Iterator[None]:
    """Replace these exact values in everything redacted inside the block. Very short ones are left
    alone: hiding every ``12`` would destroy the text and protect nothing."""
    values = sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True)
    token = _known.set((*values, *_known.get()))
    try:
        yield
    finally:
        _known.reset(token)


def mask_email(email: str) -> str:
    """``ch•••@example.com``: enough to recognise one's own address."""
    name, _, domain = email.partition("@")
    return f"{name[:2]}•••@{domain}" if domain else HIDDEN


# ---------------------------------------------------------------- one line


def _line(line: str) -> str:
    body = line.rstrip("\r\n")
    end = line[len(body) :]
    body = _cut(body, LINE_MAX)
    body = _ADDRESS.sub(_clean_address, body)
    body = _PASTED_PROXY.sub(_clean_pasted_proxy, body)
    if "@" in body:
        body = _RUN.sub(_clean_at, body)
    body = _REST_OF_LINE.sub(rf"\1{HIDDEN}", body)
    for pattern, replacement in _SHAPES:
        body = pattern.sub(replacement, body)
    body = _hide_named(body)
    body = _RANDOM.sub(_clean_random, body)
    for pattern in _HOMES:
        body = pattern.sub(r"\1<用户>", body)
    return body + end


def _cut(text: str, most: int) -> str:
    """The beginning of a text that is too long. The last word goes too: half a token would no longer
    look like one."""
    if len(text) <= most or text.endswith(CUT):
        return text
    kept = text[:most]
    space = max(kept.rfind(c, most - 1000) for c in " \t\n")
    return (kept[:space] if space >= 0 else kept[: most - 1000]) + CUT


# ---------------------------------------------------------------- addresses and proxies

_ADDRESS = re.compile(r"(?<![A-Za-z0-9+.\-])([A-Za-z][A-Za-z0-9+.\-]{0,19}://)([^\s\"'<>`]{1,8000})")
_HOST = r"(?:[\w\-]{1,63}(?:\.[\w\-]{1,63}){1,10}|localhost|\[[0-9A-Fa-f:.]{2,45}\])"
_AFTER_PORT = re.compile(r"([^:/@?#\[\]]{1,253}|\[[0-9A-Fa-f:.]{2,45}\]):(\d{1,5}):.")
_PASTED_PROXY = re.compile(
    rf"(?<![\w.\-@:/])({_HOST}:\d{{1,5}}):([^\s:\"'<>,;]{{1,256}}):([^\s\"'<>,;]{{1,512}})"
)
_LOOKS_LIKE_HOST = re.compile(rf"{_HOST}(?::\d{{1,5}})?(?=[/?#]|$)|[\w\-]{{1,63}}:\d{{1,5}}(?=[/?#]|$)")


def _clean_address(match: re.Match[str]) -> str:
    scheme, rest = match.groups()
    if port := _AFTER_PORT.match(rest):  # host:port:user:password, as proxy sellers write it
        return f"{scheme}{port[1]}:{port[2]}:{HIDDEN}"
    before, mark, query = _split_at_any(rest, "?#")
    credentials, at, host = before.rpartition("@")
    # An @ in the path (a package, a user's page) is not a password; one before a host is.
    if at and ("/" not in credentials or _LOOKS_LIKE_HOST.match(host)):
        before = f"{HIDDEN}@{host}"
    if not query:
        return f"{scheme}{before}{mark}"
    return f"{scheme}{before}?{HIDDEN}"


def _split_at_any(text: str, marks: str) -> tuple[str, str, str]:
    at = min((i for i in map(text.find, marks) if i >= 0), default=-1)
    return (text, "", "") if at < 0 else (text[:at], text[at], text[at + 1 :])


def _clean_pasted_proxy(match: re.Match[str]) -> str:
    # ``file.py:12:5:message`` is a place in a source file, not a proxy.
    return match.group() if match[2].isdigit() else f"{match[1]}:{HIDDEN}"


_RUN = re.compile(r"[^\s\"'<>(){},;`]{1,4000}")
_MAIL_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-•")
_DOMAIN = re.compile(r"[\w\-]{1,63}(?:\.[\w\-]{1,63}){1,10}")


def _clean_at(match: re.Match[str]) -> str:
    """A run of characters that may hold ``user:password@host`` or an e-mail address."""
    run = match.group()
    if "@" not in run or "://" in run:
        return run
    before, _, after = run.rpartition("@")
    if ":" in before and _LOOKS_LIKE_HOST.match(after):
        return f"{HIDDEN}@{after}"
    out: list[str] = []
    done = 0
    for at in (i for i, c in enumerate(run) if c == "@"):
        start = at
        while start > done and at - start < 64 and run[start - 1] in _MAIL_CHARS:
            start -= 1
        if start < at and _DOMAIN.match(run, at + 1):
            out += [
                run[done:start],
                run[start:at] if "•" in run[start:at] else f"{run[start : min(start + 2, at)]}•••",
            ]
            done = at
    return "".join(out) + run[done:]


# ---------------------------------------------------------------- things known by their shape

_REST_OF_LINE = re.compile(
    r"(?i)((?<![\w\-])(?:(?:proxy-)?authorization|(?:set-)?cookie2?)\s{0,4}:\s{0,4})(?![\"'\[{\s]|<已隐藏>$)[^\r\n]{1,8000}"
)
"""Headers whose whole value is the secret, however many parts it has."""
_CODE_WORDS = r"(?:\bcode|\botp|\bpin|验证码|设备码|配对码|登录码)"
_SHAPES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer|basic|digest)\s{1,4}[A-Za-z0-9._~+/=\-]{6,4000}"), rf"\1 {HIDDEN}"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,4000}(?:\.[A-Za-z0-9_\-]{1,4000}){1,4}"), HIDDEN),
    (
        re.compile(
            r"\b((?:sk|pk|rk|rt|at|hf|ac|xai|gsk|tpr|tpk|tpg|ghp|gho|ghu|ghs|github_pat|glpat|xox[a-z])[_\-])"
            r"[A-Za-z0-9_\-]{10,4000}"
        ),
        rf"\1{HIDDEN}",
    ),
    (re.compile(r"\b(AIza|ya29\.|AKIA|ASIA)[A-Za-z0-9_\-.]{10,4000}"), rf"\1{HIDDEN}"),
    (re.compile(r"(?<![\w/])([14]/)[A-Za-z0-9_\-]{10,1000}"), rf"\1{HIDDEN}"),
    # The end of a sign-in address, pasted without its beginning.
    (re.compile(r"(?i)\b((?:code|state)=)[^\s&\"'<>]{1,4000}"), rf"\1{HIDDEN}"),
    (
        re.compile(
            rf"(?i)({_CODE_WORDS}(?:\s{{1,4}}is\b|\s{{0,4}}[是为])?[^\w<\r\n]{{0,8}})"
            r"(?:\d{6,8}|[A-Z0-9]{3,5}-[A-Z0-9]{3,5})(?![\w\-])"
        ),
        rf"\1{HIDDEN}",
    ),
    (
        re.compile(r"((?:密码|口令|密钥|令牌)\s{0,4}(?:[:：=]|是|为)?\s{0,4})(?!<)[\x21-\x7e]{3,500}"),
        rf"\1{HIDDEN}",
    ),
)

_RANDOM = re.compile(r"(?<![\w\-./~])[A-Za-z0-9_\-]{36,4000}(?![\w\-./])")


def _clean_random(match: re.Match[str]) -> str:
    """A long random string with nothing to say what it is. Hex (IDs, digests) and UUIDs are not
    secrets, and neither are long words."""
    text = match.group()
    mixed = (
        any(c.islower() for c in text) and any(c.isupper() for c in text) and any(c.isdigit() for c in text)
    )
    return HIDDEN if mixed else text


_HOMES = (
    re.compile(r"(?<![\w/])((?:/Users|/home)/)(?!<)[^/\s\"':]{1,64}"),
    re.compile(r"(?i)\b([a-z]:\\{1,2}Users\\{1,2})(?!<)(?:[^\\\r\n\"':]{1,64}(?=\\)|[^\\\s\"':]{1,64})"),
)


# ---------------------------------------------------------------- name = value

_KEYWORD = re.compile(
    r"(?i)(?:pass(?:word|wd|phrase|code)|secret(?:[_\-]?key)?|token|api[ _\-]?key|"
    r"(?:access|private|encryption)[_\-]?key|authorization|cookie|credential|session[_\-]?(?:key|id)?|"
    r"(?:user|auth|device|verification|pairing)[_\-]?code|(?<![a-z])(?:pass|pwd|otp))"
    r"s?(?:[_\-]?\d{1,3})?(?![\w\-])"
)
"""The end of a name that means a secret. What comes before it (``THINGPRISM_``, ``x-``) does not
matter; ``token_type`` and ``key_hint`` are about a secret and do not end like one."""
_SEPARATOR = re.compile(
    r"[\"']?\s{0,4}(?:=>|[:=：])\s{0,4}|[\"']\s{0,4},\s{0,4}(?=[\"'])|\s{1,4}(?:is|was)\s{1,4}"
)
_FLAG_SEPARATOR = re.compile(r"\s{1,4}(?!-)")
_VALUE = re.compile(r"\"[^\"\r\n]{0,8000}\"?|'[^'\r\n]{0,8000}'?|[^\s\"',;&}\])<][^\s\"',;&}\]<]{0,8000}")
_PLAIN_WORDS = frozenset(
    {"wrong", "incorrect", "invalid", "required", "missing", "empty", "expired", "not", "no", "too"}
    | {"set", "unset", "null", "none", "true", "false"}
)
"""``password is wrong`` says nothing secret."""


def _hide_named(line: str) -> str:
    out: list[str] = []
    done = 0
    for match in _KEYWORD.finditer(line):
        if match.start() < done:
            continue
        flag = _is_flag(line, match.start())
        separator = _SEPARATOR.match(line, match.end()) or (
            _FLAG_SEPARATOR.match(line, match.end()) if flag else None
        )
        value = _VALUE.match(line, separator.end()) if separator else None
        if value is None or _harmless(match.group(), value.group()):
            continue
        quote = value.group()[0] if value.group()[0] in "\"'" else ""
        out += [line[done : value.start()], quote, HIDDEN, quote]
        done = value.end()
    return "".join(out) + line[done:]


def _is_flag(line: str, at: int) -> bool:
    """``--proxy-password``: looks back over the name, no further than names are long."""
    start = at
    while start > 0 and at - start < 64 and (line[start - 1].isalnum() or line[start - 1] in "-_"):
        start -= 1
    return line.startswith("--", start)


def _harmless(name: str, value: str) -> bool:
    bare = value.strip("\"'")
    counted = name.lower().rstrip("s").endswith("token") and bare.isdigit()
    return not bare or counted or bare.lower().rstrip(".!") in _PLAIN_WORDS


# ---------------------------------------------------------------- data


def _redact_list(values: list[Any]) -> list[Any]:
    if (
        len(values) == 2
        and isinstance(values[0], str)
        and _names_a_secret(values[0])
        and _has_text(values[1])
    ):
        return [values[0], HIDDEN]  # a header as a pair
    out: list[Any] = []
    for i, value in enumerate(values):
        before = values[i - 1] if i else None
        flagged = isinstance(before, str) and before.startswith("-") and _names_a_secret(before.lstrip("-"))
        out.append(HIDDEN if flagged and _has_text(value) else redact_data(value))
    return out


def _names_a_secret(name: str) -> bool:
    if len(name) > 200:
        return False
    match = None
    for match in _KEYWORD.finditer(name):  # noqa: B007 - the last one counts
        pass
    return match is not None and match.end() == len(name)


def _has_text(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_has_text(v) for v in value.values())
    if isinstance(value, list | tuple):
        return any(_has_text(v) for v in value)
    return isinstance(value, str | bytes) and bool(value)
