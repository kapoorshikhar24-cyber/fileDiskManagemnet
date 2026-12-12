"""
Windows File Explorer Shell Context Menu Integration
Registers and unregisters right-click context menu options under HKEY_CURRENT_USER
without requiring administrator privileges.
"""

from __future__ import annotations

import os
import sys
import winreg
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)


def get_application_executable_path() -> str:
    """Finds the absolute path of the running executable or python entry point."""
    if getattr(sys, "frozen", False):
        return sys.executable
    # Running from source code
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dist_exe = os.path.join(base_dir, "dist", "WindowsDriveSpaceManager", "WindowsDriveSpaceManager.exe")
    if os.path.exists(dist_exe):
        return dist_exe
    # Fallback to python runner
    return f'"{sys.executable}" "{os.path.join(base_dir, "run_desktop.py")}"'


class ShellIntegration:
    """Manages Windows Explorer context menu registry entries."""

    REG_ROOTS = [
        r"Software\Classes\Directory\shell\DriveSpaceManager",
        r"Software\Classes\Directory\Background\shell\DriveSpaceManager",
        r"Software\Classes\Drive\shell\DriveSpaceManager",
    ]

    @classmethod
    def is_registered(cls) -> bool:
        """Checks if the context menu entry exists in HKCU."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, cls.REG_ROOTS[0]):
                return True
        except (FileNotFoundError, OSError):
            return False

    @classmethod
    def register(cls) -> Dict[str, Any]:
        """
        Registers right-click menu items in Windows File Explorer:
        '📊 Analyze Space with Drive Space Manager'
        """
        exe_path = get_application_executable_path()
        menu_title = "📊 Analyze Space with Drive Space Manager"

        try:
            for root_path in cls.REG_ROOTS:
                # 1. Create main verb key
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, root_path) as key:
                    winreg.SetValueEx(key, "", 0, winreg.REG_SZ, menu_title)
                    # Set icon if executable
                    if exe_path.endswith(".exe"):
                        winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, f'"{exe_path}",0')

                # 2. Create command key
                cmd_path = rf"{root_path}\command"
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, cmd_path) as cmd_key:
                    # Background uses %V, directories and drives use %1
                    param = "%V" if "Background" in root_path else "%1"
                    if exe_path.endswith(".exe"):
                        command_str = f'"{exe_path}" --analyze "{param}"'
                    else:
                        command_str = f'{exe_path} --analyze "{param}"'
                    winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, command_str)

            logger.info("Successfully registered Windows Explorer context menu entries.")
            return {"success": True, "message": "Context menu registered successfully."}
        except Exception as e:
            logger.error(f"Failed to register context menu: {e}")
            return {"success": False, "error": str(e)}

    @classmethod
    def unregister(cls) -> Dict[str, Any]:
        """Removes context menu registry entries from HKCU."""
        errors = []
        for root_path in cls.REG_ROOTS:
            cmd_path = rf"{root_path}\command"
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, cmd_path)
            except FileNotFoundError:
                pass
            except Exception as e:
                errors.append(f"Error removing {cmd_path}: {e}")

            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, root_path)
            except FileNotFoundError:
                pass
            except Exception as e:
                errors.append(f"Error removing {root_path}: {e}")

        if errors:
            return {"success": False, "error": "; ".join(errors)}
        return {"success": True, "message": "Context menu unregistered successfully."}
