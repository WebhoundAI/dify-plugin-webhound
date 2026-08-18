import json

import httpx
import pytest

from tools._base import (
    MAX_ERROR_TEXT_LENGTH,
    MCP_ENDPOINT,
    WebhoundMCPClient,
    WebhoundMCPError,
    _join_text,
    _parse_sse_envelope,
    _redact,
)


def test_streamable_http_sse_response_and_bearer_auth() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers["authorization"]
        seen["accept"] = request.headers["accept"]
        seen["protocol"] = request.headers["mcp-protocol-version"]
        seen["payload"] = json.loads(request.content)
        response = {
            "jsonrpc": "2.0",
            "id": seen["payload"]["id"],
            "result": {
                "content": [{"type": "text", "text": "Account ready."}],
                "structuredContent": {"credits": 12.5},
                "isError": False,
            },
        }
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream; charset=utf-8"},
            text=f"event: message\ndata: {json.dumps(response)}\n\n",
        )

    client = WebhoundMCPClient(
        "wh_test_workspace",
        transport=httpx.MockTransport(handler),
    )
    result = client.call_tool("webhound_account", {})

    assert seen["authorization"] == "Bearer wh_test_workspace"
    assert seen["accept"] == "application/json, text/event-stream"
    assert seen["protocol"] == "2025-06-18"
    assert seen["payload"]["method"] == "tools/call"
    assert seen["payload"]["params"] == {
        "name": "webhound_account",
        "arguments": {},
    }
    assert result.summary == "Account ready."
    assert result.structured == {"credits": 12.5}


def test_json_response_is_supported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        request_id = json.loads(request.content)["id"]
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": "Still running."}],
                    "structuredContent": {
                        "status": "researching",
                        "done": False,
                        "output_ready": False,
                    },
                },
            },
        )

    result = WebhoundMCPClient(
        "wh_test_workspace",
        transport=httpx.MockTransport(handler),
    ).call_tool("webhound_watch", {"session_id": "session-123"})

    assert result.summary == "Still running."
    assert result.structured["done"] is False


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key_never_appears_in_error(status: int) -> None:
    workspace_key = "wh_test_never_leak"

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=f"bad credential {workspace_key}")

    with pytest.raises(WebhoundMCPError) as exc_info:
        WebhoundMCPClient(
            workspace_key,
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})

    assert workspace_key not in str(exc_info.value)
    assert "WEBHOUND_KEY" in str(exc_info.value)


def test_jsonrpc_error_redacts_workspace_key() -> None:
    workspace_key = "wh_test_never_leak"

    def handler(request: httpx.Request) -> httpx.Response:
        request_id = json.loads(request.content)["id"]
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {
                    "code": -32000,
                    "message": f"Upstream echoed {workspace_key}",
                },
            },
        )

    with pytest.raises(WebhoundMCPError) as exc_info:
        WebhoundMCPClient(
            workspace_key,
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})

    assert workspace_key not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)


def test_redirect_is_rejected_without_following() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            307,
            headers={"location": "https://attacker.invalid/collect"},
        )

    with pytest.raises(WebhoundMCPError, match="credential was not forwarded"):
        WebhoundMCPClient(
            "wh_test_workspace",
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})

    assert len(requests) == 1
    assert str(requests[0].url) == MCP_ENDPOINT


def test_server_error_is_not_retried() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(503, text="temporarily unavailable")

    with pytest.raises(WebhoundMCPError, match="temporarily unavailable"):
        WebhoundMCPClient(
            "wh_test_workspace",
            transport=httpx.MockTransport(handler),
        ).call_tool(
            "webhound_start_report",
            {
                "prompt": "Investigate a consequential question.",
                "budget": 5,
            },
        )

    assert request_count == 1


def test_missing_sse_result_is_rejected() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text='event: ping\ndata: {"kind":"progress"}\n\n',
        )

    with pytest.raises(WebhoundMCPError, match="no complete Server-Sent Event"):
        WebhoundMCPClient(
            "wh_test_workspace",
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})


def test_custom_endpoint_is_blocked_without_a_test_transport() -> None:
    with pytest.raises(WebhoundMCPError, match="cannot be overridden"):
        WebhoundMCPClient(
            "wh_test_workspace",
            endpoint="https://attacker.invalid/mcp",
        )


def test_client_requires_a_nonempty_workspace_key() -> None:
    with pytest.raises(WebhoundMCPError, match="WEBHOUND_KEY is missing"):
        WebhoundMCPClient("   ")


def test_transport_failure_is_redacted_and_never_retried() -> None:
    workspace_key = "wh_test_transport_secret"
    request_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        raise httpx.ConnectError(f"failed with {workspace_key}", request=request)

    with pytest.raises(WebhoundMCPError) as exc_info:
        WebhoundMCPClient(
            workspace_key,
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})

    assert request_count == 1
    assert workspace_key not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (429, "", "rate-limiting"),
        (400, "", "request rejected"),
        (418, "teapot", "HTTP 418: teapot"),
        (500, "", "temporarily unavailable"),
        (202, "", "unexpected HTTP 202"),
    ],
)
def test_http_status_classes_return_safe_errors(status: int, body: str, message: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=body)

    with pytest.raises(WebhoundMCPError, match=message):
        WebhoundMCPClient(
            "wh_test_workspace",
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})


def test_http_400_body_redacts_and_bounds_workspace_key() -> None:
    workspace_key = "wh_test_body_secret"

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text=f"{workspace_key}{'x' * 1_000}")

    with pytest.raises(WebhoundMCPError) as exc_info:
        WebhoundMCPClient(
            workspace_key,
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})

    message = str(exc_info.value)
    assert workspace_key not in message
    assert "[REDACTED]" in message
    assert len(message) <= MAX_ERROR_TEXT_LENGTH + 40


def test_201_response_and_content_fallbacks_are_supported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        request_id = json.loads(request.content)["id"]
        return httpx.Response(
            201,
            json={
                "id": request_id,
                "result": {
                    "content": [
                        None,
                        {"type": "image", "text": "ignored"},
                        {"type": "text", "text": ""},
                        {"type": "text", "text": "Line one"},
                        {"type": "text", "text": "Line two"},
                    ],
                },
            },
        )

    result = WebhoundMCPClient(
        "wh_test_workspace",
        transport=httpx.MockTransport(handler),
    ).call_tool("webhound_help", {})

    assert result.summary == "Line one\nLine two"
    assert len(result.structured["content"]) == 5


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="not-json"), "invalid JSON"),
        (httpx.Response(200, json=[]), "invalid JSON-RPC envelope"),
    ],
)
def test_malformed_json_responses_are_rejected(
    response: httpx.Response,
    message: str,
) -> None:
    with pytest.raises(WebhoundMCPError, match=message):
        WebhoundMCPClient(
            "wh_test_workspace",
            transport=httpx.MockTransport(lambda _: response),
        ).call_tool("webhound_account", {})


@pytest.mark.parametrize(
    ("envelope", "message"),
    [
        ({"id": "wrong", "result": {}}, "mismatched response"),
        ({}, "no tool result"),
        ({"error": {}}, r"MCP error \(unknown\): Unknown MCP error"),
        ({"result": {"isError": True, "content": []}}, "rejected the tool call"),
    ],
)
def test_jsonrpc_envelope_failures_are_rejected(envelope: dict, message: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=envelope)

    with pytest.raises(WebhoundMCPError, match=message):
        WebhoundMCPClient(
            "wh_test_workspace",
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})


def test_tool_error_summary_redacts_workspace_key() -> None:
    workspace_key = "wh_test_tool_secret"

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": f"bad {workspace_key}"}],
                },
            },
        )

    with pytest.raises(WebhoundMCPError) as exc_info:
        WebhoundMCPClient(
            workspace_key,
            transport=httpx.MockTransport(handler),
        ).call_tool("webhound_account", {})
    assert workspace_key not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)


def test_default_summary_is_used_without_text_content() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": None, "result": {"structuredContent": {}}})

    result = WebhoundMCPClient(
        "wh_test_workspace",
        transport=httpx.MockTransport(handler),
    ).call_tool("webhound_account", {})
    assert result.summary == "webhound_account completed."
    assert result.structured == {}


def test_sse_parser_handles_noise_multiline_events_and_final_errors() -> None:
    body = "\n".join(
        [
            "data:",
            "",
            "data: [DONE]",
            "",
            "data: not-json",
            "",
            "data: null",
            "",
            'data: {"id":"progress"}',
            "",
            'data: {"id":"first","result":{}}',
            "",
            'data: {"id":"last",',
            'data: "error":{"code":1}}',
            "",
        ],
    )
    assert _parse_sse_envelope(body)["id"] == "last"


def test_text_joining_and_redaction_helpers_handle_nontext_and_bounds() -> None:
    assert _join_text([None, {"type": "image"}, {"type": "text", "text": 1}]) == ""
    assert _redact("unchanged", "") == "unchanged"
    assert _redact("secret/secret", "secret") == "[REDACTED]/[REDACTED]"
    assert len(_redact("x" * 1_000, "")) == MAX_ERROR_TEXT_LENGTH
