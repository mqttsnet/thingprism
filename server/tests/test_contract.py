"""What the clients are built against (thingprism/contract.py): every refusal can be said in every
language, which takes one code for one meaning, and every value in it as a parameter."""

import ast
from collections.abc import Iterator
from pathlib import Path

import thingprism
from thingprism import contract

BEING_SEPARATED = {
    "device_is_server",
    "provider_missing",
    "sign_in.run",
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


NOT_YET = {
    "account.forget",
    "instance.device",
    "instance.forget",
    "instance.keep",
    "instance.start",
    "instance.stop",
    "instance.switch",
    "web.shell",
}
"""As above: these lines are still written with texts made while running."""


def test_every_line_of_the_log_can_be_translated() -> None:
    """The log page translates an action by its name. A text made while running is in no catalogue: take
    ``params={...}`` and a name for each sentence, or register the sentences (``register_reasons``)."""
    known = contract.codes().keys() | NOT_YET
    assert {f"{where}: {name}" for where, name in _log_names() if name not in known} == set()


def _log_names() -> Iterator[tuple[str, str]]:
    root = Path(thingprism.__file__).parent
    for file in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text())):
            if not isinstance(node, ast.Call):
                continue
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if called in ("trace", "event", "_trace"):
                texts = [a.value for a in node.args if isinstance(a, ast.Constant)]
                for name in texts[:1]:
                    yield f"{file.relative_to(root)}:{node.lineno}", str(name)
