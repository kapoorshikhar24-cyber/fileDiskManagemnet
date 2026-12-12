"""
OneDrive "Free Up Space" (Cloud Files Dehydration) Engine
Identifies locally hydrated files and folders inside OneDrive that are consuming local SSD
space and dehydrates them to cloud-only placeholders (`attrib +U -P`) without deleting
anything from OneDrive cloud.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from core.datetime_utils import format_bytes
from engines.cleanup.dev_virtualization_cleaner import _age_days_from_mtime, _get_physical_file_size

logger = logging.getLogger(__name__)

# Windows Cloud Files / NTFS file attributes
FILE_ATTRIBUTE_OFFLINE = 0x00001000
FILE_ATTRIBUTE_PINNED = 0x00080000
FILE_ATTRIBUTE_UNPINNED = 0x00100000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000


def _get_win_attributes(path: str) -> int:
    if os.name != "nt":
        return 0
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        return 0 if attrs == 0xFFFFFFFF else int(attrs)
    except Exception:
        return 0


def is_cloud_only_placeholder(path: str) -> bool:
    """Returns True if the file is already dehydrated (cloud-only placeholder)."""
    attrs = _get_win_attributes(path)
    if attrs & (FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_OFFLINE):
        return True
    return False


class OneDriveDehydrator:
    """Scans OneDrive directories for locally cached files and dehydrates them safely."""

    @classmethod
    def discover_onedrive_roots(cls) -> List[str]:
        """Discovers OneDrive sync folders from environment variables and user profile."""
        candidates: List[str] = []
        for env_key in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
            val = os.environ.get(env_key)
            if val and os.path.isdir(val):
                candidates.append(val)

        home = Path.home()
        try:
            for entry in home.iterdir():
                if entry.is_dir() and entry.name.lower().startswith("onedrive"):
                    candidates.append(str(entry))
        except OSError:
            pass

        roots: List[str] = []
        seen: Set[str] = set()
        for c in candidates:
            norm = os.path.normcase(os.path.abspath(c))
            if norm not in seen:
                seen.add(norm)
                roots.append(os.path.abspath(c))
        return roots

    @classmethod
    def scan_hydrated_items(
        cls,
        root_path: Optional[str] = None,
        min_size_mb: int = 5,
    ) -> Dict[str, Any]:
        """
        Scans OneDrive for locally hydrated files consuming physical disk space.
        Returns top large local files + total local hydrated footprint.
        """
        roots = [os.path.abspath(root_path)] if root_path else cls.discover_onedrive_roots()
        roots = [r for r in roots if os.path.isdir(r)]

        if not roots:
            return {
                "roots": [],
                "items": [],
                "total_local_bytes": 0,
                "formatted_total": "0 B",
                "cloud_only_count": 0,
            }

        min_bytes = max(1, min_size_mb) * 1024 * 1024
        hydrated_items: List[Dict[str, Any]] = []
        total_local_bytes = 0
        cloud_only_count = 0

        for root in roots:
            stack = [root]
            while stack:
                cur = stack.pop()
                try:
                    with os.scandir(cur) as it:
                        for entry in it:
                            try:
                                if entry.is_symlink():
                                    continue
                                if entry.is_dir(follow_symlinks=False):
                                    stack.append(entry.path)
                                elif entry.is_file(follow_symlinks=False):
                                    if is_cloud_only_placeholder(entry.path):
                                        cloud_only_count += 1
                                        continue
                                    phys = _get_physical_file_size(entry.path)
                                    if phys <= 0:
                                        cloud_only_count += 1
                                        continue
                                    total_local_bytes += phys
                                    if phys >= min_bytes:
                                        st = entry.stat(follow_symlinks=False)
                                        attrs = _get_win_attributes(entry.path)
                                        is_pinned = bool(attrs & FILE_ATTRIBUTE_PINNED)
                                        hydrated_items.append({
                                            "filename": entry.name,
                                            "path": entry.path,
                                            "local_bytes": phys,
                                            "formatted_size": format_bytes(phys),
                                            "age_days": _age_days_from_mtime(st.st_mtime),
                                            "status": "📌 Always Keep on Device" if is_pinned else "💾 Local Copy (Hydrated)",
                                            "is_pinned": is_pinned,
                                        })
                            except OSError:
                                continue
                except OSError:
                    continue

        hydrated_items.sort(key=lambda x: x["local_bytes"], reverse=True)
        return {
            "roots": roots,
            "items": hydrated_items[:500],
            "total_local_bytes": total_local_bytes,
            "formatted_total": format_bytes(total_local_bytes),
            "cloud_only_count": cloud_only_count,
        }

    @classmethod
    def free_up_space(cls, target_paths: List[str]) -> Dict[str, Any]:
        """
        Dehydrates selected OneDrive files or folders to cloud-only placeholders
        using `attrib +U -P` so local SSD space is freed without deleting cloud data.
        """
        if os.name != "nt":
            return {"success": False, "reclaimed_bytes": 0, "error": "OneDrive dehydration is only supported on Windows."}

        reclaimed_bytes = 0
        processed = 0
        failed = 0
        last_err = ""

        for path in target_paths:
            if not path or not os.path.exists(path):
                continue
            before_b = _get_physical_file_size(path) if os.path.isfile(path) else 0
            try:
                if os.path.isdir(path):
                    proc = subprocess.run(
                        ["attrib", "+U", "-P", os.path.join(path, "*"), "/S", "/D"],
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                else:
                    proc = subprocess.run(
                        ["attrib", "+U", "-P", path],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                if proc.returncode == 0:
                    processed += 1
                    if os.path.isfile(path):
                        after_b = _get_physical_file_size(path)
                        reclaimed_bytes += max(0, before_b - after_b)
                else:
                    failed += 1
                    last_err = (proc.stderr or proc.stdout or "").strip()
            except Exception as e:
                failed += 1
                last_err = str(e)

        return {
            "success": processed > 0 or failed == 0,
            "processed_count": processed,
            "failed_count": failed,
            "reclaimed_bytes": reclaimed_bytes,
            "formatted_reclaimed": format_bytes(reclaimed_bytes),
            "error": last_err,
        }
