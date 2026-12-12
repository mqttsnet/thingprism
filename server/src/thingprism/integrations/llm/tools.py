"""Tool calling (function calling) in both protocols, for the agent.

One request, one answer: the model either answers in text or asks for one or more tool calls. The
conversation is kept in a provider-neutral shape and translated on every request:

    {"role": "system" | "user", "content": str}
    {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "arguments": dict}]}
    {"role": "tool", "tool_call_id": str, "name": str, "content": str, "is_error": bool}

Not streamed: an agent step is short, and a whole answer is simpler to check.
"""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2

from thingprism.integrations.llm import (
    ANTHROPIC_MAX_TOKENS,
    ANTHROPIC_VERSION,
    TIMEOUT,
    Endpoint,
    LLMError,
    status_error,
)

Turn = dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    """JSON Schema of the arguments (an object)."""


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None
    """``None`` when the model sent arguments that are not a JSON object (``raw`` keeps them)."""
    raw: str = ""


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens one request used, in the same terms for every protocol (OpenTelemetry GenAI's
    ``gen_ai.usage.*``): input counts cached input too, output counts reasoning too."""

    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "reasoning_tokens": self.reasoning_tokens,
        }


@dataclass(slots=True)
class Answer:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    stop: str = ""
    """Why the model stopped: ``end``, ``tool_use`` or ``max_tokens``."""
    usage: Usage | None = None
    """``None`` when the service did not say."""


def chat_with_tools(
    endpoint: Endpoint,
    messages: list[Turn],
    tools: list[ToolSpec],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    transport: httpx2.BaseTransport | None = None,
    timeout: httpx2.Timeout = TIMEOUT,
) -> Answer:
    """Ask the model for its next step. Raises ``LLMError``."""
    if endpoint.protocol == "anthropic":
        url, headers, body = _anthropic_request(endpoint, messages, tools, temperature, max_tokens)
        parse = _anthropic_answer
    else:
        url, headers, body = _openai_request(endpoint, messages, tools, temperature, max_tokens)
        parse = _openai_answer
    try:
        with httpx2.Client(timeout=timeout, transport=transport, follow_redirects=False) as client:
            response = client.post(url, json=body, headers=headers)
    except httpx2.TimeoutException:
        raise LLMError("timeout", "模型服务响应超时，请稍后重试") from None
    except httpx2.TransportError as exc:
        raise LLMError("unavailable", "无法连接模型服务，请检查服务地址或网络", detail=str(exc)) from None
    if response.status_code >= 400:
        raise status_error(response.status_code, response.text)
    try:
        data = response.json()
    except ValueError:
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=response.text[:200]) from None
    if not isinstance(data, dict):
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=response.text[:200])
    answer = parse(data)
    if not answer.text.strip() and not answer.calls:
        raise LLMError("bad_response", "模型没有返回内容，请重试或换一个模型")
    return answer


# ---------------------------------------------------------------- OpenAI


def _openai_request(
    endpoint: Endpoint,
    messages: list[Turn],
    tools: list[ToolSpec],
    temperature: float | None,
    max_tokens: int | None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    for message in messages:
        role = message["role"]
        if role == "assistant":
            turn: dict[str, Any] = {"role": "assistant", "content": message.get("content") or None}
            calls = message.get("tool_calls") or []
            if calls:
                turn["tool_calls"] = [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {
                            "name": c["name"],
                            "arguments": json.dumps(c["arguments"], ensure_ascii=False),
                        },
                    }
                    for c in calls
                ]
            turns.append(turn)
        elif role == "tool":
            turns.append(
                {"role": "tool", "tool_call_id": message["tool_call_id"], "content": message["content"]}
            )
        else:
            turns.append({"role": role, "content": message["content"]})
    body: dict[str, Any] = {"model": endpoint.model, "messages": turns, "stream": False}
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
            }
            for t in tools
        ]
        body["tool_choice"] = "auto"
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    headers = {"Accept": "application/json"}
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    return f"{endpoint.base_url}/chat/completions", headers, body


def _openai_answer(data: dict[str, Any]) -> Answer:
    if isinstance(data.get("error"), dict | str):
        error = data["error"]
        detail = error.get("message", "") if isinstance(error, dict) else error
        raise LLMError("unavailable", "模型服务暂时不可用，请稍后重试", detail=str(detail))
    try:
        choice = data["choices"][0]
        message = choice["message"]
    except (KeyError, IndexError, TypeError):
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=json.dumps(data)[:200]) from None
    content = message.get("content")
    text = content if isinstance(content, str) else ""
    calls: list[ToolCall] = []
    for index, call in enumerate(message.get("tool_calls") or []):
        if not isinstance(call, dict):
            continue
        function = call.get("function") or {}
        name = function.get("name") if isinstance(function, dict) else None
        if not isinstance(name, str) or not name:
            continue
        raw = function.get("arguments") if isinstance(function, dict) else None
        calls.append(_call(str(call.get("id") or f"call_{index}"), name, raw))
    reason = choice.get("finish_reason")
    stop = "tool_use" if calls else ("max_tokens" if reason == "length" else "end")
    return Answer(text=text, calls=calls, stop=stop, usage=_openai_usage(data.get("usage")))


def _openai_usage(usage: Any) -> Usage | None:
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens_details")
    completion = usage.get("completion_tokens_details")
    cached = _count(prompt.get("cached_tokens")) if isinstance(prompt, dict) else 0
    return Usage(
        input_tokens=_count(usage.get("prompt_tokens")),
        output_tokens=_count(usage.get("completion_tokens")),
        # DeepSeek reports cache hits in a field of its own.
        cached_input_tokens=cached or _count(usage.get("prompt_cache_hit_tokens")),
        reasoning_tokens=_count(completion.get("reasoning_tokens")) if isinstance(completion, dict) else 0,
    )


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _call(call_id: str, name: str, raw: Any) -> ToolCall:
    if isinstance(raw, dict):
        return ToolCall(call_id, name, raw)
    text = raw if isinstance(raw, str) else ""
    if not text.strip():
        return ToolCall(call_id, name, {})
    try:
        arguments = json.loads(text)
    except json.JSONDecodeError:
        return ToolCall(call_id, name, None, raw=text[:500])
    return ToolCall(call_id, name, arguments if isinstance(arguments, dict) else None, raw=text[:500])


# ---------------------------------------------------------------- Anthropic


def _anthropic_request(
    endpoint: Endpoint,
    messages: list[Turn],
    tools: list[ToolSpec],
    temperature: float | None,
    max_tokens: int | None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system" and m["content"])
    turns: list[dict[str, Any]] = []

    def add(role: str, blocks: list[dict[str, Any]]) -> None:
        # Roles must alternate: consecutive turns of one speaker become one turn.
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"].extend(blocks)
        else:
            turns.append({"role": role, "content": blocks})

    for message in messages:
        role = message["role"]
        if role == "system":
            continue
        if role == "assistant":
            blocks: list[dict[str, Any]] = []
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            blocks.extend(
                {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]}
                for c in message.get("tool_calls") or []
            )
            if blocks:
                add("assistant", blocks)
        elif role == "tool":
            result: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": message["tool_call_id"],
                "content": message["content"],
            }
            if message.get("is_error"):
                result["is_error"] = True
            add("user", [result])
        elif message["content"]:
            add("user", [{"type": "text", "text": message["content"]}])
    if not turns or turns[0]["role"] != "user":
        turns.insert(0, {"role": "user", "content": [{"type": "text", "text": "请继续。"}]})
    body: dict[str, Any] = {
        "model": endpoint.model,
        "messages": turns,
        "max_tokens": max_tokens or ANTHROPIC_MAX_TOKENS,
    }
    if system:
        body["system"] = system
    if tools:
        body["tools"] = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools
        ]
    if temperature is not None:
        body["temperature"] = min(temperature, 1.0)
    headers = {"Accept": "application/json", "anthropic-version": ANTHROPIC_VERSION}
    if endpoint.api_key:
        headers["x-api-key"] = endpoint.api_key
    return f"{endpoint.base_url}/v1/messages", headers, body


def _anthropic_answer(data: dict[str, Any]) -> Answer:
    if data.get("type") == "error":
        error = data.get("error")
        detail = error.get("message", "") if isinstance(error, dict) else str(error or "")
        raise LLMError("unavailable", "模型服务暂时不可用，请稍后重试", detail=str(detail))
    blocks = data.get("content")
    if not isinstance(blocks, list):
        raise LLMError("bad_response", "模型服务返回的数据无法识别", detail=json.dumps(data)[:200])
    texts: list[str] = []
    calls: list[ToolCall] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            texts.append(block["text"])
        elif block.get("type") == "tool_use" and isinstance(block.get("name"), str):
            calls.append(
                _call(str(block.get("id") or f"toolu_{len(calls)}"), block["name"], block.get("input"))
            )
    reason = data.get("stop_reason")
    stop = "tool_use" if calls else ("max_tokens" if reason == "max_tokens" else "end")
    return Answer(text="".join(texts), calls=calls, stop=stop, usage=_anthropic_usage(data.get("usage")))


def _anthropic_usage(usage: Any) -> Usage | None:
    if not isinstance(usage, dict):
        return None
    # Anthropic's input_tokens leaves out what was read from or written to the cache.
    cached = _count(usage.get("cache_read_input_tokens"))
    return Usage(
        input_tokens=_count(usage.get("input_tokens"))
        + cached
        + _count(usage.get("cache_creation_input_tokens")),
        output_tokens=_count(usage.get("output_tokens")),
        cached_input_tokens=cached,
    )
