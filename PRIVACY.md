# Webhound Dify Plugin Privacy Notice

Last updated: July 24, 2026

This plugin connects a Dify workspace to the hosted Webhound MCP endpoint at
`https://api.webhound.ai/api/v2/mcp`.

## Data the plugin handles

The plugin sends the following data to Webhound over HTTPS when a tool is
invoked:

- The `WEBHOUND_KEY` configured by the Dify workspace, as a Bearer credential.
- Tool arguments, which can include research prompts, requested output
  structure, dollar budgets, session identifiers, and retrieval options.
- Standard network metadata created by an HTTPS request, such as an IP address
  and user agent.

The plugin returns Webhound's tool response to the invoking Dify application.
Responses can include research status, reports, dataset rows, working
documents, claim traces, sources, account usage, and billing-readiness
information.

Research prompts and returned material may contain personal data if a user
chooses to include or research it. Users are responsible for ensuring that
their use is lawful and appropriate.

## Credential handling

The plugin does not contain a publisher-owned Webhound credential. Each Dify
workspace must supply its own `WEBHOUND_KEY`. Dify stores provider credentials
using its secret-input mechanism. The plugin reads the credential only to
authenticate requests to Webhound, never returns it in tool output, and
redacts it from upstream error text.

## Storage and retention

The plugin itself does not maintain a database, analytics service, or
persistent cache. Webhound stores account, session, usage, research, and output
data as needed to provide its service. Dify may store plugin configuration and
workflow or conversation data according to the Dify deployment's own
configuration and policies.

## Third-party processing

Webhound may use web sources and service providers while conducting research.
Webhound's collection, use, sharing, security, and retention practices are
described in the [Webhound Privacy Policy](https://www.webhound.ai/privacy).
Dify's handling of workspace data is governed by the policy of the Dify Cloud
service or self-hosted deployment used by the workspace.

## Contact and data requests

For questions or requests concerning data processed by Webhound, email
team@webhound.ai. The full Webhound privacy notice and available data-rights
process are at https://www.webhound.ai/privacy.
