"""
Windows Application Builder
Compiles Windows Drive Space Manager into a native Windows executable using PyInstaller.
"""

from __future__ import annotations

import os
import sys
import shutil
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

def build_app(onefile: bool = False):
    print("=" * 70)
    print("  Windows Drive Space Manager - Standalone Executable Builder")
    print("=" * 70)

    # 0. Terminate any running instances of the app to release file locks
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/IM", "WindowsDriveSpaceManager.exe"], capture_output=True)
    except Exception:
        pass

    # 1. Ensure icons exist
    ico_path = PROJECT_ROOT / "apps" / "desktop" / "resources" / "icon.ico"
    png_path = PROJECT_ROOT / "apps" / "desktop" / "resources" / "icon.png"
    if not ico_path.exists():
        print("[*] Generating application icons...")
        from scripts.generate_icon import create_app_icon
        create_app_icon(ico_path, png_path)

    # 2. Check web frontend dist
    dist_dir = PROJECT_ROOT / "apps" / "web" / "frontend" / "dist"
    if not dist_dir.exists():
        print("[!] Web frontend dist not found. Building with npm...")
        frontend_dir = PROJECT_ROOT / "apps" / "web" / "frontend"
        try:
            subprocess.run(["npm", "run", "build"], cwd=str(frontend_dir), check=True, shell=True)
        except Exception as e:
            print(f"[WARN] Failed to build web frontend dist: {e}. Proceeding without web bundle.")

    # 3. Assemble PyInstaller arguments
    entry_point = PROJECT_ROOT / "run_desktop.py"
    output_name = "WindowsDriveSpaceManager"

    datas = [
        f"{PROJECT_ROOT / 'apps' / 'desktop' / 'resources'}{os.pathsep}apps/desktop/resources",
        f"{PROJECT_ROOT / 'apps' / 'desktop' / 'themes'}{os.pathsep}apps/desktop/themes",
    ]
    if dist_dir.exists():
        datas.append(f"{dist_dir}{os.pathsep}apps/web/frontend/dist")

    hidden_imports = [
        "apps",
        "apps.desktop",
        "apps.desktop.main",
        "apps.desktop.windows",
        "apps.desktop.windows.main_window",
        "apps.desktop.components",
        "apps.desktop.components.drive_card",
        "apps.desktop.components.treemap_widget",
        "apps.desktop.components.storage_donut",
        "apps.desktop.components.winsxs_widget",
        "apps.desktop.components.similar_photos_widget",
        "apps.desktop.components.apps_footprint_widget",
        "apps.desktop.components.vss_hiber_widget",
        "apps.desktop.components.cold_storage_widget",
        "apps.desktop.components.orphaned_appdata_widget",
        "apps.desktop.dialogs",
        "apps.desktop.dialogs.cleanup_dialog",
        "apps.desktop.dialogs.compression_dialog",
        "apps.desktop.dialogs.growth_tracker_dialog",
        "apps.desktop.dialogs.similar_photo_dialog",
        "apps.desktop.dialogs.autopilot_dialog",
        "apps.desktop.dialogs.disk_benchmark_dialog",
        "apps.desktop.dialogs.reconcile_dialog",
        "apps.desktop.components.tray_daemon",
        "apps.desktop.themes",
        "apps.desktop.themes.fluent",
        "core",
        "core.config",
        "core.database",
        "core.datetime_utils",
        "core.events",
        "core.exceptions",
        "core.security",
        "core.shell_integration",
        "models",
        "models.drive",
        "models.file",
        "models.folder",
        "models.scan",
        "models.duplicate",
        "models.cleanup",
        "models.analytics",
        "models.automation",
        "models.recommendation",
        "repositories",
        "repositories.drive_repository",
        "repositories.file_repository",
        "repositories.folder_repository",
        "repositories.scan_repository",
        "repositories.duplicate_repository",
        "repositories.cleanup_repository",
        "repositories.recommendation_repository",
        "services",
        "services.drive_service",
        "services.scan_service",
        "services.analytics_service",
        "services.cleanup_service",
        "services.automation_service",
        "services.autopilot_service",
        "engines",
        "engines.drive_discovery",
        "engines.drive_discovery.detector",
        "engines.drive_health",
        "engines.drive_health.health_monitor",
        "engines.drive_health.disk_benchmark",
        "engines.scanner",
        "engines.scanner.scanner",
        "engines.scanner.usn_journal_scanner",
        "engines.duplicate_detector",
        "engines.duplicate_detector.detector",
        "engines.duplicate_detector.similar_photo_finder",
        "engines.duplicate_detector.hardlink_deduplicator",
        "engines.large_file_finder",
        "engines.large_file_finder.finder",
        "engines.folder_analyzer",
        "engines.folder_analyzer.analyzer",
        "engines.storage_analytics",
        "engines.storage_analytics.analytics",
        "engines.storage_analytics.growth_tracker",
        "engines.storage_analytics.app_footprint_inspector",
        "engines.storage_analytics.report_exporter",
        "engines.storage_analytics.cold_storage_analyzer",
        "engines.recommendation",
        "engines.recommendation.engine",
        "engines.cleanup",
        "engines.cleanup.cleanup_manager",
        "engines.cleanup.sweeper_engine",
        "engines.cleanup.winsxs_cleaner",
        "engines.cleanup.vss_hiber_manager",
        "engines.cleanup.orphaned_appdata_cleaner",
        "engines.compression",
        "engines.compression.ntfs_compressor",
        "engines.storage_analytics.growth_tracker",
        "engines.watcher",
        "engines.watcher.file_watcher",
        "engines.watcher.record_updater",
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "sqlalchemy",
        "sqlalchemy.dialects.sqlite",
        "sqlite3",
        "win32api",
        "win32con",
        "win32file",
        "win32gui",
        "win32process",
        "win32com",
        "win32com.client",
        "psutil",
        "send2trash",
        "watchdog",
        "watchdog.observers",
        "watchdog.observers.read_directory_changes",
        "apscheduler",
        "apscheduler.schedulers.background",
        "fastapi",
        "uvicorn",
        "anyio",
        "pydantic",
        "PIL",
        "PIL.Image",
        "PIL.PngImagePlugin",
        "PIL.JpegImagePlugin",
        "PIL.WebPImagePlugin",
        "PIL.BmpImagePlugin",
        "PIL.TiffImagePlugin",
    ]

    excludes = [
        "numpy",
        "scipy",
        "matplotlib",
        "tkinter",
        "_tkinter",
        "tcl",
        "tk",
        "cryptography",
        "IPython",
        "ipywidgets",
        "pytest",
        "unittest",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.QtPdf",
        "PySide6.QtMultimedia",
        "PySide6.QtSpatialAudio",
        "PySide6.QtDesigner",
        "PySide6.QtTest",
        "PySide6.QtOpenGL",
        "PySide6.QtSql",
        "PySide6.QtXml",
    ]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--name", output_name,
        "--noconsole",
        "--windowed",
        "--clean",
        "--noconfirm",
    ]

    for ex in excludes:
        cmd.extend(["--exclude-module", ex])

    if onefile:
        cmd.append("--onefile")
    else:
        cmd.append("--onedir")

    if ico_path.exists():
        cmd.extend(["--icon", str(ico_path)])

    for d in datas:
        cmd.extend(["--add-data", d])

    for hi in hidden_imports:
        cmd.extend(["--hidden-import", hi])

    cmd.extend(["--collect-all", "PIL"])

    cmd.extend(["--paths", str(PROJECT_ROOT)])
    cmd.append(str(entry_point))

    print(f"[*] Executing PyInstaller command...")
    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT))

    if result.returncode == 0:
        # Reclaim temporary build space immediately
        build_dir = PROJECT_ROOT / "build"
        if build_dir.exists():
            try:
                shutil.rmtree(build_dir, ignore_errors=True)
                print("[*] Reclaimed temporary build folder space (~75 MB saved).")
            except Exception:
                pass

        # Post-process: strip heavy unused fallback dlls (e.g. 20MB software opengl)
        dist_folder = PROJECT_ROOT / "dist" / output_name
        if not onefile and dist_folder.exists():
            sw_gl = dist_folder / "_internal" / "PySide6" / "opengl32sw.dll"
            if sw_gl.exists():
                try:
                    sw_gl.unlink()
                    print("[*] Removed 20MB software OpenGL fallback library (DirectX hardware used).")
                except Exception:
                    pass

        print("\n" + "=" * 70)
        print("  BUILD SUCCESSFUL!")
        print("=" * 70)
        if onefile:
            exe_path = PROJECT_ROOT / "dist" / f"{output_name}.exe"
            print(f"Standalone Executable: {exe_path}")
        else:
            print(f"Application Directory: {dist_folder}")
            print(f"Executable: {dist_folder / f'{output_name}.exe'}")
        print("=" * 70)
    else:
        print(f"\n[!] Build failed with exit code: {result.returncode}")
        sys.exit(result.returncode)

if __name__ == "__main__":
    is_onefile = "--onefile" in sys.argv
    build_app(onefile=is_onefile)

