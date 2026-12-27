"""Command line switches of desktop apps built on Chromium (Electron)."""

from ..base import LaunchRequest


def electron_args(request: LaunchRequest) -> tuple[str, ...]:
    """The switches that give a window its own data, exit and language.

    Nothing about the program's identity is changed: these are settings Chromium documents for
    everyone. The proxy is the local relay, which holds the real address and password, so neither
    shows in the process list."""
    args: list[str] = []
    if request.user_data is not None:
        args.append(f"--user-data-dir={request.user_data}")
    if request.proxy:
        args.append(f"--proxy-server={request.proxy}")
        # Otherwise WebRTC could send packets around the proxy and show the real address.
        args.append("--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
    if request.locale:
        args.append(f"--lang={request.locale}")
    return tuple(args)
