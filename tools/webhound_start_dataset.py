from typing import ClassVar

from dify_plugin import Tool

from tools._base import WebhoundMCPMixin


class WebhoundStartDatasetTool(WebhoundMCPMixin, Tool):
    mcp_tool_name = "webhound_start_dataset"
    spend_bearing = True
    excluded_parameter_keys = frozenset({"confirm_spend"})
    parameter_aliases: ClassVar[dict[str, str]] = {"schema_json": "schema"}
    json_parameter_types: ClassVar[dict[str, type]] = {"schema_json": dict}
    output_variable_fields = ("session_id", "url")
