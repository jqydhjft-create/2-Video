# Legacy Plugin Packaging

This directory is kept for compatibility with older Codex plugin-style loading.

The repository is now organized as a standalone application first. The primary
Codex integration lives under:

- `integrations/codex/skills/`
- `integrations/codex/mcp.json`
- `integrations/codex/mcp_server.py`

This `.codex-plugin/` folder remains only as a compatibility wrapper.
