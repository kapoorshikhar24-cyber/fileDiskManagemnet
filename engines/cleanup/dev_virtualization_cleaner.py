"""
Deep Developer, Virtualization & AI/ML Bloat Cleaner Engine
Detects and reclaims gigabytes from:
1. Docker Desktop & WSL2 virtual hard disks (ext4.vhdx / docker_data.vhdx)
2. Per-project dev environments (node_modules, .venv, Rust target, .NET bin/obj, Gradle, Conda)
3. AI/ML model caches (HuggingFace, Ollama, PyTorch, LM Studio, Whisper)
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import send2trash

from core.datetime_utils import format_bytes
from core.security import SecurityValidator

logger = logging.getLogger(__name__)


def is_admin() -> bool:
    """Returns True if the current process has Windows Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _get_physical_file_size(path: str) -> int:
    """Returns actual on-disk size (handles NTFS sparse/compressed files)."""
    try:
        if os.name == "nt":
            high = ctypes.c_ulong(0)
            low = ctypes.windll.kernel32.GetCompressedFileSizeW(str(path), ctypes.byref(high))
            if low != 0xFFFFFFFF or ctypes.GetLastError() == 0:
                return (high.value << 32) | low
    except Exception:
        pass
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _dir_size_and_mtime(root_path: str) -> Tuple[int, float]:
    """Fast iterative directory size and latest mtime calculator (skips symlinks/junctions)."""
    total_size = 0
    latest_mtime = 0.0
    try:
        latest_mtime = os.stat(root_path, follow_symlinks=False).st_mtime
    except OSError:
        pass

    stack = [root_path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            total_size += st.st_size
                            if st.st_mtime > latest_mtime:
                                latest_mtime = st.st_mtime
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue
    return total_size, latest_mtime


def _age_days_from_mtime(mtime: float) -> int:
    if not mtime or mtime <= 0:
        return 0
    return max(0, int((time.time() - mtime) / 86400.0))


class DevVirtualizationCleaner:
    """Engine for scanning and cleaning Docker/WSL2 VHDXs, Dev environments, and AI/ML model caches."""

    # ------------------------------------------------------------------
    # 1. Docker & WSL2 Virtual Disk (.vhdx) Compactor
    # ------------------------------------------------------------------
    @classmethod
    def scan_wsl_docker_vhdx(cls) -> Dict[str, Any]:
        """Discovers Docker Desktop and WSL2 .vhdx virtual disks and measures their footprint."""
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates: List[Tuple[str, str]] = []  # (label, vhdx_path)
        seen_paths: Set[str] = set()

        def _add_vhdx(label: str, path: str) -> None:
            if not path or not os.path.isfile(path):
                return
            norm = os.path.normcase(os.path.abspath(path))
            if norm in seen_paths:
                return
            seen_paths.add(norm)
            candidates.append((label, os.path.abspath(path)))

        # Docker Desktop WSL2 VHDX locations
        if local_app:
            docker_wsl = os.path.join(local_app, "Docker", "wsl")
            if os.path.isdir(docker_wsl):
                for root, _, files in os.walk(docker_wsl):
                    for fn in files:
                        if fn.lower().endswith(".vhdx"):
                            full = os.path.join(root, fn)
                            tag = "Docker Desktop Data" if "data" in fn.lower() or "data" in root.lower() else "Docker Desktop Distro"
                            _add_vhdx(tag, full)

            # Standard Store-installed WSL2 distros
            pkgs_dir = os.path.join(local_app, "Packages")
            if os.path.isdir(pkgs_dir):
                try:
                    with os.scandir(pkgs_dir) as it:
                        for entry in it:
                            if not entry.is_dir(follow_symlinks=False):
                                continue
                            vhdx = os.path.join(entry.path, "LocalState", "ext4.vhdx")
                            if os.path.isfile(vhdx):
                                distro_label = entry.name.split("_")[0]
                                _add_vhdx(f"WSL2 ({distro_label})", vhdx)
                except OSError:
                    pass

        # Registry Lxss distros (catches custom-imported WSL2 distros on D:\, etc.)
        if os.name == "nt":
            try:
                import winreg
                lxss_key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Lxss",
                )
                idx = 0
                while True:
                    try:
                        sub_name = winreg.EnumKey(lxss_key, idx)
                        idx += 1
                        with winreg.OpenKey(lxss_key, sub_name) as sk:
                            try:
                                base_path, _ = winreg.QueryValueEx(sk, "BasePath")
                                distro_name, _ = winreg.QueryValueEx(sk, "DistributionName")
                                vhdx = os.path.join(str(base_path), "ext4.vhdx")
                                _add_vhdx(f"WSL2 ({distro_name})", vhdx)
                            except FileNotFoundError:
                                continue
                    except OSError:
                        break
                winreg.CloseKey(lxss_key)
            except Exception:
                pass

        items: List[Dict[str, Any]] = []
        total_bytes = 0
        for label, vhdx_path in candidates:
            try:
                st = os.stat(vhdx_path)
                logical = st.st_size
                physical = _get_physical_file_size(vhdx_path)
                total_bytes += physical
                items.append({
                    "name": label,
                    "filename": os.path.basename(vhdx_path),
                    "path": vhdx_path,
                    "logical_bytes": logical,
                    "physical_bytes": physical,
                    "formatted_size": format_bytes(physical),
                    "formatted_logical": format_bytes(logical),
                    "age_days": _age_days_from_mtime(st.st_mtime),
                })
            except OSError:
                continue

        items.sort(key=lambda x: x["physical_bytes"], reverse=True)
        return {
            "items": items,
            "total_bytes": total_bytes,
            "formatted_total": format_bytes(total_bytes),
            "is_admin": is_admin(),
            "has_wsl": bool(shutil.which("wsl")),
            "has_docker": bool(shutil.which("docker")),
        }

    @classmethod
    def run_docker_prune(cls, include_volumes: bool = False) -> Dict[str, Any]:
        """Runs `docker system prune -f` safely to free unused images/containers/cache inside Docker."""
        docker_exe = shutil.which("docker")
        if not docker_exe:
            return {"success": False, "error": "Docker CLI not found in PATH."}

        cmd = [docker_exe, "system", "prune", "-f"]
        if include_volumes:
            cmd.append("--volumes")

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            if proc.returncode != 0:
                return {"success": False, "error": out.strip() or f"Docker exited with code {proc.returncode}"}
            return {"success": True, "output": out.strip()}
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "Docker prune timed out after 3 minutes."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def compact_vhdx(cls, vhdx_path: str) -> Dict[str, Any]:
        """
        Safely shuts down WSL2 (`wsl --shutdown`) and compacts the target .vhdx file
        using Optimize-VHD (Hyper-V) or diskpart `compact vdisk` fallback.
        """
        if not vhdx_path or not os.path.isfile(vhdx_path) or not vhdx_path.lower().endswith(".vhdx"):
            return {"success": False, "error": "Invalid or missing .vhdx file path."}

        if not is_admin():
            return {
                "success": False,
                "error": "Compacting .vhdx virtual disks requires Administrator privileges. Please relaunch as Administrator.",
            }

        before_bytes = _get_physical_file_size(vhdx_path)

        # 1. Shut down WSL2 so no process holds a lock on ext4.vhdx / docker_data.vhdx
        wsl_exe = shutil.which("wsl")
        if wsl_exe:
            try:
                subprocess.run([wsl_exe, "--shutdown"], capture_output=True, text=True, timeout=30)
                time.sleep(1.5)
            except Exception as e:
                logger.warning("wsl --shutdown notice: %s", e)

        # 2. Try PowerShell Optimize-VHD first (fastest, native Hyper-V cmdlet)
        escaped = vhdx_path.replace("'", "''")
        ps_cmd = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"Optimize-VHD -Path '{escaped}' -Mode Full",
        ]
        try:
            proc = subprocess.run(ps_cmd, capture_output=True, text=True, timeout=300)
            if proc.returncode == 0:
                after_bytes = _get_physical_file_size(vhdx_path)
                reclaimed = max(0, before_bytes - after_bytes)
                return {
                    "success": True,
                    "method": "Optimize-VHD",
                    "before_bytes": before_bytes,
                    "after_bytes": after_bytes,
                    "reclaimed_bytes": reclaimed,
                    "formatted_reclaimed": format_bytes(reclaimed),
                }
        except Exception:
            pass

        # 3. Fallback: diskpart compact vdisk (works on all Windows editions without Hyper-V module)
        script_path = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
                script_path = tf.name
                tf.write(f'select vdisk file="{vhdx_path}"\n')
                tf.write("attach vdisk readonly\n")
                tf.write("compact vdisk\n")
                tf.write("detach vdisk\n")
                tf.write("exit\n")

            dp_proc = subprocess.run(
                ["diskpart", "/s", script_path],
                capture_output=True,
                text=True,
                timeout=360,
            )
            if dp_proc.returncode != 0:
                return {
                    "success": False,
                    "error": (dp_proc.stderr or dp_proc.stdout or "diskpart compact failed").strip(),
                }

            after_bytes = _get_physical_file_size(vhdx_path)
            reclaimed = max(0, before_bytes - after_bytes)
            return {
                "success": True,
                "method": "diskpart",
                "before_bytes": before_bytes,
                "after_bytes": after_bytes,
                "reclaimed_bytes": reclaimed,
                "formatted_reclaimed": format_bytes(reclaimed),
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "VHDX compaction timed out."}
        except Exception as e:
            return {"success": False, "error": str(e)}
        finally:
            if script_path and os.path.exists(script_path):
                try:
                    os.remove(script_path)
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # 2. Dev Environment & Package Store Inspector
    # ------------------------------------------------------------------
    @classmethod
    def get_default_dev_roots(cls) -> List[str]:
        """Returns existing common developer project root folders."""
        home = Path.home()
        candidates = [
            home / "Projects",
            home / "Code",
            home / "source",
            home / "dev",
            home / "workspace",
            home / "Desktop",
            home / "Documents",
            Path(r"C:\storage\Code"),
            Path(r"C:\dev"),
            Path(r"C:\projects"),
        ]
        roots: List[str] = []
        seen: Set[str] = set()
        for c in candidates:
            try:
                if c.exists() and c.is_dir():
                    norm = os.path.normcase(os.path.abspath(str(c)))
                    if norm not in seen:
                        seen.add(norm)
                        roots.append(os.path.abspath(str(c)))
            except OSError:
                continue
        return roots

    @classmethod
    def scan_dev_environments(
        cls,
        search_roots: Optional[List[str]] = None,
        max_depth: int = 5,
        include_global_caches: bool = True,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Scans project directories for per-project bloat (node_modules, .venv, Rust target,
        .NET bin/obj, .gradle, .next) and global package stores (Gradle, Cargo, NuGet, Conda, pnpm/Yarn).
        """
        roots = search_roots if search_roots is not None else cls.get_default_dev_roots()
        items: List[Dict[str, Any]] = []
        seen_paths: Set[str] = set()

        def _record(name: str, category: str, path: str, size_b: int, mtime: float, is_global: bool = False) -> None:
            norm = os.path.normcase(os.path.abspath(path))
            if norm in seen_paths or size_b <= 0:
                return
            seen_paths.add(norm)
            items.append({
                "project_name": name,
                "category": category,
                "path": os.path.abspath(path),
                "size_bytes": size_b,
                "formatted_size": format_bytes(size_b),
                "age_days": _age_days_from_mtime(mtime),
                "is_global_cache": is_global,
            })

        # A. Per-project bloat crawler (non-recursive inside matched bloat dirs)
        skip_dirs = {"$recycle.bin", "system volume information", ".git", ".hg", ".svn", "windows", "program files", "program files (x86)"}

        for root in roots:
            if not root or not os.path.isdir(root):
                continue
            if progress_cb:
                progress_cb(f"Scanning {root}...")

            stack: List[Tuple[str, int]] = [(os.path.abspath(root), 0)]
            while stack:
                cur_dir, depth = stack.pop()
                if depth > max_depth or SecurityValidator.is_protected_directory(cur_dir):
                    continue

                try:
                    entries = list(os.scandir(cur_dir))
                except OSError:
                    continue

                sibling_names = {e.name.lower() for e in entries}
                has_cargo = "cargo.toml" in sibling_names
                has_dotnet = any(n.endswith((".csproj", ".fsproj", ".vbproj")) for n in sibling_names)
                project_label = os.path.basename(cur_dir) or cur_dir

                for entry in entries:
                    try:
                        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                            continue
                        lname = entry.name.lower()
                        if lname in skip_dirs:
                            continue

                        matched_cat: Optional[str] = None
                        if lname == "node_modules":
                            matched_cat = "Node.js (node_modules)"
                        elif lname in (".venv", "venv", ".conda"):
                            matched_cat = "Python VirtualEnv"
                        elif lname == ".gradle":
                            matched_cat = "Gradle Project Cache"
                        elif lname in (".next", ".nuxt", ".svelte-kit", ".parcel-cache"):
                            matched_cat = "Frontend Build Cache"
                        elif lname == "target" and has_cargo:
                            matched_cat = "Rust Build (target)"
                        elif lname in ("bin", "obj") and has_dotnet:
                            matched_cat = ".NET Build (bin/obj)"
                        elif lname == "__pycache__":
                            sz, mt = _dir_size_and_mtime(entry.path)
                            if sz >= 5 * 1024 * 1024:
                                _record(project_label, "Python __pycache__", entry.path, sz, mt)
                            continue

                        if matched_cat:
                            sz, mt = _dir_size_and_mtime(entry.path)
                            if sz >= 1024 * 1024:  # >= 1 MB
                                _record(project_label, matched_cat, entry.path, sz, mt)
                            continue  # Do not recurse inside matched bloat directory

                        if depth + 1 <= max_depth:
                            stack.append((entry.path, depth + 1))
                    except OSError:
                        continue

        # B. Global Developer Package Stores
        if include_global_caches:
            home = Path.home()
            local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
            global_stores = [
                ("Gradle Global Caches", "Global Package Store", home / ".gradle" / "caches"),
                ("Rust Cargo Registry", "Global Package Store", home / ".cargo" / "registry" / "cache"),
                (".NET NuGet Packages", "Global Package Store", home / ".nuget" / "packages"),
                ("Miniconda Packages", "Conda Package Cache", home / "miniconda3" / "pkgs"),
                ("Anaconda Packages", "Conda Package Cache", home / "anaconda3" / "pkgs"),
                ("Miniconda Local Packages", "Conda Package Cache", local_app / "miniconda3" / "pkgs"),
                ("pnpm Global Store", "Global Package Store", local_app / "pnpm" / "store"),
                ("Yarn Global Cache", "Global Package Store", local_app / "Yarn" / "Cache"),
                ("Maven Repository (.m2)", "Global Package Store", home / ".m2" / "repository"),
            ]
            for label, cat, path_obj in global_stores:
                if path_obj.exists() and path_obj.is_dir():
                    if progress_cb:
                        progress_cb(f"Measuring {label}...")
                    sz, mt = _dir_size_and_mtime(str(path_obj))
                    if sz >= 5 * 1024 * 1024:
                        _record(label, cat, str(path_obj), sz, mt, is_global=True)

        items.sort(key=lambda x: x["size_bytes"], reverse=True)
        return items

    # ------------------------------------------------------------------
    # 3. AI/ML Model & HuggingFace / Ollama Cache Manager
    # ------------------------------------------------------------------
    @classmethod
    def scan_ai_ml_models(cls) -> List[Dict[str, Any]]:
        """
        Inspects HuggingFace, Ollama, PyTorch, LM Studio, and Whisper caches
        so users can inspect and delete individual multi-GB model weights.
        """
        home = Path.home()
        local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
        items: List[Dict[str, Any]] = []
        seen_paths: Set[str] = set()

        def _add_item(name: str, framework: str, path: str, size_b: int, mtime: float) -> None:
            norm = os.path.normcase(os.path.abspath(path))
            if norm in seen_paths or size_b <= 0:
                return
            seen_paths.add(norm)
            items.append({
                "model_name": name,
                "framework": framework,
                "path": os.path.abspath(path),
                "size_bytes": size_b,
                "formatted_size": format_bytes(size_b),
                "age_days": _age_days_from_mtime(mtime),
            })

        # 1. HuggingFace Hub (models--org--name / datasets--org--name)
        hf_roots = [home / ".cache" / "huggingface" / "hub"]
        if os.environ.get("HF_HOME"):
            hf_roots.append(Path(os.environ["HF_HOME"]) / "hub")
        for hf_hub in hf_roots:
            if not hf_hub.is_dir():
                continue
            try:
                with os.scandir(hf_hub) as it:
                    for entry in it:
                        if entry.is_dir(follow_symlinks=False) and (
                            entry.name.startswith("models--") or entry.name.startswith("datasets--")
                        ):
                            parts = entry.name.split("--")
                            display = "/".join(parts[1:]) if len(parts) > 1 else entry.name
                            sz, mt = _dir_size_and_mtime(entry.path)
                            if sz >= 1024 * 1024:
                                _add_item(display, "HuggingFace", entry.path, sz, mt)
            except OSError:
                pass

        # 2. Ollama Models (resolve manifests to blob sizes, or fall back to large blobs)
        ollama_roots = [home / ".ollama" / "models"]
        if os.environ.get("OLLAMA_MODELS"):
            ollama_roots.append(Path(os.environ["OLLAMA_MODELS"]))
        for o_root in ollama_roots:
            if not o_root.is_dir():
                continue
            blobs_dir = o_root / "blobs"
            manifests_dir = o_root / "manifests"
            referenced_blobs: Set[str] = set()

            if manifests_dir.is_dir():
                for root, _, files in os.walk(manifests_dir):
                    for fn in files:
                        m_path = os.path.join(root, fn)
                        try:
                            with open(m_path, "r", encoding="utf-8") as mf:
                                data = json.load(mf)
                            rel = os.path.relpath(m_path, manifests_dir).replace("\\", "/")
                            # Shorten registry.ollama.ai/library/llama3/latest -> llama3:latest
                            parts = rel.split("/")
                            if len(parts) >= 2:
                                model_label = f"{parts[-2]}:{parts[-1]}"
                            else:
                                model_label = rel

                            model_size = 0
                            latest_mt = os.stat(m_path).st_mtime
                            largest_blob_path = m_path
                            largest_blob_sz = 0
                            for layer in data.get("layers", []):
                                digest = layer.get("digest", "")
                                if digest:
                                    blob_fn = digest.replace(":", "-")
                                    blob_p = blobs_dir / blob_fn
                                    referenced_blobs.add(os.path.normcase(str(blob_p)))
                                    if blob_p.is_file():
                                        st = blob_p.stat()
                                        model_size += st.st_size
                                        if st.st_mtime > latest_mt:
                                            latest_mt = st.st_mtime
                                        if st.st_size > largest_blob_sz:
                                            largest_blob_sz = st.st_size
                                            largest_blob_path = str(blob_p)
                            if model_size >= 1024 * 1024:
                                _add_item(model_label, "Ollama", largest_blob_path, model_size, latest_mt)
                        except Exception:
                            continue

            # Unreferenced or standalone large Ollama blobs
            if blobs_dir.is_dir():
                try:
                    with os.scandir(blobs_dir) as it:
                        for entry in it:
                            if entry.is_file(follow_symlinks=False):
                                norm_b = os.path.normcase(os.path.abspath(entry.path))
                                if norm_b in referenced_blobs:
                                    continue
                                st = entry.stat(follow_symlinks=False)
                                if st.st_size >= 50 * 1024 * 1024:
                                    _add_item(f"Ollama Blob ({entry.name[:18]}...)", "Ollama", entry.path, st.st_size, st.st_mtime)
                except OSError:
                    pass

        # 3. PyTorch / Torchvision checkpoints
        torch_roots = [home / ".cache" / "torch" / "hub" / "checkpoints"]
        if os.environ.get("TORCH_HOME"):
            torch_roots.append(Path(os.environ["TORCH_HOME"]) / "hub" / "checkpoints")
        for t_dir in torch_roots:
            if t_dir.is_dir():
                try:
                    with os.scandir(t_dir) as it:
                        for entry in it:
                            if entry.is_file(follow_symlinks=False):
                                st = entry.stat(follow_symlinks=False)
                                if st.st_size >= 1024 * 1024:
                                    _add_item(entry.name, "PyTorch", entry.path, st.st_size, st.st_mtime)
                except OSError:
                    pass

        # 4. LM Studio & Whisper model weights
        lm_models = home / ".cache" / "lm-studio" / "models"
        if lm_models.is_dir():
            for root, _, files in os.walk(lm_models):
                for fn in files:
                    if fn.lower().endswith((".gguf", ".safetensors", ".bin")):
                        full = os.path.join(root, fn)
                        try:
                            st = os.stat(full)
                            if st.st_size >= 10 * 1024 * 1024:
                                _add_item(fn, "LM Studio", full, st.st_size, st.st_mtime)
                        except OSError:
                            continue

        whisper_dir = home / ".cache" / "whisper"
        if whisper_dir.is_dir():
            try:
                with os.scandir(whisper_dir) as it:
                    for entry in it:
                        if entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if st.st_size >= 1024 * 1024:
                                _add_item(entry.name, "Whisper", entry.path, st.st_size, st.st_mtime)
            except OSError:
                pass

        # 5. Python pip / uv Wheel Caches
        for label, fw, c_dir in [
            ("pip Wheel & HTTP Cache", "pip Cache", local_app / "pip" / "Cache"),
            ("uv Package Cache", "uv Cache", local_app / "uv" / "cache"),
        ]:
            if c_dir.is_dir():
                sz, mt = _dir_size_and_mtime(str(c_dir))
                if sz >= 10 * 1024 * 1024:
                    _add_item(label, fw, str(c_dir), sz, mt)

        items.sort(key=lambda x: x["size_bytes"], reverse=True)
        return items

    # ------------------------------------------------------------------
    # 4. Safe Deletion / Recycle Bin Helper
    # ------------------------------------------------------------------
    @classmethod
    def delete_target(cls, target_path: str, use_recycle_bin: bool = True) -> Dict[str, Any]:
        """Safely moves a file or directory to the Windows Recycle Bin (or deletes permanently)."""
        if not target_path or not os.path.exists(target_path):
            return {"success": False, "error": "Target path no longer exists.", "reclaimed_bytes": 0}

        norm = os.path.normcase(os.path.abspath(target_path))
        home_norm = os.path.normcase(os.path.abspath(str(Path.home())))
        if norm == home_norm or len(norm) <= 3:
            return {"success": False, "error": "Refusing to delete drive root or user home directory.", "reclaimed_bytes": 0}

        is_prot, reason = SecurityValidator.is_protected_path(target_path)
        if is_prot:
            return {"success": False, "error": f"Protected path denied: {reason}", "reclaimed_bytes": 0}

        if os.path.isdir(target_path):
            size_b, _ = _dir_size_and_mtime(target_path)
        else:
            try:
                size_b = os.path.getsize(target_path)
            except OSError:
                size_b = 0

        try:
            if use_recycle_bin:
                send2trash.send2trash(os.path.normpath(target_path))
            else:
                if os.path.isdir(target_path):
                    shutil.rmtree(target_path)
                else:
                    os.remove(target_path)
            return {"success": True, "reclaimed_bytes": size_b, "formatted_reclaimed": format_bytes(size_b)}
        except Exception as e:
            return {"success": False, "error": str(e), "reclaimed_bytes": 0}
