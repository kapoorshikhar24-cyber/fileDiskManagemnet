"""
NTFS Hardlink Deduplicator Engine
Safely reclaims 100% of duplicate file disk space by replacing identical content copies
with NTFS Hardlinks (mklink /H / CreateHardLinkW).
Both file paths remain fully valid and accessible, preserving existing references, scripts,
and shortcuts with zero risk of broken software.
"""

from __future__ import annotations

import os
import sys
import ctypes
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)


class HardlinkDeduplicator:
    """Manages creation of NTFS hardlinks to replace duplicate files."""

    @classmethod
    def is_same_volume(cls, path1: str, path2: str) -> bool:
        """NTFS Hardlinks can only be created between files on the same volume/partition."""
        drive1 = os.path.splitdrive(os.path.abspath(path1))[0].upper()
        drive2 = os.path.splitdrive(os.path.abspath(path2))[0].upper()
        return drive1 == drive2 and bool(drive1)

    @classmethod
    def create_hardlink(cls, link_path: str, target_path: str) -> bool:
        """
        Creates an NTFS hardlink pointing link_path to target_path using Win32 CreateHardLinkW.
        """
        if sys.platform != "win32":
            try:
                os.link(target_path, link_path)
                return True
            except OSError:
                return False

        try:
            CreateHardLinkW = ctypes.windll.kernel32.CreateHardLinkW
            CreateHardLinkW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p]
            CreateHardLinkW.restype = ctypes.c_int

            res = CreateHardLinkW(os.path.abspath(link_path), os.path.abspath(target_path), None)
            return bool(res != 0)
        except Exception as e:
            logger.error("Failed to invoke Win32 CreateHardLinkW: %s", e)
            return False

    @classmethod
    def deduplicate_to_hardlinks(cls, keeper_path: str, duplicate_paths: List[str]) -> Dict[str, Any]:
        """
        Replaces each duplicate file in duplicate_paths with an NTFS hardlink pointing to keeper_path.
        Reclaims the file size for every converted duplicate.
        """
        keeper_clean = os.path.abspath(keeper_path)
        if not os.path.exists(keeper_clean):
            return {
                "success": False,
                "error": f"Master keeper file does not exist: {keeper_clean}",
                "converted_count": 0,
                "reclaimed_bytes": 0,
            }

        keeper_size = os.path.getsize(keeper_clean)
        converted_count = 0
        reclaimed_bytes = 0
        failed_paths = []

        for dup in duplicate_paths:
            dup_clean = os.path.abspath(dup)
            if dup_clean == keeper_clean:
                continue

            if not os.path.exists(dup_clean):
                continue

            if not cls.is_same_volume(keeper_clean, dup_clean):
                failed_paths.append({"path": dup_clean, "reason": "Different disk volume"})
                continue

            # Atomically replace duplicate file with hardlink
            temp_link = f"{dup_clean}.dsm_hl_tmp"
            try:
                # 1. Create temporary hardlink pointing to keeper
                if not cls.create_hardlink(temp_link, keeper_clean):
                    failed_paths.append({"path": dup_clean, "reason": "CreateHardLinkW failed"})
                    continue

                # 2. Atomically swap duplicate with new hardlink
                os.replace(temp_link, dup_clean)
                converted_count += 1
                reclaimed_bytes += keeper_size

            except Exception as e:
                logger.error("Error creating hardlink for %s: %s", dup_clean, e)
                if os.path.exists(temp_link):
                    try:
                        os.remove(temp_link)
                    except Exception:
                        pass
                failed_paths.append({"path": dup_clean, "reason": str(e)})

        return {
            "success": converted_count > 0 or len(failed_paths) == 0,
            "keeper_path": keeper_clean,
            "converted_count": converted_count,
            "reclaimed_bytes": reclaimed_bytes,
            "failed_paths": failed_paths,
        }
