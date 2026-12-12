"""
Windows Update & WinSxS Component Cleaner Engine
Deep system cleaner leveraging Microsoft DISM (Deployment Image Servicing and Management)
and SoftwareDistribution cleanup to reclaim 5 to 15+ GB of superseded OS updates.
"""

from __future__ import annotations

import os
import re
import sys
import shutil
import ctypes
import logging
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, Callable, List

logger = logging.getLogger(__name__)


def is_admin() -> bool:
    """Checks whether the current process is running with administrative privileges."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


class WinSxSCleaner:
    """
    Manages analysis and cleaning of Windows Update download cache and
    WinSxS (Windows Component Store) superseded packages via DISM.
    """

    SOFTWARE_DIST_DOWNLOAD = os.path.expandvars(r"%SystemRoot%\SoftwareDistribution\Download")
    DELIVERY_OPTIMIZATION = os.path.expandvars(r"%SystemRoot%\SoftwareDistribution\DeliveryOptimization")

    @classmethod
    def get_download_cache_metrics(cls) -> Dict[str, Any]:
        """Calculates size and file count of Windows Update downloaded installer packages."""
        total_size = 0
        file_count = 0
        path = cls.SOFTWARE_DIST_DOWNLOAD

        if os.path.exists(path) and os.path.isdir(path):
            try:
                for root, dirs, files in os.walk(path):
                    for f in files:
                        try:
                            fp = os.path.join(root, f)
                            total_size += os.path.getsize(fp)
                            file_count += 1
                        except (OSError, PermissionError):
                            pass
            except Exception as e:
                logger.warning(f"Error reading SoftwareDistribution cache: {e}")

        # Also check Delivery Optimization if exists
        do_size = 0
        do_count = 0
        if os.path.exists(cls.DELIVERY_OPTIMIZATION):
            try:
                for root, dirs, files in os.walk(cls.DELIVERY_OPTIMIZATION):
                    for f in files:
                        try:
                            fp = os.path.join(root, f)
                            do_size += os.path.getsize(fp)
                            do_count += 1
                        except (OSError, PermissionError):
                            pass
            except Exception:
                pass

        return {
            "software_distribution_path": path,
            "software_distribution_size": total_size,
            "software_distribution_files": file_count,
            "delivery_optimization_size": do_size,
            "delivery_optimization_files": do_count,
            "total_cache_size": total_size + do_size,
            "total_cache_files": file_count + do_count,
        }

    @classmethod
    def analyze_component_store(cls, progress_callback: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
        """
        Executes 'dism.exe /Online /Cleanup-Image /AnalyzeComponentStore' to query
        the official WinSxS component store state.
        """
        res: Dict[str, Any] = {
            "is_admin": is_admin(),
            "component_store_size_str": "Unknown",
            "actual_size_bytes": 0,
            "reclaimable_packages": 0,
            "cleanup_recommended": False,
            "raw_output": "",
            "success": False,
            "error": None,
        }

        # Cache metrics are always readable even in non-admin mode
        cache_metrics = cls.get_download_cache_metrics()
        res.update(cache_metrics)

        if not is_admin():
            res["error"] = "Administrator privileges required to execute DISM analysis."
            return res

        try:
            if progress_callback:
                progress_callback("Analyzing Windows Component Store (DISM)...")

            # Run DISM analysis
            cmd = ["dism.exe", "/Online", "/Cleanup-Image", "/AnalyzeComponentStore"]
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )

            stdout, stderr = proc.communicate(timeout=180)
            res["raw_output"] = stdout
            res["success"] = proc.returncode == 0

            # Parse DISM output
            for line in stdout.splitlines():
                if "Component Store (WinSxS)" in line or "Windows Size of Component Store" in line:
                    match = re.search(r":\s*([\d\.]+\s*(?:GB|MB|KB|Bytes))", line, re.IGNORECASE)
                    if match:
                        res["component_store_size_str"] = match.group(1).strip()
                elif "Reclaimable Packages" in line or "Backups of Superseded Components" in line:
                    match = re.search(r":\s*(\d+)", line)
                    if match:
                        res["reclaimable_packages"] = int(match.group(1))
                elif "Component Store Cleanup Recommended" in line:
                    if "Yes" in line or "True" in line:
                        res["cleanup_recommended"] = True

        except subprocess.TimeoutExpired:
            res["error"] = "DISM analysis timed out (took longer than 180 seconds)."
        except Exception as e:
            res["error"] = str(e)

        return res

    @classmethod
    def clean_software_distribution(cls) -> Dict[str, Any]:
        """
        Safely clears C:\\Windows\\SoftwareDistribution\\Download and Delivery Optimization files.
        """
        reclaimed_bytes = 0
        deleted_count = 0
        failed_count = 0

        target_dirs = [cls.SOFTWARE_DIST_DOWNLOAD, cls.DELIVERY_OPTIMIZATION]

        for base_dir in target_dirs:
            if not os.path.exists(base_dir) or not os.path.isdir(base_dir):
                continue
            for item in os.listdir(base_dir):
                item_path = os.path.join(base_dir, item)
                try:
                    if os.path.isfile(item_path) or os.path.islink(item_path):
                        sz = os.path.getsize(item_path)
                        os.unlink(item_path)
                        reclaimed_bytes += sz
                        deleted_count += 1
                    elif os.path.isdir(item_path):
                        for root, _, files in os.walk(item_path):
                            for f in files:
                                try:
                                    reclaimed_bytes += os.path.getsize(os.path.join(root, f))
                                    deleted_count += 1
                                except (OSError, PermissionError):
                                    pass
                        shutil.rmtree(item_path, ignore_errors=True)
                except Exception as e:
                    logger.debug(f"Could not delete {item_path}: {e}")
                    failed_count += 1

        return {
            "reclaimed_bytes": reclaimed_bytes,
            "deleted_count": deleted_count,
            "failed_count": failed_count,
            "success": True,
        }

    @classmethod
    def clean_winsxs_component_store(
        cls,
        reset_base: bool = True,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Executes DISM Component Store cleanup:
        'dism.exe /Online /Cleanup-Image /StartComponentCleanup [/ResetBase]'
        Streams output in real-time to report progress percentage.
        """
        if not is_admin():
            return {
                "success": False,
                "error": "Administrator privileges required to execute DISM Component Store cleanup. Please launch Windows Drive Space Manager as Administrator.",
            }

        # Step 1: Clean software distribution download cache first
        sd_res = cls.clean_software_distribution()
        reclaimed_cache = sd_res["reclaimed_bytes"]

        cmd = ["dism.exe", "/Online", "/Cleanup-Image", "/StartComponentCleanup"]
        if reset_base:
            cmd.append("/ResetBase")

        if progress_callback:
            progress_callback(5, "Initiating Windows DISM Component Cleanup...")

        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )

            percent_regex = re.compile(r"(\d+(?:\.\d+)?)\s*%")
            output_lines: List[str] = []

            for line in iter(proc.stdout.readline, ""):
                line_str = line.strip()
                if not line_str:
                    continue
                output_lines.append(line_str)
                match = percent_regex.search(line_str)
                if match and progress_callback:
                    pct = int(float(match.group(1)))
                    progress_callback(pct, f"Cleaning Windows Component Store ({pct}%)...")

            proc.stdout.close()
            return_code = proc.wait(timeout=600)

            if progress_callback:
                progress_callback(100, "Component Cleanup Completed!")

            return {
                "success": return_code == 0,
                "return_code": return_code,
                "reclaimed_cache_bytes": reclaimed_cache,
                "output": "\n".join(output_lines),
            }

        except subprocess.TimeoutExpired:
            return {"success": False, "error": "DISM Component Store Cleanup timed out."}
        except Exception as e:
            return {"success": False, "error": str(e)}
