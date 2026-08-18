from collections.abc import Mapping
from typing import Any, ClassVar

import pytest
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from provider.webhound import WebhoundProvider
from tools._base import (
    WebhoundMCPClient,
    WebhoundMCPError,
    WebhoundMCPMixin,
    WebhoundToolResult,
)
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


def test_provider_validation_requires_key_and_wraps_safe_client_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ToolProviderCredentialValidationError, match="WEBHOUND_KEY is required"):
        WebhoundProvider._validate_credentials(object(), {})

    def fail_validation(*_: Any, **__: Any) -> WebhoundToolResult:
        raise WebhoundMCPError("safe account failure")

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", fail_validation)
    with pytest.raises(ToolProviderCredentialValidationError, match="safe account failure"):
        WebhoundProvider._validate_credentials(
            object(),
            {"webhound_key": "wh_test_workspace"},
        )


def test_tool_invocation_requires_workspace_credentials() -> None:
    tool = WebhoundAccountTool.from_credentials({})
    with pytest.raises(WebhoundMCPError, match="missing from this Dify workspace"):
        list(tool._invoke({}))


@pytest.mark.parametrize("budget", [True, "5", None])
def test_spend_tools_reject_nonnumeric_budgets_before_network(
    monkeypatch: pytest.MonkeyPatch,
    budget: object,
) -> None:
    called = False

    def forbidden_call(*_: Any, **__: Any) -> WebhoundToolResult:
        nonlocal called
        called = True
        raise AssertionError("No network request should be made.")

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", forbidden_call)
    tool = WebhoundStartReportTool.from_credentials({"webhound_key": "wh_test_workspace"})
    with pytest.raises(WebhoundMCPError, match="budget is required"):
        list(tool._invoke({"confirm_spend": True, "budget": budget}))
    assert called is False


@pytest.mark.parametrize("budget", [0, -1, 500.01, float("inf"), float("nan")])
def test_spend_tools_reject_out_of_range_budgets_before_network(
    monkeypatch: pytest.MonkeyPatch,
    budget: float,
) -> None:
    called = False

    def forbidden_call(*_: Any, **__: Any) -> WebhoundToolResult:
        nonlocal called
        called = True
        raise AssertionError("No network request should be made.")

    monkeypatch.setattr(WebhoundMCPClient, "call_tool", forbidden_call)
    tool = WebhoundStartReportTool.from_credentials({"webhound_key": "wh_test_workspace"})
    with pytest.raises(WebhoundMCPError, match=r"between \$1 and \$500"):
        list(tool._invoke({"confirm_spend": True, "budget": budget}))
    assert called is False


def test_base_mixin_requires_a_tool_mapping_and_filters_empty_arguments() -> None:
    mixin = WebhoundMCPMixin()
    with pytest.raises(WebhoundMCPError, match="missing its Webhound MCP mapping"):
        mixin._prepare_call({})

    class ExampleMixin(WebhoundMCPMixin):
        mcp_tool_name = "example"
        excluded_parameter_keys = frozenset({"excluded"})
        parameter_aliases: ClassVar[dict[str, str]] = {"old_name": "new_name"}
        json_parameter_types: ClassVar[dict[str, type | tuple[type, ...]]] = {
            "payload": (dict, list),
        }

    example = ExampleMixin()
    assert example._build_arguments(
        {
            "excluded": "secret",
            "none": None,
            "empty": "",
            "old_name": "value",
            "payload": '[{"ok":true}]',
        },
    ) == {"new_name": "value", "payload": [{"ok": True}]}
    assert example._build_arguments({"payload": {"ok": True}}) == {
        "payload": {"ok": True},
    }

    with pytest.raises(WebhoundMCPError, match="dict or list"):
        example._build_arguments({"payload": '"wrong"'})


@pytest.mark.parametrize(
    ("parameters", "message"),
    [
        ({}, "session_id is required"),
        ({"session_id": "session", "wait_seconds": True}, "wait_seconds must be a number"),
        ({"session_id": "session", "wait_seconds": "1"}, "wait_seconds must be a number"),
        ({"session_id": "session", "wait_seconds": 1.5}, "wait_seconds must be a whole"),
        ({"session_id": "session", "wait_seconds": -1}, "wait_seconds must be from"),
        ({"session_id": "session", "wait_seconds": 61}, "wait_seconds must be from"),
        (
            {"session_id": "session", "wait_seconds": 1, "poll_interval_seconds": True},
            "poll_interval_seconds must be a number",
        ),
        (
            {"session_id": "session", "wait_seconds": 1, "poll_interval_seconds": "10"},
            "poll_interval_seconds must be a number",
        ),
        (
            {"session_id": "session", "wait_seconds": 1, "poll_interval_seconds": 3.5},
            "poll_interval_seconds must be a whole",
        ),
        (
            {"session_id": "session", "wait_seconds": 1, "poll_interval_seconds": 2},
            "poll_interval_seconds must be from",
        ),
        (
            {"session_id": "session", "wait_seconds": 1, "poll_interval_seconds": 31},
            "poll_interval_seconds must be from",
        ),
    ],
)
def test_watch_rejects_invalid_local_parameters(
    parameters: dict[str, Any],
    message: str,
) -> None:
    tool = WebhoundWatchTool.from_credentials({"webhound_key": "wh_test_workspace"})
    with pytest.raises(WebhoundMCPError, match=message):
        tool._prepare_call(parameters)


def test_watch_trims_session_and_accepts_poll_bounds() -> None:
    tool = WebhoundWatchTool.from_credentials({"webhound_key": "wh_test_workspace"})
    assert tool._prepare_call(
        {
            "session_id": " session-123 ",
            "wait_seconds": 1.0,
            "poll_interval_seconds": 3.0,
        },
    ) == (
        "webhound_wait",
        {
            "session_id": "session-123",
            "max_wait_seconds": 1,
            "poll_interval_seconds": 3,
        },
    )
    assert tool._prepare_call(
        {
            "session_id": "session-123",
            "wait_seconds": 60,
            "poll_interval_seconds": 30,
        },
    )[1]["poll_interval_seconds"] == 30
