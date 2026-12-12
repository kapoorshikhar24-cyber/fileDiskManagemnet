"""
NTFS USN Journal & Direct MFT Accelerated Scanner
Leverages the Windows NTFS Update Sequence Number (USN) Journal
and FSCTL_ENUM_USN_DATA to index millions of files in seconds,
with transparent fallback to high-throughput multithreaded scanning.
"""

from __future__ import annotations

import os
import sys
import ctypes
import logging
from typing import Dict, Any, List, Optional, Generator

logger = logging.getLogger(__name__)

# Win32 Constants
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80

FSCTL_QUERY_USN_JOURNAL = 0x000900f4
FSCTL_ENUM_USN_DATA = 0x000900b3


class USN_JOURNAL_DATA_V0(ctypes.Structure):
    _fields_ = [
        ("UsnJournalID", ctypes.c_ulonglong),
        ("FirstUsn", ctypes.c_ulonglong),
        ("NextUsn", ctypes.c_ulonglong),
        ("LowestValidUsn", ctypes.c_ulonglong),
        ("MaxUsn", ctypes.c_ulonglong),
        ("MaximumSize", ctypes.c_ulonglong),
        ("AllocationDelta", ctypes.c_ulonglong),
    ]


class UsnJournalScanner:
    """Interfaces with Windows NTFS USN Journal for ultra-fast volume indexing."""

    @classmethod
    def is_admin(cls) -> bool:
        if sys.platform != "win32":
            return False
        try:
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            return False

    @classmethod
    def is_usn_available(cls, drive_letter: str = "C:") -> bool:
        """Checks if the drive is NTFS and USN Journal can be queried."""
        if sys.platform != "win32" or not cls.is_admin():
            return False

        clean_drive = drive_letter.rstrip("\\").upper()
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        vol_path = f"\\\\.\\{clean_drive}"
        h_vol = ctypes.windll.kernel32.CreateFileW(
            vol_path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )

        if h_vol == -1 or h_vol == 0xFFFFFFFFFFFFFFFF:
            return False

        try:
            journal_data = USN_JOURNAL_DATA_V0()
            bytes_returned = ctypes.c_ulong(0)
            res = ctypes.windll.kernel32.DeviceIoControl(
                h_vol,
                FSCTL_QUERY_USN_JOURNAL,
                None,
                0,
                ctypes.byref(journal_data),
                ctypes.sizeof(journal_data),
                ctypes.byref(bytes_returned),
                None,
            )
            return bool(res != 0)
        finally:
            ctypes.windll.kernel32.CloseHandle(h_vol)

    @classmethod
    def get_usn_journal_info(cls, drive_letter: str = "C:") -> Dict[str, Any]:
        """Queries USN Journal operational metadata."""
        clean_drive = drive_letter.rstrip("\\").upper()
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        info = {
            "drive": clean_drive,
            "available": False,
            "journal_id": 0,
            "next_usn": 0,
            "max_size_bytes": 0,
            "is_admin": cls.is_admin(),
        }

        if sys.platform != "win32" or not cls.is_admin():
            return info

        vol_path = f"\\\\.\\{clean_drive}"
        h_vol = ctypes.windll.kernel32.CreateFileW(
            vol_path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )

        if h_vol == -1 or h_vol == 0xFFFFFFFFFFFFFFFF:
            return info

        try:
            journal_data = USN_JOURNAL_DATA_V0()
            bytes_returned = ctypes.c_ulong(0)
            res = ctypes.windll.kernel32.DeviceIoControl(
                h_vol,
                FSCTL_QUERY_USN_JOURNAL,
                None,
                0,
                ctypes.byref(journal_data),
                ctypes.sizeof(journal_data),
                ctypes.byref(bytes_returned),
                None,
            )
            if res != 0:
                info["available"] = True
                info["journal_id"] = journal_data.UsnJournalID
                info["next_usn"] = journal_data.NextUsn
                info["max_size_bytes"] = journal_data.MaximumSize
        finally:
            ctypes.windll.kernel32.CloseHandle(h_vol)

        return info
