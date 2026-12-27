"""Where people reach this server."""

from fastapi import Request

from .config import Settings


def address_of(settings: Settings, request: Request) -> str:
    """``https://thingprism.example.com``: as set, else as the page that asks was opened."""
    return settings.public_url or str(request.base_url).rstrip("/")
