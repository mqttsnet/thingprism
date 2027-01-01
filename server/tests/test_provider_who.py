"""Keys that may lack the workspace at the vendor (integrations/providers/common/who.py)."""

import pytest

from thingprism.integrations.providers.common import who


@pytest.mark.parametrize(
    ("one", "other", "same", "elsewhere"),
    [
        ("p1", "p1", True, False),
        ("p1.w1", "p1.w1", True, False),
        ("p1", "p1.w1", True, False),
        ("p1.w1", "p1.w2", False, True),
        ("p1", "p2", False, False),
        ("p1.w1", "p2.w1", False, False),
        ("p1", "p11", False, False),
        (None, "p1", False, False),
        (None, None, False, False),
    ],
)
def test_who_is_the_same(one: str | None, other: str | None, same: bool, elsewhere: bool) -> None:
    for a, b in ((one, other), (other, one)):
        assert who.same(a, b) is same
        assert who.elsewhere(a, b) is elsewhere


def test_of_several_workspaces_one_that_is_not_told_is_none() -> None:
    crowded = who.crowded(["p1", "p1.w1", "p1.w2", "p2.w1", "p2.w1", None])
    assert crowded == {"p1"}
    assert not who.same("p1", "p1.w1", crowded) and who.same("p1.w1", "p1.w1", crowded)
    assert who.same("p2", "p2.w1", crowded)


@pytest.mark.parametrize(
    ("new", "before", "kept"),
    [
        ("p1.w1", "p1", "p1.w1"), ("p1", "p1.w1", "p1.w1"), ("p1.w2", "p1.w1", "p1.w2"),
        ("p2", "p1.w1", "p2"), (None, "p1", "p1"), ("p1", None, "p1"), (None, None, None),
    ],
)  # fmt: skip
def test_what_is_known_is_not_forgotten(new: str | None, before: str | None, kept: str | None) -> None:
    assert who.fuller(new, before) == kept


def test_a_key_fits_where_it_is_kept() -> None:
    key = who.with_workspace("f" * 32, who.workspace_of("0190c5f2-7f0e-7abc-8def-0123456789ab"))
    assert key is not None and len(key) <= 64 and who.parts(key)[0] == "f" * 32
    assert who.with_workspace("p", None) == "p" and who.with_workspace(None, "w") is None
    assert who.workspace_of(None) is None and who.workspace_of("") is None
