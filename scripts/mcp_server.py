#!/usr/bin/env python3
"""Legacy compatibility shim for older MCP entrypoints.

Prefer `integrations/codex/mcp_server.py` for the primary Codex integration
entrypoint. This wrapper is kept to avoid breaking older local references.
"""

from __future__ import annotations

import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from mcp_adapter import main


if __name__ == "__main__":
    main()
