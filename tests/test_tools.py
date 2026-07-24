from collections.abc import Mapping
from typing import Any

import pytest

from provider.webhound import WebhoundProvider
from tools._base import WebhoundMCPClient, WebhoundMCPError, WebhoundToolResult
from tools.webhound_account import WebhoundAccountTool
from tools.webhound_get_evidence_pack import WebhoundGetEvidencePackTool
from tools.webhound_get_output import WebhoundGetOutputTool
from tools.webhound_help import WebhoundHelpTool
from tools.webhound_start_dataset import WebhoundStartDatasetTool
from tools.webhound_start_report import WebhoundStartReportTool
from tools.webhound_watch import WebhoundWatchTool


def test_start_report_requires_explicit_spend_confirmation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def forbidden_call(*_: Any, **__: Any) -> WebhoundToolResult:
        nonlocal called
        called = True
        raise AssertionError("No network request should be made.")

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", forbidden_call)
    tool = WebhoundStartReportTool.from_credentials(
        {"webhound_key": "wh_test_workspace"},
    )

    with pytest.raises(WebhoundMCPError, match="confirm_spend=true"):
        list(
            tool._invoke(
                {
                    "prompt": "Compare two markets using primary sources.",
                    "budget": 5,
                    "confirm_spend": False,
                },
            ),
        )

    assert called is False


def test_start_report_forwards_only_user_approved_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def fake_call(
        _: WebhoundMCPClient,
        tool_name: str,
        arguments: Mapping[str, Any],
        **__: Any,
    ) -> WebhoundToolResult:
        seen["tool_name"] = tool_name
        seen["arguments"] = dict(arguments)
        return WebhoundToolResult(
            summary="Report started.",
            structured={
                "session_id": "report-123",
                "url": "https://www.webhound.ai/session/report-123",
            },
        )

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", fake_call)
    tool = WebhoundStartReportTool.from_credentials(
        {"webhound_key": "wh_test_workspace"},
    )
    messages = list(
        tool._invoke(
            {
                "prompt": "Compare two markets using primary sources.",
                "budget": 5,
                "confirm_spend": True,
                "use_free_run_when_available": True,
            },
        ),
    )

    assert seen == {
        "tool_name": "webhound_start_report",
        "arguments": {
            "prompt": "Compare two markets using primary sources.",
            "budget": 5,
            "use_free_run_when_available": True,
        },
    }
    assert len(messages) == 6


def test_dataset_schema_json_is_parsed_and_renamed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def fake_call(
        _: WebhoundMCPClient,
        tool_name: str,
        arguments: Mapping[str, Any],
        **__: Any,
    ) -> WebhoundToolResult:
        seen["tool_name"] = tool_name
        seen["arguments"] = dict(arguments)
        return WebhoundToolResult(
            summary="Dataset started.",
            structured={"session_id": "dataset-123"},
        )

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", fake_call)
    tool = WebhoundStartDatasetTool.from_credentials(
        {"webhound_key": "wh_test_workspace"},
    )
    list(
        tool._invoke(
            {
                "prompt": "Build a sourced list of ten companies.",
                "budget": 5,
                "confirm_spend": True,
                "schema_json": '{"company":{"type":"string"}}',
            },
        ),
    )

    assert seen["tool_name"] == "webhound_start_dataset"
    assert seen["arguments"]["schema"] == {"company": {"type": "string"}}
    assert "schema_json" not in seen["arguments"]
    assert "confirm_spend" not in seen["arguments"]


def test_dataset_rejects_invalid_schema_before_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def forbidden_call(*_: Any, **__: Any) -> WebhoundToolResult:
        nonlocal called
        called = True
        raise AssertionError("No network request should be made.")

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", forbidden_call)
    tool = WebhoundStartDatasetTool.from_credentials(
        {"webhound_key": "wh_test_workspace"},
    )

    with pytest.raises(WebhoundMCPError, match="valid JSON"):
        list(
            tool._invoke(
                {
                    "prompt": "Build a sourced list of ten companies.",
                    "budget": 5,
                    "confirm_spend": True,
                    "schema_json": "{not-json}",
                },
            ),
        )

    assert called is False


@pytest.mark.parametrize(
    ("wait_seconds", "expected_tool", "expected_arguments"),
    [
        (0, "webhound_watch", {"session_id": "session-123"}),
        (
            60,
            "webhound_wait",
            {
                "session_id": "session-123",
                "max_wait_seconds": 60,
                "poll_interval_seconds": 10,
            },
        ),
    ],
)
def test_watch_uses_immediate_or_bounded_server_tool(
    monkeypatch: pytest.MonkeyPatch,
    wait_seconds: int,
    expected_tool: str,
    expected_arguments: dict[str, Any],
) -> None:
    seen: dict[str, Any] = {}

    def fake_call(
        _: WebhoundMCPClient,
        tool_name: str,
        arguments: Mapping[str, Any],
        **__: Any,
    ) -> WebhoundToolResult:
        seen["tool_name"] = tool_name
        seen["arguments"] = dict(arguments)
        return WebhoundToolResult(
            summary="Still running.",
            structured={
                "status": "researching",
                "done": False,
                "output_ready": False,
            },
        )

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", fake_call)
    tool = WebhoundWatchTool.from_credentials(
        {"webhound_key": "wh_test_workspace"},
    )
    list(
        tool._invoke(
            {
                "session_id": "session-123",
                "wait_seconds": wait_seconds,
                "poll_interval_seconds": 10,
            },
        ),
    )

    assert seen == {
        "tool_name": expected_tool,
        "arguments": expected_arguments,
    }


def test_watch_rejects_wait_over_60_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def forbidden_call(*_: Any, **__: Any) -> WebhoundToolResult:
        nonlocal called
        called = True
        raise AssertionError("No network request should be made.")

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", forbidden_call)
    tool = WebhoundWatchTool.from_credentials(
        {"webhound_key": "wh_test_workspace"},
    )

    with pytest.raises(WebhoundMCPError, match="0 to 60"):
        list(
            tool._invoke(
                {
                    "session_id": "session-123",
                    "wait_seconds": 61,
                },
            ),
        )

    assert called is False


@pytest.mark.parametrize(
    ("tool_class", "tool_name", "arguments"),
    [
        (
            WebhoundGetOutputTool,
            "webhound_get_output",
            {
                "session_id": "session-123",
                "select": "output",
                "allow_partial": False,
            },
        ),
        (
            WebhoundGetEvidencePackTool,
            "webhound_get_evidence_pack",
            {
                "session_id": "session-123",
                "include_working_docs": True,
                "include_claims": True,
                "include_sources": True,
                "allow_partial": False,
            },
        ),
        (
            WebhoundHelpTool,
            "webhound_help",
            {
                "topic": "budget",
                "question": "How does the stopping point work?",
            },
        ),
        (
            WebhoundAccountTool,
            "webhound_account",
            {},
        ),
    ],
)
def test_no_spend_tools_map_to_expected_mcp_calls(
    monkeypatch: pytest.MonkeyPatch,
    tool_class: type,
    tool_name: str,
    arguments: dict[str, Any],
) -> None:
    seen: dict[str, Any] = {}

    def fake_call(
        _: WebhoundMCPClient,
        called_tool_name: str,
        called_arguments: Mapping[str, Any],
        **__: Any,
    ) -> WebhoundToolResult:
        seen["tool_name"] = called_tool_name
        seen["arguments"] = dict(called_arguments)
        return WebhoundToolResult(
            summary=f"{called_tool_name} completed.",
            structured={"ok": True},
        )

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", fake_call)
    tool = tool_class.from_credentials({"webhound_key": "wh_test_workspace"})
    list(tool._invoke(arguments))

    assert seen == {
        "tool_name": tool_name,
        "arguments": arguments,
    }


def test_provider_validation_uses_no_spend_account_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def fake_call(
        _: WebhoundMCPClient,
        tool_name: str,
        arguments: Mapping[str, Any],
        **__: Any,
    ) -> WebhoundToolResult:
        seen["tool_name"] = tool_name
        seen["arguments"] = dict(arguments)
        return WebhoundToolResult(summary="Account ready.", structured={})

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", fake_call)
    WebhoundProvider._validate_credentials(
        object(),
        {"webhound_key": "wh_test_workspace"},
    )

    assert seen == {
        "tool_name": "webhound_account",
        "arguments": {},
    }
