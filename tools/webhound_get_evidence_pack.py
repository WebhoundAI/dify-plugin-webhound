from dify_plugin import Tool

from tools._base import WebhoundMCPMixin


class WebhoundGetEvidencePackTool(WebhoundMCPMixin, Tool):
    mcp_tool_name = "webhound_get_evidence_pack"
