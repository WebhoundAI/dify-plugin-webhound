from collections.abc import Mapping
from typing import Any

from dify_plugin import Tool

from tools._base import WebhoundMCPError, WebhoundMCPMixin


class WebhoundWatchTool(WebhoundMCPMixin, Tool):
    mcp_tool_name = "webhound_watch"
    excluded_parameter_keys = frozenset({"wait_seconds", "poll_interval_seconds"})
    output_variable_fields = ("status", "done", "output_ready")

    def _prepare_call(
        self,
        parameters: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        session_id = str(parameters.get("session_id", "")).strip()
        if not session_id:
            raise WebhoundMCPError("session_id is required.")

        wait_seconds = parameters.get("wait_seconds") or 0
        if isinstance(wait_seconds, bool) or not isinstance(wait_seconds, int | float):
            raise WebhoundMCPError("wait_seconds must be a number from 0 to 60.")
        if not float(wait_seconds).is_integer():
            raise WebhoundMCPError("wait_seconds must be a whole number from 0 to 60.")
        wait_seconds = int(wait_seconds)
        if not 0 <= wait_seconds <= 60:
            raise WebhoundMCPError("wait_seconds must be from 0 to 60.")

        if wait_seconds == 0:
            return self.mcp_tool_name, {"session_id": session_id}

        poll_interval = parameters.get("poll_interval_seconds") or 10
        if isinstance(poll_interval, bool) or not isinstance(poll_interval, int | float):
            raise WebhoundMCPError("poll_interval_seconds must be a number from 3 to 30.")
        if not float(poll_interval).is_integer():
            raise WebhoundMCPError(
                "poll_interval_seconds must be a whole number from 3 to 30.",
            )
        poll_interval = int(poll_interval)
        if not 3 <= poll_interval <= 30:
            raise WebhoundMCPError("poll_interval_seconds must be from 3 to 30.")

        return "webhound_wait", {
            "session_id": session_id,
            "max_wait_seconds": wait_seconds,
            "poll_interval_seconds": poll_interval,
        }
