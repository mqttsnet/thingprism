"""What a check means for a proxy. No database, no clock, no network: everything comes in from outside.

One failed check is a hiccup, three in a row mean the proxy is down. A proxy that never worked has no
credit: it is down at once, since the user has probably mistyped something.

A new address in the same country is accepted silently. Another country is not: the accounts would
suddenly appear somewhere else, so they wait until the user has looked at it.
"""

from dataclasses import dataclass, replace
from typing import Literal

State = Literal["ok", "down", "changed", "unknown"]
FAILURES_BEFORE_DOWN = 3


@dataclass(frozen=True, slots=True)
class Exit:
    ip: str
    country: str | None = None
    city: str | None = None
    isp: str | None = None
    timezone: str | None = None
    locale: str | None = None


@dataclass(frozen=True, slots=True)
class Status:
    """What is remembered of a proxy."""

    state: State = "unknown"
    failures: int = 0
    exit: Exit | None = None
    """The one accounts rely on."""
    pending: Exit | None = None
    """Another country, waiting for the user."""


Change = Literal["went_down", "came_back", "exit_moved", "exit_returned", "address_changed"]


@dataclass(frozen=True, slots=True)
class Verdict:
    status: Status
    changes: tuple[Change, ...] = ()


def judge(before: Status, *, failed: bool, exit: Exit | None, hold: bool) -> Verdict:
    """``failed``: the proxy itself did not work. ``exit``: what the check found, if it looked and got
    an answer. ``hold``: the user wants to confirm another country."""
    if failed:
        failures = before.failures + 1
        never_worked = before.state == "unknown" and before.exit is None
        if before.state == "down" or not (never_worked or failures >= FAILURES_BEFORE_DOWN):
            return Verdict(replace(before, failures=failures))
        return Verdict(replace(before, state="down", failures=failures), ("went_down",))

    changes: list[Change] = ["came_back"] if before.state == "down" else []
    settled = replace(before, failures=0, state="changed" if before.pending else "ok")
    if exit is None or (exit.country is None and before.exit is not None):
        return Verdict(settled, tuple(changes))  # nothing new is known about where it comes out
    known = before.exit
    if known is None:
        return Verdict(replace(settled, state="ok", exit=exit, pending=None), tuple(changes))
    if known.country is not None and exit.country != known.country and hold:
        if before.pending is None or before.pending.country != exit.country:
            changes.append("exit_moved")
        return Verdict(replace(settled, state="changed", pending=exit), tuple(changes))
    if before.pending is not None:
        changes.append("exit_returned")
    if exit.ip != known.ip or exit.country != known.country:
        changes.append("address_changed")
    return Verdict(replace(settled, state="ok", exit=exit, pending=None), tuple(changes))


def accept(before: Status) -> Status:
    """The user is fine with the new country."""
    if before.pending is None:
        return before
    state: State = "down" if before.state == "down" else "ok"
    return replace(before, exit=before.pending, pending=None, state=state)
