"""An application that asks many things at once: every answer is kept, and every token counted.

SQLite lets one writer in after the other, so only PostgreSQL shows what goes wrong here: two transactions
that wait for each other, of which the database ends one. Its request and its tokens were lost then, with
nothing but a line in the log."""

import logging

import pytest

from .llm_fakes import CHAT_USAGE
from .test_gateway import Desk, desk, vendors
from .test_gateway_live import _work

__all__ = ["desk", "vendors"]

MANY = 16


def test_many_at_once_are_all_counted(desk: Desk, caplog: pytest.LogCaptureFixture) -> None:
    desk.account("openai")
    desk.read_lists()
    app = desk.app()
    with caplog.at_level(logging.ERROR):
        _work(desk, app["key"], *[{} for _ in range(MANY)], together=True)
    assert [record.getMessage() for record in caplog.records] == []
    assert len(desk.requests()) == MANY
    (row,) = desk.hub.call("GET", "/gateway/apps")
    assert row["used_tokens"] == MANY * CHAT_USAGE["total_tokens"]
