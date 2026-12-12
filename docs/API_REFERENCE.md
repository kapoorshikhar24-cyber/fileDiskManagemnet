# Windows Drive Space Manager — API Reference

Base URL: `http://127.0.0.1:8765/api/v1`

---

## 1. Drives Endpoints

### `GET /drives`
Lists all detected storage devices and refreshes capacity statistics.

- **Query Parameters:**
  - `include_network` (bool, default: `false`): Include mapped network drives.
- **Response:**
  ```json
  [
    {
      "id": 1,
      "letter": "C:",
      "label": "Local Disk",
      "filesystem": "NTFS",
      "drive_type": "FIXED",
      "media_type": "SSD",
      "bus_type": "NVMe",
      "total_bytes": 512110190592,
      "free_bytes": 110245101568,
      "used_bytes": 401865089024,
      "percent_used": 78.5,
      "is_system": true,
      "is_ready": true
    }
  ]
  ```

### `GET /drives/{drive_id}`
Retrieves detailed information and partition metadata for a specific drive.

---

## 2. Scan Endpoints

### `POST /scans`
Starts an asynchronous drive or directory scan session.

- **Request Body:**
  ```json
  {
    "target_path": "C:\\Users\\Username\\Downloads",
    "drive_id": 1,
    "scan_type": "FULL"
  }
  ```
- **Response:**
  ```json
  {
    "scan_id": 12,
    "status": "STARTED"
  }
  ```

### `GET /scans/{scan_id}`
Returns current scan status and metrics.

### `POST /scans/{scan_id}/cancel`
Cancels an ongoing scan session gracefully.

### `GET /scans/{scan_id}/events`
Server-Sent Events (SSE) stream yielding real-time progress updates.

- **SSE Event Data Payload:**
  ```json
  {
    "files": 14200,
    "folders": 820,
    "bytes": 2490150240,
    "errors": 0,
    "percent": 45.2,
    "folder": "C:\\Users\\Username\\Downloads\\Datasets",
    "status": "RUNNING",
    "completed": false
  }
  ```

---

## 3. File Discovery Endpoints

### `GET /files/large`
Retrieves files consuming the most storage space.

- **Query Parameters:**
  - `tier` (string): `"very_large"` (>5GB), `"large"` (>1GB), `"medium"` (>500MB), `"small"` (>100MB)
  - `drive_id` (int, optional)
  - `category` (string, optional): `"Videos"`, `"Archives"`, `"Documents"`, etc.
  - `extension` (string, optional): `"mp4"`, `"iso"`, `"zip"`, etc.
  - `sort_by` (string, default: `"size_bytes"`)
  - `limit` (int, default: 50)
  - `offset` (int, default: 0)

---

## 4. Duplicate Detection Endpoints

### `GET /duplicates`
Retrieves verified duplicate groups with member file lists.

### `POST /duplicates/scan`
Executes multi-tier duplicate detection (Size Match → Partial Fingerprint → SHA-256 Validation).

---

## 5. Folder Hierarchy & Treemap

### `GET /folders/top`
Returns the largest folders sorted by recursive byte size.

### `GET /folders/treemap`
Generates hierarchical nested Treemap data structure for visual drilldown.

- **Query Parameters:**
  - `root_path` (string, required): e.g. `"C:\\"`
  - `max_depth` (int, default: 2)

---

## 6. Cleanup & Safety Endpoints

### `POST /cleanup/preview`
Performs pre-flight validation on selected files and calculates recoverable space.

- **Request Body:**
  ```json
  {
    "file_paths": ["C:\\Users\\Username\\AppData\\Local\\Temp\\old_cache.tmp"]
  }
  ```

### `POST /cleanup/approve`
Executes manual cleanup, moving approved items to the **Windows Recycle Bin**.

- **Request Body:**
  ```json
  {
    "approved_items": [
      {
        "path": "C:\\Users\\Username\\AppData\\Local\\Temp\\old_cache.tmp",
        "expected_size": 1542000,
        "expected_mtime": 1700000000.0
      }
    ],
    "confirm_phrase": "CONFIRM_CLEANUP"
  }
  ```

---

## 7. Hardware & Health Endpoints

### `GET /health`
Returns physical disk health, interface type (NVMe, SATA, USB), media classification, and SMART telemetry.

---

## 8. Real-Time Watcher & Auto-Update Endpoints

### `GET /watcher/status`
Returns the status of the background file system watcher and the list of active monitored directories.

- **Response:**
  ```json
  {
    "is_running": true,
    "monitored_paths": [
      "C:\\Users\\Username\\Downloads"
    ],
    "count": 1
  }
  ```

### `POST /watcher/watch`
Dynamically registers an additional directory path with the real-time background watcher.

- **Query Parameters:**
  - `path` (string, required): Directory to monitor.
  - `recursive` (bool, default: `true`): Monitor subdirectories recursively.

### `POST /watcher/unwatch`
Stops monitoring a previously registered directory path.

- **Query Parameters:**
  - `path` (string, required): Monitored directory path to unregister.

### `POST /records/auto-update`
Triggers an immediate incremental reconciliation scan across all indexed file and folder records. Re-stats existing database records against disk, purges deleted entries, reconciles modified timestamps and file sizes, and adjusts parent folder metrics without requiring a full drive rescan.

- **Query Parameters:**
  - `drive_id` (int, optional): Restrict reconciliation to a specific drive.
  - `max_records` (int, optional, default: `10000`): Maximum batch size to reconcile.
- **Response:**
  ```json
  {
    "checked": 10000,
    "updated": 14,
    "deleted": 3,
    "errors": 0
  }
  ```

### `POST /records/sync-file`
Directly synchronizes a single file path between disk and the database, updating or removing its record and recalculating parent folder recursive metrics.

- **Query Parameters:**
  - `file_path` (string, required): Absolute file path to synchronize.


