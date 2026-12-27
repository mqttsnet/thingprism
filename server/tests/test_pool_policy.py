"""The pool rules (modules/pools/policy.py): who is used, why, and when a window changes accounts.

The first part names single rules. The second throws thousands of random pools at the policy and checks
what must hold whatever the numbers are.
"""

import random
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from thingprism.core.schemas import Reason
from thingprism.modules.pools.policy import (
    CLEARLY_BETTER,
    MIN_STAY,
    Change,
    Member,
    Rules,
    Stuck,
    Tier,
    Window,
    choose,
    earliest_return,
    needs_reading,
    pool_remaining,
    recovered,
    remaining,
    should_switch,
    verdicts,
    why_not,
)

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
LONG_AGO = NOW - timedelta(hours=3)
A, B, C, D = (uuid.UUID(int=n) for n in range(1, 5))
SIGNED_OUT = Reason(code="needs_login", text="需要登录")


def hours(n: float) -> datetime:
    return NOW + timedelta(hours=n)


def member(
    account_id: uuid.UUID,
    five: int | None = 80,
    week: int | None = 80,
    *,
    five_resets: datetime | None = NOW + timedelta(hours=3),
    week_resets: datetime | None = NOW + timedelta(hours=80),
    **more: Any,
) -> Member:
    return Member(
        account_id=account_id,
        position=more.pop("position", account_id.int),
        windows=(Window("five_hour", five, five_resets), Window("week", week, week_resets)),
        fresh=more.pop("fresh", True),
        **more,
    )


# ---------------------------------------------------------------- choosing


def test_the_tightest_window_counts() -> None:
    assert remaining(member(A, 80, 12), NOW) == 12
    assert remaining(Member(account_id=A, windows=(Window("week", 40),), fresh=True), NOW) == 40
    assert choose(Rules(), [member(A, 90, 30), member(B, 50, 60)], NOW).account_id == B


@pytest.mark.parametrize(
    ("strategy", "chosen", "code"),
    [
        ("most", B, "most_left"),
        ("reset", C, "resets_first"),
        ("order", A, "first_in_order"),
        ("turn", D, "its_turn"),
    ],
)
def test_each_strategy_picks_its_own(strategy: Any, chosen: uuid.UUID, code: str) -> None:
    members = [
        member(A, 40, 40, last_picked_at=hours(-1)),
        member(B, 90, 90, last_picked_at=hours(-2)),
        member(C, 50, 50, week_resets=hours(5), last_picked_at=hours(-3)),
        member(D, 60, 60, last_picked_at=hours(-9)),
    ]
    choice = choose(Rules(strategy=strategy), members, NOW)
    assert (choice.account_id, choice.reason.code, choice.tier) == (chosen, code, Tier.MAIN)


def test_equal_accounts_go_to_the_least_busy_then_the_longest_rested() -> None:
    busy = member(A, in_use=2)
    recent = member(B, last_used_at=hours(-1))
    rested = member(C, last_used_at=hours(-5))
    assert choose(Rules(), [busy, recent, rested], NOW).account_id == C
    assert choose(Rules(), [busy, recent], NOW).account_id == B
    assert choose(Rules(), [member(B), member(A)], NOW).account_id == A  # then the order in the pool


def test_backups_wait_until_no_main_account_is_above_its_limit() -> None:
    main, backup = member(A, 20), member(B, 100, 100, backup=True)
    assert choose(Rules(), [main, backup], NOW).account_id == A
    choice = choose(Rules(), [replace(main, windows=(Window("five_hour", 14),)), backup], NOW)
    assert (choice.account_id, choice.tier, choice.reason.code) == (B, Tier.BACKUP, "backup_used")


def test_a_known_good_account_beats_an_unknown_one_and_unknown_beats_low() -> None:
    unknown = member(A, None, None)
    stale = member(B, 100, 100, fresh=False)
    good = member(C, 20, 20)
    assert choose(Rules(), [unknown, stale, good], NOW).account_id == C
    choice = choose(Rules(), [unknown, member(C, 5, 50)], NOW)
    assert (choice.account_id, choice.tier, choice.reason.code) == (A, Tier.UNKNOWN, "quota_unknown_used")


def test_when_everything_is_low_the_fullest_is_used() -> None:
    choice = choose(Rules(), [member(A, 3), member(B, 12), member(C, 9)], NOW)
    assert (choice.account_id, choice.tier) == (B, Tier.LOW)


def test_a_member_may_have_its_own_limit() -> None:
    careful = member(A, 40, limit_five_hour=50)
    assert choose(Rules(), [careful, member(B, 30, 30)], NOW).account_id == B
    assert verdicts(Rules(), [careful, member(B, 30, 30)], NOW)[A].reason.params == {"left": 40, "limit": 50}


def test_a_pinned_account_is_used_alone() -> None:
    members = [member(A, 6, 80), member(B, 100, 100)]
    rules = Rules(pinned=A)
    assert choose(rules, members, NOW).account_id == A  # low, but it was chosen
    out = choose(rules, [replace(members[0], blocked=SIGNED_OUT), members[1]], NOW)
    assert (out.account_id, out.reason.code) == (None, "pinned_unavailable")
    assert choose(Rules(pinned=C), members, NOW).reason.code == "pinned_missing"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"disabled": True}, "account_paused"),
        ({"paused": True}, "member_paused"),
        ({"blocked": SIGNED_OUT}, "needs_login"),
        ({"resting_until": hours(1)}, "cooling_down"),
        ({"windows": (Window("five_hour", 0, hours(1)),)}, "used_up"),
    ],
)
def test_accounts_that_cannot_work_are_left_out_and_say_why(change: dict[str, Any], code: str) -> None:
    out = replace(member(A, 100, 100), **change)
    assert choose(Rules(), [out, member(B, 1, 1)], NOW).account_id == B
    verdict = verdicts(Rules(), [out, member(B)], NOW)[A]
    assert (verdict.state, verdict.reason.code) == ("skipped", code)


def test_an_old_zero_counts_until_its_reset_and_not_longer() -> None:
    empty = member(A, 0, 50, five_resets=hours(1), fresh=False)
    assert why_not(empty, NOW) is not None
    assert why_not(empty, hours(2)) is None and remaining(empty, hours(2)) is None
    assert why_not(member(A, 0, 50, five_resets=None, fresh=False), NOW) is None


def test_nothing_left_says_when_the_first_one_returns() -> None:
    members = [
        member(A, 0, 50, five_resets=hours(4)),
        member(B, 0, 0, five_resets=hours(1), week_resets=hours(30)),  # the later of the two counts
        member(C, 90, resting_until=hours(2)),
        member(D, 0, 50, five_resets=hours(1), blocked=SIGNED_OUT),  # needs a person, not time
    ]
    choice = choose(Rules(), members, NOW)
    assert choice.account_id is None and choice.reason.code == "none_available"
    assert (choice.earliest_return_at, choice.earliest_return_account_id) == (hours(2), C)
    assert choose(Rules(), members[:3], NOW).reason.code == "all_used_up"
    assert choose(Rules(), [], NOW).reason.code == "pool_empty"
    assert earliest_return([member(A, 0, 50, five_resets=None)], NOW) is None


def test_a_conversation_keeps_its_account_while_it_can_work() -> None:
    members = [member(A, 3), member(B, 100, 100)]
    assert choose(Rules(), members, NOW, bound=A).account_id == A
    assert choose(Rules(sticky=False), members, NOW, bound=A).account_id == B
    assert (
        choose(Rules(), [replace(members[0], blocked=SIGNED_OUT), members[1]], NOW, bound=A).account_id == B
    )


def test_the_pool_average_leaves_out_what_nobody_knows() -> None:
    members = [member(A, 40, 80), member(B, 0, 50), member(C, None, 90), member(D, 100, disabled=True)]
    assert pool_remaining(members, NOW) == 20
    assert pool_remaining([member(C, None, 90)], NOW) is None


# ---------------------------------------------------------------- changing


def test_low_moves_to_a_clearly_better_account_after_a_while() -> None:
    low, good = member(A, 12), member(B, 60, 60)
    change = should_switch(Rules(), [low, good], A, LONG_AGO, NOW)
    assert isinstance(change, Change)
    assert (change.to, change.reason.code, change.urgent) == (B, "low_five_hour", False)
    assert change.reason.text == "5 小时额度剩 12%，低于 15%"
    assert should_switch(Rules(), [low, good], A, NOW - MIN_STAY / 2, NOW) is None
    barely = member(B, 12 + CLEARLY_BETTER - 1, 80)
    assert should_switch(Rules(), [low, barely], A, LONG_AGO, NOW) is None
    assert should_switch(Rules(), [low, member(B, None, None)], A, LONG_AGO, NOW) is None


def test_old_numbers_never_cause_a_change() -> None:
    old = member(A, 2, fresh=False)
    assert should_switch(Rules(), [old, member(B)], A, LONG_AGO, NOW) is None
    assert needs_reading(old, NOW) and not needs_reading(member(A), NOW)
    assert should_switch(Rules(), [member(A, 2), member(B, 90, fresh=False)], A, LONG_AGO, NOW) is None


@pytest.mark.parametrize(
    "gone",
    [member(A, 0, 50), member(A, blocked=SIGNED_OUT), member(A, resting_until=hours(1))],
)
def test_an_account_that_cannot_go_on_is_left_at_once(gone: Member) -> None:
    just_started = NOW - timedelta(seconds=5)
    change = should_switch(Rules(), [gone, member(B, None, None)], A, just_started, NOW)
    assert isinstance(change, Change) and change.urgent and change.to == B
    stuck = should_switch(Rules(), [gone], A, just_started, NOW)
    assert isinstance(stuck, Stuck) and stuck.choice.account_id is None


def test_a_window_is_not_moved_because_a_person_paused_the_account() -> None:
    for paused in (member(A, paused=True), member(A, disabled=True)):
        assert should_switch(Rules(), [paused, member(B)], A, LONG_AGO, NOW) is None


def test_the_account_just_left_is_not_gone_back_to_before_it_has_recovered() -> None:
    left = member(A, 40, left_at=LONG_AGO)
    low = member(B, 5)
    assert should_switch(Rules(), [left, low], B, LONG_AGO, NOW) is None
    assert not recovered(Rules(), member(A, 15 + CLEARLY_BETTER - 1), NOW)
    assert recovered(Rules(), member(A, 15 + CLEARLY_BETTER), NOW)
    assert not recovered(Rules(), member(A, 90, fresh=False), NOW)
    # Better the account just left than none at all.
    change = should_switch(Rules(), [left, member(B, 0)], B, LONG_AGO, NOW)
    assert isinstance(change, Change) and change.to == A


def test_a_pinned_account_is_never_changed_by_itself() -> None:
    members = [member(A, 1), member(B, 100, 100)]
    assert should_switch(Rules(pinned=A), members, A, LONG_AGO, NOW) is None
    stuck = should_switch(
        Rules(pinned=A), [replace(members[0], blocked=SIGNED_OUT), members[1]], A, LONG_AGO, NOW
    )
    assert isinstance(stuck, Stuck) and stuck.reason == SIGNED_OUT
    assert should_switch(Rules(pinned=B), members, A, LONG_AGO, NOW) is None


# ---------------------------------------------------------------- whatever the numbers are

ROUNDS = 3000


def random_member(rng: random.Random, n: int) -> Member:
    def value() -> int | None:
        return rng.choice([None, 0, 1, 4, 5, 14, 15, 16, 25, rng.randint(0, 100), rng.randint(0, 100)])

    def resets() -> datetime | None:
        return rng.choice([None, hours(-1), hours(rng.randint(1, 100))])

    kinds = rng.choice([["five_hour", "week"], ["week"], ["day"], ["credits"], []])
    return Member(
        account_id=uuid.UUID(int=n + 1),
        position=rng.randint(0, 5),
        backup=rng.random() < 0.3,
        paused=rng.random() < 0.1,
        limit_five_hour=rng.choice([None, None, 0, 50]),
        disabled=rng.random() < 0.1,
        blocked=SIGNED_OUT if rng.random() < 0.15 else None,
        resting_until=rng.choice([None, None, None, hours(-1), hours(2)]),
        windows=tuple(Window(k, value(), resets()) for k in kinds),  # type: ignore[arg-type]
        fresh=rng.random() < 0.7,
        in_use=rng.choice([0, 0, 1, 3]),
        last_used_at=rng.choice([None, hours(-1), hours(-8)]),
        last_picked_at=rng.choice([None, hours(-1), hours(-8)]),
        left_at=rng.choice([None, None, None, hours(-1)]),
    )


def random_pool(rng: random.Random) -> tuple[Rules, list[Member]]:
    members = [random_member(rng, n) for n in range(rng.randint(0, 6))]
    rules = Rules(
        strategy=rng.choice(["most", "reset", "order", "turn"]),
        limit_five_hour=rng.choice([0, 15, 40]),
        limit_week=rng.choice([0, 5, 20]),
        pinned=rng.choice(members).account_id if members and rng.random() < 0.15 else None,
        sticky=rng.random() < 0.5,
    )
    return rules, members


def test_an_account_that_cannot_work_is_never_chosen() -> None:
    rng = random.Random(1)
    for _ in range(ROUNDS):
        rules, members = random_pool(rng)
        by_id = {m.account_id: m for m in members}
        bound = rng.choice([None, *by_id])
        choice = choose(rules, members, NOW, bound=bound)
        if choice.account_id is not None:
            assert why_not(by_id[choice.account_id], NOW) is None
        else:
            candidates = [m for m in members if rules.pinned in (None, m.account_id)]
            assert all(why_not(m, NOW) is not None for m in candidates)
        for current in by_id:
            change = should_switch(rules, members, current, LONG_AGO, NOW)
            if isinstance(change, Change):
                assert change.to != current and why_not(by_id[change.to], NOW) is None


def test_the_order_of_the_list_does_not_matter() -> None:
    rng = random.Random(2)
    for _ in range(ROUNDS):
        rules, members = random_pool(rng)
        shuffled = rng.sample(members, len(members))
        assert choose(rules, members, NOW) == choose(rules, shuffled, NOW)


def test_every_member_is_explained_and_next_is_what_would_be_chosen() -> None:
    rng = random.Random(3)
    for _ in range(ROUNDS):
        rules, members = random_pool(rng)
        told = verdicts(rules, members, NOW)
        assert told.keys() == {m.account_id for m in members}
        chosen = choose(rules, members, NOW).account_id
        for m in members:
            if told[m.account_id].state == "next":
                assert m.account_id == chosen
            if m.account_id == chosen and not m.in_use:
                assert told[m.account_id].state == "next"
            assert told[m.account_id].reason.text


def test_a_pinned_account_stays_whatever_happens() -> None:
    rng = random.Random(4)
    for _ in range(ROUNDS):
        rules, members = random_pool(rng)
        if not members:
            continue
        pinned = replace(rules, pinned=rng.choice(members).account_id)
        for m in members:
            assert not isinstance(should_switch(pinned, members, m.account_id, LONG_AGO, NOW), Change)
        assert choose(pinned, members, NOW).account_id in (None, pinned.pinned)


def test_unknown_or_old_numbers_never_move_a_window() -> None:
    rng = random.Random(5)
    for _ in range(ROUNDS):
        rules, members = random_pool(rng)
        for m in members:
            change = should_switch(rules, members, m.account_id, LONG_AGO, NOW)
            if isinstance(change, Change) and not change.urgent:
                target = next(x for x in members if x.account_id == change.to)
                mine, theirs = remaining(m, NOW), remaining(target, NOW)
                assert m.fresh and target.fresh and mine is not None and theirs is not None
                assert theirs >= mine + CLEARLY_BETTER


def test_with_numbers_that_stand_still_no_window_goes_back_and_forth() -> None:
    """Runs windows for hours on quotas that do not change. A window may move on from an account, but
    never returns to one, and after at most one move per account everything is quiet."""
    rng = random.Random(6)
    moved = 0
    for _ in range(ROUNDS):
        rules, members = random_pool(rng)
        rules = replace(rules, pinned=None)
        state = {m.account_id: replace(m, left_at=None, resting_until=None) for m in members}
        if not state:
            continue
        # Accounts that stay unusable are fine; accounts are not used up while we look.
        for start in list(state):
            path = [start]
            since, now = LONG_AGO, NOW
            for _step in range(20):
                change = should_switch(rules, list(state.values()), path[-1], since, now)
                if isinstance(change, Change):
                    state[path[-1]] = replace(state[path[-1]], left_at=now)
                    path.append(change.to)
                    since = now
                    moved += 1
                now += timedelta(minutes=1)
            assert len(path) == len(set(path)), (rules, path)
    assert moved > 100, "the test must see real moves"
