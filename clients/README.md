# Other clients
- **Custom GPT:** run `uvicorn triage_mcp.rest:app` (REST facade, TODO) and import its OpenAPI spec as an Action.
- **Copilot Studio:** add this server as an MCP tool over streamable HTTP (`triage-mcp --http`).
- **Teams buttons:** a Power Automate flow posts the Adaptive Card and waits for the response, then POSTs `{draft_id, decision, approver, text}` to `/approval/callback` with the `x-flow-key` header.
