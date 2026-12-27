"""ntfy: a topic on ntfy.sh or on a server of one's own.

Read in its documentation (December 2026): JSON goes to the root of the server and names the topic; the
fields; a token as ``Authorization: Bearer``.
"""

from urllib.parse import urlsplit, urlunsplit

from .base import ForwardFailed, Notice, Place, Post, Target


class Ntfy(Place):
    id = "ntfy"
    name = "ntfy"
    has_secret = True

    def post(self, target: Target, notice: Notice) -> Post:
        parts = urlsplit(target.address)
        above, _, topic = parts.path.strip("/").rpartition("/")
        if not topic:
            raise ForwardFailed("forward_bad_address")
        root = f"/{above}/" if above else "/"  # some run it below a path
        url = urlunsplit(parts._replace(path=root, query="", fragment=""))
        body = {"topic": topic, "title": "ThingPrism", "message": notice.title}
        headers = {"Authorization": f"Bearer {target.secret}"} if target.secret else {}
        return Post(url, body, headers)


PLACE = Ntfy()
