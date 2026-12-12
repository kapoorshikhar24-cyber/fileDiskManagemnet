"""
Orphaned Program Data & Leftover AppData Cleaner
Identifies abandoned configuration directories, leftover CEF web caches,
and orphaned application data in %AppData%, %LocalAppData%, and %ProgramData%
from programs that have already been uninstalled.
Safe removal sends all items to the Windows Recycle Bin first.
"""

from __future__ import annotations

import os
import sys
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

from engines.storage_analytics.app_footprint_inspector import AppFootprintInspector, calculate_dir_size
from core.datetime_utils import format_bytes

logger = logging.getLogger(__name__)

# System and critical developer runtimes that should never be marked as orphaned
SYSTEM_WHITELIST = {
    "microsoft", "windows", "packages", "system", "temp", "pip", "npm", "yarn",
    "git", "nvidia", "intel", "amd", "realtek", "google", "mozilla", "common files",
    "connecteddevicesplatform", "microsoft corporation", "windows security",
    "windows defender", "d3dscache", "iconcache.db", "assembly", "crashdumps",
    "usoprivate", "usoshared", "system32", "syswow64", "dotnet", "powershell"
}


class OrphanedAppDataCleaner:
    """Discovers and reclaims storage from uninstalled applications' leftover directories."""

    @classmethod
    def scan_orphaned_directories(cls) -> List[Dict[str, Any]]:
        """
        Scans %LocalAppData%, %AppData%, and %ProgramData% for folders belonging
        to applications no longer registered in the Windows Registry, Steam, or Epic.
        """
        installed_apps = AppFootprintInspector.scan_installed_apps()
        known_names = set()
        for app in installed_apps:
            name = (app.get("name") or "").lower().strip()
            pub = (app.get("publisher") or "").lower().strip()
            if name:
                known_names.add(name)
                # Also add individual words if distinct
                for part in name.replace("-", " ").replace("_", " ").split():
                    if len(part) > 3:
                        known_names.add(part)
            if pub:
                known_names.add(pub)

        scan_roots = []
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app and os.path.exists(local_app):
            scan_roots.append(("Local AppData", Path(local_app)))

        roaming_app = os.environ.get("APPDATA")
        if roaming_app and os.path.exists(roaming_app):
            scan_roots.append(("Roaming AppData", Path(roaming_app)))

        prog_data = os.environ.get("ProgramData", r"C:\ProgramData")
        if os.path.exists(prog_data):
            scan_roots.append(("ProgramData", Path(prog_data)))

        candidates: List[Dict[str, Any]] = []

        for category_label, root_dir in scan_roots:
            try:
                for entry in root_dir.iterdir():
                    if not entry.is_dir():
                        continue
                    folder_name = entry.name.lower().strip()

                    # 1. Skip system protected folders
                    if folder_name in SYSTEM_WHITELIST or folder_name.startswith("microsoft"):
                        continue

                    # 2. Check if matches any active installed app name or publisher
                    is_known = False
                    for kn in known_names:
                        if kn in folder_name or folder_name in kn:
                            is_known = True
                            break
                    if is_known:
                        continue

                    # 3. Check if an associated executable exists in Program Files
                    prog_files = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
                    has_install_exe = False
                    for pf in prog_files:
                        if pf and os.path.exists(os.path.join(pf, entry.name)):
                            has_install_exe = True
                            break
                    if has_install_exe:
                        continue

                    # 4. Measure size of suspected leftover
                    size = calculate_dir_size(str(entry))
                    if size > 1024 * 1024:  # Only report leftovers > 1 MB
                        candidates.append({
                            "folder_name": entry.name,
                            "path": str(entry),
                            "category": category_label,
                            "size_bytes": size,
                            "formatted_size": format_bytes(size),
                            "reason": "No registered uninstaller or application executable found",
                            "risk": "REVIEW_RECOMMENDED",
                        })

            except (PermissionError, OSError) as e:
                logger.warning("Could not scan directory %s: %s", root_dir, e)

        # Sort by largest first
        candidates.sort(key=lambda x: x["size_bytes"], reverse=True)
        return candidates

    @classmethod
    def clean_orphaned_folder(cls, folder_path: str) -> Dict[str, Any]:
        """Sends an orphaned directory to the Windows Recycle Bin."""
        p = Path(folder_path)
        if not p.exists() or not p.is_dir():
            return {"success": False, "error": "Folder not found"}

        # Security check: never delete roots or whitelist
        fname = p.name.lower().strip()
        if fname in SYSTEM_WHITELIST:
            return {"success": False, "error": "Protected system directory"}

        try:
            import send2trash
            size = calculate_dir_size(str(p))
            send2trash.send2trash(str(p))
            return {"success": True, "reclaimed_bytes": size, "path": str(p)}
        except Exception as e:
            return {"success": False, "error": str(e)}
