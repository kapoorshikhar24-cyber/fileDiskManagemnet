"""
Storage Donut Chart Component
Modern interactive vector ring chart visualizing disk category distribution.
Supports hover highlights, tooltips, and click-through filtering to Large Files.
"""

from __future__ import annotations

import math
from typing import List, Dict, Any, Optional, Callable
from PySide6.QtWidgets import QWidget, QToolTip
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QMouseEvent, QCursor
from PySide6.QtCore import Qt, QRectF, Signal, QPoint

from apps.desktop.components.drive_card import format_bytes


CATEGORY_COLORS = {
    "Videos": QColor("#0078d4"),         # Vibrant Blue
    "Archives": QColor("#a855f7"),       # Purple
    "Applications": QColor("#06b6d4"),   # Cyan / Teal
    "Documents": QColor("#22c55e"),      # Emerald Green
    "Images": QColor("#f97316"),         # Orange
    "Audio": QColor("#ec4899"),          # Pink
    "System": QColor("#64748b"),         # Slate
    "Other": QColor("#8b5cf6"),          # Violet
}

DEFAULT_PALETTE = [
    QColor("#0078d4"), QColor("#a855f7"), QColor("#06b6d4"),
    QColor("#22c55e"), QColor("#f97316"), QColor("#ec4899"),
    QColor("#eab308"), QColor("#64748b"),
]


class StorageDonutWidget(QWidget):
    """
    High-performance vector Donut Chart for storage category breakdown.
    Emits category_clicked(category_name) when a slice is clicked.
    """
    category_clicked = Signal(str)

    def __init__(self, on_category_clicked: Optional[Callable[[str], None]] = None, parent=None):
        super().__init__(parent)
        self.on_category_clicked = on_category_clicked
        self.setMinimumSize(220, 200)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

        self._categories: List[Dict[str, Any]] = []
        self._total_bytes: int = 1
        self._slices: List[Dict[str, Any]] = []
        self._hovered_idx: int = -1

    def set_data(self, categories: List[Dict[str, Any]], total_bytes: Optional[int] = None):
        """Sets category data: [{'category': 'Videos', 'total_bytes': 12345}, ...]"""
        self._categories = list(categories or [])
        calc_total = sum(c.get("total_bytes", 0) for c in self._categories)
        self._total_bytes = max(1, total_bytes if total_bytes else calc_total)
        self._compute_slices()
        self.update()

    def _compute_slices(self):
        self._slices.clear()
        if not self._categories or self._total_bytes <= 0:
            return

        start_angle = 90.0  # Top of circle
        for idx, cat in enumerate(self._categories):
            size = cat.get("total_bytes", 0)
            if size <= 0:
                continue
            span_angle = (size / self._total_bytes) * 360.0
            cat_name = cat.get("category", "Other")
            color = CATEGORY_COLORS.get(cat_name, DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)])

            self._slices.append({
                "category": cat_name,
                "bytes": size,
                "percent": (size / self._total_bytes) * 100.0,
                "start_angle": start_angle,
                "span_angle": span_angle,
                "color": color,
            })
            start_angle -= span_angle

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = self.rect()
        cx = rect.width() / 2.0
        cy = rect.height() / 2.0
        size = min(rect.width(), rect.height()) - 24
        if size <= 30:
            return

        outer_radius = size / 2.0
        inner_radius = outer_radius * 0.62

        outer_rect = QRectF(cx - outer_radius, cy - outer_radius, outer_radius * 2, outer_radius * 2)

        if not self._slices:
            # Empty placeholder ring
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor("#242432")))
            painter.drawEllipse(outer_rect)
            painter.setBrush(QBrush(QColor("#181822")))
            painter.drawEllipse(QRectF(cx - inner_radius, cy - inner_radius, inner_radius * 2, inner_radius * 2))
            return

        # Draw slices
        for idx, sl in enumerate(self._slices):
            is_hovered = (idx == self._hovered_idx)
            color = sl["color"]
            if is_hovered:
                color = color.lighter(125)

            painter.setPen(QPen(QColor("#181822"), 2))
            painter.setBrush(QBrush(color))

            # 16ths of a degree for drawPie
            start_16 = int(sl["start_angle"] * 16)
            span_16 = -int(sl["span_angle"] * 16)
            painter.drawPie(outer_rect, start_16, span_16)

        # Draw Center Hole (creates donut shape)
        inner_rect = QRectF(cx - inner_radius, cy - inner_radius, inner_radius * 2, inner_radius * 2)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor("#181822")))
        painter.drawEllipse(inner_rect)

        # Center Text: Total Used Size
        painter.setPen(QColor("#ffffff"))
        f_val = QFont("Segoe UI Variable Display", 11, QFont.Bold)
        painter.setFont(f_val)
        used_str = format_bytes(self._total_bytes)
        painter.drawText(inner_rect, Qt.AlignCenter, f"{used_str}\nUsed")

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.position()
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        dx = pos.x() - cx
        dy = pos.y() - cy
        dist = math.sqrt(dx * dx + dy * dy)

        size = min(self.width(), self.height()) - 24
        outer_r = size / 2.0
        inner_r = outer_r * 0.62

        new_hover = -1
        if inner_r <= dist <= outer_r:
            angle = math.degrees(math.atan2(-dy, dx))
            if angle < 0:
                angle += 360.0

            for idx, sl in enumerate(self._slices):
                start = sl["start_angle"] % 360.0
                end = (sl["start_angle"] - sl["span_angle"]) % 360.0
                # Check angle in sector
                in_slice = False
                if start >= end:
                    in_slice = (end <= angle <= start)
                else:
                    in_slice = (angle >= end or angle <= start)

                if in_slice:
                    new_hover = idx
                    sl_item = self._slices[idx]
                    QToolTip.showText(
                        event.globalPosition().toPoint(),
                        f"<b>{sl_item['category']}</b>: {format_bytes(sl_item['bytes'])} ({sl_item['percent']:.1f}%)\nClick to filter in Large Files",
                        self
                    )
                    break

        if new_hover != self._hovered_idx:
            self._hovered_idx = new_hover
            self.update()

        if new_hover == -1:
            QToolTip.hideText()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hovered_idx != -1:
            self._hovered_idx = -1
            self.update()
        QToolTip.hideText()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton and self._hovered_idx >= 0:
            sl = self._slices[self._hovered_idx]
            cat_name = sl["category"]
            self.category_clicked.emit(cat_name)
            if self.on_category_clicked:
                self.on_category_clicked(cat_name)
        super().mousePressEvent(event)
