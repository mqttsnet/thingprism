"""Checking a proxy from a user's computer instead of from the server (the ``proxy_check`` command).

Some proxies exist only there, such as a proxy program on that computer. JSON in, JSON out, so that
the runner only passes it along:

    {"endpoint": {"kind", "host", "port", "username", "password"}, "hosts": [...],
     "exit": true, "check_url": "https://…"}
        -> {"latency_ms", "error": {"code", "text"} | null, "reach": {host: ms | null},
            "exit": {...} | null, "exit_error": str | null}
    {"find_local": true}
        -> {"local": [{"kind", "host", "port", "program", "is_system"}]}
"""

from dataclasses import asdict, dataclass
from typing import Any

from .endpoint import ProxyEndpoint, ProxyError
from .exit import DEFAULT_CHECK_URL, ExitInfo, ExitServiceError, find_exit
from .local import find_local
from .reach import fault, latency, reach


@dataclass(frozen=True, slots=True)
class CheckResult:
    latency_ms: int | None
    error: ProxyError | None
    """Why the proxy is unusable; ``None`` when it works."""
    reach: dict[str, int | None]
    """Milliseconds by host; ``None`` for a host it cannot reach."""
    exit: ExitInfo | None
    exit_error: str | None = None
    """Why the exit could not be looked up although the proxy works."""


def check_endpoint(
    endpoint: ProxyEndpoint, hosts: list[str], *, look_up_exit: bool, check_url: str = DEFAULT_CHECK_URL
) -> CheckResult:
    """Try the hosts and, when the proxy works and ``look_up_exit`` is set, ask for its exit."""
    results = reach(endpoint, hosts) if hosts else {}
    error = fault(results)
    exit_info, exit_error = None, None
    if look_up_exit and not (error and error.is_proxy_fault):
        try:
            exit_info = find_exit(endpoint, check_url)
            error = None  # none of the vendors answers, but the proxy itself works
        except ProxyError as exc:
            error, exit_error = error or exc, exc.text
        except ExitServiceError as exc:
            exit_error = exc.text
    times = {host: result.latency_ms for host, result in results.items()}
    return CheckResult(latency(results), error, times, exit_info, exit_error)


def check(payload: dict[str, Any]) -> dict[str, Any]:
    """The command as it arrives on the computer."""
    if payload.get("find_local"):
        return {"local": [asdict(found) for found in find_local()]}
    data = payload["endpoint"]
    endpoint = ProxyEndpoint(
        data["kind"], data["host"], int(data["port"]), data.get("username") or None, data.get("password")
    )
    result = check_endpoint(
        endpoint,
        list(payload.get("hosts") or []),
        look_up_exit=bool(payload.get("exit")),
        check_url=payload.get("check_url") or DEFAULT_CHECK_URL,
    )
    error = result.error
    return {
        "latency_ms": result.latency_ms,
        "error": {"code": error.code, "text": error.text} if error else None,
        "reach": result.reach,
        "exit": asdict(result.exit) if result.exit else None,
        "exit_error": result.exit_error,
    }
