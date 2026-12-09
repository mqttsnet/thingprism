"""OpenAI-compatible Chat Completions (streaming). Local models work through Ollama, LM Studio, vLLM…

Only this package talks to model vendors. Errors are reduced to a few kinds with a Chinese message
that can be shown as is; the vendor's own text is kept in ``LLMError.detail`` for administrators.
"""

import ipaddress
import json
from collections.abc import Generator
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

import httpx2

ErrorKind = Literal["auth", "not_found", "rate_limited", "unavailable", "timeout", "bad_response", "refused"]
TIMEOUT = httpx2.Timeout(connect=10.0, read=90.0, write=30.0, pool=10.0)
_LOCAL_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa", ".localhost")


@dataclass(frozen=True, slots=True)
class Endpoint:
    base_url: str
    model: str
    api_key: str | None = None


class LLMError(Exception):
    def __init__(self, kind: ErrorKind, message: str, *, status: int | None = None, detail: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status
        self.detail = detail[:500]


class InvalidBaseURL(ValueError):
    pass


def normalize_base_url(value: str) -> str:
    """Validate an API base address such as ``https://api.example.com/v1``.

    Plain HTTP is accepted only for local or private hosts (Ollama on this machine or the LAN, a
    container name), so a key is never sent in clear text over the internet.
    """
    url = value.strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url.removesuffix("/chat/completions")
    error = "请输入完整的服务地址，例如 https://api.example.com/v1"
    if not url.isascii() or not url.isprintable() or " " in url or "\\" in url or len(url) > 2000:
        raise InvalidBaseURL(error)
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise InvalidBaseURL(error) from None
    if (
        parts.scheme not in {"http", "https"}
        or not host
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or port == 0
    ):
        raise InvalidBaseURL(error)
    if parts.scheme == "http" and not _is_local_host(host):
        raise InvalidBaseURL("互联网上的服务请使用 HTTPS；本机、局域网和容器内的服务可以用 HTTP")
    return url


def _is_local_host(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        name = host.lower().rstrip(".")
        return name == "localhost" or "." not in name or name.endswith(_LOCAL_SUFFIXES)
    return address.is_private or address.is_loopback or address.is_link_local


def stream_chat(
    endpoint: Endpoint,
    messages: list[dict[str, str]],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    transport: httpx2.BaseTransport | None = None,
    timeout: httpx2.Timeout = TIMEOUT,
) -> Generator[str]:
    """Yield the reply text piece by piece. Raises ``LLMError``."""
    body: dict[str, object] = {"model": endpoint.model, "messages": messages, "stream": True}
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    headers = {"Accept": "text/event-stream"}
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    produced = False
    try:
        with (
            httpx2.Client(timeout=timeout, transport=transport, follow_redirects=False) as client,
            client.stream(
                "POST", f"{endpoint.base_url}/chat/completions", json=body, headers=headers
            ) as response,
        ):
            if response.status_code >= 400:
                response.read()
                raise _status_error(response.status_code, response.text)
            if response.headers.get("content-type", "").startswith("application/json"):
                # Some servers ignore ``stream`` and answer in one piece.
                response.read()
                text = _message_text(response.text)
                if text:
                    produced = True
                    yield text
            else:
                for line in response.iter_lines():
                    piece = _event_text(line)
                    if piece is None:
                        break
                    if piece:
                        produced = True
                        yield piece
    except httpx2.TimeoutException:
        raise LLMError("timeout", "模型服务响应超时，请稍后重试") from None
    except httpx2.TransportError as exc:
        raise LLMError("unavailable", "无法连接模型服务，请检查服务地址或网络", detail=str(exc)) from None
    if not produced:
        raise LLMError("bad_response", "模型没有返回内容，请重试或换一个模型")


def _event_text(line: str) -> str | None:
    """Text carried by one server-sent event line; ``None`` at the end of the stream."""
    line = line.strip()
    if not line.startswith("data:"):
        return ""
    data = line[5:].strip()
    if data == "[DONE]":
        return None
    try:
        event = json.loads(data)
    except json.JSONDecodeError:
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=data[:200]) from None
    if isinstance(event, dict) and isinstance(event.get("error"), dict | str):
        error = event["error"]
        detail = error.get("message", "") if isinstance(error, dict) else error
        raise LLMError("unavailable", "模型服务在生成中途出错，请重试", detail=str(detail))
    try:
        choice = event["choices"][0]
    except (KeyError, IndexError, TypeError):
        return ""  # usage or keep-alive events
    delta = choice.get("delta") or {}
    content = delta.get("content")
    return content if isinstance(content, str) else ""


def _message_text(raw: str) -> str:
    try:
        content = json.loads(raw)["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=raw[:200]) from None
    return content if isinstance(content, str) else ""


def _status_error(status: int, text: str) -> LLMError:
    detail = _vendor_message(text)
    if status in (401, 403):
        return LLMError("auth", "模型服务拒绝了密钥，请让管理员检查 API Key", status=status, detail=detail)
    if status == 404:
        return LLMError(
            "not_found", "找不到模型或接口，请检查服务地址和模型名称", status=status, detail=detail
        )
    if status == 429:
        return LLMError("rate_limited", "模型服务繁忙或额度不足，请稍后重试", status=status, detail=detail)
    if status in (400, 413, 422):
        return LLMError("refused", "模型服务拒绝了这次请求，内容可能过长", status=status, detail=detail)
    return LLMError("unavailable", "模型服务暂时不可用，请稍后重试", status=status, detail=detail)


def _vendor_message(text: str) -> str:
    try:
        error = json.loads(text).get("error")
    except (json.JSONDecodeError, AttributeError):
        return text[:300]
    if isinstance(error, dict):
        return str(error.get("message", ""))[:300]
    return str(error or "")[:300]
