import json

import httpx
import pytest

from tools._base import MCP_ENDPOINT, WebhoundMCPClient, WebhoundMCPError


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
