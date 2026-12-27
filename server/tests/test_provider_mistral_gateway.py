"""Mistral behind the gateway."""

import re

from thingprism.integrations.providers.mistral.gateway import GATEWAY

from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_ids_of_calls_have_the_length_it_wants() -> None:
    sent = ask(GATEWAY, "messages")
    call = next(m for m in sent.body["messages"] if m.get("tool_calls"))["tool_calls"][0]
    result = next(m for m in sent.body["messages"] if m["role"] == "tool")
    assert re.fullmatch(r"[A-Za-z0-9]{9}", call["id"]) and result["tool_call_id"] == call["id"]
    again = ask(GATEWAY, "messages").body["messages"]
    assert again == sent.body["messages"]  # the same every time, or its cache would be useless


def test_it_counts_without_being_asked() -> None:
    sent = ask(GATEWAY, "chat", stream_options={"include_usage": True})
    assert "stream_options" not in sent.body and sent.outcome.tokens is not None
