from typing import Any

from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from tools._base import WebhoundMCPClient, WebhoundMCPError


class WebhoundProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict[str, Any]) -> None:
        webhound_key = str((credentials or {}).get("webhound_key", "")).strip()
        if not webhound_key:
            raise ToolProviderCredentialValidationError(
                "WEBHOUND_KEY is required. Create a key for this workspace at "
                "https://www.webhound.ai/api.",
            )

        try:
            WebhoundMCPClient(webhound_key).call_tool(
                "webhound_account",
                {},
                timeout_seconds=20.0,
            )
        except WebhoundMCPError as exc:
            raise ToolProviderCredentialValidationError(str(exc)) from exc
