"""
Volume Shadow Copy (VSS) & Windows Hibernation Engine
Provides discovery, inspection, and safe pruning of Windows System Restore Points,
Volume Shadow Storage, Hibernation file (hiberfil.sys), and Windows Error Reporting (WER) crash dumps.
"""

from __future__ import annotations

import os
import re
import sys
import shutil
import logging
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)


class VssHiberManager:
    """Manages Volume Shadow Copies, Windows Hibernation state, and System Crash Dumps."""

    @classmethod
    def is_admin(cls) -> bool:
        """Returns True if the current process runs with elevated Administrator privileges."""
        if sys.platform != "win32":
            return False
        try:
            import ctypes
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            return False

    # -------------------------------------------------------------------------
    # 1. Volume Shadow Copies & Restore Points
    # -------------------------------------------------------------------------
    @classmethod
    def get_shadow_storage(cls, drive_letter: str = "C:") -> Dict[str, Any]:
        """
        Queries allocated, used, and maximum Shadow Copy storage for the specified volume.
        Requires elevated admin rights on Windows.
        """
        clean_drive = drive_letter.rstrip("\\")
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        result = {
            "drive": clean_drive,
            "used_bytes": 0,
            "allocated_bytes": 0,
            "max_bytes": 0,
            "used_formatted": "0 B",
            "allocated_formatted": "0 B",
            "max_formatted": "0 B",
            "raw_output": "",
            "is_admin": cls.is_admin(),
        }

        if sys.platform != "win32":
            return result

        try:
            cmd = ["vssadmin", "list", "shadowstorage", f"/for={clean_drive}"]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            output = proc.stdout or proc.stderr or ""
            result["raw_output"] = output

            # Parse "Used Shadow Copy Storage space: 8.24 GB (2%)"
            used_match = re.search(r"Used Shadow Copy Storage space:\s*([\d\.]+)\s*([KMGT]?B)", output, re.IGNORECASE)
            alloc_match = re.search(r"Allocated Shadow Copy Storage space:\s*([\d\.]+)\s*([KMGT]?B)", output, re.IGNORECASE)
            max_match = re.search(r"Maximum Shadow Copy Storage space:\s*([\d\.]+)\s*([KMGT]?B)", output, re.IGNORECASE)

            if used_match:
                result["used_bytes"] = cls._parse_size(float(used_match.group(1)), used_match.group(2))
                result["used_formatted"] = f"{used_match.group(1)} {used_match.group(2).upper()}"
            if alloc_match:
                result["allocated_bytes"] = cls._parse_size(float(alloc_match.group(1)), alloc_match.group(2))
                result["allocated_formatted"] = f"{alloc_match.group(1)} {alloc_match.group(2).upper()}"
            if max_match:
                result["max_bytes"] = cls._parse_size(float(max_match.group(1)), max_match.group(2))
                result["max_formatted"] = f"{max_match.group(1)} {max_match.group(2).upper()}"

        except Exception as e:
            logger.warning("Failed to query vssadmin shadowstorage: %s", e)

        return result

    @classmethod
    def list_shadow_copies(cls, drive_letter: str = "C:") -> List[Dict[str, Any]]:
        """Lists individual shadow copy restore points with IDs and creation timestamps."""
        clean_drive = drive_letter.rstrip("\\")
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        copies: List[Dict[str, Any]] = []
        if sys.platform != "win32":
            return copies

        try:
            cmd = ["vssadmin", "list", "shadows", f"/for={clean_drive}"]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            output = proc.stdout or ""

            blocks = output.split("Shadow Copy ID:")
            for b in blocks[1:]:
                id_match = re.search(r"^\s*\{([a-f0-9\-]+)\}", b, re.IGNORECASE)
                time_match = re.search(r"Creation Time:\s*([^\r\n]+)", b, re.IGNORECASE)
                vol_match = re.search(r"Original Volume:\s*([^\r\n]+)", b, re.IGNORECASE)

                if id_match:
                    copies.append({
                        "id": f"{{{id_match.group(1)}}}",
                        "creation_time": time_match.group(1).strip() if time_match else "Unknown",
                        "volume": vol_match.group(1).strip() if vol_match else clean_drive,
                    })
        except Exception as e:
            logger.warning("Failed to list shadow copies: %s", e)

        return copies

    @classmethod
    def delete_oldest_shadow(cls, drive_letter: str = "C:") -> Dict[str, Any]:
        """Prunes the oldest shadow copy on the specified drive, keeping recent restore points."""
        clean_drive = drive_letter.rstrip("\\")
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        if not cls.is_admin():
            return {"success": False, "error": "Administrator privileges required to prune shadow copies."}

        try:
            cmd = ["vssadmin", "delete", "shadows", f"/for={clean_drive}", "/oldest", "/quiet"]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if proc.returncode == 0:
                return {"success": True, "output": proc.stdout}
            return {"success": False, "error": proc.stderr or proc.stdout}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def delete_all_shadows(cls, drive_letter: str = "C:") -> Dict[str, Any]:
        """Purges all shadow copies on the specified drive, reclaiming maximum space."""
        clean_drive = drive_letter.rstrip("\\")
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        if not cls.is_admin():
            return {"success": False, "error": "Administrator privileges required."}

        try:
            cmd = ["vssadmin", "delete", "shadows", f"/for={clean_drive}", "/all", "/quiet"]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if proc.returncode == 0:
                return {"success": True, "output": proc.stdout}
            return {"success": False, "error": proc.stderr or proc.stdout}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # -------------------------------------------------------------------------
    # 2. Windows Hibernation (hiberfil.sys)
    # -------------------------------------------------------------------------
    @classmethod
    def get_hibernation_info(cls, drive_letter: str = "C:") -> Dict[str, Any]:
        """
        Inspects hiberfil.sys on the OS drive and determines available sleep states.
        """
        clean_drive = drive_letter.rstrip("\\")
        if not clean_drive.endswith(":"):
            clean_drive += ":"

        hiber_path = Path(f"{clean_drive}\\hiberfil.sys")
        file_size = 0
        exists = False
        try:
            if hiber_path.exists():
                file_size = hiber_path.stat().st_size
                exists = True
        except (PermissionError, OSError):
            exists = True
            # Query size via dir /a:h
            try:
                p = subprocess.run(["cmd", "/c", f"dir /a:h {clean_drive}\\hiberfil.sys"], capture_output=True, text=True)
                for line in p.stdout.splitlines():
                    if "hiberfil.sys" in line.lower():
                        parts = line.split()
                        for part in parts:
                            clean_num = part.replace(",", "").replace(".", "")
                            if clean_num.isdigit() and int(clean_num) > 1000000:
                                file_size = int(clean_num)
                                break
            except Exception:
                pass

        return {
            "drive": clean_drive,
            "path": str(hiber_path),
            "exists": exists,
            "size_bytes": file_size,
            "is_admin": cls.is_admin(),
        }

    @classmethod
    def set_hibernation_mode(cls, mode: str) -> Dict[str, Any]:
        """
        Configures Windows Hibernation:
        - 'reduced': Fast Startup only, shrinks hiberfil.sys by ~50% (reclaims 8-16 GB)
        - 'full': Full hibernation support
        - 'off': Completely disables hibernation and deletes hiberfil.sys (reclaims 100% of size)
        """
        if not cls.is_admin():
            return {"success": False, "error": "Administrator privileges required to toggle hibernation."}

        mode = mode.lower()
        try:
            if mode == "off":
                cmd = ["powercfg", "/h", "off"]
            elif mode == "reduced":
                cmd = ["powercfg", "/h", "/type", "reduced"]
            elif mode == "full":
                cmd = ["powercfg", "/h", "/type", "full"]
            else:
                return {"success": False, "error": f"Invalid mode: {mode}"}

            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if proc.returncode == 0:
                return {"success": True, "mode": mode}
            return {"success": False, "error": proc.stderr or proc.stdout}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # -------------------------------------------------------------------------
    # 3. Windows Crash Dumps & WER
    # -------------------------------------------------------------------------
    @classmethod
    def get_wer_crash_dumps_info(cls) -> Dict[str, Any]:
        """Calculates size of Windows Error Reporting and Crash Dumps."""
        paths = []
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            paths.append(Path(local_app) / "CrashDumps")

        prog_data = os.environ.get("ProgramData", r"C:\ProgramData")
        paths.append(Path(prog_data) / "Microsoft" / "Windows" / "WER" / "ReportQueue")
        paths.append(Path(prog_data) / "Microsoft" / "Windows" / "WER" / "ReportArchive")

        total_bytes = 0
        file_count = 0
        valid_paths = []

        for p in paths:
            if p.exists():
                valid_paths.append(str(p))
                try:
                    for root, _, files in os.walk(p):
                        for f in files:
                            fp = os.path.join(root, f)
                            try:
                                total_bytes += os.path.getsize(fp)
                                file_count += 1
                            except Exception:
                                pass
                except Exception:
                    pass

        return {
            "total_bytes": total_bytes,
            "file_count": file_count,
            "directories": valid_paths,
        }

    @classmethod
    def clean_wer_crash_dumps(cls) -> Dict[str, Any]:
        """Purges old Windows Error Reporting crash memory dumps."""
        info = cls.get_wer_crash_dumps_info()
        freed = 0
        deleted_count = 0

        for dir_path in info["directories"]:
            p = Path(dir_path)
            if not p.exists():
                continue
            for entry in p.iterdir():
                try:
                    if entry.is_file():
                        sz = entry.stat().st_size
                        entry.unlink()
                        freed += sz
                        deleted_count += 1
                    elif entry.is_dir():
                        sz = sum(f.stat().st_size for f in entry.glob("**/*") if f.is_file())
                        shutil.rmtree(entry, ignore_errors=True)
                        freed += sz
                        deleted_count += 1
                except Exception:
                    pass

        return {
            "success": True,
            "freed_bytes": freed,
            "deleted_count": deleted_count,
        }

    @staticmethod
    def _parse_size(val: float, unit: str) -> int:
        unit = unit.upper().strip()
        multipliers = {
            "B": 1,
            "KB": 1024,
            "MB": 1024 ** 2,
            "GB": 1024 ** 3,
            "TB": 1024 ** 4,
        }
        return int(val * multipliers.get(unit, 1024 ** 3))
