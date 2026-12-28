"""Ollama behind the gateway."""

from thingprism.integrations.providers.ollama.gateway import GATEWAY

from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_the_users_address_is_used() -> None:
    assert ask(GATEWAY, "chat", base_url="http://nas:11434").url == "http://nas:11434/v1/chat/completions"
    assert ask(GATEWAY, "messages", base_url="http://nas:11434/v1").url == "http://nas:11434/v1/messages"


def test_no_key_is_needed() -> None:
    assert GATEWAY.models_headers("") == {} and GATEWAY.headers("chat", "", {}) == {}
