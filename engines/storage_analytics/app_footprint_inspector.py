"""
Installed Apps & Games Real Footprint Inspector
Queries Windows Registry, Steam, Epic Games, and calculates the true on-disk footprint
of installed applications, overcoming Windows Settings' inaccurate or missing size metrics.
"""

from __future__ import annotations

import os
import re
import json
import winreg
import logging
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional, Tuple, Callable

logger = logging.getLogger(__name__)


def calculate_dir_size(path: str, max_files: int = 15000) -> int:
    """Calculates real directory size in bytes up to max_files limit for performance."""
    if not path or not os.path.exists(path) or not os.path.isdir(path):
        return 0

    total_bytes = 0
    count = 0
    try:
        stack = [path]
        while stack:
            curr = stack.pop()
            try:
                with os.scandir(curr) as it:
                    for entry in it:
                        try:
                            if entry.is_file(follow_symlinks=False):
                                total_bytes += entry.stat(follow_symlinks=False).st_size
                                count += 1
                                if count >= max_files:
                                    return total_bytes
                            elif entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                        except (PermissionError, OSError):
                            pass
            except (PermissionError, OSError):
                pass
    except Exception as e:
        logger.debug(f"Error calculating dir size for {path}: {e}")

    return total_bytes


@dataclass
class InstalledAppInfo:
    app_id: str
    name: str
    publisher: str
    version: str
    install_date: str
    install_location: str
    uninstall_string: str
    size_bytes: int
    source: str  # 'Registry', 'Steam', 'Epic', 'Microsoft Store'
    is_game: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AppFootprintInspector:
    """Discovers installed software and games and calculates their true disk footprint."""

    REGISTRY_TARGETS = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]

    @classmethod
    def scan_installed_apps(
        cls,
        calculate_real_sizes: bool = True,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Scans all installed applications and games, calculates real on-disk directory sizes,
        and returns them sorted by actual disk usage descending.
        """
        apps_map: Dict[str, InstalledAppInfo] = {}

        # 1. Scan Windows Registry (HKLM + HKCU + WOW6432Node)
        if progress_callback:
            progress_callback(10, "Querying Windows Registry application records...")

        for root_key, subkey in cls.REGISTRY_TARGETS:
            try:
                with winreg.OpenKey(root_key, subkey) as key:
                    num_subkeys = winreg.QueryInfoKey(key)[0]
                    for i in range(num_subkeys):
                        try:
                            app_guid = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, app_guid) as app_key:
                                app = cls._parse_registry_entry(app_key, app_guid)
                                if app:
                                    key_norm = app.name.lower().strip()
                                    if key_norm not in apps_map:
                                        apps_map[key_norm] = app
                                    elif app.install_location and not apps_map[key_norm].install_location:
                                        apps_map[key_norm] = app
                        except OSError:
                            continue
            except OSError:
                continue

        # 2. Scan Steam Libraries
        if progress_callback:
            progress_callback(35, "Scanning Steam game libraries...")
        cls._scan_steam_games(apps_map)

        # 3. Scan Epic Games Manifests
        if progress_callback:
            progress_callback(50, "Scanning Epic Games manifests...")
        cls._scan_epic_games(apps_map)

        # 4. Measure real on-disk footprint
        app_list = list(apps_map.values())
        total_apps = len(app_list)

        if calculate_real_sizes:
            for idx, app in enumerate(app_list):
                if progress_callback and idx % 15 == 0:
                    pct = 50 + int((idx / max(1, total_apps)) * 45)
                    progress_callback(pct, f"Calculating footprint: {app.name[:30]}...")

                if app.install_location and os.path.exists(app.install_location) and os.path.isdir(app.install_location):
                    measured_size = calculate_dir_size(app.install_location)
                    if measured_size > 0:
                        app.size_bytes = measured_size

        # Sort by actual disk footprint descending
        app_list.sort(key=lambda a: a.size_bytes, reverse=True)

        if progress_callback:
            progress_callback(100, f"Discovered {len(app_list)} installed applications & games.")

        return [a.to_dict() for a in app_list]

    @classmethod
    def _parse_registry_entry(cls, app_key: winreg.HKEYType, guid: str) -> Optional[InstalledAppInfo]:
        """Parses values from a single registry Uninstall subkey."""
        def get_val(name: str) -> Optional[Any]:
            try:
                val, _ = winreg.QueryValueEx(app_key, name)
                return val
            except OSError:
                return None

        # Ignore system components, updates, and hotfixes
        is_sys = get_val("SystemComponent")
        if is_sys and is_sys == 1:
            return None

        parent_key = get_val("ParentKeyName")
        if parent_key:
            return None

        name = get_val("DisplayName")
        if not name or not str(name).strip():
            return None

        name = str(name).strip()

        # Skip Windows hotfix/KB updates
        if name.startswith("KB") or "Security Update" in name or "Update for Windows" in name:
            return None

        publisher = str(get_val("Publisher") or "Unknown Publisher").strip()
        version = str(get_val("DisplayVersion") or "Unknown").strip()
        install_date = str(get_val("InstallDate") or "")
        if len(install_date) == 8 and install_date.isdigit():
            # Format YYYYMMDD -> YYYY-MM-DD
            install_date = f"{install_date[:4]}-{install_date[4:6]}-{install_date[6:]}"

        install_loc = str(get_val("InstallLocation") or "").strip().rstrip("\\")
        uninstall_str = str(get_val("UninstallString") or "").strip()

        # Try to infer install location from uninstall string if empty
        if not install_loc and uninstall_str:
            clean_str = uninstall_str.strip('"')
            parts = clean_str.split('"')
            cand_file = parts[0] if parts else clean_str
            if os.path.isabs(cand_file):
                cand_dir = os.path.dirname(cand_file)
                if os.path.exists(cand_dir):
                    install_loc = cand_dir

        # Estimated size in registry is stored in KB
        est_size_kb = get_val("EstimatedSize")
        size_bytes = 0
        if est_size_kb and isinstance(est_size_kb, (int, float)):
            size_bytes = int(est_size_kb) * 1024

        return InstalledAppInfo(
            app_id=guid,
            name=name,
            publisher=publisher,
            version=version,
            install_date=install_date or "Unknown",
            install_location=install_loc,
            uninstall_string=uninstall_str,
            size_bytes=size_bytes,
            source="Registry",
            is_game=False,
        )

    @classmethod
    def _scan_steam_games(cls, apps_map: Dict[str, InstalledAppInfo]) -> None:
        """Inspects Steam library folders and appmanifest files to get exact game sizes."""
        # Find Steam path from registry
        steam_path = None
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam_path, _ = winreg.QueryValueEx(k, "SteamPath")
        except OSError:
            pass

        if not steam_path or not os.path.exists(steam_path):
            common_paths = [
                r"C:\Program Files (x86)\Steam",
                r"C:\Program Files\Steam",
            ]
            for p in common_paths:
                if os.path.exists(p):
                    steam_path = p
                    break

        if not steam_path:
            return

        # Find library folders from libraryfolders.vdf
        lib_vdf = os.path.join(steam_path, "steamapps", "libraryfolders.vdf")
        steam_libs = [os.path.join(steam_path, "steamapps")]

        if os.path.exists(lib_vdf):
            try:
                with open(lib_vdf, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                    matches = re.findall(r'"path"\s+"([^"]+)"', content)
                    for m in matches:
                        p = m.replace(r"\\", "\\")
                        apps_p = os.path.join(p, "steamapps")
                        if os.path.exists(apps_p) and apps_p not in steam_libs:
                            steam_libs.append(apps_p)
            except Exception as e:
                logger.debug(f"Error reading Steam libraryfolders.vdf: {e}")

        # Scan each steamapps directory for appmanifest_*.acf
        for lib in steam_libs:
            if not os.path.exists(lib):
                continue
            try:
                for entry in os.scandir(lib):
                    if entry.is_file() and entry.name.startswith("appmanifest_") and entry.name.endswith(".acf"):
                        try:
                            with open(entry.path, "r", encoding="utf-8", errors="ignore") as f:
                                acf_text = f.read()
                                name_match = re.search(r'"name"\s+"([^"]+)"', acf_text)
                                dir_match = re.search(r'"installdir"\s+"([^"]+)"', acf_text)
                                size_match = re.search(r'"SizeOnDisk"\s+"([^"]+)"', acf_text)
                                appid_match = re.search(r'"appid"\s+"([^"]+)"', acf_text)

                                if name_match:
                                    g_name = name_match.group(1).strip()
                                    g_size = int(size_match.group(1)) if size_match else 0
                                    g_dir_name = dir_match.group(1) if dir_match else ""
                                    g_loc = os.path.join(lib, "common", g_dir_name) if g_dir_name else ""
                                    g_id = appid_match.group(1) if appid_match else entry.name

                                    key_norm = g_name.lower().strip()
                                    apps_map[key_norm] = InstalledAppInfo(
                                        app_id=f"steam_{g_id}",
                                        name=g_name,
                                        publisher="Steam Game",
                                        version="Steam",
                                        install_date="Steam Library",
                                        install_location=g_loc if os.path.exists(g_loc) else "",
                                        uninstall_string=f"steam://uninstall/{g_id}",
                                        size_bytes=g_size,
                                        source="Steam",
                                        is_game=True,
                                    )
                        except Exception:
                            continue
            except OSError:
                continue

    @classmethod
    def _scan_epic_games(cls, apps_map: Dict[str, InstalledAppInfo]) -> None:
        """Inspects Epic Games launcher manifests for real game installations."""
        manifest_dir = os.path.expandvars(r"%ProgramData%\Epic\EpicGamesLauncher\Data\Manifests")
        if not os.path.exists(manifest_dir):
            return

        try:
            for entry in os.scandir(manifest_dir):
                if entry.is_file() and entry.name.endswith(".item"):
                    try:
                        with open(entry.path, "r", encoding="utf-8", errors="ignore") as f:
                            data = json.load(f)
                            name = data.get("DisplayName")
                            loc = data.get("InstallLocation")
                            size = data.get("InstallSize", 0)
                            app_id = data.get("AppName", entry.name)

                            if name:
                                key_norm = name.lower().strip()
                                apps_map[key_norm] = InstalledAppInfo(
                                    app_id=f"epic_{app_id}",
                                    name=name,
                                    publisher="Epic Games",
                                    version="Epic",
                                    install_date="Epic Games Library",
                                    install_location=loc or "",
                                    uninstall_string="",
                                    size_bytes=int(size) if size else 0,
                                    source="Epic Games",
                                    is_game=True,
                                )
                    except Exception:
                        continue
        except OSError:
            pass
