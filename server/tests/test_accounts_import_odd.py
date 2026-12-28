"""Text for an import that is no whole CSV: the lines before it are taken, and the rest is said."""

import pytest

from .hub import Hub


@pytest.mark.parametrize("odd", ["x" * 140_000 + ",openai,y", "a\rb,openai,y"])
def test_from_where_on_it_cannot_be_read(hub: Hub, odd: str) -> None:
    hub.serve_keys()
    good, later = "sk-abcdefghijklmnop12,openai,Good", "sk-abcdefghijklmnop13,openai,Later"
    text = "\n".join(["api_key,provider,name", good, odd, later])
    answer = hub.call("POST", "/accounts/import", json={"text": text})
    assert [account["name"] for account in answer["created"]] == ["Good"]
    (skipped,) = answer["skipped"]
    assert skipped["reason"]["code"] == "import_unreadable" and skipped["line"] == 3
