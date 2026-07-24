from __future__ import annotations

import json
import uuid
from collections.abc import Generator, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

import httpx
from dify_plugin.entities.tool import ToolInvokeMessage

MCP_ENDPOINT = "https://api.webhound.ai/api/v2/mcp"
MCP_PROTOCOL_VERSION = "2025-06-18"
DEFAULT_TIMEOUT_SECONDS = 110.0
MAX_ERROR_TEXT_LENGTH = 500


class WebhoundMCPError(ValueError):
    """Safe, user-facing failure from the hosted Webhound MCP endpoint."""


@dataclass(frozen=True)
class WebhoundToolResult:
    summary: str
    structured: dict[str, Any]


class WebhoundMCPClient:
    """Small stateless client for Webhound's hosted Streamable HTTP transport."""

    def __init__(
        self,
        webhound_key: str,
        *,
        endpoint: str = MCP_ENDPOINT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        key = str(webhound_key or "").strip()
        if not key:
            raise WebhoundMCPError("WEBHOUND_KEY is missing.")
        if endpoint != MCP_ENDPOINT and transport is None:
            raise WebhoundMCPError("The Webhound MCP endpoint cannot be overridden.")
        self._webhound_key = key
        self._endpoint = endpoint
        self._transport = transport

    def call_tool(
        self,
        tool_name: str,
        arguments: Mapping[str, Any],
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> WebhoundToolResult:
        request_id = str(uuid.uuid4())
        payload = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": dict(arguments),
            },
        }
        headers = {
            "Authorization": f"Bearer {self._webhound_key}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            "User-Agent": "webhound-dify-plugin/0.1.1",
        }
        timeout = httpx.Timeout(
            timeout_seconds,
            connect=min(15.0, timeout_seconds),
            write=min(30.0, timeout_seconds),
            pool=min(15.0, timeout_seconds),
        )

        try:
            with httpx.Client(
                timeout=timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(self._endpoint, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            safe_message = _redact(str(exc), self._webhound_key)
            raise WebhoundMCPError(
                f"Could not reach Webhound MCP: {safe_message}",
            ) from exc

        self._raise_for_http_error(response)
        envelope = _parse_jsonrpc_response(response)
        if envelope.get("id") not in {None, request_id}:
            raise WebhoundMCPError("Webhound MCP returned a mismatched response.")

        error = envelope.get("error")
        if isinstance(error, Mapping):
            code = error.get("code", "unknown")
            message = _redact(str(error.get("message") or "Unknown MCP error"), self._webhound_key)
            raise WebhoundMCPError(f"Webhound MCP error ({code}): {message}")

        result = envelope.get("result")
        if not isinstance(result, Mapping):
            raise WebhoundMCPError("Webhound MCP returned no tool result.")

        content = result.get("content")
        content_blocks = list(content) if isinstance(content, list) else []
        summary = _join_text(content_blocks)
        if result.get("isError"):
            message = _redact(summary or "Webhound rejected the tool call.", self._webhound_key)
            raise WebhoundMCPError(message)

        structured_content = result.get("structuredContent")
        if isinstance(structured_content, Mapping):
            structured = dict(structured_content)
        else:
            structured = {"content": content_blocks}

        return WebhoundToolResult(
            summary=summary or f"{tool_name} completed.",
            structured=structured,
        )

    def _raise_for_http_error(self, response: httpx.Response) -> None:
        status = response.status_code
        if status in {301, 302, 303, 307, 308}:
            raise WebhoundMCPError(
                "Webhound MCP returned an unexpected redirect; the credential was not forwarded.",
            )
        if status in {401, 403}:
            raise WebhoundMCPError(
                "Webhound rejected WEBHOUND_KEY. Create or replace this workspace's key at "
                "https://www.webhound.ai/api.",
            )
        if status == 429:
            raise WebhoundMCPError(
                "Webhound is rate-limiting requests. Wait before trying again.",
            )
        if status >= 500:
            raise WebhoundMCPError(
                f"Webhound MCP is temporarily unavailable (HTTP {status}).",
            )
        if status >= 400:
            body = _redact(response.text[:MAX_ERROR_TEXT_LENGTH], self._webhound_key)
            raise WebhoundMCPError(
                f"Webhound MCP returned HTTP {status}: {body or 'request rejected'}",
            )
        if status not in {200, 201}:
            raise WebhoundMCPError(
                f"Webhound MCP returned unexpected HTTP {status}.",
            )


class WebhoundMCPMixin:
    """Shared adapter behavior; deliberately not a Dify Tool subclass."""

    mcp_tool_name: ClassVar[str] = ""
    spend_bearing: ClassVar[bool] = False
    excluded_parameter_keys: ClassVar[frozenset[str]] = frozenset()
    parameter_aliases: ClassVar[Mapping[str, str]] = {}
    json_parameter_types: ClassVar[Mapping[str, type | tuple[type, ...]]] = {}
    output_variable_fields: ClassVar[tuple[str, ...]] = ()

    def _invoke(
        self,
        tool_parameters: dict[str, Any],
    ) -> Generator[ToolInvokeMessage, None, None]:
        parameters = dict(tool_parameters or {})
        self._validate_local_parameters(parameters)
        tool_name, arguments = self._prepare_call(parameters)
        webhound_key = str(self.runtime.credentials.get("webhound_key", "")).strip()
        if not webhound_key:
            raise WebhoundMCPError(
                "WEBHOUND_KEY is missing from this Dify workspace's provider credentials.",
            )

        result = WebhoundMCPClient(webhound_key).call_tool(tool_name, arguments)

        yield self.create_text_message(result.summary)
        yield self.create_json_message(result.structured)
        yield self.create_variable_message("summary", result.summary)
        yield self.create_variable_message("result", result.structured)
        for field_name in self.output_variable_fields:
            if field_name in result.structured:
                yield self.create_variable_message(
                    field_name,
                    result.structured[field_name],
                )

    def _validate_local_parameters(self, parameters: Mapping[str, Any]) -> None:
        if self.spend_bearing:
            if parameters.get("confirm_spend") is not True:
                raise WebhoundMCPError(
                    "This tool can start spend. Set confirm_spend=true only after the user "
                    "has approved the displayed dollar budget.",
                )
            budget = parameters.get("budget")
            if isinstance(budget, bool) or not isinstance(budget, int | float):
                raise WebhoundMCPError("budget is required and must be a number from 1 to 500.")
            if not 1 <= float(budget) <= 500:
                raise WebhoundMCPError("budget must be between $1 and $500.")

    def _prepare_call(
        self,
        parameters: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        if not self.mcp_tool_name:
            raise WebhoundMCPError("The Dify tool is missing its Webhound MCP mapping.")
        return self.mcp_tool_name, self._build_arguments(parameters)

    def _build_arguments(self, parameters: Mapping[str, Any]) -> dict[str, Any]:
        arguments: dict[str, Any] = {}
        for key, value in parameters.items():
            if key in self.excluded_parameter_keys or value is None or value == "":
                continue
            parsed_value = value
            if key in self.json_parameter_types:
                parsed_value = self._parse_json_parameter(
                    key,
                    value,
                    self.json_parameter_types[key],
                )
            arguments[self.parameter_aliases.get(key, key)] = parsed_value
        return arguments

    @staticmethod
    def _parse_json_parameter(
        key: str,
        value: Any,
        expected_type: type | tuple[type, ...],
    ) -> Any:
        parsed = value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError as exc:
                raise WebhoundMCPError(
                    f"{key} must contain valid JSON: {exc.msg}.",
                ) from exc
        if not isinstance(parsed, expected_type):
            expected_name = (
                " or ".join(item.__name__ for item in expected_type)
                if isinstance(expected_type, tuple)
                else expected_type.__name__
            )
            raise WebhoundMCPError(f"{key} must decode to {expected_name}.")
        return parsed


def _parse_jsonrpc_response(response: httpx.Response) -> dict[str, Any]:
    content_type = response.headers.get("content-type", "").lower()
    if "text/event-stream" in content_type:
        return _parse_sse_envelope(response.text)
    try:
        payload = response.json()
    except ValueError as exc:
        raise WebhoundMCPError("Webhound MCP returned invalid JSON.") from exc
    if not isinstance(payload, dict):
        raise WebhoundMCPError("Webhound MCP returned an invalid JSON-RPC envelope.")
    return payload


def _parse_sse_envelope(body: str) -> dict[str, Any]:
    event_data: list[str] = []
    candidates: list[dict[str, Any]] = []

    def flush_event() -> None:
        if not event_data:
            return
        raw_event = "\n".join(event_data).strip()
        event_data.clear()
        if not raw_event or raw_event == "[DONE]":
            return
        try:
            decoded = json.loads(raw_event)
        except json.JSONDecodeError:
            return
        if isinstance(decoded, dict):
            candidates.append(decoded)

    for line in body.splitlines():
        if not line:
            flush_event()
        elif line.startswith("data:"):
            event_data.append(line[5:].lstrip())
    flush_event()

    for candidate in reversed(candidates):
        if "result" in candidate or "error" in candidate:
            return candidate
    raise WebhoundMCPError("Webhound MCP returned no complete Server-Sent Event.")


def _join_text(blocks: list[Any]) -> str:
    text_parts: list[str] = []
    for block in blocks:
        if isinstance(block, Mapping) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str) and text:
                text_parts.append(text)
    return "\n".join(text_parts)


def _redact(text: str, secret: str) -> str:
    safe = str(text or "")
    if secret:
        safe = safe.replace(secret, "[REDACTED]")
    return safe[:MAX_ERROR_TEXT_LENGTH]
