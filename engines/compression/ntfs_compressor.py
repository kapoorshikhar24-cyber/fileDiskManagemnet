"""
Transparent NTFS/LZX Filesystem Compression Engine
Utilizes Windows CompactOS (compact.exe) and Win32 kernel32 APIs to transparently compress
directories and files in-place using modern LZX / XPRESS16K algorithms, saving 30-50% disk space
without modifying or deleting files.
"""

from __future__ import annotations

import os
import ctypes
from ctypes import wintypes
import subprocess
import logging
from typing import Dict, Any, List, Optional
from core.security import SecurityValidator

logger = logging.getLogger(__name__)

# Win32 kernel32 binding for exact compressed physical sector allocation
_kernel32 = ctypes.windll.kernel32


def get_compressed_physical_size(path: str) -> int:
    """Returns the true physical allocated bytes occupied on the NTFS volume."""
    if not os.path.exists(path):
        return 0
    if os.path.isfile(path):
        high_order = wintypes.DWORD()
        low_order = _kernel32.GetCompressedFileSizeW(str(path), ctypes.byref(high_order))
        if low_order == 0xFFFFFFFF and ctypes.GetLastError() != 0:
            return os.path.getsize(path)
        return (high_order.value << 32) + low_order
    else:
        # Recursive sum of physical compressed file sizes
        total = 0
        try:
            for root, _, files in os.walk(path):
                for f in files:
                    fp = os.path.join(root, f)
                    high_order = wintypes.DWORD()
                    low_order = _kernel32.GetCompressedFileSizeW(fp, ctypes.byref(high_order))
                    if low_order == 0xFFFFFFFF and ctypes.GetLastError() != 0:
                        total += os.path.getsize(fp)
                    else:
                        total += (high_order.value << 32) + low_order
        except Exception as e:
            logger.debug(f"Error querying physical size for {path}: {e}")
        return total


def get_logical_size(path: str) -> int:
    """Returns the standard uncompressed logical byte size of a file or directory."""
    if not os.path.exists(path):
        return 0
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    try:
        for root, _, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except (OSError, PermissionError):
                    pass
    except Exception:
        pass
    return total


class NTFSCompressor:
    """High-ratio transparent NTFS directory and file compressor."""

    SUPPORTED_ALGORITHMS = ["LZX", "XPRESS16K", "XPRESS8K", "XPRESS4K"]

    @classmethod
    def query_compression_status(cls, path: str) -> Dict[str, Any]:
        """Queries compression metrics: logical size, physical allocated size, and ratio."""
        clean_path = os.path.abspath(path.strip())
        if not os.path.exists(clean_path):
            return {
                "exists": False,
                "logical_size_bytes": 0,
                "physical_size_bytes": 0,
                "saved_bytes": 0,
                "saved_pct": 0.0,
                "is_compressed": False,
            }

        logical = get_logical_size(clean_path)
        physical = get_compressed_physical_size(clean_path)
        saved = max(0, logical - physical)
        saved_pct = (saved / max(1, logical)) * 100.0
        is_compressed = (saved_pct >= 5.0)  # Considered compressed if saving >= 5%

        return {
            "path": clean_path,
            "exists": True,
            "logical_size_bytes": logical,
            "physical_size_bytes": physical,
            "saved_bytes": saved,
            "saved_pct": round(saved_pct, 1),
            "is_compressed": is_compressed,
            "compression_ratio": f"{logical / max(1, physical):.2f}:1" if physical > 0 else "1.00:1",
        }

    @classmethod
    def compress_target(
        cls,
        path: str,
        algorithm: str = "LZX",
        force: bool = False,
    ) -> Dict[str, Any]:
        """
        Compresses a file or directory in-place using native Windows CompactOS algorithms.
        LZX provides maximum compression ratio (typical 40-55% space savings).
        """
        clean_path = os.path.abspath(path.strip())

        # Security check: never compress drive root or critical system directories directly
        is_prot, reason = SecurityValidator.is_protected_path(clean_path)
        if is_prot and not force:
            return {
                "success": False,
                "error": f"Cannot compress protected system directory: {reason}",
                "path": clean_path,
            }

        if not os.path.exists(clean_path):
            return {
                "success": False,
                "error": f"Target path '{clean_path}' does not exist.",
                "path": clean_path,
            }

        algo = algorithm.upper() if algorithm.upper() in cls.SUPPORTED_ALGORITHMS else "LZX"
        status_before = cls.query_compression_status(clean_path)

        # Build compact.exe CLI command
        if os.path.isdir(clean_path):
            cmd = f'compact /C /S:"{clean_path}" /I /EXE:{algo} *'
        else:
            cmd = f'compact /C /I /EXE:{algo} "{clean_path}"'

        logger.info(f"Executing NTFS compression: {cmd}")
        try:
            proc = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=300,
            )
            stdout = proc.stdout
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "error": "Compression operation timed out after 5 minutes.",
                "path": clean_path,
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"Failed to execute compact command: {e}",
                "path": clean_path,
            }

        status_after = cls.query_compression_status(clean_path)
        saved_bytes = max(0, status_before["physical_size_bytes"] - status_after["physical_size_bytes"])

        return {
            "success": True,
            "path": clean_path,
            "algorithm": algo,
            "before_physical_bytes": status_before["physical_size_bytes"],
            "after_physical_bytes": status_after["physical_size_bytes"],
            "logical_bytes": status_after["logical_size_bytes"],
            "saved_bytes": saved_bytes,
            "saved_pct": status_after["saved_pct"],
            "compression_ratio": status_after["compression_ratio"],
            "raw_output": stdout[-500:] if stdout else "",
        }

    @classmethod
    def uncompress_target(cls, path: str) -> Dict[str, Any]:
        """Reverts in-place compression on target file or directory."""
        clean_path = os.path.abspath(path.strip())
        if not os.path.exists(clean_path):
            return {"success": False, "error": "Path does not exist", "path": clean_path}

        status_before = cls.query_compression_status(clean_path)

        if os.path.isdir(clean_path):
            cmd1 = f'compact /U /S:"{clean_path}" /I /EXE *'
            cmd2 = f'compact /U /S:"{clean_path}" /I *'
            subprocess.run(cmd1, shell=True, capture_output=True, timeout=180)
            subprocess.run(cmd2, shell=True, capture_output=True, timeout=180)
        else:
            cmd1 = f'compact /U /I /EXE "{clean_path}"'
            cmd2 = f'compact /U /I "{clean_path}"'
            subprocess.run(cmd1, shell=True, capture_output=True, timeout=60)
            subprocess.run(cmd2, shell=True, capture_output=True, timeout=60)

        status_after = cls.query_compression_status(clean_path)

        return {
            "success": True,
            "path": clean_path,
            "before_physical_bytes": status_before["physical_size_bytes"],
            "after_physical_bytes": status_after["physical_size_bytes"],
            "logical_bytes": status_after["logical_size_bytes"],
        }
