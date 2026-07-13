# Legacy Compatibility Shims

This folder documents root-level compatibility entrypoints kept for older local
automation, existing Codex setups, or previously shared commands.

These shims are not the preferred way to run the application.

Preferred entrypoints:

- App UI: `open_app.cmd`
- App server: `python app.py`
- Codex/MCP: `integrations/codex/mcp_server.py`

Legacy root shims still kept in place:

- `.mcp.json`
- `.codex-plugin/`
- `open_control_panel.cmd`
- `scripts/open_control_panel.ps1`
- `scripts/mcp_server.py`
