"""What a check means for a proxy: the rules alone, without database, clock or network."""

import random
from dataclasses import replace

from thingprism.modules.proxies.state import FAILURES_BEFORE_DOWN, Exit, Status, accept, judge

US = Exit("203.0.113.1", "US", "Los Angeles", "Example", "America/Los_Angeles", "en-US")
US_2 = replace(US, ip="203.0.113.2")
JP = Exit("198.51.100.7", "JP", "Tokyo", "Example", "Asia/Tokyo", "ja-JP")
NOWHERE = Exit("192.0.2.9")
FINE = Status("ok", 0, US)


def test_the_first_check_decides_at_once() -> None:
    assert judge(Status(), failed=False, exit=US, hold=True).status == FINE
    verdict = judge(Status(), failed=True, exit=None, hold=True)
    assert verdict.status.state == "down" and verdict.changes == ("went_down",)
    # It works, but nobody knows where it comes out.
    assert judge(Status(), failed=False, exit=None, hold=True).status == Status("ok")


def test_a_hiccup_is_not_an_outage() -> None:
    status = FINE
    for number in range(1, FAILURES_BEFORE_DOWN):
        verdict = judge(status, failed=True, exit=None, hold=True)
        status = verdict.status
        assert status.state == "ok" and status.failures == number and verdict.changes == ()
    verdict = judge(status, failed=True, exit=None, hold=True)
    assert verdict.status.state == "down" and verdict.changes == ("went_down",)
    again = judge(verdict.status, failed=True, exit=None, hold=True)
    assert again.status.state == "down" and again.changes == ()  # told once
    back = judge(again.status, failed=False, exit=None, hold=True)
    assert back.status == FINE and back.changes == ("came_back",)


def test_another_address_in_the_same_country_is_accepted() -> None:
    verdict = judge(FINE, failed=False, exit=US_2, hold=True)
    assert verdict.status == replace(FINE, exit=US_2) and verdict.changes == ("address_changed",)
    assert judge(FINE, failed=False, exit=US, hold=True).changes == ()


def test_another_country_waits_for_the_user() -> None:
    moved = judge(FINE, failed=False, exit=JP, hold=True)
    assert moved.status == Status("changed", 0, US, JP) and moved.changes == ("exit_moved",)
    same = judge(moved.status, failed=False, exit=replace(JP, ip="198.51.100.8"), hold=True)
    assert same.changes == () and same.status.pending and same.status.pending.ip == "198.51.100.8"
    assert judge(moved.status, failed=False, exit=None, hold=True).status.state == "changed"
    assert accept(moved.status) == Status("ok", 0, JP) and accept(FINE) == FINE

    returned = judge(moved.status, failed=False, exit=US, hold=True)
    assert returned.status == FINE and returned.changes == ("exit_returned",)
    # Down in between: it is still waiting afterwards.
    down = replace(moved.status, state="down", failures=5)
    assert judge(down, failed=False, exit=None, hold=True).status == moved.status
    assert accept(down).state == "down"


def test_the_user_may_not_mind_another_country() -> None:
    verdict = judge(FINE, failed=False, exit=JP, hold=False)
    assert verdict.status == Status("ok", 0, JP) and verdict.changes == ("address_changed",)


def test_an_exit_without_a_country_is_not_a_move() -> None:
    assert judge(FINE, failed=False, exit=NOWHERE, hold=True).status == FINE
    first = judge(Status(), failed=False, exit=NOWHERE, hold=True).status
    assert first.exit == NOWHERE
    assert judge(first, failed=False, exit=US, hold=True).status == FINE


def test_whatever_happens_the_accepted_country_changes_only_with_consent() -> None:
    rng = random.Random(7)
    for _ in range(300):
        status, consented = Status(), None
        for _ in range(40):
            if rng.random() < 0.1:
                before = status
                status = accept(status)
                consented = before.pending.country if before.pending else consented
            failed = rng.random() < 0.3
            exit = None if failed else rng.choice([None, US, US_2, JP, NOWHERE])
            verdict = judge(status, failed=failed, exit=exit, hold=True)
            after = verdict.status
            if status.exit and status.exit.country and after.exit:
                assert after.exit.country == status.exit.country
            assert (after.pending is not None) >= (after.state == "changed")
            assert after.state != "ok" or after.pending is None
            assert after.failures == 0 or failed
            assert len(set(verdict.changes)) == len(verdict.changes)
            assert (after.state == "down") >= ("went_down" in verdict.changes)
            status = after
