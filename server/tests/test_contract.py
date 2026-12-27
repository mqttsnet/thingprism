"""What the clients are built against (thingprism/contract.py): every refusal can be said in every
language, which takes one code for one meaning, and every value in it as a parameter."""

from thingprism import contract

BEING_SEPARATED = {
    "device_is_server",
    "gateway_model_not_found",
    "invalid_announcement",
    "mail_not_configured",
    "provider_missing",
    "proxy_line_unreadable",
    "sign_in.run",
    "token_invalid",
    "tool_unknown",
}
"""From before this rule. Nothing may be added; the list goes when it is empty."""


def test_a_code_has_one_meaning() -> None:
    """The client translates by the code. Two sentences under one would both be told as the first."""
    double = {code: sorted(texts) for code, texts in contract.sentences().items() if len(texts) > 1}
    assert double.keys() <= BEING_SEPARATED


def test_every_value_in_a_sentence_can_be_filled_in() -> None:
    """``…`` stands where a sentence has a value that is not among its parameters: ``params={…}``."""
    open_ended = {code: text for code, texts in contract.sentences().items() for text in texts if "…" in text}
    assert open_ended.keys() <= BEING_SEPARATED


def test_codes_fit_where_they_are_kept() -> None:
    assert [code for code in contract.codes() if len(code) > 48] == []
