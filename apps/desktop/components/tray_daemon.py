"""
System Tray Daemon & Low Disk Space Notification Monitor
Provides background monitoring of fixed storage volumes and triggers Windows
toast alerts when free disk space falls below critical thresholds.
"""

from __future__ import annotations

import sys
import psutil
import logging
from typing import Optional, Callable
from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont
from PySide6.QtCore import QObject, QTimer, Qt

from apps.desktop.components.drive_card import format_bytes

logger = logging.getLogger(__name__)


def create_tray_pixmap() -> QPixmap:
    """Generates a high-contrast dark fluent disk icon for the system tray."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    # Disk chassis
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#0078d4"))
    painter.drawRoundedRect(2, 6, 28, 20, 4, 4)

    # Status LED
    painter.setBrush(QColor("#00e676"))
    painter.drawEllipse(22, 10, 4, 4)

    # Drive slot
    painter.setBrush(QColor("#1e1e24"))
    painter.drawRoundedRect(6, 18, 20, 4, 2, 2)
    painter.end()
    return pixmap


class SystemTrayDaemon(QObject):
    """Monitors storage thresholds in the background and surfaces native Windows notifications."""

    def __init__(
        self,
        on_open_app: Callable[[], None],
        on_quick_clean: Callable[[], None],
        on_growth_tracker: Callable[[], None],
        parent=None,
    ):
        super().__init__(parent)
        self.on_open_app = on_open_app
        self.on_quick_clean = on_quick_clean
        self.on_growth_tracker = on_growth_tracker

        self.threshold_pct: float = 15.0  # Alert when <15% free
        self.threshold_bytes: int = 12 * 1024 * 1024 * 1024  # Or <12 GB free
        self._last_alerted_drive: str = ""

        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(QIcon(create_tray_pixmap()))
        self.tray_icon.setToolTip("Windows Drive Space Manager - Storage Monitor Active")

        # Context Menu
        menu = QMenu()
        open_act = menu.addAction("📊 Open Drive Space Manager")
        open_act.triggered.connect(self.on_open_app)

        clean_act = menu.addAction("⚡ 1-Click Quick Clean")
        clean_act.triggered.connect(self.on_quick_clean)

        growth_act = menu.addAction("📈 Storage Growth Tracker")
        growth_act.triggered.connect(self.on_growth_tracker)

        menu.addSeparator()
        exit_act = menu.addAction("❌ Exit Application")
        exit_act.triggered.connect(QApplication.instance().quit)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.messageClicked.connect(self.on_quick_clean)
        self.tray_icon.show()

        # Monitoring Timer (checks every 60 seconds)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setInterval(60000)
        self.monitor_timer.timeout.connect(self.check_storage_thresholds)
        self.monitor_timer.start()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.on_open_app()

    def check_storage_thresholds(self):
        """Scans all fixed disk partitions and fires toast balloon if space is low."""
        try:
            for part in psutil.disk_partitions(all=False):
                if "fixed" not in part.opts.lower() and sys.platform == "win32" and not part.device.endswith(":\\"):
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    free_pct = (usage.free / max(1, usage.total)) * 100.0
                    free_b = usage.free

                    if free_pct < self.threshold_pct or free_b < self.threshold_bytes:
                        if self._last_alerted_drive != part.mountpoint:
                            self._last_alerted_drive = part.mountpoint
                            self.tray_icon.showMessage(
                                "⚠️ Low Disk Space Warning",
                                f"Drive {part.mountpoint} has only {format_bytes(free_b)} ({free_pct:.1f}% free) remaining!\n"
                                f"Click here to sweep caches and reclaim space.",
                                QSystemTrayIcon.Warning,
                                7000,
                            )
                        break
                    else:
                        if self._last_alerted_drive == part.mountpoint:
                            self._last_alerted_drive = ""
                except (PermissionError, OSError):
                    pass
        except Exception as e:
            logger.debug(f"Error checking storage thresholds: {e}")
