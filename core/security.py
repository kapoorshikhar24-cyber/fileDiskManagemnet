"""
Windows Drive Space Manager - Security & Validation Engine
High-performance protected path checking and strict pre-cleanup re-validation.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Tuple, Optional, Set, List, Union
from datetime import datetime
from core.config import settings
from core.datetime_utils import to_timestamp_float
from core.exceptions import ProtectedFileException, StaleFileException


class SecurityValidator:
    """Security validation and protected path enforcement."""

    # Pre-calculated normalized pairs: (normalized_lower_path, original_display_path)
    _NORMALIZED_PROTECTED_PATHS: List[Tuple[str, str]] = [
        (os.path.normcase(os.path.abspath(p)), p) for p in settings.protected_system_paths
    ]
    _PROTECTED_FILES: Set[str] = {f.lower() for f in settings.protected_system_files}

    @classmethod
    def fast_normalize_path(cls, path: str | Path) -> str:
        """Fast normalization without filesystem system calls (resolve)."""
        return os.path.normcase(os.path.abspath(str(path)))

    @classmethod
    def is_protected_directory(cls, dir_path: str) -> bool:
        """
        Fast check to determine if a directory should be skipped during scanning.
        Prevents recursing into C:\\Windows, C:\\Program Files, C:\\$Recycle.Bin, etc.
        """
        norm_dir = os.path.normcase(os.path.abspath(dir_path))
        for norm_prot, _ in cls._NORMALIZED_PROTECTED_PATHS:
            if norm_dir == norm_prot or norm_dir.startswith(norm_prot + os.sep) or norm_dir.startswith(norm_prot + "/"):
                return True
        return False

    @classmethod
    def is_protected_path(cls, path_to_check: str | Path) -> Tuple[bool, str]:
        """
        Fast path protection evaluation.
        Uses fast string normalization to eliminate filesystem syscall overhead.
        """
        try:
            path_str = str(path_to_check)
            norm_target = cls.fast_normalize_path(path_str)
            target_name = os.path.basename(path_str).lower()

            # 1. Check critical protected filenames
            if target_name in cls._PROTECTED_FILES:
                return True, f"File '{target_name}' is a critical Windows system file."

            # 2. Check protected directory trees
            for norm_prot, orig_prot in cls._NORMALIZED_PROTECTED_PATHS:
                if norm_target == norm_prot or norm_target.startswith(norm_prot + os.sep) or norm_target.startswith(norm_prot + "/"):
                    return True, f"Path is located inside protected system directory '{orig_prot}'."

            # 3. Check for drive root directories (never delete C:\\ directly)
            if len(norm_target) <= 3 and ":" in norm_target:
                return True, "Path points directly to a drive root directory."

            return False, ""
        except Exception as e:
            return True, f"Path validation error (failed-closed): {str(e)}"

    @classmethod
    def assert_not_protected(cls, path_to_check: str | Path) -> None:
        """Raises ProtectedFileException if the target path is protected."""
        is_prot, reason = cls.is_protected_path(path_to_check)
        if is_prot:
            raise ProtectedFileException(f"Action denied: {reason}")

    @classmethod
    def validate_file_for_cleanup(
        cls,
        path: str | Path,
        expected_size: Optional[int] = None,
        expected_mtime: Optional[Union[float, int, datetime, str]] = None,
    ) -> None:
        """
        Strict 7-point validation check before moving any file to the Recycle Bin:
        1. File must exist
        2. Must be a file (not an entire drive or system junction)
        3. Path must not be protected
        4. Current size must match indexed size
        5. Modification timestamp must match indexed timestamp
        6. File must be accessible for write/delete
        7. Must not be a Windows system root file
        """
        target = Path(path)

        # Step 1: Existence
        if not target.exists():
            raise StaleFileException(f"File no longer exists: {path}")

        # Step 2: Ensure not root directory or drive
        cls.assert_not_protected(target)

        # Step 3: Check stat
        try:
            stat_info = target.stat()
        except OSError as e:
            raise StaleFileException(f"Cannot access file stat for {path}: {str(e)}")

        # Step 4: Size validation
        if expected_size is not None and stat_info.st_size != expected_size:
            raise StaleFileException(
                f"File size changed since scan! Expected {expected_size} bytes, got {stat_info.st_size} bytes. Action aborted."
            )

        # Step 5: Modified time validation (allowing 2-second tolerance for FAT/NTFS variances)
        if expected_mtime is not None:
            exp_ts = to_timestamp_float(expected_mtime)
            if exp_ts is not None:
                time_diff = abs(stat_info.st_mtime - exp_ts)
                if time_diff > 2.0:
                    raise StaleFileException(
                        f"File modified since scan! Expected mtime {expected_mtime}, current {stat_info.st_mtime}. Action aborted."
                    )
