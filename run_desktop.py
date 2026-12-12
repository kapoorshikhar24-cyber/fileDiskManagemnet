"""
Windows Drive Space Manager - Desktop Application Launcher
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from apps.desktop.main import main

if __name__ == "__main__":
    main()

