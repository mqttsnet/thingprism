"""An API key for an official tool: tried once before it is kept.

The key is only checked here. It is stored sealed by the server and given to the tool when it
starts; it is not written into the account's directory.
"""

import threading
from collections.abc import Callable, Mapping

import httpx2

from thingprism.core.schemas import Reason

from ..base import Identity, SignInProgress, SignInRequest, SignInState
from ..reasons import reason
from .official_sign_in import Progress


def check_key(url: str, headers: Mapping[str, str], proxy: str | None, vendor: str) -> Reason | None:
    """Ask the vendor for something free (its list of models). None: the key works."""
    try:
        # ``trust_env=False``: the account's proxy or none, never this process's own.
        with httpx2.Client(proxy=proxy, trust_env=False, timeout=20.0) as client:
            status = client.get(url, headers=dict(headers)).status_code
    except httpx2.HTTPError:
        return reason("vendor_unreachable", vendor=vendor)
    if status in (401, 403):
        return reason("api_key_refused")
    if status >= 500 or status == 429:
        return reason("vendor_busy", vendor=vendor)
    return None if status < 400 else reason("api_key_unclear", vendor=vendor)


class KeySignIn:
    def __init__(
        self, request: SignInRequest, url: str, headers: Callable[[str], Mapping[str, str]], vendor: str
    ) -> None:
        self._request = request
        self._url = url
        self._headers = headers
        self._vendor = vendor
        self._progress = Progress(request)
        self._cancelled = threading.Event()

    output: list[str] = []  # noqa: RUF012 - nothing is run, so nothing is printed

    def run(self) -> SignInProgress:
        call = self._request.call
        self._progress.change(state=SignInState.CHECKING)
        if not call.api_key:
            return self._progress.failed(reason("api_key_missing"))
        wrong = check_key(self._url, self._headers(call.api_key), call.env.get("HTTPS_PROXY"), self._vendor)
        if self._cancelled.is_set():
            return self._progress.cancelled()
        if wrong is not None:
            return self._progress.failed(wrong)
        return self._progress.change(state=SignInState.DONE, identity=Identity(plan="API Key"))

    def paste(self, text: str) -> Reason | None:
        return reason("sign_in_no_paste")

    def cancel(self) -> None:
        self._cancelled.set()
