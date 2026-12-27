"""Forwarding the title of a notification to where people are when they are not at their computer.

One file per service, all behind ``send``. An address given by a user is used only under the rules of
``integrations.web.send``.
"""

from urllib.parse import urlsplit

from thingprism.integrations.web import Outbound
from thingprism.integrations.web.send import NotSent, post_json

from . import bark, dingtalk, feishu, ntfy, webhook, wecom
from .base import ForwardFailed, Notice, Place, Target, check

PLACES: dict[str, Place] = {
    place.id: place
    for place in (wecom.PLACE, feishu.PLACE, dingtalk.PLACE, bark.PLACE, ntfy.PLACE, webhook.PLACE)
}

_REASONS = {
    "bad_address": "forward_bad_address",
    "timeout": "forward_unreachable",
    "unreachable": "forward_unreachable",
    "not_secure": "forward_not_secure",
}
"""The others (``address_never`` and the like) are reasons of their own."""

__all__ = ["PLACES", "ForwardFailed", "Notice", "Place", "Target", "check_address", "hint_of", "send"]


def check_address(place: Place, address: str) -> str:
    """The address without what does not belong to it. Raises ``ForwardFailed`` when it is not one of
    this service: a key sent to the wrong place would be given away."""
    address = address.strip()
    try:
        parts = urlsplit(address)
        host = parts.hostname
    except ValueError:
        raise ForwardFailed("forward_bad_address") from None
    if parts.scheme not in ("http", "https") or not host or len(address) > 2048:
        raise ForwardFailed("forward_bad_address")
    if place.hosts and host not in place.hosts:
        raise ForwardFailed("forward_wrong_place", service=place.name)
    return address


def hint_of(address: str) -> str:
    """Enough to recognise it, too little to use it."""
    return f"{urlsplit(address).hostname}…{address.rstrip('/')[-4:]}"


def send(place: Place, target: Target, notice: Notice, *, outbound: Outbound) -> None:
    """Raises ``ForwardFailed``."""
    check_address(place, target.address)
    post = place.post(target, notice)
    try:
        status, answer = post_json(
            post.url,
            post.body,
            headers=dict(post.headers),
            rule=outbound.addresses,
            transport=outbound.transport,
        )
    except NotSent as exc:
        raise ForwardFailed(_REASONS.get(exc.code, exc.code)) from None
    check(place, status, answer)
