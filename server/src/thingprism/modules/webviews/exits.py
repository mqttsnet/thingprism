"""The way out of pages inside the desktop app: one relay per page, in this process, while it is open.

Each has a password that is good for it alone. Only the shell learns it (``shell_api``). When the proxy
goes down or comes out in another country the relay is held: what is open is cut, nothing new gets out.
"""

import threading
import uuid

from thingprism.integrations.proxies import ProxyEndpoint, Relay


class Exits:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: dict[uuid.UUID, Relay] = {}

    def open(self, view_id: uuid.UUID, endpoint: ProxyEndpoint) -> Relay:
        """The page's relay. The one that is running is kept while it leads to the same proxy."""
        with self._lock:
            relay = self._open.get(view_id)
            if relay is not None and relay.endpoint == endpoint:
                relay.resume()
                return relay
            if relay is not None:
                relay.close()
            relay = self._open[view_id] = Relay(endpoint)
            return relay

    def hold(self, view_id: uuid.UUID, text: str) -> None:
        if (relay := self._get(view_id)) is not None:
            relay.hold(text)

    def resume(self, view_id: uuid.UUID) -> None:
        if (relay := self._get(view_id)) is not None:
            relay.resume()

    def _get(self, view_id: uuid.UUID) -> Relay | None:
        with self._lock:
            return self._open.get(view_id)

    def close(self, view_id: uuid.UUID) -> None:
        with self._lock:
            relay = self._open.pop(view_id, None)
        if relay is not None:
            relay.close()

    def close_all(self) -> None:
        with self._lock:
            relays, self._open = list(self._open.values()), {}
        for relay in relays:
            relay.close()


exits = Exits()
