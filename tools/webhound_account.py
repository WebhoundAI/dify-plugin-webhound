from dify_plugin import Tool

from tools._base import WebhoundMCPMixin


class WebhoundAccountTool(WebhoundMCPMixin, Tool):
    mcp_tool_name = "webhound_account"
