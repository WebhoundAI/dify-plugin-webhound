from dify_plugin import Tool

from tools._base import WebhoundMCPMixin


class WebhoundGetOutputTool(WebhoundMCPMixin, Tool):
    mcp_tool_name = "webhound_get_output"
