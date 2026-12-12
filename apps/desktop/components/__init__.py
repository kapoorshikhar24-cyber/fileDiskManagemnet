"""Desktop UI Components."""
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

__all__ = [
    "DriveCard",
    "TreemapWidget",
    "StorageDonutWidget",
    "WinSxSWidget",
    "SimilarPhotosWidget",
    "AppsFootprintWidget",
    "VssHiberWidget",
    "ColdStorageWidget",
    "OrphanedAppDataWidget",
    "DevBloatWidget",
    "DriverCleanerWidget",
    "OneDriveWidget",
    "format_bytes",
]

