"""
Old Windows Driver Store (pnputil) & Windows.old Upgrade Leftover Cleaner
1. Enumerates third-party OEM driver packages via `pnputil /enum-drivers`, matches them to
   DriverStore\\FileRepository folders to calculate true disk footprint, and identifies older
   superseded versions (e.g. old NVIDIA/AMD GPU drivers) for safe removal.
2. Detects and cleans Windows.old, $WINDOWS.~BT, $WINDOWS.~WS, and SoftwareDistribution.old.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

from core.datetime_utils import format_bytes
from engines.cleanup.dev_virtualization_cleaner import _age_days_from_mtime, _dir_size_and_mtime, is_admin

logger = logging.getLogger(__name__)


def _parse_version_tuple(ver_str: str) -> Tuple[int, ...]:
    """Parses a driver version like '10/22/2025 32.0.15.6603' or '32.0.15.6603' into comparable ints."""
    if not ver_str:
        return (0,)
    # Take the last whitespace-separated token if date precedes version
    token = ver_str.strip().split()[-1]
    parts = re.findall(r"\d+", token)
    return tuple(int(p) for p in parts) if parts else (0,)


def parse_pnputil_enum_output(raw_text: str) -> List[Dict[str, Any]]:
    """Parses `pnputil /enum-drivers` output into structured driver dictionaries."""
    drivers: List[Dict[str, Any]] = []
    current: Dict[str, str] = {}

    def _flush():
        if current.get("published_name"):
            drivers.append(dict(current))

    for line in (raw_text or "").splitlines():
        s = line.strip()
        if not s:
            _flush()
            current = {}
            continue
        if ":" not in s:
            continue
        key, val = s.split(":", 1)
        k = key.strip().lower()
        v = val.strip()
        if "published name" in k:
            current["published_name"] = v
        elif "original name" in k:
            current["original_name"] = v
        elif "provider name" in k:
            current["provider_name"] = v
        elif "class name" in k:
            current["class_name"] = v
        elif "driver version" in k:
            current["driver_version"] = v
        elif "signer name" in k:
            current["signer_name"] = v
    _flush()
    return drivers


class DriverWindowsOldCleaner:
    """Engine for pruning superseded OEM drivers and Windows upgrade leftovers."""

    DRIVER_REPO_DIR = r"C:\Windows\System32\DriverStore\FileRepository"

    @classmethod
    def scan_driver_store(cls) -> Dict[str, Any]:
        """
        Enumerates OEM drivers using `pnputil /enum-drivers`, resolves folder sizes in
        DriverStore\\FileRepository, and marks older superseded versions.
        """
        if not shutil.which("pnputil"):
            return {"drivers": [], "total_bytes": 0, "superseded_bytes": 0, "is_admin": is_admin(), "error": "pnputil.exe not found."}

        try:
            proc = subprocess.run(["pnputil", "/enum-drivers"], capture_output=True, text=True, timeout=30)
            parsed = parse_pnputil_enum_output(proc.stdout or "")
        except Exception as e:
            return {"drivers": [], "total_bytes": 0, "superseded_bytes": 0, "is_admin": is_admin(), "error": str(e)}

        # Index DriverStore\FileRepository folder prefixes for fast O(1) lookup
        repo_folders: Dict[str, List[str]] = {}
        if os.path.isdir(cls.DRIVER_REPO_DIR):
            try:
                with os.scandir(cls.DRIVER_REPO_DIR) as it:
                    for entry in it:
                        if entry.is_dir(follow_symlinks=False):
                            # Folder format: nv_dispi.inf_amd64_abcdef123456
                            prefix = entry.name.split("_amd64_")[0].split("_x86_")[0].split("_arm64_")[0].lower()
                            repo_folders.setdefault(prefix, []).append(entry.path)
            except OSError:
                pass

        # Group by (original_name, provider_name) to detect superseded older versions
        grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for d in parsed:
            orig = d.get("original_name", "").lower()
            prov = d.get("provider_name", "").lower()
            ver_tuple = _parse_version_tuple(d.get("driver_version", ""))
            d["version_tuple"] = ver_tuple

            # Estimate folder size from FileRepository
            matched_dirs = repo_folders.get(orig, [])
            size_b = 0
            mtime = 0.0
            repo_path = matched_dirs[0] if matched_dirs else ""
            if len(matched_dirs) == 1:
                size_b, mtime = _dir_size_and_mtime(matched_dirs[0])
            elif len(matched_dirs) > 1:
                # Multiple versions share same original_name; pick average or largest matching
                sizes_mt = [_dir_size_and_mtime(p) for p in matched_dirs]
                sizes_mt.sort(key=lambda x: x[0], reverse=True)
                size_b, mtime = sizes_mt[0]

            d["size_bytes"] = size_b
            d["formatted_size"] = format_bytes(size_b) if size_b > 0 else "Unknown"
            d["age_days"] = _age_days_from_mtime(mtime)
            d["repo_path"] = repo_path
            d["is_superseded"] = False

            grouped.setdefault((orig, prov), []).append(d)

        total_bytes = 0
        superseded_bytes = 0
        for key, group in grouped.items():
            if len(group) > 1:
                group.sort(key=lambda x: x["version_tuple"], reverse=True)
                for older in group[1:]:
                    older["is_superseded"] = True
                    superseded_bytes += older.get("size_bytes", 0)
            for item in group:
                total_bytes += item.get("size_bytes", 0)

        parsed.sort(key=lambda x: (not x["is_superseded"], -x["size_bytes"]))
        return {
            "drivers": parsed,
            "total_bytes": total_bytes,
            "formatted_total": format_bytes(total_bytes),
            "superseded_bytes": superseded_bytes,
            "formatted_superseded": format_bytes(superseded_bytes),
            "is_admin": is_admin(),
        }

    @classmethod
    def delete_driver_packages(cls, published_names: List[str]) -> Dict[str, Any]:
        """
        Safely removes selected OEM driver packages via `pnputil /delete-driver <oemXX.inf>`.
        Never passes /force so active in-use drivers cannot be broken.
        """
        if not is_admin():
            return {
                "success": False,
                "deleted_count": 0,
                "failed_count": len(published_names),
                "error": "Deleting Driver Store packages requires Administrator privileges.",
            }

        deleted = 0
        failed = 0
        errors: List[str] = []
        for pub in published_names:
            if not pub or not pub.lower().endswith(".inf"):
                continue
            try:
                proc = subprocess.run(
                    ["pnputil", "/delete-driver", pub],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if proc.returncode == 0:
                    deleted += 1
                else:
                    failed += 1
                    err_txt = (proc.stderr or proc.stdout or "").strip()
                    if err_txt:
                        errors.append(f"{pub}: {err_txt}")
            except Exception as e:
                failed += 1
                errors.append(f"{pub}: {e}")

        return {
            "success": deleted > 0 or failed == 0,
            "deleted_count": deleted,
            "failed_count": failed,
            "error": "\n".join(errors[:5]),
        }

    @classmethod
    def scan_windows_old_leftovers(cls) -> List[Dict[str, Any]]:
        """Detects Windows.old and feature-upgrade leftover folders on C:\\."""
        candidates = [
            ("Windows.old (Previous OS Installation)", r"C:\Windows.old"),
            ("$WINDOWS.~BT (Upgrade Temporary Files)", r"C:\$WINDOWS.~BT"),
            ("$WINDOWS.~WS (Windows Setup Staging)", r"C:\$WINDOWS.~WS"),
            ("SoftwareDistribution.old (Old Update Cache)", r"C:\Windows\SoftwareDistribution.old"),
        ]
        found: List[Dict[str, Any]] = []
        for label, path in candidates:
            if os.path.isdir(path):
                sz, mt = _dir_size_and_mtime(path)
                found.append({
                    "name": label,
                    "path": path,
                    "size_bytes": sz,
                    "formatted_size": format_bytes(sz),
                    "age_days": _age_days_from_mtime(mt),
                })
        return found

    @classmethod
    def clean_windows_old_folder(cls, target_path: str) -> Dict[str, Any]:
        """Safely removes a detected Windows upgrade leftover directory (requires Admin)."""
        allowed = {
            r"c:\windows.old",
            r"c:\$windows.~bt",
            r"c:\$windows.~ws",
            r"c:\windows\softwaredistribution.old",
        }
        norm = os.path.normcase(os.path.abspath(target_path))
        if norm not in allowed:
            return {"success": False, "error": "Target is not an approved Windows upgrade leftover directory."}
        if not os.path.isdir(target_path):
            return {"success": False, "error": "Directory does not exist."}
        if not is_admin():
            return {"success": False, "error": "Administrator privileges are required to remove Windows.old / upgrade folders."}

        before_sz, _ = _dir_size_and_mtime(target_path)
        try:
            # Windows.old is owned by TrustedInstaller; take ownership and remove cleanly
            subprocess.run(["takeown", "/F", target_path, "/R", "/D", "Y"], capture_output=True, timeout=180)
            subprocess.run(["icacls", target_path, "/grant", "Administrators:F", "/T", "/C", "/Q"], capture_output=True, timeout=180)
            shutil.rmtree(target_path, ignore_errors=True)
            if os.path.exists(target_path):
                subprocess.run(["cmd", "/c", "rd", "/s", "/q", target_path], capture_output=True, timeout=180)

            after_sz = _dir_size_and_mtime(target_path)[0] if os.path.exists(target_path) else 0
            reclaimed = max(0, before_sz - after_sz)
            return {
                "success": not os.path.exists(target_path) or reclaimed > 0,
                "reclaimed_bytes": reclaimed,
                "formatted_reclaimed": format_bytes(reclaimed),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
