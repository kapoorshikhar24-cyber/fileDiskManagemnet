"""
Windows Drive Space Manager - Core Configuration
Manages runtime paths, protected paths, file categorization, and scanner limits.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Set
from pydantic import BaseModel, Field


def get_default_data_dir() -> Path:
    """Returns %LOCALAPPDATA%\\DriveSpaceManager or fallback to user home directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data) / "DriveSpaceManager"
    else:
        base = Path.home() / ".drivespace_manager"
    base.mkdir(parents=True, exist_ok=True)
    return base


class Settings(BaseModel):
    """Application configuration settings."""

    app_name: str = "Windows Drive Space Manager"
    version: str = "1.0.0"

    # Runtime Directories
    base_data_dir: Path = Field(default_factory=get_default_data_dir)

    @property
    def database_dir(self) -> Path:
        p = self.base_data_dir / "database"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        return self.database_dir / "drive_manager.db"

    @property
    def logs_dir(self) -> Path:
        p = self.base_data_dir / "logs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cache_dir(self) -> Path:
        p = self.base_data_dir / "cache"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def reports_dir(self) -> Path:
        p = self.base_data_dir / "reports"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def temp_dir(self) -> Path:
        p = self.base_data_dir / "temp"
        p.mkdir(parents=True, exist_ok=True)
        return p

    # Scanner Settings
    batch_insert_size: int = 2500
    hash_chunk_size: int = 65536  # 64 KB
    partial_hash_bytes: int = 16384  # 16 KB for candidate comparison
    max_scan_workers: int = 4
    follow_symlinks: bool = False
    include_network_drives: bool = False

    # Large File Thresholds (Bytes)
    very_large_threshold: int = 5 * 1024 * 1024 * 1024  # 5 GB
    large_threshold: int = 1 * 1024 * 1024 * 1024       # 1 GB
    medium_threshold: int = 500 * 1024 * 1024           # 500 MB

    # Web & API
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    api_secret_key: str = "wdsm-local-secret-key-change-on-start"

    # Protected Directories (Case-Insensitive Windows)
    protected_system_paths: List[str] = Field(
        default_factory=lambda: [
            r"C:\Windows",
            r"C:\Program Files",
            r"C:\Program Files (x86)",
            r"C:\ProgramData",
            r"C:\$Recycle.Bin",
            r"C:\System Volume Information",
            r"C:\Recovery",
            r"C:\Boot",
            r"C:\EFI",
        ]
    )

    # Protected Files
    protected_system_files: Set[str] = Field(
        default_factory=lambda: {
            "pagefile.sys",
            "hiberfil.sys",
            "swapfile.sys",
            "dumpstack.log.tmp",
            "bootmgr",
            "bootnxt",
            "ntldr",
            "bootsect.bak",
        }
    )

    # File Category Extension Mapping
    category_extensions: Dict[str, Set[str]] = Field(
        default_factory=lambda: {
            "Videos": {"mp4", "mkv", "mov", "avi", "wmv", "flv", "webm", "m4v", "3gp", "ts"},
            "Images": {"jpg", "jpeg", "png", "webp", "gif", "bmp", "tiff", "svg", "ico", "raw", "psd"},
            "Documents": {"pdf", "docx", "doc", "xlsx", "xls", "pptx", "ppt", "txt", "rtf", "csv", "odt"},
            "Archives": {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "cab"},
            "Applications": {"exe", "msi", "appx", "msix", "dll", "sys", "drv"},
            "Development": {"py", "js", "ts", "jsx", "tsx", "html", "css", "java", "c", "cpp", "h", "cs", "go", "rs", "php", "json", "xml", "sql"},
            "Temporary": {"tmp", "temp", "log", "bak", "old", "chk", "dmp", "crash"},
        }
    )


settings = Settings()

