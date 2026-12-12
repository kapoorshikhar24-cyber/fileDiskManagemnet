# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('C:\\storage\\Code\\Python Scripts\\fileDiskManagemnet\\apps\\desktop\\resources', 'apps/desktop/resources'), ('C:\\storage\\Code\\Python Scripts\\fileDiskManagemnet\\apps\\desktop\\themes', 'apps/desktop/themes'), ('C:\\storage\\Code\\Python Scripts\\fileDiskManagemnet\\apps\\web\\frontend\\dist', 'apps/web/frontend/dist')]
binaries = []
hiddenimports = ['apps', 'apps.desktop', 'apps.desktop.main', 'apps.desktop.windows', 'apps.desktop.windows.main_window', 'apps.desktop.components', 'apps.desktop.components.drive_card', 'apps.desktop.components.treemap_widget', 'apps.desktop.components.storage_donut', 'apps.desktop.components.winsxs_widget', 'apps.desktop.components.similar_photos_widget', 'apps.desktop.components.apps_footprint_widget', 'apps.desktop.components.vss_hiber_widget', 'apps.desktop.components.cold_storage_widget', 'apps.desktop.components.orphaned_appdata_widget', 'apps.desktop.dialogs', 'apps.desktop.dialogs.cleanup_dialog', 'apps.desktop.dialogs.compression_dialog', 'apps.desktop.dialogs.growth_tracker_dialog', 'apps.desktop.dialogs.similar_photo_dialog', 'apps.desktop.dialogs.autopilot_dialog', 'apps.desktop.dialogs.disk_benchmark_dialog', 'apps.desktop.dialogs.reconcile_dialog', 'apps.desktop.components.tray_daemon', 'apps.desktop.themes', 'apps.desktop.themes.fluent', 'core', 'core.config', 'core.database', 'core.datetime_utils', 'core.events', 'core.exceptions', 'core.security', 'core.shell_integration', 'models', 'models.drive', 'models.file', 'models.folder', 'models.scan', 'models.duplicate', 'models.cleanup', 'models.analytics', 'models.automation', 'models.recommendation', 'repositories', 'repositories.drive_repository', 'repositories.file_repository', 'repositories.folder_repository', 'repositories.scan_repository', 'repositories.duplicate_repository', 'repositories.cleanup_repository', 'repositories.recommendation_repository', 'services', 'services.drive_service', 'services.scan_service', 'services.analytics_service', 'services.cleanup_service', 'services.automation_service', 'services.autopilot_service', 'engines', 'engines.drive_discovery', 'engines.drive_discovery.detector', 'engines.drive_health', 'engines.drive_health.health_monitor', 'engines.drive_health.disk_benchmark', 'engines.scanner', 'engines.scanner.scanner', 'engines.scanner.usn_journal_scanner', 'engines.duplicate_detector', 'engines.duplicate_detector.detector', 'engines.duplicate_detector.similar_photo_finder', 'engines.duplicate_detector.hardlink_deduplicator', 'engines.large_file_finder', 'engines.large_file_finder.finder', 'engines.folder_analyzer', 'engines.folder_analyzer.analyzer', 'engines.storage_analytics', 'engines.storage_analytics.analytics', 'engines.storage_analytics.growth_tracker', 'engines.storage_analytics.app_footprint_inspector', 'engines.storage_analytics.report_exporter', 'engines.storage_analytics.cold_storage_analyzer', 'engines.recommendation', 'engines.recommendation.engine', 'engines.cleanup', 'engines.cleanup.cleanup_manager', 'engines.cleanup.sweeper_engine', 'engines.cleanup.winsxs_cleaner', 'engines.cleanup.vss_hiber_manager', 'engines.cleanup.orphaned_appdata_cleaner', 'engines.compression', 'engines.compression.ntfs_compressor', 'engines.storage_analytics.growth_tracker', 'engines.watcher', 'engines.watcher.file_watcher', 'engines.watcher.record_updater', 'PySide6.QtCore', 'PySide6.QtGui', 'PySide6.QtWidgets', 'sqlalchemy', 'sqlalchemy.dialects.sqlite', 'sqlite3', 'win32api', 'win32con', 'win32file', 'win32gui', 'win32process', 'win32com', 'win32com.client', 'psutil', 'send2trash', 'watchdog', 'watchdog.observers', 'watchdog.observers.read_directory_changes', 'apscheduler', 'apscheduler.schedulers.background', 'fastapi', 'uvicorn', 'anyio', 'pydantic', 'PIL', 'PIL.Image', 'PIL.PngImagePlugin', 'PIL.JpegImagePlugin', 'PIL.WebPImagePlugin', 'PIL.BmpImagePlugin', 'PIL.TiffImagePlugin']
tmp_ret = collect_all('PIL')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['C:\\storage\\Code\\Python Scripts\\fileDiskManagemnet\\run_desktop.py'],
    pathex=['C:\\storage\\Code\\Python Scripts\\fileDiskManagemnet'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy', 'scipy', 'matplotlib', 'tkinter', '_tkinter', 'tcl', 'tk', 'cryptography', 'IPython', 'ipywidgets', 'pytest', 'unittest', 'PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtPdf', 'PySide6.QtMultimedia', 'PySide6.QtSpatialAudio', 'PySide6.QtDesigner', 'PySide6.QtTest', 'PySide6.QtOpenGL', 'PySide6.QtSql', 'PySide6.QtXml'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='WindowsDriveSpaceManager',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:\\storage\\Code\\Python Scripts\\fileDiskManagemnet\\apps\\desktop\\resources\\icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='WindowsDriveSpaceManager',
)
