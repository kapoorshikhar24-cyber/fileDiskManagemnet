"""
Windows Drive Space Manager - Desktop Application Entry Point
Launches native Windows 11 PySide6 GUI.
"""

from __future__ import annotations

import sys
import os
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon

from core.config import settings
from core.database import init_db
from apps.desktop.qt_utils import install_global_exception_handlers, shutdown_all_workers
from apps.desktop.windows.main_window import MainWindow


def main():
    # Tell Windows shell to associate this process with its own AppUserModelID
    # so the taskbar icon displays correctly instead of grouping with generic python.exe
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "WindowsDriveManager.DiskIntelligenceEngine.1.0"
            )
        except Exception:
            pass

    # Enable high DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Windows Drive Space Manager")
    app.setOrganizationName("WindowsDriveManager")

    # Set application icon
    res_dir = Path(__file__).resolve().parent / "resources"
    icon_ico = res_dir / "icon.ico"
    icon_png = res_dir / "icon.png"
    icon_target = icon_ico if icon_ico.exists() else icon_png
    if icon_target.exists():
        app.setWindowIcon(QIcon(str(icon_target)))

    # Initialize crash protection and rotating file logging
    install_global_exception_handlers(settings.database_dir)

    # Initialize local SQLite database
    init_db()

    # Apply global Windows 11 Fluent dark theme and palette
    from apps.desktop.themes.fluent import apply_fluent_theme
    apply_fluent_theme(app)

    target_path = None
    for i, arg in enumerate(sys.argv):
        if arg in ("--analyze", "-a") and i + 1 < len(sys.argv):
            target_path = sys.argv[i + 1]
            break

    window = MainWindow()
    if icon_target.exists():
        window.setWindowIcon(QIcon(str(icon_target)))
    window.showMaximized()

    app.aboutToQuit.connect(lambda: shutdown_all_workers(3000))

    if target_path and os.path.exists(target_path):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(200, lambda p=target_path: window.drill_to_folder(p))

    exit_code = app.exec()
    all_stopped = shutdown_all_workers(3000)
    try:
        import logging
        logging.shutdown()
    except Exception:
        pass
    if not all_stopped:
        # Avoid C++ "QThread: Destroyed while thread is still running" abort during GC
        os._exit(exit_code)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
