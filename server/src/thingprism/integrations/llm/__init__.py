"""Model vendors, spoken in one of two protocols: OpenAI-compatible Chat Completions and Anthropic
Messages. Both stream. Gateways such as ThingRoute accept either at the same address; local models
work through Ollama, LM Studio, vLLM… (OpenAI protocol).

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

Protocol = Literal["openai", "anthropic"]
ErrorKind = Literal["auth", "not_found", "rate_limited", "unavailable", "timeout", "bad_response", "refused"]
TIMEOUT = httpx2.Timeout(connect=10.0, read=90.0, write=30.0, pool=10.0)
_LOCAL_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa", ".localhost")
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_MAX_TOKENS = 4096
"""Anthropic requires ``max_tokens``; this is enough for a long article and below every model's cap."""


@dataclass(frozen=True, slots=True)
class Endpoint:
    base_url: str
    model: str
    api_key: str | None = None
    protocol: Protocol = "openai"


class LLMError(Exception):
    def __init__(self, kind: ErrorKind, message: str, *, status: int | None = None, detail: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status
        self.detail = detail[:500]


class InvalidBaseURL(ValueError):
    pass


def normalize_base_url(value: str, protocol: Protocol = "openai") -> str:
    """Validate an API base address: ``https://api.example.com/v1`` for the OpenAI protocol, the
    host root such as ``https://api.anthropic.com`` for Anthropic (a pasted ``/v1`` or full request
    path is trimmed).

    Plain HTTP is accepted only for local or private hosts (Ollama on this machine or the LAN, a
    container name), so a key is never sent in clear text over the internet.
    """
    url = value.strip().rstrip("/")
    if protocol == "anthropic":
        for suffix in ("/v1/messages", "/messages", "/v1"):
            url = url.removesuffix(suffix)
    else:
        url = url.removesuffix("/chat/completions")
    example = "https://api.example.com" if protocol == "anthropic" else "https://api.example.com/v1"
    error = f"请输入完整的服务地址，例如 {example}"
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
    """Yield the reply text piece by piece. Raises ``LLMError``.

    ``messages`` use the OpenAI shape (``system``, ``user``, ``assistant`` roles) for both protocols.
    """
    body: dict[str, object]
    headers: dict[str, str]
    if endpoint.protocol == "anthropic":
        url, headers, body = _anthropic_request(endpoint, messages, temperature, max_tokens)
        event_text, message_text = _anthropic_event_text, _anthropic_message_text
    else:
        url = f"{endpoint.base_url}/chat/completions"
        body = {"model": endpoint.model, "messages": messages, "stream": True}
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        headers = {"Accept": "text/event-stream"}
        if endpoint.api_key:
            headers["Authorization"] = f"Bearer {endpoint.api_key}"
        event_text, message_text = _event_text, _message_text
    produced = False
    try:
        with (
            httpx2.Client(timeout=timeout, transport=transport, follow_redirects=False) as client,
            client.stream("POST", url, json=body, headers=headers) as response,
        ):
            if response.status_code >= 400:
                response.read()
                raise _status_error(response.status_code, response.text)
            if response.headers.get("content-type", "").startswith("application/json"):
                # Some servers ignore ``stream`` and answer in one piece.
                response.read()
                text = message_text(response.text)
                if text:
                    produced = True
                    yield text
            else:
                for line in response.iter_lines():
                    piece = event_text(line)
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


def list_models(
    protocol: Protocol,
    base_url: str,
    api_key: str | None,
    *,
    transport: httpx2.BaseTransport | None = None,
    timeout: httpx2.Timeout = TIMEOUT,
) -> list[str]:
    """Model IDs the service offers (``GET /models``), sorted. Raises ``LLMError``."""
    if protocol == "anthropic":
        url = f"{base_url}/v1/models"
        headers = {"anthropic-version": ANTHROPIC_VERSION}
        if api_key:
            headers["x-api-key"] = api_key
    else:
        url = f"{base_url}/models"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    params = {"limit": "1000"} if protocol == "anthropic" else None
    try:
        with httpx2.Client(timeout=timeout, transport=transport, follow_redirects=False) as client:
            response = client.get(url, headers=headers, params=params)
    except httpx2.TimeoutException:
        raise LLMError("timeout", "模型服务响应超时，请稍后重试") from None
    except httpx2.TransportError as exc:
        raise LLMError("unavailable", "无法连接模型服务，请检查服务地址或网络", detail=str(exc)) from None
    if response.status_code >= 400:
        if response.status_code == 404:
            raise LLMError(
                "not_found",
                "这个服务不提供模型列表，请直接填写模型名称",
                status=404,
                detail=response.text[:300],
            )
        raise _status_error(response.status_code, response.text)
    try:
        data = response.json()
        items = data["data"] if isinstance(data, dict) else data
        ids = {str(item["id"]).strip() for item in items if isinstance(item, dict) and item.get("id")}
    except (ValueError, KeyError, TypeError):
        raise LLMError("bad_response", "模型服务返回的模型列表无法识别", detail=response.text[:200]) from None
    return sorted(i for i in ids if i and len(i) <= 200)


def _anthropic_request(
    endpoint: Endpoint, messages: list[dict[str, str]], temperature: float | None, max_tokens: int | None
) -> tuple[str, dict[str, str], dict[str, object]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system" and m["content"])
    turns: list[dict[str, str]] = []
    for message in messages:
        if message["role"] == "system":
            continue
        role = "assistant" if message["role"] == "assistant" else "user"
        if turns and turns[-1]["role"] == role:
            # Messages must alternate; join consecutive turns of the same speaker.
            turns[-1] = {"role": role, "content": f"{turns[-1]['content']}\n\n{message['content']}"}
        else:
            turns.append({"role": role, "content": message["content"]})
    if not turns or turns[0]["role"] != "user":
        turns.insert(0, {"role": "user", "content": "请继续。"})
    body: dict[str, object] = {
        "model": endpoint.model,
        "messages": turns,
        "max_tokens": max_tokens or ANTHROPIC_MAX_TOKENS,
        "stream": True,
    }
    if system:
        body["system"] = system
    if temperature is not None:
        body["temperature"] = min(temperature, 1.0)
    headers = {"Accept": "text/event-stream", "anthropic-version": ANTHROPIC_VERSION}
    if endpoint.api_key:
        headers["x-api-key"] = endpoint.api_key
    return f"{endpoint.base_url}/v1/messages", headers, body


def _anthropic_event_text(line: str) -> str | None:
    """Text carried by one Anthropic stream line; ``None`` at ``message_stop``."""
    line = line.strip()
    if not line.startswith("data:"):
        return ""  # "event:" lines repeat the type that the data line carries
    data = line[5:].strip()
    try:
        event = json.loads(data)
    except json.JSONDecodeError:
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=data[:200]) from None
    if not isinstance(event, dict):
        return ""
    kind = event.get("type")
    if kind == "error":
        error = event.get("error")
        detail = error.get("message", "") if isinstance(error, dict) else str(error or "")
        raise LLMError("unavailable", "模型服务在生成中途出错，请重试", detail=str(detail))
    if kind == "message_stop":
        return None
    if kind == "content_block_delta":
        delta = event.get("delta") or {}
        if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
            return delta["text"]
    return ""


def _anthropic_message_text(raw: str) -> str:
    try:
        blocks = json.loads(raw)["content"]
        return "".join(
            b["text"] for b in blocks if b.get("type") == "text" and isinstance(b.get("text"), str)
        )
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=raw[:200]) from None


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
