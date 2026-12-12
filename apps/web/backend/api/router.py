"""
FastAPI Version 1 REST API Router
Provides comprehensive endpoints for drives, scans, files, duplicates, analytics, and cleanup.
"""

from __future__ import annotations

import json
import asyncio
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, HTTPException, Query, Path, Body
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from services.drive_service import DriveService
from services.scan_service import ScanService
from services.analytics_service import AnalyticsService
from services.cleanup_service import CleanupService
from services.automation_service import AutomationService
from core.events import event_bus, ScanProgressEvent

router = APIRouter(prefix="/api/v1")


# --- Pydantic Request / Response Models ---
class StartScanRequest(BaseModel):
    target_path: str = Field(..., description="Target directory or drive root to scan, e.g. C:\\ or D:\\Projects")
    drive_id: Optional[int] = None
    scan_type: str = Field(default="FULL", description="FULL, SELECTIVE, QUICK, DUPLICATE")


class CleanupPreviewRequest(BaseModel):
    file_paths: List[str]


class CleanupApproveRequest(BaseModel):
    approved_items: List[Dict[str, Any]]
    confirm_phrase: str = Field(..., description="Must equal 'CONFIRM_CLEANUP' to authorize execution")


class WatchPathRequest(BaseModel):
    path: str = Field(..., description="Absolute path of directory to watch for real-time auto-updates")
    recursive: bool = Field(default=True)


class AutoUpdateRecordsRequest(BaseModel):
    drive_id: Optional[int] = None
    target_path: Optional[str] = None


class SyncFileRequest(BaseModel):
    path: str = Field(..., description="Absolute path of the file to synchronize")


# --- Drives Endpoints ---
@router.get("/drives")
def list_drives(include_network: bool = False):
    """Enumerates connected drives and synchronizes storage stats."""
    return DriveService.sync_and_list_drives(include_network=include_network)


@router.get("/drives/{drive_id}")
def get_drive(drive_id: int = Path(...)):
    drive = DriveService.get_drive_details(drive_id)
    if not drive:
        raise HTTPException(status_code=404, detail="Drive not found")
    return drive


# --- Scan Endpoints ---
@router.post("/scans")
def start_scan(req: StartScanRequest):
    """Initiates an asynchronous drive or directory scan."""
    session_id = ScanService.start_scan(
        target_path=req.target_path,
        drive_id=req.drive_id,
        scan_type=req.scan_type,
    )
    return {"scan_id": session_id, "status": "STARTED"}


@router.get("/scans/{scan_id}")
def get_scan(scan_id: int = Path(...)):
    status = ScanService.get_scan_status(scan_id)
    if not status:
        raise HTTPException(status_code=404, detail="Scan session not found")
    return status


@router.post("/scans/{scan_id}/cancel")
def cancel_scan(scan_id: int = Path(...)):
    cancelled = ScanService.cancel_scan(scan_id)
    return {"scan_id": scan_id, "cancelled": cancelled}


@router.get("/scans")
def list_scans():
    return ScanService.list_recent_scans()


@router.get("/scans/{scan_id}/events")
async def scan_events(scan_id: int = Path(...)):
    """Server-Sent Events (SSE) stream for real-time progress updates."""
    async def event_generator():
        queue: asyncio.Queue[ScanProgressEvent] = asyncio.Queue(maxsize=32)

        def on_event(evt: ScanProgressEvent):
            if evt.scan_id == scan_id:
                try:
                    queue.put_nowait(evt)
                except asyncio.QueueFull:
                    pass

        event_bus.subscribe(on_event)
        try:
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=1.0)
                    payload = json.dumps({
                        "files": evt.files_processed,
                        "folders": evt.folders_scanned,
                        "bytes": evt.total_bytes_scanned,
                        "errors": evt.access_errors,
                        "percent": round(evt.percentage, 1),
                        "folder": evt.current_folder,
                        "status": evt.status,
                        "completed": evt.is_completed,
                    })
                    yield f"data: {payload}\n\n"
                    if evt.is_completed:
                        break
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            event_bus.unsubscribe(on_event)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# --- File Management & Large Files ---
@router.get("/files/large")
def get_large_files(
    tier: str = Query("medium", description="very_large (>5GB), large (>1GB), medium (>500MB), small (>100MB)"),
    drive_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None),
    extension: Optional[str] = Query(None),
    folder_prefix: Optional[str] = Query(None),
    sort_by: str = Query("size_bytes"),
    ascending: bool = Query(False),
    limit: int = Query(50),
    offset: int = Query(0),
):
    return AnalyticsService.get_large_files(
        tier=tier,
        drive_id=drive_id,
        category=category,
        extension=extension,
        folder_prefix=folder_prefix,
        sort_by=sort_by,
        ascending=ascending,
        limit=limit,
        offset=offset,
    )


# --- Duplicates ---
@router.get("/duplicates")
def get_duplicates(category: Optional[str] = Query(None), limit: int = 50, offset: int = 0):
    return AnalyticsService.get_duplicates(category=category, limit=limit, offset=offset)


@router.post("/duplicates/scan")
def trigger_duplicate_detection(drive_id: Optional[int] = Query(None), min_size: int = Query(1024)):
    groups = AnalyticsService.run_duplicate_analysis(drive_id=drive_id, min_size=min_size)
    return {"message": "Duplicate scan complete", "duplicate_groups_found": groups}


# --- Folder Analysis & Treemap ---
@router.get("/folders/top")
def get_top_folders(drive_id: Optional[int] = Query(None), limit: int = 25):
    return AnalyticsService.get_top_folders(drive_id=drive_id, limit=limit)


@router.get("/folders/treemap")
def get_treemap(root_path: str = Query(...), max_depth: int = Query(2)):
    return AnalyticsService.get_folder_treemap(root_path=root_path, max_depth=max_depth)


# --- Storage Analytics ---
@router.get("/analytics")
def get_analytics(drive_id: Optional[int] = Query(None)):
    return AnalyticsService.get_dashboard(drive_id=drive_id)


# --- Cleanup Recommendations ---
@router.get("/recommendations")
def get_recommendations(risk_level: Optional[str] = Query(None), rec_type: Optional[str] = Query(None)):
    return AnalyticsService.get_recommendations(risk_level=risk_level, rec_type=rec_type)


@router.post("/recommendations/refresh")
def refresh_recommendations(drive_id: Optional[int] = Query(None)):
    count = AnalyticsService.generate_recommendations(drive_id=drive_id)
    return {"message": "Recommendations refreshed", "total_recommendations": count}


# --- Safe Cleanup Actions ---
@router.post("/cleanup/preview")
def preview_cleanup(req: CleanupPreviewRequest):
    return CleanupService.preview(req.file_paths)


@router.post("/cleanup/approve")
def approve_cleanup(req: CleanupApproveRequest):
    if req.confirm_phrase != "CONFIRM_CLEANUP":
        raise HTTPException(
            status_code=400,
            detail="Confirmation phrase must be 'CONFIRM_CLEANUP' to authorize execution.",
        )
    result = CleanupService.approve_and_execute(req.approved_items)
    return result


@router.get("/cleanup/history")
def get_cleanup_history():
    return CleanupService.get_history()


# --- Hardware & Health ---
@router.get("/health")
def get_drive_health():
    return DriveService.get_health_status()


# --- Real-Time File Watcher & Record Auto-Update ---
@router.get("/watcher/status")
def get_watcher_status():
    """Returns status of real-time file watcher and registered paths."""
    return AutomationService.get_watcher_status()


@router.post("/watcher/watch")
def watch_directory(req: WatchPathRequest):
    """Registers a directory for real-time filesystem auto-updating."""
    success = AutomationService.watch_directory(req.path, recursive=req.recursive)
    if not success:
        raise HTTPException(status_code=400, detail="Cannot watch path (invalid, protected, or inaccessible).")
    return {"status": "WATCHING", "path": req.path}


@router.post("/watcher/unwatch")
def unwatch_directory(req: WatchPathRequest):
    """Unregisters a directory from real-time filesystem auto-updating."""
    success = AutomationService.unwatch_directory(req.path)
    return {"status": "UNWATCHED" if success else "NOT_FOUND", "path": req.path}


@router.post("/records/auto-update")
def auto_update_records(req: Optional[AutoUpdateRecordsRequest] = None):
    """
    Performs on-demand incremental auto-update / reconciliation between disk and database records.
    Detects externally modified, deleted, and created files without full rescan.
    """
    drive_id = req.drive_id if req else None
    target_path = req.target_path if req else None
    stats = AutomationService.auto_update_records(drive_id=drive_id, target_path=target_path)
    return {"status": "SUCCESS", "stats": stats}


@router.post("/records/sync-file")
def sync_file_record(req: SyncFileRequest):
    """Immediately synchronizes a specific file's database record with disk."""
    result = AutomationService.sync_file_record(req.path)
    if not result:
        return {"status": "NOT_CHANGED", "path": req.path}
    return result
