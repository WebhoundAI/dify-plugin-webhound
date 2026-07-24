from dify_plugin import Tool

from tools._base import WebhoundMCPMixin


class WebhoundStartReportTool(WebhoundMCPMixin, Tool):
    mcp_tool_name = "webhound_start_report"
    spend_bearing = True
    excluded_parameter_keys = frozenset({"confirm_spend"})
    output_variable_fields = ("session_id", "url")
