"""
Windows Drive Space Manager - Web Server Launcher
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from apps.web.backend.main import run_server

if __name__ == "__main__":
    run_server()

