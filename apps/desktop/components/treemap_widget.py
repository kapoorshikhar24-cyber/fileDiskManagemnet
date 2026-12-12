"""
Interactive Folder Analyzer Component for PySide6
Features:
1. 2D Squarified visual Treemap with luminous hover highlights & tooltips
2. Synchronized sortable Contents Table arranged by size descending
3. Direct "Open File" button to launch any file with its Windows default application
4. Quick filter toggles: All Items, Folders Only, Files Only
5. Sort arrangement selector: Size (Largest/Smallest), Name, Items Count
6. Visual proportional storage bars in table
7. Interactive clickable Breadcrumb bar and "Browse Folder..." picker
8. Empty folders discovery and Windows Explorer integration
"""

from __future__ import annotations

import os
import subprocess
from typing import List, Dict, Any, Optional, Callable
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QToolTip, QMenu, QApplication, QLineEdit, QSplitter,
    QTableWidget, QTableWidgetItem, QHeaderView, QComboBox,
    QDialog, QFileDialog, QButtonGroup, QProgressBar, QMessageBox
)
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QMouseEvent, QCursor
from PySide6.QtCore import Qt, QRectF, Signal, QPoint, QTimer

from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import wrap_text_smart


COLORS = [
    QColor("#0078d4"), QColor("#107c41"), QColor("#d83b01"),
    QColor("#5c2d91"), QColor("#008272"), QColor("#8e562e"),
    QColor("#b146c2"), QColor("#038387"), QColor("#498205"),
    QColor("#0063b1"), QColor("#0e7a0d"), QColor("#c239b3"),
    QColor("#ca5010"), QColor("#004e8c"), QColor("#1b6e40"),
]

FILE_COLOR = QColor("#3c4454")

HEATMAP_COLORS = {
    "HOT": QColor("#e53935"),      # Vibrant Red/Coral (< 30 days)
    "WARM": QColor("#fb8c00"),     # Amber / Orange (30 - 180 days)
    "COOL": QColor("#00897b"),     # Teal / Emerald (180 - 365 days)
    "COLD": QColor("#3949ab"),     # Slate / Indigo Blue (1 - 2 years)
    "FROZEN": QColor("#7e57c2"),   # Deep Violet / Purple (> 2 years)
}


def open_file_default(path: str):
    """Launches/opens any file with its registered Windows default application."""
    if not path:
        return
    clean_path = os.path.abspath(path.strip())
    if os.path.exists(clean_path):
        try:
            os.startfile(clean_path)
        except Exception:
            try:
                subprocess.Popen(f'explorer.exe "{clean_path}"')
            except Exception as e:
                print(f"Error opening file: {e}")


def reveal_in_explorer(path: str):
    """Reveals the given file or folder in Windows File Explorer."""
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
    """Custom table widget item enabling accurate numerical sorting."""
    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class TreemapCanvas(QWidget):
    item_double_clicked = Signal(str, bool)  # path, is_folder
    item_selected = Signal(str)             # path

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(400, 220)
        self.raw_items: List[Dict[str, Any]] = []
        self.filtered_items: List[Dict[str, Any]] = []
        self._rect_map: List[tuple[QRectF, Dict[str, Any], int, QColor]] = []
        self._hovered_idx: int = -1
        self._selected_path: str = ""
        self._total_bytes: int = 1
        self.color_mode: str = "SIZE"  # "SIZE" or "HEATMAP"
        self.age_filter: str = "ALL"   # "ALL", "HOT", "WARM", "COOL", "COLD", "FROZEN"

    def set_color_mode(self, mode: str):
        """Switches canvas coloring between Proportional Size and Stale Age Heatmap."""
        self.color_mode = mode
        self._compute_2d_layout()
        self.update()

    def set_data(self, items: List[Dict[str, Any]], filter_text: str = "", view_mode: str = "ALL", age_filter: str = "ALL"):
        self.raw_items = items or []
        self._hovered_idx = -1
        self.apply_filter(filter_text, view_mode, age_filter)

    def apply_filter(self, filter_text: str = "", view_mode: str = "ALL", age_filter: str = "ALL"):
        term = filter_text.strip().lower()
        self.age_filter = age_filter
        items = self.raw_items

        if view_mode == "FOLDERS":
            items = [it for it in items if it.get("is_folder")]
        elif view_mode == "FILES":
            items = [it for it in items if not it.get("is_folder")]

        if age_filter and age_filter != "ALL":
            items = [it for it in items if it.get("age_category") == age_filter]

        if not term:
            self.filtered_items = list(items)
        else:
            self.filtered_items = [
                it for it in items
                if term in it.get("name", "").lower() or term in it.get("path", "").lower()
            ]
        self._compute_2d_layout()
        self.update()

    def select_path(self, path: str):
        self._selected_path = path
        self.update()

    def _compute_2d_layout(self):
        """2D recursive squarified partitioning algorithm."""
        self._rect_map.clear()
        if not self.filtered_items:
            return

        valid_items: List[tuple[int, Dict[str, Any], int]] = []
        for idx, item in enumerate(self.filtered_items):
            size = item.get("recursive_size_bytes") if item.get("is_folder") else item.get("size_bytes", 0)
            size = max(0, size or 0)
            if size > 0:
                valid_items.append((idx, item, size))

        if not valid_items:
            return

        # Arrange by size descending
        valid_items.sort(key=lambda x: x[2], reverse=True)
        self._total_bytes = sum(x[2] for x in valid_items)
        if self._total_bytes <= 0:
            return

        root_rect = QRectF(2, 2, max(10, self.width() - 4), max(10, self.height() - 4))
        self._rect_map = self._partition_rect(root_rect, valid_items)

    def _partition_rect(
        self, rect: QRectF, items: List[tuple[int, Dict[str, Any], int]]
    ) -> List[tuple[QRectF, Dict[str, Any], int, QColor]]:
        if not items or rect.width() <= 1 or rect.height() <= 1:
            return []

        if len(items) == 1:
            idx, item, _ = items[0]
            if self.color_mode == "HEATMAP":
                cat = item.get("age_category", "COLD")
                color = HEATMAP_COLORS.get(cat, QColor("#3949ab"))
            else:
                if item.get("is_folder", True):
                    color = COLORS[idx % len(COLORS)]
                else:
                    color = FILE_COLOR
            return [(rect, item, idx, color)]

        total_sum = sum(x[2] for x in items)
        half_sum = total_sum / 2.0

        running_sum = 0
        split_idx = 1
        best_diff = float("inf")

        for i, (_, _, sz) in enumerate(items):
            running_sum += sz
            diff = abs(running_sum - half_sum)
            if diff < best_diff:
                best_diff = diff
                split_idx = i + 1
            elif running_sum > half_sum:
                break

        split_idx = max(1, min(len(items) - 1, split_idx))
        left_items = items[:split_idx]
        right_items = items[split_idx:]

        left_sum = sum(x[2] for x in left_items)
        ratio = max(0.01, min(0.99, left_sum / total_sum))

        rx, ry, rw, rh = rect.x(), rect.y(), rect.width(), rect.height()

        if rw >= rh:
            w_left = rw * ratio
            r1 = QRectF(rx, ry, w_left, rh)
            r2 = QRectF(rx + w_left, ry, rw - w_left, rh)
        else:
            h_top = rh * ratio
            r1 = QRectF(rx, ry, rw, h_top)
            r2 = QRectF(rx, ry + h_top, rw, rh - h_top)

        res = []
        res.extend(self._partition_rect(r1, left_items))
        res.extend(self._partition_rect(r2, right_items))
        return res

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._compute_2d_layout()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.fillRect(self.rect(), QColor("#141418"))

        if not self._rect_map:
            painter.setPen(QColor("#808092"))
            painter.setFont(QFont("Segoe UI", 11))
            painter.drawText(self.rect(), Qt.AlignCenter, "No folder or file records in this view.")
            return

        font = QFont("Segoe UI", 9, QFont.Bold)
        painter.setFont(font)

        for rect, item, idx, color in self._rect_map:
            is_hovered = (idx == self._hovered_idx)
            is_selected = (item.get("path") == self._selected_path)
            is_folder = item.get("is_folder", True)

            # Styling border and brush
            if is_selected:
                painter.setPen(QPen(QColor("#ffffff"), 2.5))
                painter.setBrush(QBrush(color.lighter(140)))
            elif is_hovered:
                painter.setPen(QPen(QColor("#60cdff"), 2.0))
                painter.setBrush(QBrush(color.lighter(130)))
            else:
                painter.setPen(QPen(QColor("#181820"), 1.2))
                painter.setBrush(QBrush(color if is_folder else color.darker(110)))

            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)

            # Draw labels
            if rect.width() > 50 and rect.height() > 30:
                painter.setPen(QColor("#ffffff") if (is_hovered or is_selected) else QColor("#ececf2"))
                name = item.get("name", "Item")
                size = item.get("recursive_size_bytes") if is_folder else item.get("size_bytes", 0)
                size_str = format_bytes(size or 0)
                icon = "📁 " if is_folder else "📄 "

                text = f"{icon}{name}\n{size_str}"
                padding = 5
                text_rect = rect.adjusted(padding, padding, -padding, -padding)
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignTop, text)

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.position()
        found_idx = -1
        found_item = None
        found_rect = None

        for rect, item, idx, _ in self._rect_map:
            if rect.contains(pos):
                found_idx = idx
                found_item = item
                found_rect = rect
                break

        if found_idx != self._hovered_idx:
            self._hovered_idx = found_idx
            self.update()

        if found_item and found_rect:
            self.setCursor(Qt.PointingHandCursor)
            is_folder = found_item.get("is_folder", True)
            sz = found_item.get("recursive_size_bytes") if is_folder else found_item.get("size_bytes", 0)
            sz = sz or 0
            pct = (sz / max(1, self._total_bytes)) * 100.0
            name = found_item.get("name", "Item")
            path = found_item.get("path", "")
            age_lbl = found_item.get("age_label", "")
            mtime_iso = found_item.get("mtime_iso", "")
            age_info = ""
            if age_lbl:
                age_info = f"<br><b>Activity / Age:</b> {age_lbl}"
            if mtime_iso and mtime_iso != "Unknown":
                age_info += f"<br><b>Modified:</b> {mtime_iso}"

            if is_folder:
                files_count = found_item.get("recursive_file_count", 0)
                tip_html = (
                    f"<b>📁 Folder:</b> {name}<br>"
                    f"<b>Recursive Size:</b> {format_bytes(sz)} ({pct:.1f}% of current view)<br>"
                    f"<b>Contained Files:</b> {files_count:,}"
                    f"{age_info}<br>"
                    f"<b>Path:</b> <span style='color:#60cdff;'>{path}</span><br><br>"
                    f"<span style='color:#a0a0ab; font-size:11px;'>💡 Double-click to drill down • Click to select</span>"
                )
            else:
                cat = found_item.get("category", "General")
                tip_html = (
                    f"<b>📄 File:</b> {name}<br>"
                    f"<b>Size:</b> {format_bytes(sz)} ({pct:.1f}% of current view)<br>"
                    f"<b>Category:</b> {cat}"
                    f"{age_info}<br>"
                    f"<b>Path:</b> <span style='color:#60cdff;'>{path}</span><br><br>"
                    f"<span style='color:#a0a0ab; font-size:11px;'>💡 Double-click to open file • Right-click for options</span>"
                )
            QToolTip.showText(event.globalPosition().toPoint(), tip_html, self)
        else:
            self.setCursor(Qt.ArrowCursor)
            QToolTip.hideText()

    def leaveEvent(self, event):
        if self._hovered_idx != -1:
            self._hovered_idx = -1
            self.update()
        self.setCursor(Qt.ArrowCursor)
        QToolTip.hideText()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        pos = event.position()
        for rect, item, _, _ in self._rect_map:
            if rect.contains(pos):
                path = item.get("path", "")
                if path:
                    self._selected_path = path
                    self.item_selected.emit(path)
                    self.update()
                if event.button() == Qt.RightButton and path:
                    self._show_context_menu(item)
                break

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            pos = event.position()
            for rect, item, _, _ in self._rect_map:
                if rect.contains(pos):
                    path = item.get("path", "")
                    is_folder = item.get("is_folder", True)
                    if path:
                        self.item_double_clicked.emit(path, is_folder)
                    break

    def _show_context_menu(self, item: Dict[str, Any]):
        path = item.get("path", "")
        is_folder = item.get("is_folder", True)
        name = item.get("name", "Item")

        menu = QMenu(self)
        if is_folder:
            drill_act = menu.addAction(f"🔍 Drill Down into '{name}'")
            open_act = None
        else:
            drill_act = None
            open_act = menu.addAction(f"▶ Open '{name}' with Default App")

        exp_act = menu.addAction("📂 Reveal in Windows File Explorer")
        copy_act = menu.addAction("📋 Copy Full Path")

        chosen = menu.exec(QCursor.pos())
        if drill_act and chosen == drill_act:
            self.item_double_clicked.emit(path, True)
        elif open_act and chosen == open_act:
            open_file_default(path)
        elif chosen == exp_act:
            reveal_in_explorer(path)
        elif chosen == copy_act:
            QApplication.clipboard().setText(path)


class EmptyFoldersDialog(QDialog):
    """Modal dialog displaying empty directories with interactive checkbox selection, filtering, and safe batch pruning."""

    def __init__(self, empty_folders: List[Dict[str, Any]], parent=None, on_pruned_callback: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        self.setWindowTitle("Empty Folders Discovery & Safe Pruner")
        self.resize(850, 520)
        self.setStyleSheet("background-color: #1e1e24; color: #ffffff;")
        self.empty_folders: List[Dict[str, Any]] = list(empty_folders or [])
        self.on_pruned_callback = on_pruned_callback

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # Header with Prune action
        top_layout = QHBoxLayout()
        self.header_lbl = QLabel(f"<b>Discovered {len(self.empty_folders):,} Empty Folders (0 files & 0 bytes)</b>")
        self.header_lbl.setStyleSheet("font-size: 14px; color: #60cdff;")
        top_layout.addWidget(self.header_lbl)
        top_layout.addStretch()

        self.prune_btn = QPushButton("🗑️ Prune Selected Empty Folders")
        self.prune_btn.setProperty("class", "danger-btn")
        self.prune_btn.setStyleSheet("font-weight: bold; padding: 6px 14px; background-color: #d13438; color: white;")
        self.prune_btn.setCursor(Qt.PointingHandCursor)
        self.prune_btn.clicked.connect(self._prune_selected)
        top_layout.addWidget(self.prune_btn)
        layout.addLayout(top_layout)

        sub_lbl = QLabel("These directories contain no files and can be safely removed to reclaim directory index entries. Protected system folders are strictly guarded.")
        sub_lbl.setStyleSheet("color: #a0a0ab; font-size: 12px;")
        layout.addWidget(sub_lbl)

        # Controls row
        ctrl_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Filter empty folders by name or path...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._filter_table)
        ctrl_row.addWidget(self.search_input, stretch=2)

        sel_all_btn = QPushButton("☑️ Select All")
        sel_all_btn.setProperty("class", "secondary-btn")
        sel_all_btn.setCursor(Qt.PointingHandCursor)
        sel_all_btn.clicked.connect(lambda: self._set_all_checked(True))
        ctrl_row.addWidget(sel_all_btn)

        clear_btn = QPushButton("⬜ Deselect All")
        clear_btn.setProperty("class", "secondary-btn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(lambda: self._set_all_checked(False))
        ctrl_row.addWidget(clear_btn)

        self.sel_count_lbl = QLabel("0 selected")
        self.sel_count_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 12px;")
        ctrl_row.addWidget(self.sel_count_lbl)
        layout.addLayout(ctrl_row)

        # 3 columns: [Select, Folder Name, Full Path]
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Select", "Folder Name", "Full Path"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(self._on_double_clicked)
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table)

        self._populate_table(self.empty_folders)

        # Bottom buttons
        btn_box = QHBoxLayout()
        open_btn = QPushButton("📂 Reveal in Explorer")
        open_btn.setProperty("class", "secondary-btn")
        open_btn.clicked.connect(self._open_selected)
        btn_box.addWidget(open_btn)

        copy_btn = QPushButton("📋 Copy Path")
        copy_btn.setProperty("class", "secondary-btn")
        copy_btn.clicked.connect(self._copy_selected)
        btn_box.addWidget(copy_btn)

        btn_box.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setProperty("class", "primary-btn")
        close_btn.clicked.connect(self.accept)
        btn_box.addWidget(close_btn)

        layout.addLayout(btn_box)

    def _populate_table(self, items: List[Dict[str, Any]]):
        self.table.blockSignals(True)
        self.table.setRowCount(len(items))
        for row, f in enumerate(items):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked)
            self.table.setItem(row, 0, chk)

            name_item = QTableWidgetItem(wrap_text_smart(f.get("folder_name", ""), 25))
            self.table.setItem(row, 1, name_item)

            p_item = QTableWidgetItem(wrap_text_smart(f.get("path", ""), 28))
            p_item.setData(Qt.UserRole, f.get("path", ""))
            self.table.setItem(row, 2, p_item)

        self.table.blockSignals(False)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 30:
                self.table.setRowHeight(r, 30)
        self._update_selected_count()

    def _filter_table(self, text: str):
        term = text.strip().lower()
        if not term:
            filtered = self.empty_folders
        else:
            filtered = [
                f for f in self.empty_folders
                if term in f.get("folder_name", "").lower() or term in f.get("path", "").lower()
            ]
        self._populate_table(filtered)

    def _set_all_checked(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item:
                item.setCheckState(state)
        self.table.blockSignals(False)
        self._update_selected_count()

    def _on_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            self._update_selected_count()

    def _update_selected_count(self):
        cnt = 0
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item and item.checkState() == Qt.Checked:
                cnt += 1
        self.sel_count_lbl.setText(f"{cnt:,} selected")
        self.prune_btn.setEnabled(cnt > 0)

    def _on_double_clicked(self, row: int, col: int):
        item = self.table.item(row, 2)
        if item:
            path = item.data(Qt.UserRole)
            if path:
                reveal_in_explorer(path)

    def _open_selected(self):
        curr = self.table.currentRow()
        if curr >= 0:
            self._on_double_clicked(curr, 2)

    def _copy_selected(self):
        curr = self.table.currentRow()
        if curr >= 0:
            item = self.table.item(curr, 2)
            if item:
                QApplication.clipboard().setText(item.text())

    def _prune_selected(self):
        selected_paths: List[str] = []
        for r in range(self.table.rowCount()):
            chk = self.table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                p_item = self.table.item(r, 2)
                if p_item:
                    p = p_item.data(Qt.UserRole) or p_item.text()
                    if p:
                        selected_paths.append(p)

        if not selected_paths:
            QMessageBox.information(self, "No Folders Selected", "Please select one or more empty folders to prune.")
            return

        confirm = QMessageBox.question(
            self,
            "Confirm Empty Folder Pruning",
            f"Are you sure you want to prune {len(selected_paths):,} empty folder(s)?\n\n"
            "This will remove strictly empty directories from disk and clear their database index entries.\n"
            "Protected system folders will be safely skipped.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        from engines.folder_analyzer.analyzer import FolderAnalyzer
        res = FolderAnalyzer.prune_empty_folders(selected_paths)

        msg = f"Prune Summary:\n• Successfully pruned: {res['pruned_count']}\n"
        if res.get("skipped_protected_count", 0) > 0:
            msg += f"• Skipped protected system paths: {res['skipped_protected_count']}\n"
        if res.get("failed_count", 0) > 0:
            msg += f"• Failed/Non-empty: {res['failed_count']}\n"

        QMessageBox.information(self, "Pruning Complete", msg)

        # Remove pruned paths from list
        pruned_set = set(res.get("pruned_paths", []))
        self.empty_folders = [f for f in self.empty_folders if f.get("path") not in pruned_set]
        self._filter_table(self.search_input.text())
        self.header_lbl.setText(f"<b>Discovered {len(self.empty_folders):,} Empty Folders (0 files & 0 bytes)</b>")

        if self.on_pruned_callback:
            self.on_pruned_callback()


class TreemapWidget(QWidget):
    """
    Comprehensive Folder Analyzer Component featuring:
    - Clickable interactive Breadcrumbs
    - Splitter layout: Visual 2D Treemap on top, Synchronized Contents Table on bottom
    - Proportional Size and Stale Data Age Heatmap dual viewing modes
    - Age intelligence & Cold Storage discovery (<30d, 1-6m, 6-12m, 1-2y, >2y)
    - Quick Drive switcher, direct path jump, and Browse Folder picker
    - Direct "▶ Open File" button for any file
    - Size arrangement filters: All Items, Folders Only, Files Only
    - Sort selector: Size (Largest/Smallest), Age (Oldest/Newest), Name, Items Count
    - Visual storage proportion bars and safe empty folder pruner
    - Real-time debounced filtering
    """

    def __init__(
        self,
        on_navigate: Optional[Callable[[str], None]] = None,
        on_empty_folders_clicked: Optional[Callable[[], None]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.on_navigate = on_navigate
        self.on_empty_folders_clicked = on_empty_folders_clicked

        self.current_path: str = "C:\\"
        self._history: List[str] = []
        self._all_items: List[Dict[str, Any]] = []
        self._total_folder_bytes: int = 1
        self._current_view_mode: str = "ALL"  # ALL, FOLDERS, FILES
        self._current_sort_mode: str = "SIZE_DESC"  # SIZE_DESC, SIZE_ASC, AGE_ASC, AGE_DESC, NAME_ASC, FILES_DESC
        self._current_age_filter: str = "ALL"  # ALL, HOT, WARM, COOL, COLD, FROZEN
        self._current_color_mode: str = "SIZE"  # SIZE, HEATMAP

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # 1. Top Control Bar: Up, Drive Selector, Path Jump, Browse, Open File, Explorer
        self._init_top_bar(layout)

        # 2. Interactive Breadcrumb Navigation Strip
        self._init_breadcrumb_bar(layout)

        # 3. Size Arrangement, Heatmap & View Filter, and Search Controls
        self._init_filter_and_sort_bar(layout)

        # 4. Heatmap Legend Indicator Bar
        self._init_heatmap_legend_bar(layout)

        # 5. Dual-Pane Splitter: Treemap Canvas (top) + Contents Table (bottom)
        self._init_dual_pane(layout)

    def _init_top_bar(self, parent_layout: QVBoxLayout):
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.back_btn = QPushButton("← Up")
        self.back_btn.setProperty("class", "secondary-btn")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.setToolTip("Navigate up to parent directory")
        self.back_btn.clicked.connect(self._go_back)
        bar.addWidget(self.back_btn)

        self.drive_combo = QComboBox()
        self.drive_combo.setMinimumWidth(80)
        self.drive_combo.setToolTip("Switch active storage drive")
        self.drive_combo.currentTextChanged.connect(self._on_drive_changed)
        bar.addWidget(self.drive_combo)

        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("Enter or paste directory path (e.g. C:\\storage)...")
        self.path_input.returnPressed.connect(self._jump_to_input_path)
        bar.addWidget(self.path_input, stretch=3)

        jump_btn = QPushButton("Go")
        jump_btn.setProperty("class", "secondary-btn")
        jump_btn.setCursor(Qt.PointingHandCursor)
        jump_btn.clicked.connect(self._jump_to_input_path)
        bar.addWidget(jump_btn)

        browse_folder_btn = QPushButton("📁 Browse...")
        browse_folder_btn.setProperty("class", "secondary-btn")
        browse_folder_btn.setCursor(Qt.PointingHandCursor)
        browse_folder_btn.setToolTip("Choose any folder on your computer to analyze")
        browse_folder_btn.clicked.connect(self._browse_custom_folder)
        bar.addWidget(browse_folder_btn)

        # Direct Open Any File Button
        self.open_any_file_btn = QPushButton("▶ Open File...")
        self.open_any_file_btn.setProperty("class", "primary-btn")
        self.open_any_file_btn.setCursor(Qt.PointingHandCursor)
        self.open_any_file_btn.setToolTip("Open selected file with Windows default app, or choose any file to open")
        self.open_any_file_btn.clicked.connect(self._open_any_file_action)
        bar.addWidget(self.open_any_file_btn)

        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.setProperty("class", "secondary-btn")
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.clicked.connect(self._refresh_current_folder)
        bar.addWidget(self.refresh_btn)

        self.empty_btn = QPushButton("🧹 Empty Folders")
        self.empty_btn.setProperty("class", "secondary-btn")
        self.empty_btn.setCursor(Qt.PointingHandCursor)
        self.empty_btn.setToolTip("Scan and prune 0-byte orphan directories on this volume")
        self.empty_btn.clicked.connect(self._show_empty_folders)
        bar.addWidget(self.empty_btn)

        self.compact_btn = QPushButton("📦 Compact...")
        self.compact_btn.setProperty("class", "secondary-btn")
        self.compact_btn.setCursor(Qt.PointingHandCursor)
        self.compact_btn.setToolTip("Transparently compress current or selected folder using Windows NTFS/LZX algorithms")
        self.compact_btn.clicked.connect(self._open_compact_dialog)
        bar.addWidget(self.compact_btn)

        self.copy_path_btn = QPushButton("📋 Copy Path")
        self.copy_path_btn.setProperty("class", "secondary-btn")
        self.copy_path_btn.setCursor(Qt.PointingHandCursor)
        self.copy_path_btn.clicked.connect(self._copy_current_path)
        bar.addWidget(self.copy_path_btn)

        self.open_explorer_btn = QPushButton("📂 Explorer")
        self.open_explorer_btn.setProperty("class", "secondary-btn")
        self.open_explorer_btn.setCursor(Qt.PointingHandCursor)
        self.open_explorer_btn.setToolTip("Open current folder in Windows File Explorer")
        self.open_explorer_btn.clicked.connect(self._open_in_explorer)
        bar.addWidget(self.open_explorer_btn)

        parent_layout.addLayout(bar)

    def _init_breadcrumb_bar(self, parent_layout: QVBoxLayout):
        crumb_frame = QWidget()
        self.crumb_layout = QHBoxLayout(crumb_frame)
        self.crumb_layout.setContentsMargins(4, 2, 4, 2)
        self.crumb_layout.setSpacing(4)
        crumb_frame.setStyleSheet("background-color: #1a1a20; border: 1px solid #2e2e3a; border-radius: 6px;")
        parent_layout.addWidget(crumb_frame)

    def _init_filter_and_sort_bar(self, parent_layout: QVBoxLayout):
        f_row = QHBoxLayout()
        f_row.setSpacing(8)

        # 1. View Mode Toggles (All / Folders Only / Files Only)
        f_row.addWidget(QLabel("<b>Review:</b>"))
        self.view_btn_group = QButtonGroup(self)
        self.view_btn_group.setExclusive(True)

        self.all_view_btn = QPushButton("All Items")
        self.all_view_btn.setProperty("class", "secondary-btn")
        self.all_view_btn.setCheckable(True)
        self.all_view_btn.setChecked(True)
        self.all_view_btn.setCursor(Qt.PointingHandCursor)
        self.all_view_btn.clicked.connect(lambda: self._set_view_mode("ALL"))
        self.view_btn_group.addButton(self.all_view_btn)
        f_row.addWidget(self.all_view_btn)

        self.folders_view_btn = QPushButton("📁 Folders")
        self.folders_view_btn.setProperty("class", "secondary-btn")
        self.folders_view_btn.setCheckable(True)
        self.folders_view_btn.setCursor(Qt.PointingHandCursor)
        self.folders_view_btn.setToolTip("Review folder list arranged by storage size")
        self.folders_view_btn.clicked.connect(lambda: self._set_view_mode("FOLDERS"))
        self.view_btn_group.addButton(self.folders_view_btn)
        f_row.addWidget(self.folders_view_btn)

        self.files_view_btn = QPushButton("📄 Files")
        self.files_view_btn.setProperty("class", "secondary-btn")
        self.files_view_btn.setCheckable(True)
        self.files_view_btn.setCursor(Qt.PointingHandCursor)
        self.files_view_btn.setToolTip("Review direct files arranged by size")
        self.files_view_btn.clicked.connect(lambda: self._set_view_mode("FILES"))
        self.view_btn_group.addButton(self.files_view_btn)
        f_row.addWidget(self.files_view_btn)

        f_row.addSpacing(6)

        # 2. Color Mode: Proportional Size vs Stale Age Heatmap
        f_row.addWidget(QLabel("<b>Visualization:</b>"))
        self.color_btn_group = QButtonGroup(self)
        self.color_btn_group.setExclusive(True)

        self.size_color_btn = QPushButton("📊 Size Palette")
        self.size_color_btn.setProperty("class", "secondary-btn")
        self.size_color_btn.setCheckable(True)
        self.size_color_btn.setChecked(True)
        self.size_color_btn.setCursor(Qt.PointingHandCursor)
        self.size_color_btn.setToolTip("Color treemap tiles by proportional storage size")
        self.size_color_btn.clicked.connect(lambda: self._set_color_mode("SIZE"))
        self.color_btn_group.addButton(self.size_color_btn)
        f_row.addWidget(self.size_color_btn)

        self.heat_color_btn = QPushButton("🔥 Stale Heatmap")
        self.heat_color_btn.setProperty("class", "secondary-btn")
        self.heat_color_btn.setCheckable(True)
        self.heat_color_btn.setCursor(Qt.PointingHandCursor)
        self.heat_color_btn.setToolTip("Color treemap tiles by modified age: Red (Recent) to Purple (Cold / Stale >2 years)")
        self.heat_color_btn.clicked.connect(lambda: self._set_color_mode("HEATMAP"))
        self.color_btn_group.addButton(self.heat_color_btn)
        f_row.addWidget(self.heat_color_btn)

        f_row.addSpacing(6)

        # 3. Age Filter Dropdown
        f_row.addWidget(QLabel("<b>Age:</b>"))
        self.age_combo = QComboBox()
        self.age_combo.addItem("📅 All Ages", "ALL")
        self.age_combo.addItem("🔥 Hot (<30d)", "HOT")
        self.age_combo.addItem("🟡 Warm (1-6m)", "WARM")
        self.age_combo.addItem("🟢 Cool (6-12m)", "COOL")
        self.age_combo.addItem("❄️ Cold (>1yr)", "COLD")
        self.age_combo.addItem("🧊 Deep Freeze (>2yr)", "FROZEN")
        self.age_combo.currentIndexChanged.connect(self._on_age_filter_changed)
        f_row.addWidget(self.age_combo)

        f_row.addSpacing(6)

        # 4. Sort Arrangement Dropdown
        f_row.addWidget(QLabel("<b>Arrange:</b>"))
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("⬇ Size: Largest First", "SIZE_DESC")
        self.sort_combo.addItem("⬆ Size: Smallest First", "SIZE_ASC")
        self.sort_combo.addItem("❄️ Age: Oldest First (Cold Storage)", "AGE_ASC")
        self.sort_combo.addItem("🔥 Age: Newest First (Recently Modified)", "AGE_DESC")
        self.sort_combo.addItem("🔤 Name: A to Z", "NAME_ASC")
        self.sort_combo.addItem("📊 Most Contained Files", "FILES_DESC")
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        f_row.addWidget(self.sort_combo)

        f_row.addSpacing(6)

        # 5. Real-time Search Filter Input
        self.search_filter = QLineEdit()
        self.search_filter.setPlaceholderText("🔍 Filter in current folder...")
        self.search_filter.setClearButtonEnabled(True)

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._apply_search_filter)
        self.search_filter.textChanged.connect(lambda: self._filter_timer.start())
        f_row.addWidget(self.search_filter, stretch=2)

        self.stats_lbl = QLabel("0 items in directory")
        self.stats_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 12px;")
        f_row.addWidget(self.stats_lbl, stretch=1)

        parent_layout.addLayout(f_row)

    def _init_heatmap_legend_bar(self, parent_layout: QVBoxLayout):
        """Visual legend strip for the Age Heatmap mode."""
        self.legend_frame = QWidget()
        leg_layout = QHBoxLayout(self.legend_frame)
        leg_layout.setContentsMargins(6, 3, 6, 3)
        leg_layout.setSpacing(10)
        self.legend_frame.setStyleSheet("background-color: #16161e; border: 1px solid #2a2a38; border-radius: 4px;")

        lbl_title = QLabel("<b>🔥 Stale Data Age Scale:</b>")
        lbl_title.setStyleSheet("color: #d0d0dc; font-size: 11px;")
        leg_layout.addWidget(lbl_title)

        chips = [
            ("🔥 < 30 Days (Hot / Active)", "#e53935"),
            ("🟡 1 - 6 Months (Warm)", "#fb8c00"),
            ("🟢 6 - 12 Months (Cool)", "#00897b"),
            ("❄️ 1 - 2 Years (Cold Stale)", "#3949ab"),
            ("🧊 > 2 Years (Deep Freeze)", "#7e57c2"),
        ]

        for text, color_hex in chips:
            chip_lbl = QLabel(f"<span style='color: {color_hex}; font-size: 13px;'>■</span> {text}")
            chip_lbl.setStyleSheet("font-size: 11px; color: #ececf2;")
            leg_layout.addWidget(chip_lbl)

        leg_layout.addStretch()
        parent_layout.addWidget(self.legend_frame)

    def _init_dual_pane(self, parent_layout: QVBoxLayout):
        self.splitter = QSplitter(Qt.Vertical)

        # Top Pane: Visual 2D Squarified Treemap
        self.canvas = TreemapCanvas(self)
        self.canvas.item_double_clicked.connect(self._on_canvas_item_double_clicked)
        self.canvas.item_selected.connect(self._on_canvas_item_selected)
        self.splitter.addWidget(self.canvas)

        # Bottom Pane: Contents Table
        bottom_widget = QWidget()
        b_layout = QVBoxLayout(bottom_widget)
        b_layout.setContentsMargins(0, 0, 0, 0)
        b_layout.setSpacing(4)

        b_header = QHBoxLayout()
        b_header.addWidget(QLabel("<b>Folder & File Contents Arranged by Size & Age (Click '▶ Open File' to launch directly):</b>"))
        b_header.addStretch()
        b_layout.addLayout(b_header)

        # 8 Columns: Name, Type, Size, Age / Activity, % of Folder, Items / Details, Action, Full Path
        self.contents_table = QTableWidget(0, 8)
        self.contents_table.setMinimumHeight(260)
        self.contents_table.setHorizontalHeaderLabels([
            "Name", "Type", "Size", "Age / Activity", "% of Folder", "Items / Details", "Action", "Full Path"
        ])
        self.contents_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.contents_table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        self.contents_table.setWordWrap(True)
        self.contents_table.setTextElideMode(Qt.ElideNone)
        self.contents_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.contents_table.setSortingEnabled(True)
        self.contents_table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        self.contents_table.itemSelectionChanged.connect(self._on_table_selection_changed)
        self.contents_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.contents_table.customContextMenuRequested.connect(self._show_table_context_menu)
        b_layout.addWidget(self.contents_table)

        self.splitter.addWidget(bottom_widget)
        self.splitter.setSizes([320, 260])
        parent_layout.addWidget(self.splitter)

    def set_available_drives(self, drives: List[str]):
        """Populates the drive switcher combo box."""
        self.drive_combo.blockSignals(True)
        self.drive_combo.clear()
        for d in drives:
            d_norm = d if d.endswith("\\") else d + "\\"
            self.drive_combo.addItem(f"💾 {d_norm}", d_norm)
        self.drive_combo.blockSignals(False)

    def load_breakdown(self, breakdown: Dict[str, Any]):
        """Renders complete directory drilldown breakdown."""
        self.current_path = breakdown.get("path", "C:\\")
        self.path_input.setText(self.current_path)

        # Combine subfolders and direct files
        subfolders = breakdown.get("subfolders", [])
        direct_files = breakdown.get("direct_files", [])
        self._all_items = list(subfolders) + list(direct_files)
        self._total_folder_bytes = max(1, breakdown.get("total_size_bytes", 1))

        # Update Breadcrumb Bar
        self._render_breadcrumbs(self.current_path)

        # Update Treemap
        self.canvas.set_data(
            self._all_items,
            filter_text=self.search_filter.text(),
            view_mode=self._current_view_mode,
            age_filter=self._current_age_filter,
        )

        # Update Contents Table
        self._populate_table()

    def _render_breadcrumbs(self, path: str):
        """Builds interactive segmented buttons for each crumb in the path."""
        while self.crumb_layout.count():
            item = self.crumb_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        norm = os.path.normpath(path)
        parts = []
        curr = norm
        while True:
            parent = os.path.dirname(curr)
            name = os.path.basename(curr)
            if not name:
                parts.append((curr, curr))
                break
            parts.append((name, curr))
            if not parent or parent == curr:
                break
            curr = parent

        parts.reverse()

        for idx, (crumb_name, crumb_path) in enumerate(parts):
            btn = QPushButton(f"💾 {crumb_name}" if idx == 0 else f"📁 {crumb_name}")
            btn.setProperty("class", "secondary-btn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet("font-size: 11px; padding: 3px 8px; border: none; background-color: #24242e;")
            btn.clicked.connect(lambda checked=False, p=crumb_path: self._drill_down(p))
            self.crumb_layout.addWidget(btn)

            if idx < len(parts) - 1:
                sep = QLabel("›")
                sep.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 12px;")
                self.crumb_layout.addWidget(sep)

        self.crumb_layout.addStretch()

    def _set_view_mode(self, mode: str):
        self._current_view_mode = mode
        self.canvas.apply_filter(self.search_filter.text(), self._current_view_mode, self._current_age_filter)
        self._populate_table()

    def _set_color_mode(self, mode: str):
        self._current_color_mode = mode
        self.canvas.set_color_mode(mode)

    def _on_age_filter_changed(self):
        self._current_age_filter = self.age_combo.currentData() or "ALL"
        self.canvas.apply_filter(self.search_filter.text(), self._current_view_mode, self._current_age_filter)
        self._populate_table()

    def _on_sort_changed(self):
        self._current_sort_mode = self.sort_combo.currentData() or "SIZE_DESC"
        self._populate_table()

    def _apply_search_filter(self):
        text = self.search_filter.text()
        self.canvas.apply_filter(text, self._current_view_mode, self._current_age_filter)
        self._populate_table()

    def _populate_table(self):
        term = self.search_filter.text().strip().lower()
        items = list(self._all_items)

        # 1. Apply View Mode filter
        if self._current_view_mode == "FOLDERS":
            items = [it for it in items if it.get("is_folder")]
        elif self._current_view_mode == "FILES":
            items = [it for it in items if not it.get("is_folder")]

        # 2. Apply Age filter
        if self._current_age_filter != "ALL":
            items = [it for it in items if it.get("age_category") == self._current_age_filter]

        # 3. Apply search text filter
        if term:
            items = [
                it for it in items
                if term in it.get("name", "").lower() or term in it.get("path", "").lower()
            ]

        # 4. Arrange list by selected sort mode
        def get_size(it):
            if it.get("is_folder"):
                return it.get("recursive_size_bytes") or 0
            return it.get("size_bytes") or 0

        def get_files_cnt(it):
            return it.get("recursive_file_count", 0) if it.get("is_folder") else 1

        def get_mtime(it):
            return it.get("mtime_ts", 0.0) or 0.0

        if self._current_sort_mode == "SIZE_DESC":
            items.sort(key=get_size, reverse=True)
        elif self._current_sort_mode == "SIZE_ASC":
            items.sort(key=get_size, reverse=False)
        elif self._current_sort_mode == "AGE_ASC":
            items.sort(key=get_mtime, reverse=False)  # Oldest first
        elif self._current_sort_mode == "AGE_DESC":
            items.sort(key=get_mtime, reverse=True)   # Newest first
        elif self._current_sort_mode == "NAME_ASC":
            items.sort(key=lambda it: it.get("name", "").lower(), reverse=False)
        elif self._current_sort_mode == "FILES_DESC":
            items.sort(key=get_files_cnt, reverse=True)

        self.contents_table.blockSignals(True)
        self.contents_table.setUpdatesEnabled(False)
        self.contents_table.setSortingEnabled(False)
        self.contents_table.setRowCount(len(items))

        # Color map for age text
        AGE_FG = {
            "HOT": QColor("#ff5252"),
            "WARM": QColor("#ffa726"),
            "COOL": QColor("#26a69a"),
            "COLD": QColor("#5c6bc0"),
            "FROZEN": QColor("#b388ff"),
        }

        for row, it in enumerate(items):
            is_folder = it.get("is_folder", True)
            name = it.get("name", "")
            path = it.get("path", "")
            size = get_size(it)
            pct = (size / max(1, self._total_folder_bytes)) * 100.0

            # Col 0: Name with icon
            prefix = "📁 " if is_folder else "📄 "
            name_item = QTableWidgetItem(f"{prefix}{wrap_text_smart(name, 25)}")
            name_item.setData(Qt.UserRole, path)
            name_item.setData(Qt.UserRole + 1, is_folder)
            if is_folder:
                fnt = name_item.font()
                fnt.setBold(True)
                name_item.setFont(fnt)
            self.contents_table.setItem(row, 0, name_item)

            # Col 1: Type
            type_str = "Folder" if is_folder else it.get("category", "File")
            t_item = QTableWidgetItem(type_str)
            if is_folder:
                t_item.setForeground(Qt.cyan)
            self.contents_table.setItem(row, 1, t_item)

            # Col 2: Size (Numeric sorting)
            sz_item = NumericTableWidgetItem(format_bytes(size), size)
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.contents_table.setItem(row, 2, sz_item)

            # Col 3: Age / Activity (Numeric sorting by timestamp)
            age_label = it.get("age_label", "Unknown")
            age_cat = it.get("age_category", "COLD")
            mtime_ts = it.get("mtime_ts", 0.0)
            age_item = NumericTableWidgetItem(age_label, mtime_ts)
            age_item.setForeground(AGE_FG.get(age_cat, QColor("#a0a0ab")))
            age_item.setToolTip(f"Last Modified: {it.get('mtime_iso', 'Unknown')} ({it.get('age_days', 0)} days ago)")
            self.contents_table.setItem(row, 3, age_item)

            # Col 4: % of Parent (Visual bar & percentage)
            pct_item = NumericTableWidgetItem(f"{pct:4.1f}%", pct)
            pct_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if pct > 40:
                pct_item.setForeground(QColor("#ff8c00"))
            elif pct > 15:
                pct_item.setForeground(QColor("#60cdff"))
            self.contents_table.setItem(row, 4, pct_item)

            # Col 5: Contents / Details
            if is_folder:
                files_cnt = it.get("recursive_file_count", 0)
                detail_str = f"{files_cnt:,} files"
            else:
                detail_str = it.get("extension", "") or "File"
            self.contents_table.setItem(row, 5, QTableWidgetItem(detail_str))

            # Col 6: Action Button (Open File / Drill In + Explorer)
            action_widget = QWidget()
            act_layout = QHBoxLayout(action_widget)
            act_layout.setContentsMargins(4, 2, 4, 2)
            act_layout.setSpacing(4)

            if is_folder:
                btn_main = QPushButton("🔍 Drill In")
                btn_main.setProperty("class", "secondary-btn")
                btn_main.setStyleSheet("font-size: 11px; padding: 2px 8px;")
                btn_main.setCursor(Qt.PointingHandCursor)
                btn_main.clicked.connect(lambda checked=False, p=path: self._drill_down(p))
            else:
                btn_main = QPushButton("▶ Open File")
                btn_main.setProperty("class", "primary-btn")
                btn_main.setStyleSheet("font-size: 11px; padding: 2px 8px; font-weight: bold;")
                btn_main.setCursor(Qt.PointingHandCursor)
                btn_main.setToolTip(f"Open {name} with default Windows application")
                btn_main.clicked.connect(lambda checked=False, p=path: open_file_default(p))

            btn_exp = QPushButton("📂")
            btn_exp.setProperty("class", "secondary-btn")
            btn_exp.setStyleSheet("font-size: 11px; padding: 2px 6px;")
            btn_exp.setCursor(Qt.PointingHandCursor)
            btn_exp.setToolTip("Reveal in Windows File Explorer")
            btn_exp.clicked.connect(lambda checked=False, p=path: reveal_in_explorer(p))

            act_layout.addWidget(btn_main)
            act_layout.addWidget(btn_exp)
            self.contents_table.setCellWidget(row, 6, action_widget)

            # Col 7: Path
            p_item = QTableWidgetItem(wrap_text_smart(path, 28))
            p_item.setData(Qt.UserRole, path)
            p_item.setForeground(Qt.gray)
            p_item.setToolTip(path)
            self.contents_table.setItem(row, 7, p_item)

        self.contents_table.setSortingEnabled(True)
        self.contents_table.resizeRowsToContents()
        for r in range(self.contents_table.rowCount()):
            if self.contents_table.rowHeight(r) < 32:
                self.contents_table.setRowHeight(r, 32)
        if self._current_sort_mode == "SIZE_DESC":
            self.contents_table.sortItems(2, Qt.DescendingOrder)
        elif self._current_sort_mode == "SIZE_ASC":
            self.contents_table.sortItems(2, Qt.AscendingOrder)
        elif self._current_sort_mode == "AGE_ASC":
            self.contents_table.sortItems(3, Qt.AscendingOrder)
        elif self._current_sort_mode == "AGE_DESC":
            self.contents_table.sortItems(3, Qt.DescendingOrder)
        elif self._current_sort_mode == "NAME_ASC":
            self.contents_table.sortItems(0, Qt.AscendingOrder)
        elif self._current_sort_mode == "FILES_DESC":
            self.contents_table.sortItems(5, Qt.DescendingOrder)

        self.contents_table.setUpdatesEnabled(True)
        self.contents_table.blockSignals(False)

        # Update stats counter
        folder_cnt = sum(1 for it in items if it.get("is_folder"))
        file_cnt = len(items) - folder_cnt
        total_b = sum(get_size(it) for it in items)
        self.stats_lbl.setText(
            f"Reviewing {folder_cnt} folders, {file_cnt} files • {format_bytes(total_b)} total"
        )

    def _open_any_file_action(self):
        """Opens selected file, or prompts file chooser to open any file."""
        selected_rows = self.contents_table.selectionModel().selectedRows()
        if selected_rows:
            row = selected_rows[0].row()
            item = self.contents_table.item(row, 0)
            if item:
                path = item.data(Qt.UserRole)
                is_folder = item.data(Qt.UserRole + 1)
                if not is_folder and path:
                    open_file_default(path)
                    return
                elif is_folder and path:
                    self._drill_down(path)
                    return

        # If no file is selected, let user pick ANY file on PC
        chosen, _ = QFileDialog.getOpenFileName(self, "Select Any File to Open", self.current_path)
        if chosen:
            open_file_default(chosen)

    def _browse_custom_folder(self):
        """Opens folder picker to analyze any custom directory."""
        chosen = QFileDialog.getExistingDirectory(self, "Choose Any Folder to Analyze", self.current_path)
        if chosen:
            self._drill_down(chosen)

    def _on_canvas_item_double_clicked(self, path: str, is_folder: bool):
        if is_folder:
            self._drill_down(path)
        else:
            open_file_default(path)

    def _on_canvas_item_selected(self, path: str):
        for r in range(self.contents_table.rowCount()):
            item = self.contents_table.item(r, 0)
            if item and item.data(Qt.UserRole) == path:
                self.contents_table.selectRow(r)
                break

    def _on_table_cell_double_clicked(self, row: int, col: int):
        if col == 6:  # Action column
            return
        item = self.contents_table.item(row, 0)
        if item:
            path = item.data(Qt.UserRole)
            is_folder = item.data(Qt.UserRole + 1)
            if is_folder:
                self._drill_down(path)
            else:
                open_file_default(path)

    def _on_table_selection_changed(self):
        selected = self.contents_table.selectionModel().selectedRows()
        if selected:
            row = selected[0].row()
            item = self.contents_table.item(row, 0)
            if item:
                path = item.data(Qt.UserRole)
                is_folder = item.data(Qt.UserRole + 1)
                if path:
                    self.canvas.select_path(path)
                if not is_folder:
                    self.open_any_file_btn.setText(f"▶ Open '{os.path.basename(path)}'")
                else:
                    self.open_any_file_btn.setText("▶ Open File...")
        else:
            self.open_any_file_btn.setText("▶ Open File...")

    def _show_table_context_menu(self, pos):
        item = self.contents_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        name_item = self.contents_table.item(row, 0)
        if not name_item:
            return
        path = name_item.data(Qt.UserRole)
        is_folder = name_item.data(Qt.UserRole + 1)

        menu = QMenu(self)
        compact_act = None
        if is_folder:
            drill_act = menu.addAction(f"🔍 Drill Down into '{name_item.text().lstrip('📁 ')}'")
            compact_act = menu.addAction("📦 Compact Folder (NTFS LZX Compression)...")
            open_act = None
        else:
            drill_act = None
            open_act = menu.addAction(f"▶ Open '{name_item.text().lstrip('📄 ')}' with Default App")

        exp_act = menu.addAction("📂 Reveal in Windows File Explorer")
        copy_act = menu.addAction("📋 Copy Full Path")

        chosen = menu.exec(QCursor.pos())
        if drill_act and chosen == drill_act:
            self._drill_down(path)
        elif compact_act and chosen == compact_act:
            self._open_compact_dialog(path)
        elif open_act and chosen == open_act:
            open_file_default(path)
        elif chosen == exp_act:
            reveal_in_explorer(path)
        elif chosen == copy_act:
            QApplication.clipboard().setText(path)

    def _open_compact_dialog(self, target_path: Optional[str] = None):
        path = target_path or self.current_path
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Invalid Path", "Please select a valid existing directory to compress.")
            return
        from apps.desktop.dialogs.compression_dialog import CompressionDialog
        dlg = CompressionDialog(path, self, on_completed=self._refresh_current_folder)
        dlg.exec()

    def _drill_down(self, path: str):
        if self.current_path and self.current_path != path:
            self._history.append(self.current_path)
        if self.on_navigate:
            self.on_navigate(path)

    def _go_back(self):
        if self._history:
            prev = self._history.pop()
            if self.on_navigate:
                self.on_navigate(prev)
        elif self.current_path:
            parent = os.path.dirname(self.current_path.rstrip("\\/"))
            if parent and os.path.exists(parent):
                if self.on_navigate:
                    self.on_navigate(parent)

    def _refresh_current_folder(self):
        if self.on_navigate:
            self.on_navigate(self.current_path)

    def _jump_to_input_path(self):
        target = self.path_input.text().strip()
        if target and os.path.exists(target):
            self._drill_down(target)

    def _on_drive_changed(self, drive_text: str):
        target = self.drive_combo.currentData() or drive_text
        if target:
            clean = target.replace("💾", "").strip()
            self._drill_down(clean)

    def _show_empty_folders(self):
        if self.on_empty_folders_clicked:
            self.on_empty_folders_clicked()
        else:
            from engines.folder_analyzer.analyzer import FolderAnalyzer
            empties = FolderAnalyzer.get_empty_folders()
            dlg = EmptyFoldersDialog(empties, self, on_pruned_callback=self._refresh_current_folder)
            dlg.exec()

    def _open_in_explorer(self):
        if self.current_path:
            clean = os.path.abspath(self.current_path)
            try:
                subprocess.Popen(f'explorer.exe "{clean}"')
            except Exception as e:
                print(f"Error opening explorer: {e}")

    def _copy_current_path(self):
        if self.current_path:
            QApplication.clipboard().setText(self.current_path)

    def _open_any_file_action(self):
        """Opens selected file, or prompts file chooser to open any file."""
        selected_rows = self.contents_table.selectionModel().selectedRows()
        if selected_rows:
            row = selected_rows[0].row()
            item = self.contents_table.item(row, 0)
            if item:
                path = item.data(Qt.UserRole)
                is_folder = item.data(Qt.UserRole + 1)
                if not is_folder and path:
                    open_file_default(path)
                    return
                elif is_folder and path:
                    self._drill_down(path)
                    return

        # If no file is selected, let user pick ANY file on PC
        chosen, _ = QFileDialog.getOpenFileName(self, "Select Any File to Open", self.current_path)
        if chosen:
            open_file_default(chosen)

    def _browse_custom_folder(self):
        """Opens folder picker to analyze any custom directory."""
        chosen = QFileDialog.getExistingDirectory(self, "Choose Any Folder to Analyze", self.current_path)
        if chosen:
            self._drill_down(chosen)

    def _on_canvas_item_double_clicked(self, path: str, is_folder: bool):
        if is_folder:
            self._drill_down(path)
        else:
            open_file_default(path)

    def _on_canvas_item_selected(self, path: str):
        for r in range(self.contents_table.rowCount()):
            item = self.contents_table.item(r, 0)
            if item and item.data(Qt.UserRole) == path:
                self.contents_table.selectRow(r)
                break

    def _on_table_cell_double_clicked(self, row: int, col: int):
        item = self.contents_table.item(row, 0)
        if item:
            path = item.data(Qt.UserRole)
            is_folder = item.data(Qt.UserRole + 1)
            if is_folder:
                self._drill_down(path)
            else:
                open_file_default(path)

    def _on_table_selection_changed(self):
        selected = self.contents_table.selectionModel().selectedRows()
        if selected:
            row = selected[0].row()
            item = self.contents_table.item(row, 0)
            if item:
                path = item.data(Qt.UserRole)
                is_folder = item.data(Qt.UserRole + 1)
                if path:
                    self.canvas.select_path(path)
                if not is_folder:
                    self.open_any_file_btn.setText(f"▶ Open '{os.path.basename(path)}'")
                else:
                    self.open_any_file_btn.setText("▶ Open File...")
        else:
            self.open_any_file_btn.setText("▶ Open File...")

    def _show_table_context_menu(self, pos):
        item = self.contents_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        name_item = self.contents_table.item(row, 0)
        if not name_item:
            return
        path = name_item.data(Qt.UserRole)
        is_folder = name_item.data(Qt.UserRole + 1)

        menu = QMenu(self)
        compact_act = None
        if is_folder:
            drill_act = menu.addAction(f"🔍 Drill Down into '{name_item.text().lstrip('📁 ')}'")
            compact_act = menu.addAction("📦 Compact Folder (NTFS LZX Compression)...")
            open_act = None
        else:
            drill_act = None
            open_act = menu.addAction(f"▶ Open '{name_item.text().lstrip('📄 ')}' with Default App")

        exp_act = menu.addAction("📂 Reveal in Windows File Explorer")
        copy_act = menu.addAction("📋 Copy Full Path")

        chosen = menu.exec(QCursor.pos())
        if drill_act and chosen == drill_act:
            self._drill_down(path)
        elif compact_act and chosen == compact_act:
            self._open_compact_dialog(path)
        elif open_act and chosen == open_act:
            open_file_default(path)
        elif chosen == exp_act:
            reveal_in_explorer(path)
        elif chosen == copy_act:
            QApplication.clipboard().setText(path)

    def _open_compact_dialog(self, target_path: Optional[str] = None):
        path = target_path or self.current_path
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Invalid Path", "Please select a valid existing directory to compress.")
            return
        from apps.desktop.dialogs.compression_dialog import CompressionDialog
        dlg = CompressionDialog(path, self, on_completed=self._refresh_current_folder)
        dlg.exec()

    def _drill_down(self, path: str):
        if self.current_path and self.current_path != path:
            self._history.append(self.current_path)
        if self.on_navigate:
            self.on_navigate(path)

    def _go_back(self):
        if self._history:
            prev = self._history.pop()
            if self.on_navigate:
                self.on_navigate(prev)
        elif self.current_path:
            parent = os.path.dirname(self.current_path.rstrip("\\/"))
            if parent and os.path.exists(parent):
                if self.on_navigate:
                    self.on_navigate(parent)

    def _refresh_current_folder(self):
        if self.on_navigate:
            self.on_navigate(self.current_path)

    def _jump_to_input_path(self):
        target = self.path_input.text().strip()
        if target and os.path.exists(target):
            self._drill_down(target)

    def _on_drive_changed(self, drive_text: str):
        target = self.drive_combo.currentData() or drive_text
        if target:
            clean = target.replace("💾", "").strip()
            self._drill_down(clean)

    def _show_empty_folders(self):
        if self.on_empty_folders_clicked:
            self.on_empty_folders_clicked()

    def _open_in_explorer(self):
        if self.current_path:
            clean = os.path.abspath(self.current_path)
            try:
                subprocess.Popen(f'explorer.exe "{clean}"')
            except Exception as e:
                print(f"Error opening explorer: {e}")

    def _copy_current_path(self):
        if self.current_path:
            QApplication.clipboard().setText(self.current_path)
