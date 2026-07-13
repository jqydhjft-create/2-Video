#!/usr/bin/env python3
"""Standalone app entrypoint for the local web console."""

from __future__ import annotations

import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from app_config import load_app_config
from local_server import main


if __name__ == "__main__":
    config = load_app_config()
    main(
        default_host=str(config.get("server", {}).get("host") or "127.0.0.1"),
        default_port=int(config.get("server", {}).get("port") or 8765),
    )
