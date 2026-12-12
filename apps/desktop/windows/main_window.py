"""
Windows Drive Space Manager - Desktop Main Window (PySide6)
High-performance native Windows 11 storage management and disk intelligence platform.
"""

from __future__ import annotations

import os
import sys
import subprocess
from typing import Optional, List, Dict, Any, Callable
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget,
    QPushButton, QLabel, QFrame, QProgressBar, QTableWidget,
    QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox, QComboBox,
    QLineEdit, QButtonGroup, QMenu, QApplication, QSplitter, QStatusBar,
    QTabWidget, QScrollArea
)
from PySide6.QtCore import Qt, QThread, Signal, Slot, QTimer
from PySide6.QtGui import QIcon, QFont, QAction, QCursor, QKeySequence, QShortcut, QColor

from apps.desktop.themes.fluent import DARK_THEME, apply_fluent_theme, enable_dark_title_bar, wrap_text_smart
from apps.desktop.qt_utils import start_worker, shutdown_all_workers
from apps.desktop.components.drive_card import DriveCard, format_bytes
from apps.desktop.components.treemap_widget import TreemapWidget
from apps.desktop.components.storage_donut import StorageDonutWidget
from apps.desktop.components.winsxs_widget import WinSxSWidget
from apps.desktop.components.similar_photos_widget import SimilarPhotosWidget
from apps.desktop.components.apps_footprint_widget import AppsFootprintWidget
from apps.desktop.components.vss_hiber_widget import VssHiberWidget
from apps.desktop.components.cold_storage_widget import ColdStorageWidget
from apps.desktop.components.orphaned_appdata_widget import OrphanedAppDataWidget
from apps.desktop.components.dev_bloat_widget import DevBloatWidget
from apps.desktop.components.driver_cleaner_widget import DriverCleanerWidget
from apps.desktop.components.onedrive_widget import OneDriveWidget
from apps.desktop.dialogs.disk_benchmark_dialog import DiskBenchmarkDialog
from apps.desktop.dialogs.reconcile_dialog import RecordReconcileDialog
from engines.duplicate_detector.hardlink_deduplicator import HardlinkDeduplicator
from engines.scanner.usn_journal_scanner import UsnJournalScanner
from apps.desktop.dialogs.cleanup_dialog import CleanupApprovalDialog
from apps.desktop.dialogs.compression_dialog import CompressionDialog
from apps.desktop.dialogs.autopilot_dialog import AutoPilotDialog
from apps.desktop.components.tray_daemon import SystemTrayDaemon
from apps.desktop.dialogs.growth_tracker_dialog import GrowthTrackerDialog
from engines.storage_analytics.report_exporter import ReportExporter
from core.shell_integration import ShellIntegration
from services.drive_service import DriveService
from services.scan_service import ScanService
from services.analytics_service import AnalyticsService
from services.cleanup_service import CleanupService
from services.automation_service import AutomationService
from core.events import event_bus, ScanProgressEvent


def reveal_in_explorer(path: str):
    """Reveals the given file in Windows File Explorer, selecting it."""
    if not path:
        return
    clean_path = os.path.abspath(path.strip())
    try:
        if os.path.exists(clean_path):
            subprocess.Popen(f'explorer.exe /select,"{clean_path}"')
        else:
            parent = os.path.dirname(clean_path)
            if os.path.exists(parent):
                subprocess.Popen(f'explorer.exe "{parent}"')
    except Exception as e:
        print(f"Error revealing in explorer: {e}")


class NumericTableWidgetItem(QTableWidgetItem):
    """Custom table widget item that enables accurate numerical sorting."""
    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class GenericTaskWorker(QThread):
    """Background worker for non-blocking analysis operations (duplicates, recommendations)."""
    task_finished = Signal(object)
    task_failed = Signal(str)

    def __init__(self, task_fn: Callable, *args, **kwargs):
        super().__init__()
        self.task_fn = task_fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            result = self.task_fn(*self.args, **self.kwargs)
            self.task_finished.emit(result)
        except Exception as e:
            self.task_failed.emit(str(e))


class ScanWorker(QThread):
    progress_updated = Signal(dict)
    scan_finished = Signal(dict)

    def __init__(self, target_path: str, scan_type: str = "FULL"):
        super().__init__()
        self.target_path = target_path
        self.scan_type = scan_type
        self.session_id: Optional[int] = None

    def run(self):
        def on_event(evt: ScanProgressEvent):
            if evt.scan_id == self.session_id and not self.isInterruptionRequested():
                try:
                    self.progress_updated.emit({
                        "files": evt.files_processed,
                        "folders": evt.folders_scanned,
                        "bytes": evt.total_bytes_scanned,
                        "errors": evt.access_errors,
                        "percent": evt.percentage,
                        "folder": evt.current_folder,
                        "status": evt.status,
                        "completed": evt.is_completed,
                    })
                except RuntimeError:
                    pass

        event_bus.subscribe(on_event)
        try:
            self.session_id = ScanService.start_scan(self.target_path, scan_type=self.scan_type)
            while not self.isInterruptionRequested():
                self.msleep(200)
                status = ScanService.get_scan_status(self.session_id)
                if status and status["status"] in ["COMPLETED", "CANCELLED", "FAILED"]:
                    self.scan_finished.emit(status)
                    break
        except Exception as e:
            self.scan_finished.emit({"status": "FAILED", "error": str(e), "total_files": 0, "total_bytes": 0})
        finally:
            event_bus.unsubscribe(on_event)

    def cancel(self):
        if self.session_id:
            ScanService.cancel_scan(self.session_id)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Windows Drive Space Manager")
        self.resize(1200, 800)
        app_inst = QApplication.instance()
        if app_inst:
            apply_fluent_theme(app_inst)
        self.setStyleSheet(DARK_THEME)
        self.setAcceptDrops(True)
        enable_dark_title_bar(self)

        self.current_scan_worker: Optional[ScanWorker] = None
        self.current_task_worker: Optional[GenericTaskWorker] = None
        self.active_drives: List[Dict[str, Any]] = []
        self._loaded_pages: set[int] = set()
        self._page_workers: Dict[int, GenericTaskWorker] = {}

        # Large Files state
        self._current_lf_tier: str = "small"
        self._current_lf_category: str = "All"
        self._raw_lf_items: List[Dict[str, Any]] = []

        # Duplicate Finder state
        self._raw_duplicates: List[Dict[str, Any]] = []
        self._filtered_duplicates: List[Dict[str, Any]] = []
        self._selected_dup_group: Optional[Dict[str, Any]] = None

        # Cleanup state
        self._raw_recommendations: List[Dict[str, Any]] = []

        # Start background automation and live file watcher asynchronously so UI launches independently
        self._init_ui()
        self._init_shortcuts()
        self._init_debouncers()
        self._init_tray_daemon()

        # Instant zero-blocking launch: window appears in <50ms, data & watcher load asynchronously
        QTimer.singleShot(15, self._async_initial_load)
        QTimer.singleShot(250, self._start_automation_async)

    def _start_automation_async(self):
        """Starts background scheduler & file watcher without blocking the GUI thread."""
        def _boot():
            try:
                AutomationService.start_scheduler()
                return True
            except Exception as e:
                return False

        w = GenericTaskWorker(_boot)
        w.task_finished.connect(lambda ok: (
            self.watcher_btn.setText("🟢 Live Watcher: Active" if ok else "🟡 Live Watcher: Standby")
            if hasattr(self, "watcher_btn") else None
        ))
        start_worker(w)

    def _init_tray_daemon(self):
        """Initializes the background system tray storage monitor and alert daemon."""
        try:
            self.tray_daemon = SystemTrayDaemon(
                on_open_app=self._restore_from_tray,
                on_quick_clean=self._quick_clean_from_tray,
                on_growth_tracker=self._show_growth_tracker,
                parent=self,
            )
        except Exception as e:
            pass

    def _restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quick_clean_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._switch_page(5)
        self._scan_sweeper_caches()

    def _show_growth_tracker(self):
        dlg = GrowthTrackerDialog(drive_id=1, parent=self)
        dlg.exec()

    def _open_autopilot_dialog(self):
        dlg = AutoPilotDialog(parent=self)
        dlg.exec()

    def _export_html_report(self):
        default_name = f"Storage_Audit_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        path, _ = QFileDialog.getSaveFileName(self, "Save Interactive HTML Report", default_name, "HTML Files (*.html)")
        if path:
            res = ReportExporter.export_html(path)
            if res.get("success"):
                open_now = QMessageBox.question(
                    self,
                    "Report Generated",
                    f"Interactive HTML Storage Audit Report created successfully at:\n{path}\n\nWould you like to open it in your web browser now?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if open_now == QMessageBox.Yes:
                    import subprocess
                    subprocess.Popen(f'start "" "{os.path.normpath(path)}"', shell=True)
            else:
                QMessageBox.warning(self, "Export Error", f"Failed to export report: {res.get('error')}")

    def _export_csv_report(self):
        default_name = f"Storage_Audit_Data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Save CSV Summary", default_name, "CSV Files (*.csv)")
        if path:
            res = ReportExporter.export_csv(path)
            if res.get("success"):
                open_now = QMessageBox.question(
                    self,
                    "CSV Exported",
                    f"Storage CSV audit summary created successfully at:\n{path}\n\nWould you like to open it now?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if open_now == QMessageBox.Yes:
                    import subprocess
                    subprocess.Popen(f'start "" "{os.path.normpath(path)}"', shell=True)
            else:
                QMessageBox.warning(self, "Export Error", f"Failed to export CSV: {res.get('error')}")

    def _toggle_shell_integration(self):
        if ShellIntegration.is_registered():
            ans = QMessageBox.question(
                self,
                "Context Menu Integration",
                "Windows Explorer context menu is currently ENABLED.\n\nDo you want to remove it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans == QMessageBox.Yes:
                res = ShellIntegration.unregister()
                if res.get("success"):
                    self.shell_int_btn.setText("🖱️ Explorer Menu: OFF")
                    QMessageBox.information(self, "Removed", "Context menu removed from Windows Explorer.")
                else:
                    QMessageBox.warning(self, "Error", f"Failed to remove: {res.get('error')}")
        else:
            res = ShellIntegration.register()
            if res.get("success"):
                self.shell_int_btn.setText("🖱️ Explorer Menu: ON")
                QMessageBox.information(
                    self,
                    "Context Menu Enabled",
                    "Successfully added 'Analyze Space with Drive Space Manager' to Windows File Explorer!\n\n"
                    "You can now right-click any folder or drive in Windows Explorer to analyze it directly.",
                )
            else:
                QMessageBox.warning(self, "Error", f"Failed to register: {res.get('error')}")

    def drill_to_folder(self, folder_path: str):
        """Switches to Folder Analyzer and drills down into the specified folder path."""
        clean = os.path.abspath(folder_path.strip().strip('"'))
        self._switch_page(2)
        if hasattr(self, "treemap"):
            self.treemap._drill_down(clean)

    def dragEnterEvent(self, event):
        """Accepts dragged folders from Windows File Explorer."""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                lp = url.toLocalFile()
                if lp and os.path.exists(lp) and os.path.isdir(lp):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        """Handles dropped folder by drilling down into Folder Analyzer."""
        for url in event.mimeData().urls():
            lp = url.toLocalFile()
            if lp and os.path.exists(lp) and os.path.isdir(lp):
                clean = os.path.abspath(lp)
                self.target_combo.addItem(f"Folder: {clean}", clean)
                self.target_combo.setCurrentIndex(self.target_combo.count() - 1)
                self.drill_to_folder(clean)
                self._set_status_action(f"📂 Drag & Drop: Analyzing {os.path.basename(clean)} ({clean})")
                event.acceptProposedAction()
                return

    def _init_shortcuts(self):
        """Global keyboard shortcuts for power users."""
        QShortcut(QKeySequence("F5"), self, self._refresh_current_view)
        QShortcut(QKeySequence("Ctrl+R"), self, self._refresh_current_view)
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search_input)
        QShortcut(QKeySequence("Backspace"), self, self._navigate_up_shortcut)
        QShortcut(QKeySequence("Alt+Left"), self, self._navigate_up_shortcut)
        QShortcut(QKeySequence("Delete"), self, self._delete_shortcut)
        QShortcut(QKeySequence("F11"), self, self._toggle_fullscreen)
        QShortcut(QKeySequence("Escape"), self, self._exit_fullscreen)
        for idx in range(8):
            QShortcut(QKeySequence(f"Ctrl+{idx+1}"), self, lambda i=idx: self._switch_page(i))

    def _toggle_fullscreen(self):
        """Toggles between borderless Full Screen and Maximized window."""
        if self.isFullScreen():
            self.showMaximized()
            if hasattr(self, "fullscreen_btn"):
                self.fullscreen_btn.setText("⛶ Full Screen")
                self.fullscreen_btn.setChecked(False)
        else:
            self.showFullScreen()
            if hasattr(self, "fullscreen_btn"):
                self.fullscreen_btn.setText("🗗 Exit Full Screen")
                self.fullscreen_btn.setChecked(True)

    def _exit_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
            if hasattr(self, "fullscreen_btn"):
                self.fullscreen_btn.setText("⛶ Full Screen")
                self.fullscreen_btn.setChecked(False)

    def _focus_search_input(self):
        curr = self.stack.currentIndex()
        if curr == 2 and hasattr(self, "treemap") and hasattr(self.treemap, "search_input"):
            self.treemap.search_input.setFocus()
            self.treemap.search_input.selectAll()
        elif curr == 3 and hasattr(self, "lf_search_input"):
            self.lf_search_input.setFocus()
            self.lf_search_input.selectAll()
        elif curr == 4 and hasattr(self, "dup_search_input"):
            self.dup_search_input.setFocus()
            self.dup_search_input.selectAll()
        elif curr == 5 and hasattr(self, "rec_search_input"):
            self.rec_search_input.setFocus()
            self.rec_search_input.selectAll()

    def _navigate_up_shortcut(self):
        if self.stack.currentIndex() == 2 and hasattr(self, "treemap"):
            self.treemap._go_back()

    def _delete_shortcut(self):
        curr = self.stack.currentIndex()
        if curr == 3:
            self._cleanup_selected_large_files()
        elif curr == 4:
            self._recycle_selected_duplicates()

    def _init_debouncers(self):
        """Initializes single-shot debounce timers for instant, stutter-free typing."""
        self._lf_debounce_timer = QTimer(self)
        self._lf_debounce_timer.setSingleShot(True)
        self._lf_debounce_timer.setInterval(150)
        self._lf_debounce_timer.timeout.connect(self._populate_lf_table)

        self._dup_debounce_timer = QTimer(self)
        self._dup_debounce_timer.setSingleShot(True)
        self._dup_debounce_timer.setInterval(150)
        self._dup_debounce_timer.timeout.connect(self._filter_and_display_duplicates)

        self._rec_debounce_timer = QTimer(self)
        self._rec_debounce_timer.setSingleShot(True)
        self._rec_debounce_timer.setInterval(150)
        self._rec_debounce_timer.timeout.connect(self._populate_cleanup_table)

    def _refresh_current_view(self):
        curr = self.stack.currentIndex()
        self._set_status_action("Refreshing active view...")
        self._load_page_async(curr, force=True)

    def _set_status_action(self, text: str):
        if hasattr(self, "status_action_lbl"):
            self.status_action_lbl.setText(text)

    def _async_initial_load(self):
        """Asynchronously loads drive discovery and dashboard without freezing the UI."""
        self._load_page_async(1, force=True)
        self._load_page_async(0, force=True)

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Left Sidebar (Wrapped in QScrollArea for small/scaled screens)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar_outer_layout = QVBoxLayout(sidebar)
        sidebar_outer_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_outer_layout.setSpacing(0)

        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFrameShape(QFrame.NoFrame)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sidebar_content = QWidget()
        s_layout = QVBoxLayout(sidebar_content)
        s_layout.setContentsMargins(12, 16, 12, 16)
        s_layout.setSpacing(6)

        # Brand Identity Card
        brand_box = QFrame()
        brand_box.setObjectName("sidebar_brand_box")
        bb_layout = QVBoxLayout(brand_box)
        bb_layout.setContentsMargins(10, 8, 10, 8)
        bb_layout.setSpacing(2)

        title_row = QHBoxLayout()
        title_icon = QLabel("💾")
        title_icon.setStyleSheet("font-size: 16px;")
        title_row.addWidget(title_icon)

        brand_lbl = QLabel("Drive Space Manager")
        brand_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #ffffff;")
        title_row.addWidget(brand_lbl)
        title_row.addStretch()
        bb_layout.addLayout(title_row)

        sub_row = QHBoxLayout()
        sub_brand = QLabel("Storage Intelligence")
        sub_brand.setStyleSheet("font-size: 10px; color: #8e8ea4; font-weight: 500;")
        sub_row.addWidget(sub_brand)

        ver_badge = QLabel("v1.2 Pro")
        ver_badge.setStyleSheet("font-size: 9px; font-weight: 700; color: #4cc2ff; background-color: #19385c; border-radius: 4px; padding: 1px 5px;")
        sub_row.addWidget(ver_badge)
        sub_row.addStretch()
        bb_layout.addLayout(sub_row)

        s_layout.addWidget(brand_box)

        self.nav_btns: List[QPushButton] = []
        nav_items = [
            ("📊 Dashboard", 0),
            ("💾 My Drives", 1),
            ("📁 Folder Analyzer", 2),
            ("🔍 Large Files", 3),
            ("👥 Duplicate Finder", 4),
            ("🧹 Cleanup Center", 5),
            ("🎮 Apps & Games", 8),
            ("🧊 Cold Storage", 9),
            ("🩺 Drive Health", 6),
            ("📜 History & Logs", 7),
        ]

        for text, page_idx in nav_items:
            btn = QPushButton(text)
            btn.setProperty("class", "nav-btn")
            btn.setProperty("page_idx", page_idx)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked, idx=page_idx: self._switch_page(idx))
            s_layout.addWidget(btn)
            self.nav_btns.append(btn)

        s_layout.addStretch()

        # Persistent Mini Storage Glance Card in Sidebar
        self.sidebar_drive_widget = QFrame()
        self.sidebar_drive_widget.setStyleSheet(
            "background-color: #1b1b26; border: 1px solid #28283a; border-radius: 8px; padding: 10px;"
        )
        self.sidebar_drive_widget.setCursor(Qt.PointingHandCursor)
        self.sidebar_drive_widget.setToolTip("Click to explore C:\\ in Folder Analyzer")
        self.sidebar_drive_widget.mousePressEvent = lambda e: self.drill_to_folder("C:\\")

        sd_layout = QVBoxLayout(self.sidebar_drive_widget)
        sd_layout.setContentsMargins(8, 8, 8, 8)
        sd_layout.setSpacing(6)

        sd_top = QHBoxLayout()
        sd_title = QLabel("<b>💾 System (C:)</b>")
        sd_title.setStyleSheet("font-size: 11px; color: #e4e4eb;")
        sd_top.addWidget(sd_title)
        sd_top.addStretch()

        self.sidebar_drive_pct = QLabel("--%")
        self.sidebar_drive_pct.setStyleSheet("font-size: 11px; font-weight: bold; color: #4cc2ff;")
        sd_top.addWidget(self.sidebar_drive_pct)
        sd_layout.addLayout(sd_top)

        self.sidebar_pbar = QProgressBar()
        self.sidebar_pbar.setFixedHeight(5)
        self.sidebar_pbar.setRange(0, 100)
        self.sidebar_pbar.setValue(0)
        self.sidebar_pbar.setTextVisible(False)
        sd_layout.addWidget(self.sidebar_pbar)

        self.sidebar_drive_free = QLabel("Free: Calculating...")
        self.sidebar_drive_free.setStyleSheet("font-size: 10px; color: #8c8c9e;")
        sd_layout.addWidget(self.sidebar_drive_free)

        s_layout.addWidget(self.sidebar_drive_widget)

        autopilot_btn = QPushButton("⚡ Auto-Pilot Settings")
        autopilot_btn.setProperty("class", "nav-btn")
        autopilot_btn.setCursor(Qt.PointingHandCursor)
        autopilot_btn.clicked.connect(self._open_autopilot_dialog)
        s_layout.addWidget(autopilot_btn)

        settings_btn = QPushButton("⚙️ About & Engine")
        settings_btn.setProperty("class", "nav-btn")
        settings_btn.setCursor(Qt.PointingHandCursor)
        settings_btn.clicked.connect(lambda: QMessageBox.information(self, "About", "Windows Drive Space Manager v1.2 Pro\n• High-Throughput SQLite WAL Engine\n• Transparent NTFS CompactOS Compression\n• Non-blocking Multi-Threaded Analysis"))
        s_layout.addWidget(settings_btn)

        sidebar_scroll.setWidget(sidebar_content)
        sidebar_outer_layout.addWidget(sidebar_scroll)
        main_layout.addWidget(sidebar)

        # 2. Main Content Area
        right_container = QFrame()
        right_container.setObjectName("content_area")
        r_layout = QVBoxLayout(right_container)
        r_layout.setContentsMargins(20, 16, 20, 16)
        r_layout.setSpacing(14)

        self._init_top_scan_bar(r_layout)

        self.stack = QStackedWidget()
        self.page_dashboard = self._create_dashboard_page()
        self.page_drives = self._create_drives_page()
        self.page_folders = self._create_folders_page()
        self.page_large_files = self._create_large_files_page()
        self.page_duplicates = self._create_duplicates_page()
        self.page_cleanup = self._create_cleanup_page()
        self.page_health = self._create_health_page()
        self.page_history = self._create_history_page()
        self.page_apps = self._create_apps_page()
        self.page_cold_storage = self._create_cold_storage_page()

        self.stack.addWidget(self._wrap_scrollable(self.page_dashboard))
        self.stack.addWidget(self._wrap_scrollable(self.page_drives))
        self.stack.addWidget(self._wrap_scrollable(self.page_folders))
        self.stack.addWidget(self._wrap_scrollable(self.page_large_files))
        self.stack.addWidget(self._wrap_scrollable(self.page_duplicates))
        self.stack.addWidget(self._wrap_scrollable(self.page_cleanup))
        self.stack.addWidget(self._wrap_scrollable(self.page_health))
        self.stack.addWidget(self._wrap_scrollable(self.page_history))
        self.stack.addWidget(self._wrap_scrollable(self.page_apps))
        self.stack.addWidget(self._wrap_scrollable(self.page_cold_storage))

        r_layout.addWidget(self.stack)
        main_layout.addWidget(right_container)

        # 3. Modern Interactive Status Bar
        self._init_status_bar()

        self._switch_page(0)

    def _wrap_scrollable(self, page: QWidget) -> QScrollArea:
        """Wraps a tab page in a seamless, resizable QScrollArea."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setWidget(page)
        return scroll

    def _init_status_bar(self):
        """Initializes the modern Windows 11 status telemetry bar."""
        self.status_bar = self.statusBar()

        self.status_state_lbl = QLabel("🟢 System Ready")
        self.status_state_lbl.setStyleSheet("color: #60cdff; padding: 0 10px; font-weight: 600; font-size: 11px;")
        self.status_bar.addWidget(self.status_state_lbl)

        self.status_action_lbl = QLabel("Welcome to Windows Drive Space Manager")
        self.status_action_lbl.setStyleSheet("color: #e0e0e0; padding: 0 10px; font-size: 11px;")
        self.status_bar.addWidget(self.status_action_lbl, stretch=1)

        self.status_db_lbl = QLabel("📦 630,944 files indexed • SQLite WAL")
        self.status_db_lbl.setStyleSheet("color: #8c8c9a; padding: 0 12px; font-size: 11px;")
        self.status_bar.addPermanentWidget(self.status_db_lbl)

    def _init_top_scan_bar(self, layout: QVBoxLayout):
        bar = QFrame()
        bar.setObjectName("top_scan_bar")
        bar.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 10px; padding: 10px 14px;")
        b_layout = QVBoxLayout(bar)
        b_layout.setContentsMargins(12, 10, 12, 10)
        b_layout.setSpacing(8)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)

        ctrl_row.addWidget(QLabel("<b>Target:</b>"))
        self.target_combo = QComboBox()
        self.target_combo.setMinimumWidth(160)
        ctrl_row.addWidget(self.target_combo)

        browse_btn = QPushButton("📁 Browse...")
        browse_btn.setProperty("class", "secondary-btn")
        browse_btn.setCursor(Qt.PointingHandCursor)
        browse_btn.setToolTip("Select any custom folder or external drive")
        browse_btn.clicked.connect(self._browse_custom_folder)
        ctrl_row.addWidget(browse_btn)

        self.scan_action_btn = QPushButton("⚡ Start Scan")
        self.scan_action_btn.setProperty("class", "primary-btn")
        self.scan_action_btn.setCursor(Qt.PointingHandCursor)
        self.scan_action_btn.setToolTip("Begin high-speed disk analysis")
        self.scan_action_btn.clicked.connect(self._toggle_scan)
        ctrl_row.addWidget(self.scan_action_btn)

        self.cancel_scan_btn = QPushButton("🛑 Cancel")
        self.cancel_scan_btn.setProperty("class", "danger-btn")
        self.cancel_scan_btn.setEnabled(False)
        self.cancel_scan_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_scan_btn.clicked.connect(self._cancel_active_scan)
        ctrl_row.addWidget(self.cancel_scan_btn)

        ctrl_row.addStretch()

        self.scan_metric_lbl = QLabel("Ready to scan")
        self.scan_metric_lbl.setStyleSheet("color: #9292a4; font-size: 11px;")
        ctrl_row.addWidget(self.scan_metric_lbl)

        b_layout.addLayout(ctrl_row)

        # Row 2: Secondary Tools & Utilities Strip (Clean, Spacious & Responsive)
        tools_row = QHBoxLayout()
        tools_row.setSpacing(8)

        self.auto_update_btn = QPushButton("🔄 Reconcile Records")
        self.auto_update_btn.setProperty("class", "secondary-btn")
        self.auto_update_btn.setCursor(Qt.PointingHandCursor)
        self.auto_update_btn.setToolTip("Reconcile and synchronize indexed SQLite records with physical disk changes")
        self.auto_update_btn.clicked.connect(self._run_auto_update_records)
        tools_row.addWidget(self.auto_update_btn)

        self.growth_btn = QPushButton("📈 Storage Growth")
        self.growth_btn.setProperty("class", "secondary-btn")
        self.growth_btn.setCursor(Qt.PointingHandCursor)
        self.growth_btn.setToolTip("Compare snapshots to track folder growth over time")
        self.growth_btn.clicked.connect(self._show_growth_tracker)
        tools_row.addWidget(self.growth_btn)

        self.shell_int_btn = QPushButton(
            "🖱️ Explorer Context Menu: " + ("ON" if ShellIntegration.is_registered() else "OFF")
        )
        self.shell_int_btn.setProperty("class", "secondary-btn")
        self.shell_int_btn.setCursor(Qt.PointingHandCursor)
        self.shell_int_btn.setToolTip("Toggle Windows File Explorer right-click context menu integration")
        self.shell_int_btn.clicked.connect(self._toggle_shell_integration)
        tools_row.addWidget(self.shell_int_btn)

        self.export_btn = QPushButton("📄 Export Storage Audit ▾")
        self.export_btn.setProperty("class", "secondary-btn")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setToolTip("Export storage audit as interactive HTML report or CSV")
        export_menu = QMenu(self)
        html_act = export_menu.addAction("🌐 Export Interactive HTML Report...")
        html_act.triggered.connect(self._export_html_report)
        csv_act = export_menu.addAction("📊 Export CSV Spreadsheet Summary...")
        csv_act.triggered.connect(self._export_csv_report)
        self.export_btn.setMenu(export_menu)
        tools_row.addWidget(self.export_btn)

        tools_row.addStretch()

        self.watcher_btn = QPushButton("🟢 Live Watcher: Active")
        self.watcher_btn.setProperty("class", "secondary-btn")
        self.watcher_btn.setCursor(Qt.PointingHandCursor)
        self.watcher_btn.setStyleSheet("color: #4cc2ff; font-size: 11px; font-weight: 600; padding: 4px 8px;")
        self.watcher_btn.setToolTip("Click to view real-time watched directories")
        self.watcher_btn.clicked.connect(self._show_watcher_info)
        tools_row.addWidget(self.watcher_btn)

        self.fullscreen_btn = QPushButton("⛶ Full Screen")
        self.fullscreen_btn.setProperty("class", "secondary-btn")
        self.fullscreen_btn.setCheckable(True)
        self.fullscreen_btn.setCursor(Qt.PointingHandCursor)
        self.fullscreen_btn.setToolTip("Toggle borderless Full Screen mode (F11 / Esc)")
        self.fullscreen_btn.clicked.connect(self._toggle_fullscreen)
        tools_row.addWidget(self.fullscreen_btn)

        b_layout.addLayout(tools_row)

        self.top_pbar = QProgressBar()
        self.top_pbar.setRange(0, 100)
        self.top_pbar.setValue(0)
        self.top_pbar.setTextVisible(False)
        self.top_pbar.setFixedHeight(3)
        b_layout.addWidget(self.top_pbar)

        layout.addWidget(bar)

    def _switch_page(self, index: int):
        self.stack.setCurrentIndex(index)
        for btn in self.nav_btns:
            btn.setChecked(btn.property("page_idx") == index)

        nav_names = {
            0: "Dashboard", 1: "My Drives", 2: "Folder Analyzer", 3: "Large Files",
            4: "Duplicate Finder", 5: "Cleanup Center", 6: "Drive Health",
            7: "History & Logs", 8: "Apps & Games", 9: "Cold Storage"
        }
        name = nav_names.get(index, f"Tab {index}")
        self._set_status_action(f"Viewing {name}")

        if index not in self._loaded_pages:
            self._load_page_async(index)

    def _load_page_async(self, index: int, force: bool = False, **kwargs):
        """Dispatches non-blocking background workers to fetch page data."""
        if not force and index in self._loaded_pages:
            return

        if index in self._page_workers and self._page_workers[index].isRunning():
            return

        # Start smooth indeterminate activity pulse on progress bar
        self.top_pbar.setRange(0, 0)
        self.status_state_lbl.setText("⏳ Loading data...")

        worker = None
        if index == 0:
            worker = GenericTaskWorker(AnalyticsService.get_dashboard)
            worker.task_finished.connect(self._on_dashboard_loaded)
        elif index == 1:
            worker = GenericTaskWorker(DriveService.sync_and_list_drives)
            worker.task_finished.connect(self._on_drives_loaded)
        elif index == 2:
            root = kwargs.get("folder_path")
            if not root:
                root = (self.active_drives[0]["letter"] + "\\") if self.active_drives else "C:\\"
            worker = GenericTaskWorker(AnalyticsService.get_folder_breakdown, folder_path=root)
            worker.task_finished.connect(self._on_folders_loaded)
        elif index == 3:
            tier = kwargs.get("tier", self._current_lf_tier)
            if hasattr(self, "lf_summary_lbl"):
                self.lf_summary_lbl.setText("Scanning large files in background...")
            worker = GenericTaskWorker(AnalyticsService.get_large_files, tier=tier, limit=200)
            worker.task_finished.connect(self._on_large_files_loaded)
            worker.task_failed.connect(lambda err: self.lf_summary_lbl.setText(f"Error loading files: {err}") if hasattr(self, "lf_summary_lbl") else None)
        elif index == 4:
            worker = GenericTaskWorker(AnalyticsService.get_duplicates, limit=50)
            worker.task_finished.connect(self._on_duplicates_loaded)
        elif index == 5:
            worker = GenericTaskWorker(AnalyticsService.get_recommendations)
            worker.task_finished.connect(self._on_cleanup_loaded)
            if force or not hasattr(self, "_sweeper_items") or not self._sweeper_items:
                self._scan_sweeper_caches()
        elif index == 6:
            worker = GenericTaskWorker(DriveService.get_health_status)
            worker.task_finished.connect(self._on_health_loaded)
        elif index == 7:
            worker = GenericTaskWorker(ScanService.list_recent_scans)
            worker.task_finished.connect(self._on_history_loaded)
        elif index == 8:
            if hasattr(self, "apps_widget"):
                self.apps_widget.start_scan()
            self._loaded_pages.add(8)
            self._check_and_reset_activity_bar()
        elif index == 9:
            if hasattr(self, "cold_storage_widget"):
                self.cold_storage_widget.refresh_data()
            self._loaded_pages.add(9)
            self._check_and_reset_activity_bar()

        if worker:
            worker.task_failed.connect(lambda err, idx=index: self._on_page_load_failed(idx, err))
            self._page_workers[index] = worker
            start_worker(worker)

    def _on_page_load_failed(self, index: int, err: str):
        """Fault-isolation handler: keeps UI responsive even if a single tab fails."""
        self._loaded_pages.add(index)
        self._check_and_reset_activity_bar()
        self._set_status_action(f"Tab {index} notice: {err}")
        if index == 3 and hasattr(self, "lf_summary_lbl"):
            self.lf_summary_lbl.setText(f"Error loading files: {err}")

    def _check_and_reset_activity_bar(self):
        """Checks if all background page loaders are idle; resets pulse bar when complete."""
        any_running = any(w and w.isRunning() for w in self._page_workers.values())
        if not any_running:
            self.top_pbar.setRange(0, 100)
            self.top_pbar.setValue(0)
            self.status_state_lbl.setText("🟢 System Ready")

    def _create_dashboard_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        # 1-Click Smart Clean Hero Banner
        self.smart_clean_banner = QFrame()
        self.smart_clean_banner.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #162436, stop:1 #1c1c28);"
            "border: 1px solid #284468; border-radius: 10px; padding: 12px 16px;"
        )
        sc_layout = QHBoxLayout(self.smart_clean_banner)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(14)

        icon_lbl = QLabel("⚡")
        icon_lbl.setStyleSheet("font-size: 24px;")
        sc_layout.addWidget(icon_lbl)

        sc_text_layout = QVBoxLayout()
        sc_text_layout.setSpacing(2)
        sc_title = QLabel("<b>Smart Storage Optimizer</b>")
        sc_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #ffffff;")
        sc_text_layout.addWidget(sc_title)

        self.sc_desc = QLabel("Reclaim temporary system & browser caches, and prune safe empty folders in 1 click.")
        self.sc_desc.setStyleSheet("color: #a0a0b8; font-size: 12px;")
        sc_text_layout.addWidget(self.sc_desc)
        sc_layout.addLayout(sc_text_layout, stretch=1)

        self.sc_badge = QLabel("🛡️ 100% Safe • Reversible")
        self.sc_badge.setStyleSheet(
            "background-color: #162c46; color: #4cc2ff; border: 1px solid #234770; border-radius: 12px; padding: 4px 10px; font-size: 11px; font-weight: 600;"
        )
        sc_layout.addWidget(self.sc_badge)

        self.smart_clean_btn = QPushButton("⚡ Smart Clean Now")
        self.smart_clean_btn.setProperty("class", "primary-btn")
        self.smart_clean_btn.setCursor(Qt.PointingHandCursor)
        self.smart_clean_btn.setStyleSheet(
            "background-color: #0078d4; color: white; font-weight: bold; padding: 8px 18px; border-radius: 6px; font-size: 13px;"
        )
        self.smart_clean_btn.clicked.connect(self._run_smart_clean_hero)
        sc_layout.addWidget(self.smart_clean_btn)

        layout.addWidget(self.smart_clean_banner)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)

        # Interactive Clickable Metric Cards
        self.total_storage_card = self._create_metric_card(
            "Total Capacity", "---", "#4cc2ff",
            tooltip="Click to inspect all drives in My Drives",
            on_click=lambda: self._switch_page(1)
        )
        self.free_storage_card = self._create_metric_card(
            "Free Storage", "---", "#22c55e",
            tooltip="Click to inspect all drives in My Drives",
            on_click=lambda: self._switch_page(1)
        )
        self.caches_card = self._create_metric_card(
            "Reclaimable Caches", "---", "#f59e0b",
            tooltip="Click to sweep system, browser & developer caches in Cleanup Center",
            on_click=lambda: self._switch_page(5)
        )
        self.duplicate_card = self._create_metric_card(
            "Duplicate Waste", "---", "#ef4444",
            tooltip="Click to view and clean duplicate files in Duplicate Finder",
            on_click=lambda: self._switch_page(4)
        )

        cards_row.addWidget(self.total_storage_card)
        cards_row.addWidget(self.free_storage_card)
        cards_row.addWidget(self.caches_card)
        cards_row.addWidget(self.duplicate_card)
        layout.addLayout(cards_row)

        mid_row = QHBoxLayout()
        mid_row.setSpacing(12)

        # Storage Distribution by Category (Interactive Donut Chart + Table)
        cat_frame = QFrame()
        cat_frame.setProperty("class", "card")
        c_layout = QVBoxLayout(cat_frame)
        cat_header = QHBoxLayout()
        cat_header.addWidget(QLabel("<b>Storage Distribution by Category</b>"))
        cat_hint = QLabel("Click donut slice to filter in Large Files")
        cat_hint.setStyleSheet("color: #4cc2ff; font-size: 11px;")
        cat_header.addWidget(cat_hint)
        cat_header.addStretch()
        c_layout.addLayout(cat_header)

        cat_body = QHBoxLayout()
        cat_body.setSpacing(10)

        self.storage_donut = StorageDonutWidget(on_category_clicked=self._drill_large_files_by_category)
        cat_body.addWidget(self.storage_donut)

        self.cat_table = QTableWidget(0, 3)
        self.cat_table.setHorizontalHeaderLabels(["Category", "Size", "Files"])
        self.cat_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.cat_table.setMinimumHeight(260)
        self.cat_table.setWordWrap(True)
        self.cat_table.setTextElideMode(Qt.ElideNone)
        self.cat_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cat_table.cellDoubleClicked.connect(self._on_dash_cat_double_clicked)
        self.cat_table.setCursor(Qt.PointingHandCursor)
        cat_body.addWidget(self.cat_table, stretch=1)

        c_layout.addLayout(cat_body)
        mid_row.addWidget(cat_frame)

        # Largest Files Detected
        lf_frame = QFrame()
        lf_frame.setProperty("class", "card")
        lf_layout = QVBoxLayout(lf_frame)
        lf_header = QHBoxLayout()
        lf_header.addWidget(QLabel("<b>Largest Files Detected</b>"))
        lf_hint = QLabel("Double-click to open in Explorer")
        lf_hint.setStyleSheet("color: #60cdff; font-size: 11px;")
        lf_header.addWidget(lf_hint)
        lf_header.addStretch()
        lf_layout.addLayout(lf_header)

        self.dash_lf_table = QTableWidget(0, 3)
        self.dash_lf_table.setHorizontalHeaderLabels(["Filename", "Category", "Size"])
        self.dash_lf_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.dash_lf_table.setMinimumHeight(260)
        self.dash_lf_table.setWordWrap(True)
        self.dash_lf_table.setTextElideMode(Qt.ElideNone)
        self.dash_lf_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.dash_lf_table.cellDoubleClicked.connect(self._on_dash_lf_double_clicked)
        self.dash_lf_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.dash_lf_table.customContextMenuRequested.connect(self._show_dash_lf_context_menu)
        self.dash_lf_table.setCursor(Qt.PointingHandCursor)
        lf_layout.addWidget(self.dash_lf_table)
        mid_row.addWidget(lf_frame)

        layout.addLayout(mid_row)
        return page

    def _create_metric_card(
        self, title: str, default_val: str, color_hex: str,
        tooltip: str = "", on_click: Optional[Callable[[], None]] = None
    ) -> QFrame:
        card = QFrame()
        card.setProperty("class", "card")
        if tooltip:
            card.setToolTip(tooltip)
        if on_click:
            card.setCursor(Qt.PointingHandCursor)
            card.mousePressEvent = lambda e: on_click()

        layout = QVBoxLayout(card)
        t_lbl = QLabel(title)
        t_lbl.setProperty("class", "card-title")
        v_lbl = QLabel(default_val)
        v_lbl.setProperty("class", "card-value")
        v_lbl.setStyleSheet(f"font-size: 24px; font-weight: bold; color: {color_hex};")
        layout.addWidget(t_lbl)
        layout.addWidget(v_lbl)
        card.value_lbl = v_lbl  # type: ignore
        return card

    def _on_dash_cat_double_clicked(self, row: int, col: int):
        cat_item = self.cat_table.item(row, 0)
        if cat_item:
            cat_name = cat_item.text()
            self._drill_large_files_by_category(cat_name)

    def _drill_large_files_by_category(self, category: str):
        """Cross-tab navigation: Jumps directly to Large Files with target category pre-filtered."""
        self._switch_page(3)
        if hasattr(self, "lf_cat_combo"):
            idx = self.lf_cat_combo.findText(category)
            if idx >= 0:
                self.lf_cat_combo.setCurrentIndex(idx)
            else:
                self._current_lf_category = category
                self._populate_lf_table()

    def _show_dash_lf_context_menu(self, pos):
        item = self.dash_lf_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        fn_item = self.dash_lf_table.item(row, 0)
        path = fn_item.data(Qt.UserRole) if fn_item else ""
        if not path:
            return

        menu = QMenu(self)
        open_act = menu.addAction("📂 Reveal in File Explorer")
        copy_act = menu.addAction("📋 Copy Full Path")
        action = menu.exec(QCursor.pos())
        if action == open_act:
            reveal_in_explorer(path)
        elif action == copy_act:
            QApplication.clipboard().setText(path)
            self._set_status_action(f"Copied to clipboard: {path}")

    def _create_drives_page(self) -> QWidget:
        page = QWidget()
        self.drives_page_layout = QVBoxLayout(page)
        self.drives_page_layout.setSpacing(12)
        return page

    def _drill_treemap_for_drive(self, drive_letter: str):
        """Cross-tab navigation: Jumps directly to Folder Analyzer for the selected drive."""
        target = f"{drive_letter}\\" if not drive_letter.endswith("\\") else drive_letter
        self._switch_page(2)
        self._on_treemap_navigate(target)

    def _create_folders_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.treemap = TreemapWidget(
            on_navigate=self._on_treemap_navigate,
            on_empty_folders_clicked=self._on_empty_folders_clicked,
        )
        layout.addWidget(self.treemap)
        return page

    def _create_large_files_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        # Filter & Action Control Card
        filter_card = QFrame()
        filter_card.setProperty("class", "card")
        fc_layout = QVBoxLayout(filter_card)
        fc_layout.setSpacing(10)
        fc_layout.setContentsMargins(12, 12, 12, 12)

        # Row 1: Size Tiers & Category Filter
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("<b>Threshold:</b>"))
        self.lf_tier_group = QButtonGroup(self)
        self.lf_tier_group.setExclusive(True)

        tiers = [
            ("All Notable (>50MB)", "small50"),
            ("Large (>100MB)", "small"),
            ("Very Large (>500MB)", "medium"),
            ("Huge (>1GB)", "large"),
            ("Massive (>5GB)", "very_large"),
        ]

        self.lf_tier_btns: Dict[str, QPushButton] = {}
        for name, tier_val in tiers:
            btn = QPushButton(name)
            btn.setProperty("class", "secondary-btn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if tier_val == "small":
                btn.setChecked(True)
            self.lf_tier_group.addButton(btn)
            self.lf_tier_btns[tier_val] = btn
            btn.clicked.connect(lambda checked=False, t=tier_val: self._on_lf_tier_changed(t))
            row1.addWidget(btn)

        row1.addSpacing(10)
        row1.addWidget(QLabel("<b>Category:</b>"))
        self.lf_cat_combo = QComboBox()
        self.lf_cat_combo.addItems([
            "All Categories", "Archives", "Videos", "Applications",
            "Documents", "Images", "Audio", "Other"
        ])
        self.lf_cat_combo.currentTextChanged.connect(self._on_lf_category_changed)
        row1.addWidget(self.lf_cat_combo)

        row1.addStretch()

        self.lf_refresh_btn = QPushButton("🔄 Refresh")
        self.lf_refresh_btn.setProperty("class", "secondary-btn")
        self.lf_refresh_btn.setCursor(Qt.PointingHandCursor)
        self.lf_refresh_btn.clicked.connect(lambda: self.refresh_large_files(self._current_lf_tier))
        row1.addWidget(self.lf_refresh_btn)

        fc_layout.addLayout(row1)

        # Row 2: Live Debounced Search & Action Controls
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        self.lf_search_input = QLineEdit()
        self.lf_search_input.setPlaceholderText("🔍 Filter by filename or extension (e.g. .zip, .mkv, .sql)...")
        self.lf_search_input.setClearButtonEnabled(True)
        self.lf_search_input.setStyleSheet("background-color: #1e1e24; border: 1px solid #40404c; border-radius: 6px; padding: 6px 10px; color: #ffffff;")
        self.lf_search_input.textChanged.connect(lambda: self._lf_debounce_timer.start())
        row2.addWidget(self.lf_search_input, stretch=2)

        self.lf_summary_lbl = QLabel("Ready to analyze large files")
        self.lf_summary_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 12px;")
        row2.addWidget(self.lf_summary_lbl, stretch=1)

        select_all_btn = QPushButton("Select All")
        select_all_btn.setProperty("class", "secondary-btn")
        select_all_btn.setCursor(Qt.PointingHandCursor)
        select_all_btn.clicked.connect(self._select_all_large_files)
        row2.addWidget(select_all_btn)

        clear_sel_btn = QPushButton("Clear")
        clear_sel_btn.setProperty("class", "secondary-btn")
        clear_sel_btn.setCursor(Qt.PointingHandCursor)
        clear_sel_btn.clicked.connect(self._deselect_all_large_files)
        row2.addWidget(clear_sel_btn)

        open_loc_btn = QPushButton("📂 Open Location")
        open_loc_btn.setProperty("class", "secondary-btn")
        open_loc_btn.setCursor(Qt.PointingHandCursor)
        open_loc_btn.setToolTip("Reveal selected file in Windows File Explorer")
        open_loc_btn.clicked.connect(self._open_selected_file_location)
        row2.addWidget(open_loc_btn)

        self.lf_compact_btn = QPushButton("📦 NTFS Compact")
        self.lf_compact_btn.setProperty("class", "secondary-btn")
        self.lf_compact_btn.setCursor(Qt.PointingHandCursor)
        self.lf_compact_btn.setToolTip("Transparently compress selected file or directory without deleting anything")
        self.lf_compact_btn.clicked.connect(self._compact_selected_large_file)
        row2.addWidget(self.lf_compact_btn)

        self.lf_recycle_btn = QPushButton("🗑️ Review Selected for Recycle")
        self.lf_recycle_btn.setProperty("class", "primary-btn")
        self.lf_recycle_btn.setCursor(Qt.PointingHandCursor)
        self.lf_recycle_btn.clicked.connect(self._cleanup_selected_large_files)
        row2.addWidget(self.lf_recycle_btn)

        fc_layout.addLayout(row2)
        layout.addWidget(filter_card)

        # Interactive Table
        self.lf_table = QTableWidget(0, 6)
        self.lf_table.setMinimumHeight(380)
        self.lf_table.setHorizontalHeaderLabels(["Select", "Filename", "Size", "Category", "Status", "Path"])
        self.lf_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.lf_table.setColumnWidth(0, 55)
        self.lf_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.lf_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.lf_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.lf_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.lf_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.lf_table.setWordWrap(True)
        self.lf_table.setTextElideMode(Qt.ElideNone)
        self.lf_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.lf_table.setSortingEnabled(True)
        self.lf_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lf_table.customContextMenuRequested.connect(self._show_lf_context_menu)
        self.lf_table.cellDoubleClicked.connect(self._on_lf_cell_double_clicked)
        self.lf_table.itemChanged.connect(self._on_lf_item_changed)
        layout.addWidget(self.lf_table)

        return page

    def _create_duplicates_page(self) -> QWidget:
        container = QWidget()
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(6)

        dup_tabs = QTabWidget()
        dup_tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #2a2a38;
                background-color: #1e1e24;
                border-radius: 6px;
            }
            QTabBar::tab {
                background: #181820;
                color: #a0a0ab;
                padding: 8px 18px;
                font-weight: bold;
                font-size: 12px;
                border: 1px solid #242430;
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #242432;
                color: #60cdff;
                border-bottom: 2px solid #60cdff;
            }
            QTabBar::tab:hover {
                color: #ffffff;
                background: #20202a;
            }
        """)

        # Sub-tab 1: Exact Content Hash Duplicates
        exact_page = QWidget()
        layout = QVBoxLayout(exact_page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # Controls & Search Card
        top_card = QFrame()
        top_card.setProperty("class", "card")
        tc_layout = QHBoxLayout(top_card)
        tc_layout.setContentsMargins(12, 10, 12, 10)
        tc_layout.setSpacing(10)

        self.scan_dup_btn = QPushButton("Scan Duplicates")
        self.scan_dup_btn.setProperty("class", "primary-btn")
        self.scan_dup_btn.setCursor(Qt.PointingHandCursor)
        self.scan_dup_btn.clicked.connect(self._run_duplicate_scan)
        tc_layout.addWidget(self.scan_dup_btn)

        # Live Debounced Search Filter
        self.dup_search_input = QLineEdit()
        self.dup_search_input.setPlaceholderText("🔍 Filter duplicate files by name...")
        self.dup_search_input.setClearButtonEnabled(True)
        self.dup_search_input.textChanged.connect(lambda: self._dup_debounce_timer.start())
        tc_layout.addWidget(self.dup_search_input, stretch=2)

        auto_clean_btn = QPushButton("Auto-Select Copies")
        auto_clean_btn.setProperty("class", "secondary-btn")
        auto_clean_btn.setCursor(Qt.PointingHandCursor)
        auto_clean_btn.setToolTip("Selects all redundant copies in the current group while preserving the original")
        auto_clean_btn.clicked.connect(self._auto_select_duplicate_copies)
        tc_layout.addWidget(auto_clean_btn)

        clear_dup_btn = QPushButton("Clear")
        clear_dup_btn.setProperty("class", "secondary-btn")
        clear_dup_btn.setCursor(Qt.PointingHandCursor)
        clear_dup_btn.setToolTip("Deselect all files in the current duplicate group")
        clear_dup_btn.clicked.connect(self._deselect_all_duplicate_copies)
        tc_layout.addWidget(clear_dup_btn)

        self.recycle_dups_btn = QPushButton("🗑️ Recycle Selected Copies")
        self.recycle_dups_btn.setProperty("class", "danger-btn")
        self.recycle_dups_btn.setCursor(Qt.PointingHandCursor)
        self.recycle_dups_btn.setToolTip("Send selected duplicate copies to Windows Recycle Bin")
        self.recycle_dups_btn.clicked.connect(self._recycle_selected_duplicates)
        tc_layout.addWidget(self.recycle_dups_btn)

        self.dup_summary_lbl = QLabel("0 duplicate groups")
        self.dup_summary_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 13px;")
        tc_layout.addWidget(self.dup_summary_lbl)

        layout.addWidget(top_card)

        # Splitter: Master Groups on Top, Detail Files on Bottom
        splitter = QSplitter(Qt.Vertical)

        # Top Pane: Duplicate Groups Table
        top_widget = QWidget()
        top_layout = QVBoxLayout(top_widget)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addWidget(QLabel("<b>Identified Duplicate Groups (Click any row to inspect all duplicate locations):</b>"))

        self.dup_table = QTableWidget(0, 5)
        self.dup_table.setMinimumHeight(220)
        self.dup_table.setHorizontalHeaderLabels(["Sample Filename", "Category", "Individual Size", "Copies", "Wasted Storage"])
        self.dup_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.dup_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.dup_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.dup_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.dup_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.dup_table.setWordWrap(True)
        self.dup_table.setTextElideMode(Qt.ElideNone)
        self.dup_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.dup_table.itemSelectionChanged.connect(self._on_dup_group_selected)
        self.dup_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.dup_table.customContextMenuRequested.connect(self._show_dup_master_context_menu)
        top_layout.addWidget(self.dup_table)
        splitter.addWidget(top_widget)

        # Bottom Pane: Files in Selected Duplicate Group
        bottom_widget = QWidget()
        bottom_layout = QVBoxLayout(bottom_widget)
        bottom_layout.setContentsMargins(0, 0, 0, 0)

        bottom_header = QHBoxLayout()
        self.dup_group_details_lbl = QLabel("<b>Duplicate Instances:</b> (Select a group above)")
        self.dup_group_details_lbl.setStyleSheet("color: #ffffff;")
        bottom_header.addWidget(self.dup_group_details_lbl)
        bottom_header.addStretch()

        dup_open_loc_btn = QPushButton("📂 Open in Explorer")
        dup_open_loc_btn.setProperty("class", "secondary-btn")
        dup_open_loc_btn.setCursor(Qt.PointingHandCursor)
        dup_open_loc_btn.clicked.connect(self._open_selected_dup_in_explorer)
        bottom_header.addWidget(dup_open_loc_btn)

        dup_copy_btn = QPushButton("📋 Copy Path")
        dup_copy_btn.setProperty("class", "secondary-btn")
        dup_copy_btn.setCursor(Qt.PointingHandCursor)
        dup_copy_btn.clicked.connect(self._copy_selected_dup_path)
        bottom_header.addWidget(dup_copy_btn)

        dup_hardlink_btn = QPushButton("🔗 Convert to Hardlinks")
        dup_hardlink_btn.setProperty("class", "primary-btn")
        dup_hardlink_btn.setCursor(Qt.PointingHandCursor)
        dup_hardlink_btn.setToolTip("Consolidate duplicate files into NTFS hardlinks with zero broken paths")
        dup_hardlink_btn.clicked.connect(self._hardlink_selected_duplicates)
        bottom_header.addWidget(dup_hardlink_btn)

        bottom_layout.addLayout(bottom_header)

        self.dup_items_table = QTableWidget(0, 4)
        self.dup_items_table.setHorizontalHeaderLabels(["Select", "Status", "Full File Path", "Action"])
        self.dup_items_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.dup_items_table.setColumnWidth(0, 55)
        self.dup_items_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.dup_items_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.dup_items_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.dup_items_table.setWordWrap(True)
        self.dup_items_table.setTextElideMode(Qt.ElideNone)
        self.dup_items_table.setMinimumHeight(200)
        self.dup_items_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.dup_items_table.cellDoubleClicked.connect(self._on_dup_item_double_clicked)
        self.dup_items_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.dup_items_table.customContextMenuRequested.connect(self._show_dup_detail_context_menu)
        bottom_layout.addWidget(self.dup_items_table)
        splitter.addWidget(bottom_widget)

        splitter.setSizes([320, 240])
        layout.addWidget(splitter)

        dup_tabs.addTab(self._wrap_scrollable(exact_page), "👥 Exact Content Duplicates")

        # Sub-tab 2: Visual Similar Photos
        self.similar_photos_widget = SimilarPhotosWidget(self)
        dup_tabs.addTab(self._wrap_scrollable(self.similar_photos_widget), "🖼️ Visual Similar Photos")

        c_layout.addWidget(dup_tabs)
        return container

    def _show_dup_master_context_menu(self, pos):
        item = self.dup_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        if 0 <= row < len(self._filtered_duplicates):
            group = self._filtered_duplicates[row]
            items = group.get("items", [])
            first_path = items[0]["path"] if items else ""

            menu = QMenu(self)
            open_act = menu.addAction("📂 Open Sample Location in Explorer")
            copy_sha_act = menu.addAction("📋 Copy Content SHA-256 Hash")
            copy_path_act = menu.addAction("📋 Copy First Path")

            chosen = menu.exec(QCursor.pos())
            if chosen == open_act and first_path:
                reveal_in_explorer(first_path)
            elif chosen == copy_sha_act:
                QApplication.clipboard().setText(group.get("sha256", ""))
                self._set_status_action("Copied SHA-256 hash to clipboard.")
            elif chosen == copy_path_act and first_path:
                QApplication.clipboard().setText(first_path)
                self._set_status_action(f"Copied path: {first_path}")

    def _show_dup_detail_context_menu(self, pos):
        item = self.dup_items_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        p_item = self.dup_items_table.item(row, 2)
        path = p_item.text() if p_item else ""
        if not path:
            return

        menu = QMenu(self)
        open_act = menu.addAction("📂 Reveal in File Explorer")
        copy_act = menu.addAction("📋 Copy Full Path")
        menu.addSeparator()
        chk_act = menu.addAction("☑️ Check for Recycle")
        unchk_act = menu.addAction("◻️ Uncheck (Keep File)")

        chosen = menu.exec(QCursor.pos())
        if chosen == open_act:
            reveal_in_explorer(path)
        elif chosen == copy_act:
            QApplication.clipboard().setText(path)
            self._set_status_action(f"Copied path: {path}")
        elif chosen == chk_act:
            chk = self.dup_items_table.item(row, 0)
            if chk:
                chk.setCheckState(Qt.Checked)
        elif chosen == unchk_act:
            chk = self.dup_items_table.item(row, 0)
            if chk:
                chk.setCheckState(Qt.Unchecked)

    def _create_cleanup_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.cleanup_tabs = QTabWidget()
        self.cleanup_tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #2a2a38;
                background-color: #1e1e24;
                border-radius: 6px;
            }
            QTabBar::tab {
                background: #181820;
                color: #a0a0ab;
                padding: 8px 18px;
                font-weight: bold;
                font-size: 12px;
                border: 1px solid #242430;
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #242432;
                color: #60cdff;
                border-bottom: 2px solid #60cdff;
            }
            QTabBar::tab:hover {
                color: #ffffff;
                background: #20202a;
            }
        """)

        # Tab 1: System & Developer Sweeper
        sweeper_tab = self._create_sweeper_tab()
        self.cleanup_tabs.addTab(self._wrap_scrollable(sweeper_tab), "🧹 System & Developer Sweeper")

        # Tab 2: Smart Recommendations
        rec_tab = self._create_recommendations_tab()
        self.cleanup_tabs.addTab(self._wrap_scrollable(rec_tab), "💡 Smart Recommendations")

        # Tab 3: Windows Update & WinSxS Component Cleaner
        self.winsxs_widget = WinSxSWidget(self)
        self.cleanup_tabs.addTab(self._wrap_scrollable(self.winsxs_widget), "🪟 Windows Update & WinSxS")

        # Tab 4: System VSS & Hibernation
        self.vss_hiber_widget = VssHiberWidget(self)
        self.cleanup_tabs.addTab(self._wrap_scrollable(self.vss_hiber_widget), "🪟 System VSS & Hibernation")

        # Tab 5: Orphaned AppData
        self.orphaned_appdata_widget = OrphanedAppDataWidget(self)
        self.cleanup_tabs.addTab(self._wrap_scrollable(self.orphaned_appdata_widget), "🧹 Orphaned AppData")

        # Tab 6: Deep Dev, Docker/WSL2 & AI/ML Bloat
        self.dev_bloat_widget = DevBloatWidget(self)
        self.cleanup_tabs.addTab(self._wrap_scrollable(self.dev_bloat_widget), "🐳 Dev, Docker & AI Bloat")

        # Tab 7: Old Driver Store (pnputil) & Windows.old
        self.driver_cleaner_widget = DriverCleanerWidget(self)
        self.cleanup_tabs.addTab(self._wrap_scrollable(self.driver_cleaner_widget), "🚘 Drivers & Windows.old")

        # Tab 8: OneDrive Free Up Space (Cloud Dehydration)
        self.onedrive_widget = OneDriveWidget(self)
        self.cleanup_tabs.addTab(self._wrap_scrollable(self.onedrive_widget), "☁️ OneDrive Free Up Space")

        layout.addWidget(self.cleanup_tabs)
        return page

    def _create_sweeper_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        self.scan_sweeper_btn = QPushButton("🔍 Scan All Caches")
        self.scan_sweeper_btn.setProperty("class", "secondary-btn")
        self.scan_sweeper_btn.setCursor(Qt.PointingHandCursor)
        self.scan_sweeper_btn.clicked.connect(self._scan_sweeper_caches)
        top_row.addWidget(self.scan_sweeper_btn)

        self.sweeper_cat_combo = QComboBox()
        self.sweeper_cat_combo.addItem("All Categories", "ALL")
        self.sweeper_cat_combo.addItem("🪟 Windows System", "SYSTEM")
        self.sweeper_cat_combo.addItem("🌐 Web Browsers", "BROWSERS")
        self.sweeper_cat_combo.addItem("💻 Developer Bloat", "DEVELOPER")
        self.sweeper_cat_combo.currentIndexChanged.connect(self._filter_sweeper_table)
        top_row.addWidget(self.sweeper_cat_combo)

        sel_safe_btn = QPushButton("☑️ Select Safe")
        sel_safe_btn.setProperty("class", "secondary-btn")
        sel_safe_btn.setCursor(Qt.PointingHandCursor)
        sel_safe_btn.clicked.connect(self._select_safe_sweeper_items)
        top_row.addWidget(sel_safe_btn)

        clear_btn = QPushButton("⬜ Deselect All")
        clear_btn.setProperty("class", "secondary-btn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_sweeper_selection)
        top_row.addWidget(clear_btn)

        self.sweeper_summary_lbl = QLabel("0 MB selected")
        self.sweeper_summary_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 13px;")
        top_row.addWidget(self.sweeper_summary_lbl)

        top_row.addStretch()

        self.exec_sweeper_btn = QPushButton("🧹 Clean Selected Caches")
        self.exec_sweeper_btn.setProperty("class", "danger-btn")
        self.exec_sweeper_btn.setStyleSheet("font-weight: bold; padding: 6px 16px; background-color: #d13438; color: white;")
        self.exec_sweeper_btn.setCursor(Qt.PointingHandCursor)
        self.exec_sweeper_btn.clicked.connect(self._execute_sweeper_clean)
        top_row.addWidget(self.exec_sweeper_btn)

        layout.addLayout(top_row)

        self.sweeper_table = QTableWidget(0, 6)
        self.sweeper_table.setMinimumHeight(360)
        self.sweeper_table.setHorizontalHeaderLabels([
            "Select", "Category", "Target / Cache Name", "Reclaimable Size", "Items Count", "Description / Location"
        ])
        self.sweeper_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.sweeper_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.sweeper_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.sweeper_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.sweeper_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.sweeper_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.sweeper_table.setWordWrap(True)
        self.sweeper_table.setTextElideMode(Qt.ElideNone)
        self.sweeper_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.sweeper_table.itemChanged.connect(self._on_sweeper_item_changed)
        self.sweeper_table.cellDoubleClicked.connect(self._on_sweeper_cell_double_clicked)
        layout.addWidget(self.sweeper_table)

        self._sweeper_items: List[Dict[str, Any]] = []
        return tab

    def _create_recommendations_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        self.refresh_rec_btn = QPushButton("Generate Recommendations")
        self.refresh_rec_btn.setProperty("class", "secondary-btn")
        self.refresh_rec_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_rec_btn.clicked.connect(self._refresh_recommendations)
        top_row.addWidget(self.refresh_rec_btn)

        # Search filter
        self.rec_search_input = QLineEdit()
        self.rec_search_input.setPlaceholderText("🔍 Filter recommendations by name, type, or reason...")
        self.rec_search_input.setClearButtonEnabled(True)
        self.rec_search_input.textChanged.connect(lambda: self._rec_debounce_timer.start())
        top_row.addWidget(self.rec_search_input, stretch=2)

        clean_all_btn = QPushButton("Select All")
        clean_all_btn.setProperty("class", "secondary-btn")
        clean_all_btn.setCursor(Qt.PointingHandCursor)
        clean_all_btn.clicked.connect(lambda: self.rec_table.selectAll())
        top_row.addWidget(clean_all_btn)

        clean_clear_btn = QPushButton("Clear")
        clean_clear_btn.setProperty("class", "secondary-btn")
        clean_clear_btn.setCursor(Qt.PointingHandCursor)
        clean_clear_btn.clicked.connect(lambda: self.rec_table.clearSelection())
        top_row.addWidget(clean_clear_btn)

        self.rec_summary_lbl = QLabel("0 suggestions")
        self.rec_summary_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 13px;")
        top_row.addWidget(self.rec_summary_lbl)

        exec_clean_btn = QPushButton("Send Selected to Recycle Bin")
        exec_clean_btn.setProperty("class", "danger-btn")
        exec_clean_btn.setCursor(Qt.PointingHandCursor)
        exec_clean_btn.clicked.connect(self._execute_cleanup_from_recs)
        top_row.addWidget(exec_clean_btn)
        layout.addLayout(top_row)

        self.rec_table = QTableWidget(0, 5)
        self.rec_table.setMinimumHeight(360)
        self.rec_table.setHorizontalHeaderLabels(["Item Name", "Risk Level", "Type", "Size", "Reason"])
        self.rec_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.rec_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.rec_table.setWordWrap(True)
        self.rec_table.setTextElideMode(Qt.ElideNone)
        self.rec_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.rec_table.cellDoubleClicked.connect(self._on_rec_item_double_clicked)
        self.rec_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.rec_table.customContextMenuRequested.connect(self._show_rec_context_menu)
        layout.addWidget(self.rec_table)
        return tab

    def _show_rec_context_menu(self, pos):
        item = self.rec_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        fn_item = self.rec_table.item(row, 0)
        path = fn_item.data(Qt.UserRole) if fn_item else ""
        if not path:
            return

        menu = QMenu(self)
        open_act = menu.addAction("📂 Reveal in File Explorer")
        copy_act = menu.addAction("📋 Copy Full Path")
        chosen = menu.exec(QCursor.pos())
        if chosen == open_act:
            reveal_in_explorer(path)
        elif chosen == copy_act:
            QApplication.clipboard().setText(path)
            self._set_status_action(f"Copied path: {path}")

    def _create_health_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        refresh_health_btn = QPushButton("🔄 Refresh Drive Health")
        refresh_health_btn.setProperty("class", "secondary-btn")
        refresh_health_btn.setCursor(Qt.PointingHandCursor)
        refresh_health_btn.clicked.connect(self.refresh_health)
        top_row.addWidget(refresh_health_btn)

        bench_btn = QPushButton("🚀 Run Real-Time Benchmark")
        bench_btn.setProperty("class", "primary-btn")
        bench_btn.setCursor(Qt.PointingHandCursor)
        bench_btn.setToolTip("Benchmark continuous read/write throughput and random 4K IOPS")
        bench_btn.clicked.connect(self._open_disk_benchmark_dialog)
        top_row.addWidget(bench_btn)

        top_row.addStretch()

        health_info_lbl = QLabel("Direct S.M.A.R.T. & Hardware Bus Telemetry")
        health_info_lbl.setStyleSheet("color: #60cdff; font-size: 12px; font-weight: bold;")
        top_row.addWidget(health_info_lbl)
        layout.addLayout(top_row)

        self.health_table = QTableWidget(0, 5)
        self.health_table.setMinimumHeight(340)
        self.health_table.setHorizontalHeaderLabels(["Device ID", "Friendly Name", "Health Status", "Media Type", "Interface"])
        self.health_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.health_table.setWordWrap(True)
        self.health_table.setTextElideMode(Qt.ElideNone)
        self.health_table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.health_table)
        return page

    def _create_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("<b>Recent Storage Scans & Audit Logs</b>"))
        top_row.addStretch()
        refresh_hist_btn = QPushButton("🔄 Refresh History")
        refresh_hist_btn.setProperty("class", "secondary-btn")
        refresh_hist_btn.setCursor(Qt.PointingHandCursor)
        refresh_hist_btn.clicked.connect(self.refresh_history)
        top_row.addWidget(refresh_hist_btn)
        layout.addLayout(top_row)

        self.history_table = QTableWidget(0, 5)
        self.history_table.setMinimumHeight(360)
        self.history_table.setHorizontalHeaderLabels(["Scan ID", "Target Path", "Status", "Files Scanned", "Total Size"])
        self.history_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.history_table.setWordWrap(True)
        self.history_table.setTextElideMode(Qt.ElideNone)
        self.history_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.history_table.cellDoubleClicked.connect(self._on_history_double_clicked)
        self.history_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.history_table.customContextMenuRequested.connect(self._show_history_context_menu)
        layout.addWidget(self.history_table)
        return page

    def _show_history_context_menu(self, pos):
        item = self.history_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        p_item = self.history_table.item(row, 1)
        path = p_item.data(Qt.UserRole) if p_item else ""
        if not path:
            return

        menu = QMenu(self)
        open_act = menu.addAction("📂 Open Target Path in Explorer")
        copy_act = menu.addAction("📋 Copy Target Path")
        chosen = menu.exec(QCursor.pos())
        if chosen == open_act:
            reveal_in_explorer(path)
        elif chosen == copy_act:
            QApplication.clipboard().setText(path)
            self._set_status_action(f"Copied path: {path}")

    def _create_apps_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.apps_widget = AppsFootprintWidget(self)
        layout.addWidget(self.apps_widget)
        return page

    def _create_cold_storage_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.cold_storage_widget = ColdStorageWidget(self)
        layout.addWidget(self.cold_storage_widget)
        return page

    # --- High-Speed Asynchronous Non-Blocking Data Binding ---
    def refresh_drives(self):
        self._load_page_async(1, force=True)

    def _on_drives_loaded(self, drives: List[Dict[str, Any]]):
        self.active_drives = drives
        self._loaded_pages.add(1)
        self.target_combo.clear()
        for d in self.active_drives:
            self.target_combo.addItem(f"{d['letter']} ({d['drive_type']})", d["letter"] + "\\")

        while self.drives_page_layout.count():
            item = self.drives_page_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for d in self.active_drives:
            card = DriveCard(
                d,
                on_scan_clicked=self._start_scan_for_path,
                on_treemap_clicked=self._drill_treemap_for_drive,
            )
            self.drives_page_layout.addWidget(card)
        self.drives_page_layout.addStretch()

        # Update persistent sidebar drive glance widget
        if self.active_drives:
            d0 = self.active_drives[0]
            tot = max(1, d0.get("total_bytes", 1))
            used = d0.get("used_bytes", 0)
            free = d0.get("free_bytes", 0)
            pct = int((used / tot) * 100)
            if hasattr(self, "sidebar_drive_pct"):
                self.sidebar_drive_pct.setText(f"{pct}%")
                self.sidebar_pbar.setValue(pct)
                self.sidebar_drive_free.setText(f"Free: {format_bytes(free)} of {format_bytes(tot)}")
                if pct > 90:
                    self.sidebar_pbar.setStyleSheet("QProgressBar::chunk { background-color: #ef4444; }")
                    self.sidebar_drive_pct.setStyleSheet("font-size: 11px; font-weight: bold; color: #ef4444;")
                elif pct > 80:
                    self.sidebar_pbar.setStyleSheet("QProgressBar::chunk { background-color: #f59e0b; }")
                    self.sidebar_drive_pct.setStyleSheet("font-size: 11px; font-weight: bold; color: #f59e0b;")
                else:
                    self.sidebar_pbar.setStyleSheet("QProgressBar::chunk { background-color: #0078d4; }")
                    self.sidebar_drive_pct.setStyleSheet("font-size: 11px; font-weight: bold; color: #4cc2ff;")

        self._check_and_reset_activity_bar()
        self._set_status_action(f"Discovered {len(drives)} active Windows storage volumes.")

    def refresh_dashboard(self):
        self._load_page_async(0, force=True)

    def _on_dashboard_loaded(self, data: Dict[str, Any]):
        self._loaded_pages.add(0)
        total = data.get("total_storage_bytes", 0)
        free = data.get("free_storage_bytes", 0)
        dup_waste = data.get("duplicate_stats", {}).get("total_wasted_bytes", 0)

        self.total_storage_card.value_lbl.setText(format_bytes(total))  # type: ignore
        self.free_storage_card.value_lbl.setText(format_bytes(free))    # type: ignore
        self.duplicate_card.value_lbl.setText(format_bytes(dup_waste))  # type: ignore

        # Populate Reclaimable Caches KPI
        reclaimable_b = 0
        if hasattr(self, "_sweeper_items") and self._sweeper_items:
            reclaimable_b = sum(it.get("size_bytes", 0) for it in self._sweeper_items)
        if hasattr(self, "caches_card") and hasattr(self.caches_card, "value_lbl"):
            self.caches_card.value_lbl.setText(format_bytes(reclaimable_b) if reclaimable_b > 0 else "Scanning...")

        # Categories
        cats = data.get("category_distribution", [])
        if hasattr(self, "storage_donut"):
            used_b = max(1, total - free) if total > free else sum(c.get("total_bytes", 0) for c in cats)
            self.storage_donut.set_data(cats, total_bytes=used_b)

        self.cat_table.setUpdatesEnabled(False)
        self.cat_table.setRowCount(len(cats))
        for row, c in enumerate(cats):
            self.cat_table.setItem(row, 0, QTableWidgetItem(wrap_text_smart(c["category"], 20)))
            self.cat_table.setItem(row, 1, QTableWidgetItem(format_bytes(c["total_bytes"])))
            self.cat_table.setItem(row, 2, QTableWidgetItem(f"{c['file_count']:,}"))
        self.cat_table.setUpdatesEnabled(True)
        self.cat_table.resizeRowsToContents()
        for r in range(self.cat_table.rowCount()):
            if self.cat_table.rowHeight(r) < 30:
                self.cat_table.setRowHeight(r, 30)

        # Largest Files
        l_files = data.get("largest_files", [])
        self.dash_lf_table.setUpdatesEnabled(False)
        self.dash_lf_table.setRowCount(len(l_files))
        for row, f in enumerate(l_files):
            fn_item = QTableWidgetItem(wrap_text_smart(f["filename"], 22))
            fn_item.setData(Qt.UserRole, f.get("path", ""))
            fn_item.setToolTip(f"{f.get('filename')}\nPath: {f.get('path', '')}")
            self.dash_lf_table.setItem(row, 0, fn_item)
            self.dash_lf_table.setItem(row, 1, QTableWidgetItem(f["category"]))
            self.dash_lf_table.setItem(row, 2, QTableWidgetItem(format_bytes(f["size_bytes"])))
        self.dash_lf_table.setUpdatesEnabled(True)
        self.dash_lf_table.resizeRowsToContents()
        for r in range(self.dash_lf_table.rowCount()):
            if self.dash_lf_table.rowHeight(r) < 32:
                self.dash_lf_table.setRowHeight(r, 32)

        self._check_and_reset_activity_bar()
        self._set_status_action("Dashboard telemetry updated.")

    def _run_smart_clean_hero(self):
        """Executes a 1-click batch clean of low-risk temporary caches and empty folders."""
        ans = QMessageBox.question(
            self,
            "⚡ 1-Click Smart Clean",
            "Smart Clean will automatically sweep safe temporary caches (%TEMP%, browser caches, pip/npm caches) "
            "and prune safe 0-byte empty folders.\n\n"
            "🛡️ 100% Safe: Active files locked by running apps are safely skipped.\n\n"
            "Do you want to proceed?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return

        self.smart_clean_btn.setEnabled(False)
        self.smart_clean_btn.setText("⏳ Cleaning...")
        self.top_pbar.setRange(0, 0)
        self._set_status_action("⚡ Smart Clean: Sweeping temporary caches & empty folders...")

        def _do_smart_clean():
            items = CleanupService.scan_sweeper_caches()
            safe_targets = [it for it in items if it.get("risk_level") == "SAFE" and it.get("size_bytes", 0) > 0]
            clean_res = CleanupService.execute_sweeper_clean(safe_targets) if safe_targets else {"total_freed_bytes": 0}

            from engines.folder_analyzer.analyzer import FolderAnalyzer
            empty_dirs = AnalyticsService.get_empty_folders(limit=100)
            paths = [d["path"] for d in empty_dirs if d.get("path")]
            prune_res = FolderAnalyzer.prune_empty_folders(paths) if paths else {"pruned_count": 0}

            return {
                "freed_bytes": clean_res.get("total_freed_bytes", 0),
                "files_cleaned": clean_res.get("total_files_cleaned", 0),
                "empty_pruned": prune_res.get("pruned_count", 0),
            }

        self._smart_clean_worker = GenericTaskWorker(_do_smart_clean)
        self._smart_clean_worker.task_finished.connect(self._on_smart_clean_finished)
        self._smart_clean_worker.task_failed.connect(lambda err: (
            self.smart_clean_btn.setEnabled(True),
            self.smart_clean_btn.setText("⚡ Smart Clean Now"),
            self._check_and_reset_activity_bar(),
            QMessageBox.warning(self, "Clean Error", f"Error during clean: {err}")
        ))
        start_worker(self._smart_clean_worker)

    def _on_smart_clean_finished(self, res: dict):
        self._check_and_reset_activity_bar()
        self.smart_clean_btn.setEnabled(True)
        self.smart_clean_btn.setText("⚡ Smart Clean Now")

        freed_str = format_bytes(res.get("freed_bytes", 0))
        pruned_count = res.get("empty_pruned", 0)

        self.sc_desc.setText(f"🎉 Success! Reclaimed {freed_str} and pruned {pruned_count} empty folders.")
        self.smart_clean_banner.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #163628, stop:1 #1c1c28);"
            "border: 1px solid #236c46; border-radius: 10px; padding: 12px 16px;"
        )

        QMessageBox.information(
            self,
            "Smart Clean Complete",
            f"🎉 1-Click Smart Clean Finished!\n\n"
            f"• Space Reclaimed: {freed_str}\n"
            f"• Empty Folders Pruned: {pruned_count}\n"
            f"• Status: Primary drive optimized and running lean.",
        )
        self.refresh_dashboard()

    def _on_dash_lf_double_clicked(self, row: int, col: int):
        item = self.dash_lf_table.item(row, 0)
        if item:
            path = item.data(Qt.UserRole)
            if path:
                reveal_in_explorer(path)

    def refresh_folders(self):
        self._load_page_async(2, force=True)

    def _on_folders_loaded(self, breakdown: Dict[str, Any]):
        self._loaded_pages.add(2)
        if self.active_drives:
            self.treemap.set_available_drives([d["letter"] for d in self.active_drives])
        self.treemap.load_breakdown(breakdown)
        self._check_and_reset_activity_bar()
        self._set_status_action(f"Folder hierarchy loaded: {breakdown.get('path', '')}")

    def _on_treemap_navigate(self, folder_path: str):
        self._set_status_action(f"Analyzing {folder_path}...")
        self.top_pbar.setRange(0, 0)
        self._treemap_nav_worker = GenericTaskWorker(AnalyticsService.get_folder_breakdown, folder_path=folder_path)
        self._treemap_nav_worker.task_finished.connect(self._on_treemap_subfolder_loaded)
        self._treemap_nav_worker.task_failed.connect(lambda err: (self._check_and_reset_activity_bar(), QMessageBox.warning(self, "Folder Error", f"Could not load folder: {err}")))
        start_worker(self._treemap_nav_worker)

    def _on_treemap_subfolder_loaded(self, breakdown: Dict[str, Any]):
        self.treemap.load_breakdown(breakdown)
        self._check_and_reset_activity_bar()
        self._set_status_action(f"Navigated to: {breakdown.get('path', '')}")

    def _on_empty_folders_clicked(self):
        self._set_status_action("Discovering empty folders...")
        self.top_pbar.setRange(0, 0)
        self._empty_folders_worker = GenericTaskWorker(AnalyticsService.get_empty_folders, limit=200)
        self._empty_folders_worker.task_finished.connect(self._on_empty_folders_loaded)
        self._empty_folders_worker.task_failed.connect(lambda err: (self._check_and_reset_activity_bar(), QMessageBox.warning(self, "Error", f"Empty folders scan error: {err}")))
        start_worker(self._empty_folders_worker)

    def _on_empty_folders_loaded(self, empty_folders: List[Dict[str, Any]]):
        self._check_and_reset_activity_bar()
        self._set_status_action(f"Discovered {len(empty_folders):,} empty directories.")
        from apps.desktop.components.treemap_widget import EmptyFoldersDialog
        dialog = EmptyFoldersDialog(empty_folders, self, on_pruned_callback=lambda: self._on_treemap_navigate(self.treemap.current_path))
        dialog.exec()

    def refresh_large_files(self, tier: Optional[str] = None):
        t = tier or self._current_lf_tier
        self._current_lf_tier = t
        self._load_page_async(3, force=True, tier=t)

    def _on_lf_tier_changed(self, tier: str):
        self._current_lf_tier = tier
        self.refresh_large_files(tier=tier)

    def _on_lf_category_changed(self, cat_text: str):
        self._current_lf_category = "All" if cat_text == "All Categories" else cat_text
        self._populate_lf_table()

    def _on_large_files_loaded(self, res: Dict[str, Any]):
        self._loaded_pages.add(3)
        self._raw_lf_items = res.get("items", [])
        self._populate_lf_table()
        self._check_and_reset_activity_bar()
        self._set_status_action(f"Loaded {len(self._raw_lf_items)} large files.")

    def _populate_lf_table(self):
        items = self._raw_lf_items
        cat_filter = self._current_lf_category
        search_term = self.lf_search_input.text().strip().lower() if hasattr(self, "lf_search_input") else ""

        filtered = []
        for item in items:
            if cat_filter != "All" and item.get("category") != cat_filter:
                continue
            if search_term:
                fn = item.get("filename", "").lower()
                fp = item.get("path", "").lower()
                ext = (item.get("extension") or "").lower()
                if search_term not in fn and search_term not in fp and search_term not in ext:
                    continue
            filtered.append(item)

        total_bytes = sum(it.get("size_bytes", 0) for it in filtered)
        protected_count = sum(1 for it in filtered if it.get("is_protected"))

        if hasattr(self, "lf_summary_lbl"):
            self.lf_summary_lbl.setText(
                f"Showing {len(filtered):,} files • {format_bytes(total_bytes)} total • {protected_count} protected"
            )

        self.lf_table.blockSignals(True)
        self.lf_table.setUpdatesEnabled(False)
        self.lf_table.setSortingEnabled(False)
        self.lf_table.setRowCount(len(filtered))

        for row, item in enumerate(filtered):
            is_prot = item.get("is_protected", False)
            size_b = item.get("size_bytes", 0)
            path = item.get("path", "")
            filename = item.get("filename", "")
            category = item.get("category", "General")

            # Column 0: Select Checkbox
            chk_item = QTableWidgetItem()
            if is_prot:
                chk_item.setFlags(Qt.ItemIsSelectable)
                chk_item.setCheckState(Qt.Unchecked)
                chk_item.setToolTip("System protected file. Excluded from Recycle Bin.")
            else:
                chk_item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                chk_item.setCheckState(Qt.Unchecked)
                chk_item.setToolTip("Select to review for Recycle Bin")
            chk_item.setData(Qt.UserRole, path)
            self.lf_table.setItem(row, 0, chk_item)

            # Column 1: Filename (Bold)
            fn_item = QTableWidgetItem(wrap_text_smart(filename, 22))
            fn_font = fn_item.font()
            fn_font.setBold(True)
            fn_item.setFont(fn_font)
            fn_item.setData(Qt.UserRole, path)
            fn_item.setToolTip(f"{filename}\nPath: {path}")
            self.lf_table.setItem(row, 1, fn_item)

            # Column 2: Size (Numeric sorting)
            sz_item = NumericTableWidgetItem(format_bytes(size_b), size_b)
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.lf_table.setItem(row, 2, sz_item)

            # Column 3: Category
            cat_item = QTableWidgetItem(category)
            self.lf_table.setItem(row, 3, cat_item)

            # Column 4: Status Badge
            if is_prot:
                st_item = QTableWidgetItem("🔒 Protected")
                st_item.setForeground(Qt.red)
                st_item.setToolTip("Windows system-critical file. Cannot be deleted.")
            else:
                st_item = QTableWidgetItem("✓ Safe to Recycle")
                st_item.setForeground(Qt.cyan)
                st_item.setToolTip("User file. Eligible for Windows Recycle Bin.")
            self.lf_table.setItem(row, 4, st_item)

            # Column 5: Path
            p_item = QTableWidgetItem(wrap_text_smart(path, 28))
            p_item.setData(Qt.UserRole, path)
            p_item.setForeground(Qt.gray)
            p_item.setToolTip(path)
            self.lf_table.setItem(row, 5, p_item)

        self.lf_table.setSortingEnabled(True)
        self.lf_table.setUpdatesEnabled(True)
        self.lf_table.resizeRowsToContents()
        for r in range(self.lf_table.rowCount()):
            if self.lf_table.rowHeight(r) < 32:
                self.lf_table.setRowHeight(r, 32)
        self.lf_table.blockSignals(False)
        self._update_lf_selection_stats()

    def _on_lf_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            self._update_lf_selection_stats()

    def _update_lf_selection_stats(self):
        checked_count = 0
        checked_bytes = 0
        for r in range(self.lf_table.rowCount()):
            chk = self.lf_table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                checked_count += 1
                sz_item = self.lf_table.item(r, 2)
                if isinstance(sz_item, NumericTableWidgetItem):
                    checked_bytes += sz_item.sort_key

        if hasattr(self, "lf_recycle_btn"):
            if checked_count > 0:
                self.lf_recycle_btn.setText(f"🗑️ Review Selected ({checked_count} • {format_bytes(checked_bytes)})")
            else:
                self.lf_recycle_btn.setText("🗑️ Review Selected for Recycle")

    def _select_all_large_files(self):
        self.lf_table.blockSignals(True)
        for r in range(self.lf_table.rowCount()):
            chk = self.lf_table.item(r, 0)
            if chk and (chk.flags() & Qt.ItemIsUserCheckable):
                chk.setCheckState(Qt.Checked)
        self.lf_table.blockSignals(False)
        self._update_lf_selection_stats()

    def _deselect_all_large_files(self):
        self.lf_table.blockSignals(True)
        for r in range(self.lf_table.rowCount()):
            chk = self.lf_table.item(r, 0)
            if chk and (chk.flags() & Qt.ItemIsUserCheckable):
                chk.setCheckState(Qt.Unchecked)
        self.lf_table.blockSignals(False)
        self._update_lf_selection_stats()

    def _open_selected_file_location(self):
        curr_row = self.lf_table.currentRow()
        if curr_row >= 0:
            p_item = self.lf_table.item(curr_row, 5)
            if p_item:
                target_p = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
                if target_p:
                    reveal_in_explorer(target_p)
                    return
        QMessageBox.information(self, "No Row Selected", "Please click on a file in the table to open its location.")

    def _compact_selected_large_file(self):
        curr_row = self.lf_table.currentRow()
        if curr_row >= 0:
            p_item = self.lf_table.item(curr_row, 5)
            if p_item:
                path = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
                if path:
                    target_to_compact = os.path.dirname(path) if os.path.isfile(path) else path
                    dlg = CompressionDialog(target_path=target_to_compact, parent=self)
                    dlg.exec()
                    return
        QMessageBox.information(self, "No Row Selected", "Please select a file to compact its folder.")

    def _on_lf_cell_double_clicked(self, row: int, col: int):
        p_item = self.lf_table.item(row, 5)
        if p_item:
            target_p = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
            if target_p:
                reveal_in_explorer(target_p)

    def _show_lf_context_menu(self, pos):
        item = self.lf_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        p_item = self.lf_table.item(row, 5)
        path = (p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")) if p_item else ""
        if not path:
            return

        menu = QMenu(self)
        open_action = menu.addAction("📂 Reveal in File Explorer")
        copy_action = menu.addAction("📋 Copy Full Path")
        compact_action = menu.addAction("📦 Compact Folder (NTFS LZX)...")
        menu.addSeparator()
        recycle_action = menu.addAction("🗑️ Review for Recycle Bin")

        action = menu.exec(QCursor.pos())
        if action == open_action:
            reveal_in_explorer(path)
        elif action == copy_action:
            QApplication.clipboard().setText(path)
            self._set_status_action(f"Copied to clipboard: {path}")
        elif action == compact_action:
            target_to_compact = os.path.dirname(path) if os.path.isfile(path) else path
            dlg = CompressionDialog(target_path=target_to_compact, parent=self)
            dlg.exec()
        elif action == recycle_action:
            preview = CleanupService.preview([path])
            valid_items = preview.get("valid_items", [])
            if not valid_items:
                QMessageBox.information(
                    self,
                    "Protected System File",
                    "This file is a protected Windows system file and cannot be moved to the Recycle Bin."
                )
                return
            dialog = CleanupApprovalDialog(valid_items, self)
            if dialog.exec() and dialog.approved:
                res = CleanupService.approve_and_execute(valid_items)
                QMessageBox.information(
                    self,
                    "Cleanup Finished",
                    f"Recycled {res['success_count']} items ({format_bytes(res['freed_bytes'])} freed)."
                )
                self.refresh_large_files(self._current_lf_tier)
                self.refresh_dashboard()

    def refresh_duplicates(self):
        self._load_page_async(4, force=True)

    def _on_duplicates_loaded(self, dups: List[Dict[str, Any]]):
        self._loaded_pages.add(4)
        self._raw_duplicates = dups
        self._filter_and_display_duplicates()
        self._check_and_reset_activity_bar()

    def _filter_and_display_duplicates(self):
        """Filters duplicate groups in real time based on user search term."""
        search_term = self.dup_search_input.text().strip().lower() if hasattr(self, "dup_search_input") else ""
        if not search_term:
            self._filtered_duplicates = list(self._raw_duplicates)
        else:
            self._filtered_duplicates = []
            for d in self._raw_duplicates:
                items = d.get("items", [])
                match = any(search_term in it.get("path", "").lower() for it in items)
                if match:
                    self._filtered_duplicates.append(d)

        dups = self._filtered_duplicates
        total_wasted = sum(d["wasted_bytes"] for d in dups)
        self.dup_summary_lbl.setText(f"{len(dups):,} duplicate groups • {format_bytes(total_wasted)} recoverable")

        self.dup_table.setUpdatesEnabled(False)
        self.dup_table.setRowCount(len(dups))
        for row, d in enumerate(dups):
            items = d.get("items", [])
            first_path = items[0]["path"] if items else "Duplicate Group"
            sample_name = os.path.basename(first_path)

            fn_item = QTableWidgetItem(f"📄 {wrap_text_smart(sample_name, 25)}")
            fn_item.setData(Qt.UserRole, d["id"])
            fn_item.setToolTip(f"SHA-256: {d['sha256']}\nFirst path: {first_path}")
            self.dup_table.setItem(row, 0, fn_item)

            self.dup_table.setItem(row, 1, QTableWidgetItem(d.get("category", "General")))

            sz_item = NumericTableWidgetItem(format_bytes(d["size_bytes"]), d["size_bytes"])
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.dup_table.setItem(row, 2, sz_item)

            cp_item = QTableWidgetItem(str(d["file_count"]))
            cp_item.setTextAlignment(Qt.AlignCenter)
            self.dup_table.setItem(row, 3, cp_item)

            w_item = NumericTableWidgetItem(format_bytes(d["wasted_bytes"]), d["wasted_bytes"])
            w_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            w_item.setForeground(Qt.cyan)
            self.dup_table.setItem(row, 4, w_item)

        self.dup_table.setUpdatesEnabled(True)
        self.dup_table.resizeRowsToContents()
        for r in range(self.dup_table.rowCount()):
            if self.dup_table.rowHeight(r) < 32:
                self.dup_table.setRowHeight(r, 32)

        if dups:
            self.dup_table.selectRow(0)
            self._display_duplicate_group_items(dups[0])
        else:
            self.dup_items_table.setRowCount(0)
            self.dup_group_details_lbl.setText("No matching duplicate files detected.")

    def _on_dup_group_selected(self):
        selected_rows = self.dup_table.selectionModel().selectedRows()
        if not selected_rows:
            return
        row = selected_rows[0].row()
        if 0 <= row < len(self._filtered_duplicates):
            self._selected_dup_group = self._filtered_duplicates[row]
            self._display_duplicate_group_items(self._selected_dup_group)

    def _display_duplicate_group_items(self, group: Dict[str, Any]):
        items = group.get("items", [])
        self.dup_group_details_lbl.setText(
            f"<b>{len(items)} instances of '{os.path.basename(items[0]['path']) if items else 'file'}'</b> ({format_bytes(group['size_bytes'])} each):"
        )
        self.dup_items_table.setUpdatesEnabled(False)
        self.dup_items_table.setRowCount(len(items))

        for row, it in enumerate(items):
            is_orig = it.get("is_suggested_original", (row == 0))
            path = it.get("path", "")

            # Checkbox: By default, check duplicates (non-originals)
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked if is_orig else Qt.Checked)
            chk.setData(Qt.UserRole, path)
            self.dup_items_table.setItem(row, 0, chk)

            # Status
            if is_orig:
                st = QTableWidgetItem("⭐ Original (Keep)")
                st.setForeground(Qt.green)
            else:
                st = QTableWidgetItem("🗑️ Redundant Copy")
                st.setForeground(Qt.yellow)
            self.dup_items_table.setItem(row, 1, st)

            # Full Path
            p_item = QTableWidgetItem(wrap_text_smart(path, 30))
            p_item.setData(Qt.UserRole, path)
            p_item.setToolTip(path)
            self.dup_items_table.setItem(row, 2, p_item)

            # Action hint
            act = QTableWidgetItem("Double-click to open")
            act.setForeground(Qt.gray)
            self.dup_items_table.setItem(row, 3, act)

        self.dup_items_table.setUpdatesEnabled(True)
        self.dup_items_table.resizeRowsToContents()
        for r in range(self.dup_items_table.rowCount()):
            if self.dup_items_table.rowHeight(r) < 32:
                self.dup_items_table.setRowHeight(r, 32)

    def _auto_select_duplicate_copies(self):
        """Automatically checks redundant copy rows across visible items."""
        for r in range(self.dup_items_table.rowCount()):
            st_item = self.dup_items_table.item(r, 1)
            chk = self.dup_items_table.item(r, 0)
            if chk and st_item:
                chk.setCheckState(Qt.Checked if "Redundant" in st_item.text() else Qt.Unchecked)

    def _deselect_all_duplicate_copies(self):
        """Unchecks all rows in the duplicate detail table."""
        for r in range(self.dup_items_table.rowCount()):
            chk = self.dup_items_table.item(r, 0)
            if chk:
                chk.setCheckState(Qt.Unchecked)

    def _recycle_selected_duplicates(self):
        """Sends checked duplicate copies into the Windows Recycle Bin after confirmation."""
        paths_to_recycle = []
        for r in range(self.dup_items_table.rowCount()):
            chk = self.dup_items_table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                path = chk.data(Qt.UserRole)
                if path:
                    paths_to_recycle.append(path)

        if not paths_to_recycle:
            QMessageBox.warning(self, "No Selection", "Please check one or more duplicate files to recycle.")
            return

        preview = CleanupService.preview(paths_to_recycle)
        valid_items = preview.get("valid_items", [])
        if not valid_items:
            QMessageBox.information(
                self,
                "Protected System Files",
                "None of the selected duplicate files can be recycled because they are protected Windows files or already deleted.",
            )
            return

        dialog = CleanupApprovalDialog(valid_items, self)
        if dialog.exec() and dialog.approved:
            res = CleanupService.approve_and_execute(valid_items)
            QMessageBox.information(
                self,
                "Recycle Bin Complete",
                f"Successfully recycled {res['success_count']} duplicate items ({format_bytes(res['freed_bytes'])} freed).",
            )
            self.refresh_duplicates()
            self.refresh_dashboard()

    def _open_selected_dup_in_explorer(self):
        curr_row = self.dup_items_table.currentRow()
        if curr_row >= 0:
            p_item = self.dup_items_table.item(curr_row, 2)
            if p_item:
                target_p = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
                if target_p:
                    reveal_in_explorer(target_p)
                    return
        QMessageBox.information(self, "No Row Selected", "Please select a duplicate file row to open its location.")

    def _copy_selected_dup_path(self):
        curr_row = self.dup_items_table.currentRow()
        if curr_row >= 0:
            p_item = self.dup_items_table.item(curr_row, 2)
            if p_item:
                target_p = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
                if target_p:
                    QApplication.clipboard().setText(target_p)
                    self._set_status_action(f"Copied: {target_p}")
                    return

    def _hardlink_selected_duplicates(self):
        """Replaces checked duplicate files with NTFS Hardlinks to the keeper file."""
        keeper_path = None
        dup_paths = []
        for r in range(self.dup_items_table.rowCount()):
            chk = self.dup_items_table.item(r, 0)
            p_item = self.dup_items_table.item(r, 2)
            st_item = self.dup_items_table.item(r, 1)
            if not p_item or not p_item.text():
                continue
            path = p_item.text()
            if st_item and "Master" in st_item.text() and not keeper_path:
                keeper_path = path
            elif chk and chk.checkState() == Qt.Checked:
                dup_paths.append(path)
            elif not keeper_path:
                keeper_path = path

        if not keeper_path or not dup_paths:
            QMessageBox.warning(self, "No Duplicates Checked", "Please check one or more duplicate files to convert into NTFS Hardlinks.")
            return

        confirm = QMessageBox.question(
            self,
            "🔗 NTFS Hardlink Deduplication",
            f"Convert {len(dup_paths)} duplicate file(s) into NTFS Hardlinks to '{os.path.basename(keeper_path)}'?\n\n"
            "🛡️ Zero Risk: All files remain accessible at their original paths and programs continue working normally, "
            "but identical disk sectors are consolidated—reclaiming 100% of the duplicate disk space.\n\n"
            "Proceed?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes
        )
        if confirm == QMessageBox.Yes:
            res = HardlinkDeduplicator.deduplicate_to_hardlinks(keeper_path, dup_paths)
            if res.get("converted_count", 0) > 0:
                reclaimed = format_bytes(res.get("reclaimed_bytes", 0))
                QMessageBox.information(
                    self,
                    "Hardlink Deduplication Complete",
                    f"🎉 Successfully converted {res['converted_count']} duplicate file(s) into NTFS hardlinks!\n\n"
                    f"Reclaimed {reclaimed} of physical disk space with zero broken paths."
                )
                self._load_page_async(4, force=True)
            else:
                err_msg = "\n".join(f"{f['path']}: {f['reason']}" for f in res.get("failed_paths", []))
                QMessageBox.warning(self, "Hardlink Incomplete", f"Could not create hardlinks:\n\n{err_msg or res.get('error')}")

    def _open_disk_benchmark_dialog(self):
        letters = [d.get("letter", "C:") for d in self.active_drives] if self.active_drives else ["C:"]
        dlg = DiskBenchmarkDialog(letters, self)
        dlg.exec()

    def _on_dup_item_double_clicked(self, row: int, col: int):
        p_item = self.dup_items_table.item(row, 2)
        if p_item and p_item.text():
            reveal_in_explorer(p_item.text())

    def _run_duplicate_scan(self):
        """Asynchronous non-blocking duplicate detection."""
        self.scan_dup_btn.setEnabled(False)
        self.dup_summary_lbl.setText("Analyzing content hashes in background...")
        self._set_status_action("Running SHA-256 duplicate content detection...")
        self.top_pbar.setRange(0, 0)

        self.current_task_worker = GenericTaskWorker(AnalyticsService.run_duplicate_analysis)
        self.current_task_worker.task_finished.connect(self._on_duplicate_scan_finished)
        self.current_task_worker.task_failed.connect(lambda err: (self.scan_dup_btn.setEnabled(True), self._check_and_reset_activity_bar(), QMessageBox.warning(self, "Error", f"Duplicate scan error: {err}")))
        start_worker(self.current_task_worker)

    def _on_duplicate_scan_finished(self, groups_count):
        self.scan_dup_btn.setEnabled(True)
        self._check_and_reset_activity_bar()
        self.refresh_duplicates()
        QMessageBox.information(self, "Duplicate Detection", f"Found {groups_count} duplicate content groups.")

    def refresh_cleanup(self):
        self._load_page_async(5, force=True)

    def _on_cleanup_loaded(self, recs: List[Dict[str, Any]]):
        self._loaded_pages.add(5)
        self._raw_recommendations = recs
        self._populate_cleanup_table()
        self._check_and_reset_activity_bar()

    def _populate_cleanup_table(self):
        search_term = self.rec_search_input.text().strip().lower() if hasattr(self, "rec_search_input") else ""
        filtered = []
        for r in self._raw_recommendations:
            if not search_term:
                filtered.append(r)
            else:
                name = r.get("name", "").lower()
                rtype = r.get("type", "").lower()
                reason = r.get("reason", "").lower()
                if search_term in name or search_term in rtype or search_term in reason:
                    filtered.append(r)

        if hasattr(self, "rec_summary_lbl"):
            total_b = sum(r.get("size_bytes", 0) for r in filtered)
            self.rec_summary_lbl.setText(f"{len(filtered)} suggestions • {format_bytes(total_b)} recoverable")

        self.rec_table.setUpdatesEnabled(False)
        self.rec_table.setRowCount(len(filtered))
        for row, r in enumerate(filtered):
            fn_item = QTableWidgetItem(wrap_text_smart(r["name"], 24))
            fn_item.setData(Qt.UserRole, r.get("path", ""))
            fn_item.setToolTip(f"{r.get('name')}\nPath: {r.get('path', '')}")
            self.rec_table.setItem(row, 0, fn_item)

            r_item = QTableWidgetItem(r["risk_level"])
            if r["risk_level"] == "LOW":
                r_item.setForeground(Qt.green)
            else:
                r_item.setForeground(Qt.yellow)
            self.rec_table.setItem(row, 1, r_item)
            self.rec_table.setItem(row, 2, QTableWidgetItem(r["type"]))
            self.rec_table.setItem(row, 3, QTableWidgetItem(format_bytes(r["size_bytes"])))
            self.rec_table.setItem(row, 4, QTableWidgetItem(wrap_text_smart(r["reason"], 28)))
        self.rec_table.setUpdatesEnabled(True)
        self.rec_table.resizeRowsToContents()
        for r in range(self.rec_table.rowCount()):
            if self.rec_table.rowHeight(r) < 32:
                self.rec_table.setRowHeight(r, 32)

    def _on_rec_item_double_clicked(self, row: int, col: int):
        item = self.rec_table.item(row, 0)
        if item:
            path = item.data(Qt.UserRole)
            if path:
                reveal_in_explorer(path)

    def _refresh_recommendations(self):
        """Asynchronous non-blocking recommendation generation."""
        self.refresh_rec_btn.setEnabled(False)
        self._set_status_action("Generating cleanup recommendations...")
        self.top_pbar.setRange(0, 0)

        self.current_task_worker = GenericTaskWorker(AnalyticsService.generate_recommendations)
        self.current_task_worker.task_finished.connect(self._on_recommendations_finished)
        self.current_task_worker.task_failed.connect(lambda err: (self.refresh_rec_btn.setEnabled(True), self._check_and_reset_activity_bar(), QMessageBox.warning(self, "Error", f"Recommendation error: {err}")))
        start_worker(self.current_task_worker)

    def _on_recommendations_finished(self, count):
        self.refresh_rec_btn.setEnabled(True)
        self._check_and_reset_activity_bar()
        self.refresh_cleanup()
        QMessageBox.information(self, "Recommendations", f"Generated {count} cleanup suggestions.")

    def _execute_cleanup_from_recs(self):
        selected_rows = set(index.row() for index in self.rec_table.selectedIndexes())
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select items in the table to review for cleanup.")
            return

        recs = AnalyticsService.get_recommendations()
        items_to_review = [recs[r] for r in selected_rows if r < len(recs)]

        dialog = CleanupApprovalDialog(items_to_review, self)
        if dialog.exec() and dialog.approved:
            res = CleanupService.approve_and_execute(items_to_review)
            QMessageBox.information(
                self,
                "Recycle Bin Complete",
                f"Successfully recycled {res['success_count']} items ({format_bytes(res['freed_bytes'])} freed).\n"
                f"Failed: {res['failure_count']}",
            )
            self.refresh_cleanup()
            self.refresh_dashboard()

    def _scan_sweeper_caches(self):
        """Dispatches non-blocking scan of system, browser, and developer cache targets."""
        if hasattr(self, "scan_sweeper_btn"):
            self.scan_sweeper_btn.setEnabled(False)
        self._set_status_action("Scanning system, browser & developer caches...")
        self.top_pbar.setRange(0, 0)
        self._sweeper_scan_worker = GenericTaskWorker(CleanupService.scan_sweeper_caches)
        self._sweeper_scan_worker.task_finished.connect(self._on_sweeper_scanned)
        self._sweeper_scan_worker.task_failed.connect(lambda err: (
            self.scan_sweeper_btn.setEnabled(True) if hasattr(self, "scan_sweeper_btn") else None,
            self._check_and_reset_activity_bar(),
            QMessageBox.warning(self, "Sweeper Error", f"Failed to scan caches: {err}")
        ))
        start_worker(self._sweeper_scan_worker)

    def _on_sweeper_scanned(self, items: List[Dict[str, Any]]):
        if hasattr(self, "scan_sweeper_btn"):
            self.scan_sweeper_btn.setEnabled(True)
        self._sweeper_items = list(items or [])
        self._populate_sweeper_table()
        self._check_and_reset_activity_bar()
        total_bytes = sum(it.get("size_bytes", 0) for it in self._sweeper_items)
        if hasattr(self, "caches_card") and hasattr(self.caches_card, "value_lbl"):
            self.caches_card.value_lbl.setText(format_bytes(total_bytes))
        self._set_status_action(f"Discovered {format_bytes(total_bytes)} across {len(self._sweeper_items)} cache categories.")

    def _populate_sweeper_table(self):
        if not hasattr(self, "sweeper_table"):
            return

        cat_filter = self.sweeper_cat_combo.currentData() if hasattr(self, "sweeper_cat_combo") else "ALL"
        items = self._sweeper_items
        if cat_filter and cat_filter != "ALL":
            items = [it for it in items if it.get("category") == cat_filter]

        CAT_NAMES = {
            "SYSTEM": "🪟 Windows System",
            "BROWSERS": "🌐 Web Browsers",
            "DEVELOPER": "💻 Developer Artifacts",
        }

        self.sweeper_table.blockSignals(True)
        self.sweeper_table.setUpdatesEnabled(False)
        self.sweeper_table.setRowCount(len(items))

        for row, it in enumerate(items):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            has_bytes = (it.get("size_bytes", 0) > 0)
            is_default = it.get("default_checked", False) and has_bytes
            chk.setCheckState(Qt.Checked if is_default else Qt.Unchecked)
            chk.setData(Qt.UserRole, it.get("id"))
            self.sweeper_table.setItem(row, 0, chk)

            # Col 1: Category
            cat_str = CAT_NAMES.get(it.get("category", ""), it.get("category", ""))
            c_item = QTableWidgetItem(cat_str)
            if it.get("category") == "DEVELOPER":
                c_item.setForeground(QColor("#60cdff"))
            elif it.get("category") == "SYSTEM":
                c_item.setForeground(QColor("#00bcd4"))
            else:
                c_item.setForeground(QColor("#ffb74d"))
            self.sweeper_table.setItem(row, 1, c_item)

            # Col 2: Name
            n_item = QTableWidgetItem(wrap_text_smart(it.get("name", ""), 22))
            n_item.setToolTip(it.get("name", ""))
            fnt = n_item.font()
            fnt.setBold(True)
            n_item.setFont(fnt)
            self.sweeper_table.setItem(row, 2, n_item)

            # Col 3: Reclaimable Size
            sz = it.get("size_bytes", 0)
            sz_item = NumericTableWidgetItem(format_bytes(sz), sz)
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if sz > 1024 * 1024 * 1024:
                sz_item.setForeground(QColor("#ff5252"))
            elif sz > 100 * 1024 * 1024:
                sz_item.setForeground(QColor("#ffb74d"))
            self.sweeper_table.setItem(row, 3, sz_item)

            # Col 4: Items Count
            cnt = it.get("file_count", 0)
            cnt_str = f"{cnt:,} files" if cnt > 0 else ("Found" if it.get("exists") else "0 files")
            cnt_item = QTableWidgetItem(cnt_str)
            cnt_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.sweeper_table.setItem(row, 4, cnt_item)

            # Col 5: Description
            desc = it.get("description", "")
            target_path = it.get("target_path", "")
            full_desc = f"{desc} ({target_path})" if target_path and target_path != "Multiple Project Directories" else desc
            d_item = QTableWidgetItem(wrap_text_smart(full_desc, 30))
            d_item.setData(Qt.UserRole, target_path)
            d_item.setToolTip(f"Double-click to open location: {target_path}")
            self.sweeper_table.setItem(row, 5, d_item)

        self.sweeper_table.setUpdatesEnabled(True)
        self.sweeper_table.resizeRowsToContents()
        for r in range(self.sweeper_table.rowCount()):
            if self.sweeper_table.rowHeight(r) < 32:
                self.sweeper_table.setRowHeight(r, 32)
        self.sweeper_table.blockSignals(False)
        self._update_sweeper_summary()

    def _filter_sweeper_table(self):
        self._populate_sweeper_table()

    def _select_safe_sweeper_items(self):
        self.sweeper_table.blockSignals(True)
        for r in range(self.sweeper_table.rowCount()):
            chk = self.sweeper_table.item(r, 0)
            if chk:
                target_id = chk.data(Qt.UserRole)
                item_def = next((it for it in self._sweeper_items if it.get("id") == target_id), None)
                if item_def and item_def.get("risk_level") == "SAFE" and item_def.get("size_bytes", 0) > 0:
                    chk.setCheckState(Qt.Checked)
                else:
                    chk.setCheckState(Qt.Unchecked)
        self.sweeper_table.blockSignals(False)
        self._update_sweeper_summary()

    def _clear_sweeper_selection(self):
        self.sweeper_table.blockSignals(True)
        for r in range(self.sweeper_table.rowCount()):
            chk = self.sweeper_table.item(r, 0)
            if chk:
                chk.setCheckState(Qt.Unchecked)
        self.sweeper_table.blockSignals(False)
        self._update_sweeper_summary()

    def _on_sweeper_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            self._update_sweeper_summary()

    def _update_sweeper_summary(self):
        if not hasattr(self, "sweeper_summary_lbl"):
            return
        total_selected = 0
        cnt_selected = 0
        for r in range(self.sweeper_table.rowCount()):
            chk = self.sweeper_table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                target_id = chk.data(Qt.UserRole)
                item_def = next((it for it in self._sweeper_items if it.get("id") == target_id), None)
                if item_def:
                    total_selected += item_def.get("size_bytes", 0)
                    cnt_selected += 1

        self.sweeper_summary_lbl.setText(f"Selected: {format_bytes(total_selected)} across {cnt_selected} targets")
        if hasattr(self, "exec_sweeper_btn"):
            self.exec_sweeper_btn.setText(f"🧹 Clean Selected Caches ({format_bytes(total_selected)})")
            self.exec_sweeper_btn.setEnabled(cnt_selected > 0)

    def _on_sweeper_cell_double_clicked(self, row: int, col: int):
        d_item = self.sweeper_table.item(row, 5)
        if d_item:
            p = d_item.data(Qt.UserRole)
            if p and os.path.exists(p):
                reveal_in_explorer(p)

    def _execute_sweeper_clean(self):
        items_to_clean: List[Dict[str, Any]] = []
        for r in range(self.sweeper_table.rowCount()):
            chk = self.sweeper_table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                target_id = chk.data(Qt.UserRole)
                item_def = next((it for it in self._sweeper_items if it.get("id") == target_id), None)
                if item_def and item_def.get("size_bytes", 0) > 0:
                    items_to_clean.append(item_def)

        if not items_to_clean:
            QMessageBox.information(self, "No Caches Selected", "Please select one or more caches with reclaimable storage.")
            return

        total_bytes = sum(it.get("size_bytes", 0) for it in items_to_clean)
        confirm = QMessageBox.question(
            self,
            "Confirm System & Developer Cleanup",
            f"Are you sure you want to clean {len(items_to_clean)} selected cache categories?\n\n"
            f"Estimated space to reclaim: {format_bytes(total_bytes)}\n\n"
            "Active files locked by running applications will be safely skipped.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        self._set_status_action("Cleaning selected system & developer caches...")
        self.top_pbar.setRange(0, 0)
        self.exec_sweeper_btn.setEnabled(False)

        self._sweeper_clean_worker = GenericTaskWorker(CleanupService.execute_sweeper_clean, items_to_clean)
        self._sweeper_clean_worker.task_finished.connect(self._on_sweeper_clean_finished)
        self._sweeper_clean_worker.task_failed.connect(lambda err: (self.exec_sweeper_btn.setEnabled(True), self._check_and_reset_activity_bar(), QMessageBox.warning(self, "Cleanup Error", f"Error during cleanup: {err}")))
        start_worker(self._sweeper_clean_worker)

    def _on_sweeper_clean_finished(self, res: Dict[str, Any]):
        self._check_and_reset_activity_bar()
        if hasattr(self, "exec_sweeper_btn"):
            self.exec_sweeper_btn.setEnabled(True)

        msg = (
            f"Cache Cleanup Complete!\n\n"
            f"• Successfully freed: {format_bytes(res.get('total_freed_bytes', 0))}\n"
            f"• Total files cleaned: {res.get('total_files_cleaned', 0):,}\n"
        )
        if res.get("total_failed", 0) > 0:
            msg += f"• Skipped in-use/locked files: {res.get('total_failed')}\n"

        QMessageBox.information(self, "Cache Sweeper Complete", msg)
        self._scan_sweeper_caches()
        self.refresh_dashboard()

    def _cleanup_selected_large_files(self):
        paths_to_clean: List[str] = []

        # 1. First prioritize checked rows in column 0
        for r in range(self.lf_table.rowCount()):
            chk = self.lf_table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                path = chk.data(Qt.UserRole) or (self.lf_table.item(r, 5).text() if self.lf_table.item(r, 5) else None)
                if path:
                    paths_to_clean.append(path)

        # 2. Fall back to selected rows if no checkboxes are checked
        if not paths_to_clean:
            selected_rows = set(index.row() for index in self.lf_table.selectedIndexes())
            for row in selected_rows:
                p_item = self.lf_table.item(row, 5)
                if p_item and p_item.text():
                    paths_to_clean.append(p_item.text())

        if not paths_to_clean:
            QMessageBox.warning(self, "No Selection", "Please check or select one or more files to review.")
            return

        preview = CleanupService.preview(paths_to_clean)
        valid_items = preview.get("valid_items", [])
        if not valid_items:
            QMessageBox.information(
                self,
                "Protected System Files",
                "None of the selected files can be recycled because they are protected Windows system files or do not exist on disk.",
            )
            return

        dialog = CleanupApprovalDialog(valid_items, self)
        if dialog.exec() and dialog.approved:
            res = CleanupService.approve_and_execute(valid_items)
            QMessageBox.information(
                self,
                "Cleanup Finished",
                f"Successfully recycled {res['success_count']} items ({format_bytes(res['freed_bytes'])} freed).",
            )
            self.refresh_large_files(self._current_lf_tier)
            self.refresh_dashboard()

    def refresh_health(self):
        self._load_page_async(6, force=True)

    def _on_health_loaded(self, data: List[Dict[str, Any]]):
        self._loaded_pages.add(6)
        self.health_table.setUpdatesEnabled(False)
        self.health_table.setRowCount(len(data))
        for row, h in enumerate(data):
            self.health_table.setItem(row, 0, QTableWidgetItem(str(h.get("device_id"))))
            fn = h.get("friendly_name", "Disk")
            fn_item = QTableWidgetItem(wrap_text_smart(fn, 25))
            fn_item.setToolTip(fn)
            self.health_table.setItem(row, 1, fn_item)

            status_str = h.get("health_status", "Healthy")
            st_item = QTableWidgetItem(status_str)
            if "health" in status_str.lower() or "ok" in status_str.lower() or "good" in status_str.lower():
                st_item.setForeground(Qt.green)
            elif "warn" in status_str.lower():
                st_item.setForeground(Qt.yellow)
            else:
                st_item.setForeground(Qt.red)
            self.health_table.setItem(row, 2, st_item)

            self.health_table.setItem(row, 3, QTableWidgetItem(h.get("media_type", "SSD")))
            self.health_table.setItem(row, 4, QTableWidgetItem(h.get("bus_type", "NVMe")))
        self.health_table.setUpdatesEnabled(True)
        self.health_table.resizeRowsToContents()
        for r in range(self.health_table.rowCount()):
            if self.health_table.rowHeight(r) < 32:
                self.health_table.setRowHeight(r, 32)
        self._check_and_reset_activity_bar()
        self._set_status_action("Hardware health and S.M.A.R.T. telemetry synchronized.")

    def refresh_history(self):
        self._load_page_async(7, force=True)

    def _on_history_loaded(self, scans: List[Dict[str, Any]]):
        self._loaded_pages.add(7)
        self.history_table.setUpdatesEnabled(False)
        self.history_table.setRowCount(len(scans))
        for row, s in enumerate(scans):
            self.history_table.setItem(row, 0, QTableWidgetItem(str(s["id"])))

            raw_path = s["target_path"]
            path_item = QTableWidgetItem(wrap_text_smart(raw_path, 30))
            path_item.setData(Qt.UserRole, raw_path)
            path_item.setToolTip(f"{raw_path}\nDouble-click to open in Explorer")
            self.history_table.setItem(row, 1, path_item)

            st_item = QTableWidgetItem(s["status"])
            if s["status"] == "COMPLETED":
                st_item.setForeground(Qt.green)
            elif s["status"] == "CANCELLED":
                st_item.setForeground(Qt.yellow)
            else:
                st_item.setForeground(Qt.red)
            self.history_table.setItem(row, 2, st_item)

            self.history_table.setItem(row, 3, QTableWidgetItem(f"{s['total_files']:,}"))
            self.history_table.setItem(row, 4, QTableWidgetItem(format_bytes(s["total_bytes"])))
        self.history_table.setUpdatesEnabled(True)
        self.history_table.resizeRowsToContents()
        for r in range(self.history_table.rowCount()):
            if self.history_table.rowHeight(r) < 32:
                self.history_table.setRowHeight(r, 32)
        self._check_and_reset_activity_bar()
        self._set_status_action("Scan history audit records updated.")

    def _on_history_double_clicked(self, row: int, col: int):
        item = self.history_table.item(row, 1)
        if item:
            path = item.data(Qt.UserRole)
            if path:
                reveal_in_explorer(path)

    def _browse_custom_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, "Select Directory to Scan")
        if chosen:
            self.target_combo.addItem(f"Folder: {chosen}", chosen)
            self.target_combo.setCurrentIndex(self.target_combo.count() - 1)

    def _start_scan_for_path(self, drive_or_path: str):
        path = drive_or_path + "\\" if len(drive_or_path) == 2 and drive_or_path[1] == ":" else drive_or_path
        self._execute_scan(path)

    def _toggle_scan(self):
        target = self.target_combo.currentData() or self.target_combo.currentText()
        if not target:
            return
        self._execute_scan(target)

    def _execute_scan(self, path: str):
        if self.current_scan_worker and self.current_scan_worker.isRunning():
            QMessageBox.warning(self, "Scan in Progress", "A scan is already active.")
            return

        self.scan_action_btn.setEnabled(False)
        self.cancel_scan_btn.setEnabled(True)
        self.top_pbar.setRange(0, 100)
        self.top_pbar.setValue(0)
        self.scan_metric_lbl.setText(f"Scanning {path}...")
        self._set_status_action(f"Deep disk indexing started on {path}")

        self.current_scan_worker = ScanWorker(target_path=path)
        self.current_scan_worker.progress_updated.connect(self._on_scan_progress)
        self.current_scan_worker.scan_finished.connect(self._on_scan_completed)
        start_worker(self.current_scan_worker)

    def _cancel_active_scan(self):
        if self.current_scan_worker:
            self.current_scan_worker.cancel()
            self.scan_metric_lbl.setText("Cancelling scan...")
            self._set_status_action("Cancelling active scan...")

    @Slot(dict)
    def _on_scan_progress(self, progress: dict):
        self.top_pbar.setValue(int(progress.get("percent", 0)))
        files = progress.get("files", 0)
        b = format_bytes(progress.get("bytes", 0))
        folder = os.path.basename(progress.get("folder", "")) or progress.get("folder", "")
        self.scan_metric_lbl.setText(f"{files:,} files ({b}) • In: {folder}")
        self._set_status_action(f"Indexing: {files:,} files scanned ({b})")

    @Slot(dict)
    def _on_scan_completed(self, status: dict):
        self.scan_action_btn.setEnabled(True)
        self.cancel_scan_btn.setEnabled(False)
        self.top_pbar.setValue(100)
        self.scan_metric_lbl.setText(f"Scan {status.get('status', 'Done')}: {status.get('total_files_found', 0):,} files indexed.")
        self._set_status_action(f"Scan completed: {status.get('total_files_found', 0):,} files indexed.")

        # Invalidate cached analytics and mark pages for refresh
        AnalyticsService.get_dashboard_summary = getattr(AnalyticsService, "get_dashboard_summary", None)
        self._loaded_pages.clear()

        # Automatically register scanned path for real-time live record auto-updates
        tpath = status.get("target_path") or (self.target_combo.currentData() or self.target_combo.currentText())
        if tpath and os.path.exists(tpath) and os.path.isdir(tpath):
            AutomationService.watch_directory(tpath)
            if hasattr(self, "watcher_btn"):
                self.watcher_btn.setText("🟢 Live Watcher: Active")

        # Asynchronously refresh active view
        curr = self.stack.currentIndex()
        self._load_page_async(curr, force=True)

    def _show_watcher_info(self):
        """Displays real-time file watcher status and allows user to add watched paths."""
        status = AutomationService.get_watcher_status()
        paths = status.get("watched_paths", [])
        paths_str = "\n".join(f"  • {p}" for p in paths) if paths else "  None currently registered."

        msg = QMessageBox(self)
        msg.setWindowTitle("Live Filesystem Watcher")
        is_active = status.get("running")
        msg.setText(
            f"<b>Real-Time Monitoring:</b> {'<font color=\"#60cdff\">ACTIVE</font>' if is_active else '<font color=\"#d83b01\">STOPPED</font>'}<br>"
            f"<b>Events Processed & Synced:</b> {status.get('events_processed', 0):,}<br><br>"
            f"<b>Monitored Directories (Changes auto-update database records):</b><br>"
            f"<pre style=\"background-color: #1e1e24; padding: 8px; border-radius: 4px;\">{paths_str}</pre>"
        )
        add_btn = msg.addButton("Watch New Folder...", QMessageBox.ActionRole)
        msg.addButton("Close", QMessageBox.RejectRole)
        msg.exec()

        if msg.clickedButton() == add_btn:
            chosen = QFileDialog.getExistingDirectory(self, "Select Folder to Watch in Real Time")
            if chosen:
                added = AutomationService.watch_directory(chosen)
                if added:
                    QMessageBox.information(
                        self,
                        "Folder Watch Registered",
                        f"Now monitoring:\n{chosen}\n\nAny file creations, edits, or deletions in this folder will auto-sync with the database.",
                    )

    def _run_auto_update_records(self):
        """Triggers non-blocking background record auto-update / reconciliation."""
        self.auto_update_btn.setEnabled(False)
        self.top_pbar.setRange(0, 0)
        target = self.target_combo.currentData() or self.target_combo.currentText()
        if target and len(target) > 3 and os.path.exists(target):
            self.scan_metric_lbl.setText(f"Reconciling records in {target}...")
            self._set_status_action(f"Reconciling records in {target}...")
            task_fn = lambda: AutomationService.auto_update_records(target_path=target)
        else:
            self.scan_metric_lbl.setText("Reconciling database file records with disk...")
            self._set_status_action("Reconciling database file records with disk...")
            task_fn = lambda: AutomationService.auto_update_records()

        self.current_task_worker = GenericTaskWorker(task_fn)
        self.current_task_worker.task_finished.connect(self._on_auto_update_finished)
        self.current_task_worker.task_failed.connect(lambda err: (self.auto_update_btn.setEnabled(True), self._check_and_reset_activity_bar(), QMessageBox.warning(self, "Error", f"Auto-update error: {err}")))
        start_worker(self.current_task_worker)

    def _on_auto_update_finished(self, stats: dict):
        self.auto_update_btn.setEnabled(True)
        self.scan_metric_lbl.setText("File records auto-updated.")
        self._check_and_reset_activity_bar()
        self._loaded_pages.clear()
        curr = self.stack.currentIndex()
        self._load_page_async(curr, force=True)

        # Open dedicated high-contrast interactive reconciliation viewer
        dialog = RecordReconcileDialog(stats, self)
        dialog.exec()

    def closeEvent(self, event):
        """Cleanly terminates background workers and automation services on exit."""
        try:
            if hasattr(self, "tray_daemon") and self.tray_daemon and hasattr(self.tray_daemon, "tray_icon"):
                self.tray_daemon.tray_icon.hide()
        except Exception:
            pass
        shutdown_all_workers(3000)
        try:
            AutomationService.stop_scheduler()
        except Exception:
            pass
        event.accept()
