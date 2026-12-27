"""Bark, which brings messages to an iPhone. People use its own server or run one themselves.

Read in its documentation (December 2026): ``POST /push`` with ``device_key``, ``title``, ``body``
and ``group``. The app shows an address ``https://<server>/<key>/…``, so the key is taken from
there; that form is not on the page.
"""

from urllib.parse import urlsplit, urlunsplit

from .base import ForwardFailed, Notice, Place, Post, Target


class Bark(Place):
    id = "bark"
    name = "Bark"

    def post(self, target: Target, notice: Notice) -> Post:
        parts = urlsplit(target.address)
        words = [word for word in parts.path.split("/") if word]
        if not words:
            raise ForwardFailed("forward_bad_address")
        url = urlunsplit(parts._replace(path="/push", query="", fragment=""))
        body = {"device_key": words[0], "title": "ThingPrism", "body": notice.title, "group": "ThingPrism"}
        return Post(url, body)


PLACE = Bark()
