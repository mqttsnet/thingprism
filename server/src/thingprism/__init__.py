"""ThingPrism: one place for your AI accounts, tools and API keys, on your own computer or server."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("thingprism")
except PackageNotFoundError:  # pragma: no cover - running from a source tree without install
    __version__ = "0.0.0"
