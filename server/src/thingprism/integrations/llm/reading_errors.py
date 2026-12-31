"""What an error of a service most likely means: by its status first and its words second."""

import email.utils
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any

from .errors import FailureKind

_LIMIT = re.compile(r"rate.?limit|\b429\b|too many requests", re.I)
_QUOTA = re.compile(
    r"insufficient|exceeded your (current|monthly)|quota|balance|billing|credit|arrears|余额|欠费|额度", re.I
)
_PARALLEL = re.compile(r"concurren|parallel|simultaneous|并发", re.I)
_BAD_KEY = re.compile(r"api.?key.{0,30}(invalid|not valid|incorrect|expired)|invalid.{0,12}api.?key", re.I)
_ONE_MODEL = re.compile(r"access.{0,20}model|model.{0,80}(access|permission|not allowed|not enabled)", re.I)
_CLIENTS_FAULT = re.compile(r"invalid.?request|bad.?request|invalid.?argument", re.I)

_BAD_REQUESTS: tuple[tuple[re.Pattern[str], FailureKind], ...] = (
    (
        re.compile(
            r"context.{0,20}(length|window|limit)|maximum context|too long|too many (input )?tokens|"
            r"(prompt|input).{0,30}exceed|exceed.{0,40}(context|token limit)|reduce the length",
            re.I,
        ),
        "too_long",
    ),
    (_BAD_KEY, "unauthorized"),
    (
        re.compile(
            r"model.{0,60}(not found|not exist|not supported|invalid)|unknown model|invalid model", re.I
        ),
        "model_not_found",
    ),
    (re.compile(r"insufficient.{0,5}(quota|balance)|credit balance|余额不足|欠费", re.I), "quota_exhausted"),
    (re.compile(r"content.{0,12}(policy|filter|management)|敏感|违规", re.I), "content_refused"),
)
"""For answers that only say "bad request", most telling words first."""


def classify(status: int | None, words: str) -> FailureKind:
    """``status`` is ``None`` for an error inside a stream."""
    if status == 401:
        return "unauthorized"
    if status == 402:
        return "quota_exhausted"
    if status == 404:
        return "model_not_found"
    if status == 413:
        return "too_long"
    if status == 429 or (status is None and _LIMIT.search(words)):
        if _QUOTA.search(words):
            return "quota_exhausted"
        return "too_many_parallel" if _PARALLEL.search(words) else "rate_limited"
    if status == 403:
        if _QUOTA.search(words):
            return "quota_exhausted"
        return "unauthorized" if _BAD_KEY.search(words) else "forbidden"
    if status == 408 or (status is not None and not 400 <= status < 500):
        return "upstream_error"
    for pattern, kind in _BAD_REQUESTS:
        if pattern.search(words):
            return kind
    if status is None and not _CLIENTS_FAULT.search(words):
        return "upstream_error"
    return "bad_request"


def is_about_model(words: str) -> bool:
    """For a refusal: whether it is this one model that the account may not use."""
    return _ONE_MODEL.search(words) is not None


def is_page(answer: Any) -> bool:
    """Whether an answer is a web page, which many servers give for every address they do not know."""
    raw = answer.decode("utf-8", "replace") if isinstance(answer, bytes) else answer
    return isinstance(raw, str) and re.match(r"\s*(<!doctype html|<html|<head)", raw[:500], re.I) is not None


def error_words(error: Any) -> str:
    """The codes and the message of an error, in one line. Services nest them differently."""
    if isinstance(error, bytes | str):
        raw = error.decode("utf-8", "replace") if isinstance(error, bytes) else error
        try:
            error = json.loads(raw)
        except ValueError:
            return raw.strip()[:500]
    if isinstance(error, list):
        error = error[0] if error else {}
    return " ".join(dict.fromkeys(_words(error)))[:500]


def _words(error: Any, depth: int = 0) -> Iterator[str]:
    if isinstance(error, str) and error:
        yield error
    elif isinstance(error, int) and not isinstance(error, bool):
        yield str(error)
    elif isinstance(error, dict) and depth < 3:
        for name in ("type", "code", "status", "message", "msg", "error_msg", "detail", "error"):
            yield from _words(error.get(name), depth + 1)


def retry_after(headers: Mapping[str, str]) -> float | None:
    """Seconds to wait, as the service says: a number, or a date."""
    if re.fullmatch(r"[0-9]{1,15}", exact := headers.get("retry-after-ms", "")):
        return int(exact) / 1000
    value = headers.get("retry-after", "").strip()
    if re.fullmatch(r"[0-9]{1,15}(\.[0-9]{1,9})?", value):
        return float(value)
    try:
        until = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    until = until if until.tzinfo else until.replace(tzinfo=UTC)
    return max((until - datetime.now(UTC)).total_seconds(), 0.0)
