"""
Windows 11 Fluent Design Stylesheet (Dark Theme)
Provides Windows 11 native aesthetics, smooth hover states, rounded containers, modern typography,
acrylic-inspired surfaces, and refined micro-interactions.
"""

DARK_THEME = """
/* Base Window & Global Fonts */
QMainWindow {
    background-color: #16161f;
    color: #f3f3f3;
    font-family: 'Segoe UI Variable Display', 'Segoe UI Variable Text', 'Segoe UI', -apple-system, sans-serif;
}

/* Dialogs & Message Boxes (Ensures High Contrast & Crisp Readable Text) */
QDialog, QMessageBox, QMessageBox > QWidget {
    background-color: #1c1c28;
    color: #f3f3f3;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', -apple-system, sans-serif;
}

QMessageBox QLabel,
QDialog QLabel,
QLabel#qt_msgbox_label,
QLabel#qt_msgbox_informativelabel {
    color: #f3f3f3;
    font-size: 13px;
    background-color: transparent;
    line-height: 1.45;
}

QMessageBox QDialogButtonBox, QDialog QDialogButtonBox {
    background-color: transparent;
    margin-top: 10px;
}

/* Specifically style QMessageBox buttons with high-contrast accent */
QMessageBox QPushButton,
QDialog QPushButton,
QDialogButtonBox QPushButton {
    background-color: #0078d4;
    color: #ffffff;
    border: 1px solid #1084d8;
    border-radius: 6px;
    padding: 7px 22px;
    font-weight: 600;
    font-size: 12px;
    min-width: 75px;
    min-height: 24px;
}

QMessageBox QPushButton:hover,
QDialog QPushButton:hover,
QDialogButtonBox QPushButton:hover {
    background-color: #1084d8;
    border: 1px solid #2892e0;
    color: #ffffff;
}

QMessageBox QPushButton:pressed,
QDialog QPushButton:pressed,
QDialogButtonBox QPushButton:pressed {
    background-color: #006cbe;
    color: #ffffff;
}

QMessageBox QPushButton:focus,
QDialog QPushButton:focus,
QDialogButtonBox QPushButton:focus {
    border: 2px solid #60cdff;
    outline: none;
    color: #ffffff;
}

QWidget {
    color: #e4e4eb;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', -apple-system, sans-serif;
    font-size: 13px;
    selection-background-color: #0078d4;
    selection-color: #ffffff;
}

/* Tooltips */
QToolTip {
    background-color: #22222d;
    color: #ffffff;
    border: 1px solid #3e3e52;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 500;
}

/* Sidebar Navigation */
QFrame#sidebar {
    background-color: #16161d;
    border-right: 1px solid #262634;
    min-width: 240px;
    max-width: 240px;
}

/* Brand Title & Header in Sidebar */
QFrame#sidebar_brand_box {
    background-color: #1c1c26;
    border: 1px solid #2a2a3a;
    border-radius: 8px;
    padding: 10px;
    margin-bottom: 8px;
}

/* Sidebar Navigation Buttons */
QPushButton.nav-btn {
    background-color: transparent;
    color: #a2a2b4;
    border: none;
    border-radius: 7px;
    padding: 9px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
    margin: 1px 0px;
}

QPushButton.nav-btn:hover {
    background-color: #21212c;
    color: #ffffff;
}

/* Signature Windows 11 Fluent Active Left Pill Indicator */
QPushButton.nav-btn:checked {
    background-color: #252534;
    color: #ffffff;
    font-weight: 600;
    border-left: 3.5px solid #0078d4;
    border-radius: 7px;
    padding-left: 11px;
}

/* Content Area */
QFrame#content_area {
    background-color: #121217;
}

/* Cards & Elevated Containers */
QFrame.card {
    background-color: #1c1c26;
    border: 1px solid #2a2a3a;
    border-radius: 10px;
    padding: 16px;
}

QFrame.card:hover {
    border: 1px solid #3c3c52;
}

/* Specific Card Headers & Values */
QLabel.card-title {
    font-size: 12px;
    font-weight: 600;
    color: #9696a8;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

QLabel.card-value {
    font-size: 24px;
    font-weight: 700;
    color: #4cc2ff;
    margin: 4px 0px;
}

QLabel.card-subtitle {
    font-size: 11px;
    color: #7a7a8e;
}

/* Universal Buttons & Button Variants */
QPushButton {
    background-color: #232332;
    color: #ffffff;
    border: 1px solid #38384c;
    border-radius: 6px;
    padding: 6px 16px;
    font-weight: 500;
    font-size: 12px;
    min-width: 65px;
}

QPushButton:hover {
    background-color: #2c2c3e;
    border: 1px solid #0078d4;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #1a1a24;
}

QPushButton:disabled {
    background-color: #1a1a22;
    color: #555566;
    border: 1px solid #282836;
}

QPushButton.primary-btn {
    background-color: #0078d4;
    color: #ffffff;
    border: 1px solid #1084d8;
    border-radius: 6px;
    padding: 7px 16px;
    font-weight: 600;
    font-size: 12px;
}

QPushButton.primary-btn:hover {
    background-color: #1084d8;
    border: 1px solid #2892e0;
}

QPushButton.primary-btn:pressed {
    background-color: #006cbe;
}

QPushButton.primary-btn:disabled {
    background-color: #232330;
    color: #555566;
    border: 1px solid #2d2d3c;
}

QPushButton.secondary-btn {
    background-color: #232330;
    color: #e0e0ea;
    border: 1px solid #343446;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
    font-size: 12px;
}

QPushButton.secondary-btn:hover {
    background-color: #2c2c3e;
    color: #ffffff;
    border: 1px solid #484860;
}

QPushButton.secondary-btn:pressed {
    background-color: #1a1a24;
}

QPushButton.secondary-btn:checked {
    background-color: #0078d4;
    color: #ffffff;
    border: 1px solid #0078d4;
    font-weight: 600;
}

QPushButton.secondary-btn:disabled {
    background-color: #1a1a22;
    color: #525262;
    border: 1px solid #242430;
}

QPushButton.danger-btn {
    background-color: #b3261e;
    color: #ffffff;
    border: 1px solid #c9352c;
    border-radius: 6px;
    padding: 7px 16px;
    font-weight: 600;
    font-size: 12px;
}

QPushButton.danger-btn:hover {
    background-color: #cf2a20;
    border: 1px solid #e03b30;
}

QPushButton.danger-btn:pressed {
    background-color: #921b14;
}

QPushButton.danger-btn:disabled {
    background-color: #221a1b;
    color: #604044;
    border: 1px solid #2d2224;
}

/* Pill Filter Buttons */
QPushButton.pill-btn {
    background-color: #20202c;
    color: #a8a8bc;
    border: 1px solid #323244;
    border-radius: 14px;
    padding: 5px 12px;
    font-size: 11px;
    font-weight: 600;
}

QPushButton.pill-btn:hover {
    background-color: #2a2a3b;
    color: #ffffff;
    border: 1px solid #44445c;
}

QPushButton.pill-btn:checked {
    background-color: #0078d4;
    color: #ffffff;
    border: 1px solid #1a88db;
    font-weight: 600;
}

/* Tables */
QTableWidget {
    background-color: #181822;
    border: 1px solid #282838;
    border-radius: 8px;
    gridline-color: #222230;
    selection-background-color: #19385c;
    selection-color: #ffffff;
    alternate-background-color: #1c1c28;
    outline: none;
}

QTableWidget::item {
    padding: 5px 8px;
    border-bottom: 1px solid #222230;
}

QTableWidget::item:hover {
    background-color: #242434;
}

QTableWidget::item:selected {
    background-color: #173d66;
    color: #ffffff;
}

QHeaderView::section {
    background-color: #171722;
    color: #cbd5e1;
    padding: 7px 10px;
    font-weight: 700;
    font-size: 11px;
    border: none;
    border-right: 1px solid #28283a;
    border-bottom: 2px solid #0078d4;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

QHeaderView::section:last {
    border-right: none;
}

QHeaderView::section:hover {
    background-color: #1e1e2c;
    color: #ffffff;
}

/* Progress Bar */
QProgressBar {
    background-color: #222230;
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
    font-size: 10px;
    font-weight: 600;
    color: #ffffff;
}

QProgressBar::chunk {
    background-color: #0078d4;
    border-radius: 4px;
}

/* Inputs & Combos */
QLineEdit, QComboBox {
    background-color: #1e1e2a;
    border: 1px solid #333346;
    border-radius: 6px;
    padding: 6px 10px;
    color: #ffffff;
    selection-background-color: #0078d4;
    font-size: 12px;
}

QLineEdit:focus, QComboBox:focus {
    border: 1px solid #4cc2ff;
    background-color: #222232;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #1e1e2a;
    border: 1px solid #38384c;
    border-radius: 6px;
    selection-background-color: #0078d4;
    selection-color: #ffffff;
    color: #e4e4eb;
    outline: none;
    padding: 4px;
}

/* Menus & Context Menus */
QMenu {
    background-color: #20202c;
    border: 1px solid #36364a;
    border-radius: 8px;
    padding: 6px;
}

QMenu::item {
    padding: 6px 20px 6px 12px;
    border-radius: 5px;
    color: #e4e4eb;
    font-size: 12px;
}

QMenu::item:hover, QMenu::item:selected {
    background-color: #0078d4;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background: #2e2e40;
    margin: 4px 6px;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #282838;
    background-color: #181822;
    border-radius: 8px;
    top: -1px;
}

QTabBar::tab {
    background-color: #1c1c28;
    color: #9e9eb0;
    border: 1px solid #282838;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 8px 18px;
    margin-right: 4px;
    font-weight: 500;
    font-size: 12px;
}

QTabBar::tab:hover {
    background-color: #242434;
    color: #ffffff;
}

QTabBar::tab:selected {
    background-color: #0078d4;
    color: #ffffff;
    border: 1px solid #1084d8;
    border-bottom: none;
    font-weight: 600;
}

/* Splitter */
QSplitter::handle {
    background-color: #242432;
}

QSplitter::handle:hover {
    background-color: #4cc2ff;
}

QSplitter::handle:horizontal {
    width: 3px;
}

QSplitter::handle:vertical {
    height: 3px;
}

/* Status Bar */
QStatusBar {
    background-color: #14141c;
    color: #8c8c9e;
    border-top: 1px solid #242432;
    font-size: 12px;
    min-height: 24px;
}

QStatusBar::item {
    border: none;
}

/* Scroll Areas & Scrollbars */
QScrollArea {
    background-color: transparent;
    border: none;
}

QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

QScrollBar:vertical {
    border: none;
    background: #14141c;
    width: 8px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #343446;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #4c4c64;
}

QScrollBar::horizontal {
    border: none;
    background: #14141c;
    height: 8px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #343446;
    min-width: 24px;
    border-radius: 4px;
}

QScrollBar::handle:horizontal:hover {
    background: #4c4c64;
}

QScrollBar::add-line, QScrollBar::sub-line {
    border: none;
    background: none;
}
"""

LIGHT_THEME = DARK_THEME


_dark_title_bar_filter = None


class _DarkTitleBarEventFilter:
    """Event filter that automatically enables dark title bars on all windows/dialogs on Windows."""
    def __init__(self, parent=None):
        from PySide6.QtCore import QObject
        self._qobj = type("InnerQObject", (QObject,), {
            "eventFilter": self._event_filter_impl
        })(parent)

    def _event_filter_impl(self, target, watched, event):
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QWidget
        if event.type() == QEvent.Type.Show:
            try:
                if isinstance(watched, QWidget) and watched.isWindow():
                    enable_dark_title_bar(watched)
            except Exception:
                pass
        return False


def enable_dark_title_bar(window) -> None:
    """Enables Windows 10/11 immersive dark title bar via DWM API."""
    import sys
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import c_int, byref, sizeof
        hwnd = int(window.winId())
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
        value = c_int(1)
        res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, byref(value), sizeof(value)
        )
        if res != 0:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, byref(value), sizeof(value)
            )
    except Exception:
        pass


def wrap_text_smart(text: str, max_chunk: int = 25) -> str:
    """
    Inserts zero-width spaces (\\u200b) after path delimiters, punctuation, and long
    unbroken character runs so Qt can wrap long filenames, paths, and details seamlessly.
    """
    if not text:
        return ""
    import re
    s = str(text)
    # Break after delimiters
    s = s.replace("/", "/\u200b").replace("\\", "\\\u200b").replace("_", "_\u200b").replace("-", "-\u200b").replace(".", ".\u200b")
    # For any remaining unbroken run of characters > max_chunk without whitespace or break, insert \u200b
    def chunk_sub(match):
        w = match.group(0)
        return "\u200b".join(w[i:i+max_chunk] for i in range(0, len(w), max_chunk))
    return re.sub(r"[^\s\u200b]{" + str(max_chunk) + r",}", chunk_sub, s)



def apply_fluent_theme(app) -> None:
    """
    Applies global Windows 11 Fluent dark palette and stylesheet across the entire QApplication,
    ensuring all top-level QDialogs, QMessageBoxes, menus, and views render with dark surfaces
    and crisp high-contrast text.
    """
    from PySide6.QtGui import QPalette, QColor
    from PySide6.QtCore import QObject, QEvent
    from PySide6.QtWidgets import QWidget

    # Force Fusion style so native Windows uxtheme light dialog backgrounds never bleed through
    try:
        app.setStyle("Fusion")
    except Exception:
        pass

    # Install automatic dark title bar filter for all windows, dialogs, and popups
    global _dark_title_bar_filter
    if _dark_title_bar_filter is None:
        class _Filter(QObject):
            def eventFilter(self, watched, event):
                try:
                    if event and event.type() == QEvent.Type.Show:
                        if isinstance(watched, QWidget) and watched.isWindow():
                            enable_dark_title_bar(watched)
                except Exception:
                    pass
                try:
                    return super().eventFilter(watched, event)
                except Exception:
                    return False
        _dark_title_bar_filter = _Filter(app)
        app.installEventFilter(_dark_title_bar_filter)

    palette = QPalette()
    dark_bg = QColor("#16161f")
    dark_elevated = QColor("#1c1c28")
    dark_base = QColor("#121217")
    text_primary = QColor("#f3f3f3")
    text_secondary = QColor("#a2a2b4")
    accent_blue = QColor("#0078d4")

    palette.setColor(QPalette.Window, dark_bg)
    palette.setColor(QPalette.WindowText, text_primary)
    palette.setColor(QPalette.Base, dark_base)
    palette.setColor(QPalette.AlternateBase, dark_elevated)
    palette.setColor(QPalette.ToolTipBase, QColor("#22222d"))
    palette.setColor(QPalette.ToolTipText, QColor("#ffffff"))
    palette.setColor(QPalette.Text, text_primary)
    palette.setColor(QPalette.Button, QColor("#232332"))
    palette.setColor(QPalette.ButtonText, text_primary)
    palette.setColor(QPalette.BrightText, QColor("#ffffff"))
    palette.setColor(QPalette.Highlight, accent_blue)
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.PlaceholderText, text_secondary)

    # Disabled state
    palette.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#666677"))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor("#666677"))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#666677"))
    palette.setColor(QPalette.Disabled, QPalette.Highlight, QColor("#333344"))

    app.setPalette(palette)
    app.setStyleSheet(DARK_THEME)

