# Windows Drive Space Manager — Architecture & System Design

## 1. System Overview

Windows Drive Space Manager follows a **Modular Monolithic Architecture**. The core storage intelligence engine, database persistence, and services are completely decoupled from the presentation layer, allowing both the native **PySide6 Desktop Application** and the **React + TypeScript Web Interface** to share identical business logic, models, and safety guarantees.

```mermaid
graph TD
    subgraph UI_Layer [Presentation Layer]
        Desktop[PySide6 Native Desktop App]
        WebClient[React + TypeScript + Vite Web App]
    end

    subgraph API_Layer [API & Event Communication]
        FastAPI[FastAPI Server @ 127.0.0.1:8765]
        SSE[Server-Sent Events Stream /events]
        Bus[Thread-Safe In-Memory EventBus]
    end

    subgraph Service_Layer [Shared Application Services]
        DriveSvc[DriveService]
        ScanSvc[ScanService]
        AnalyticsSvc[AnalyticsService]
        CleanupSvc[CleanupService]
        AutoSvc[AutomationService]
    end

    subgraph Engine_Layer [Storage Intelligence Engines]
        Discovery[DriveDiscoveryEngine]
        Scanner[SmartScanner Multi-Threaded]
        Duplicate[DuplicateDetectionEngine]
        LargeFile[LargeFileFinder]
        Folder[FolderAnalyzer]
        Analytics[StorageAnalyticsEngine]
        RecEngine[RecommendationEngine]
        CleanupEng[CleanupEngine & SecurityValidator]
        Health[DriveHealthMonitor WMI/SMART]
        WatcherEng[RecordUpdaterEngine & FileWatcherManager]
    end

    subgraph Data_Layer [Data Access & Persistence]
        Repos[Repositories: Drives, Files, Folders, Scans]
        SQLAlchemy[SQLAlchemy ORM + DBAPI Core]
        SQLite[(SQLite WAL Mode Database)]
    end

    Desktop --> Service_Layer
    WebClient --> FastAPI
    FastAPI --> Service_Layer
    FastAPI --> SSE
    Bus --> SSE
    Scanner --> Bus

    Service_Layer --> Engine_Layer
    Engine_Layer --> Repos
    Repos --> SQLAlchemy
    SQLAlchemy --> SQLite
```

---

## 2. Layered Responsibilities

| Layer | Component | Responsibilities |
|---|---|---|
| **Presentation** | `apps/desktop/` | Native Windows 11 Fluent dark UI, TreemapWidget, DriveCard, approval dialogs. |
| **Presentation** | `apps/web/frontend/` | React 18, TypeScript, Lucide icons, responsive dashboard, Treemap visualization. |
| **API** | `apps/web/backend/` | FastAPI local server strictly bound to `127.0.0.1`, REST endpoints, SSE stream. |
| **Services** | `services/` | Facade layer encapsulating transactions, engine orchestration, and background worker lifecycle. |
| **Engines** | `engines/` | High-performance computational logic: concurrent scanning, SHA-256 deduplication, treemaps, health. |
| **Security** | `core/security.py` | Strict 7-point validation, protected system path/file registry, failed-closed security. |
| **Repositories**| `repositories/` | Direct DBAPI bulk operations, filtered pagination, composite index queries. |
| **Models** | `models/` | Declarative SQLAlchemy schema with composite indices for drives, files, folders, duplicates. |
| **Configuration**| `core/config.py` | Local application directory resolution (`%LOCALAPPDATA%\DriveSpaceManager`), thresholds. |

---

## 3. High-Throughput Multi-Threaded Scanner Architecture

The Smart File Scanner operates as an asynchronous producer-consumer pipeline:

```mermaid
sequenceDiagram
    participant Main as Scanner Orchestrator
    participant Pool as Directory Worker Pool (4-8 Threads)
    participant NTFS as Windows NTFS (os.scandir)
    participant Q as File Tuples Queue (maxsize=64)
    participant DB as Dedicated DB Writer Thread
    participant SQLite as SQLite WAL Database

    Main->>DB: Start dedicated background writer
    Main->>Pool: Enqueue target root directory
    loop Parallel Traversal
        Pool->>NTFS: os.scandir(dir)
        NTFS-->>Pool: DirEntry (attributes cached by Win32 API)
        Pool->>Pool: O(1) extension category & security check
        Pool->>Q: Push batches of 2,000 file tuples
        Pool->>Pool: Enqueue non-protected subdirectories
    end
    Q->>DB: Consume batches of tuples
    DB->>SQLite: Direct DBAPI cur.executemany()
    DB->>SQLite: Commit every 5,000 records
    Pool-->>Main: Traversal complete
    Main->>Q: Put sentinel (None)
    Q->>DB: Sentinel received -> final commit & close
    Main->>SQLite: Compute recursive folder sizing & insert
```

---

## 4. SQLite Optimization & Stability Settings

To achieve high I/O throughput and avoid locking contention between background scanners, live watchers, and user queries, SQLite is configured on connection:

- **Journal Mode:** `WAL` (Write-Ahead Logging) — Allows concurrent readers while writing file batches.
- **Synchronous:** `NORMAL` — Reduces disk flush frequency while maintaining database integrity.
- **WAL Auto-Checkpoint:** `wal_autocheckpoint = 1000` — Prevents WAL file unbounded growth.
- **Memory-Mapped I/O:** `mmap_size = 268435456` (256 MB) — Directly maps file pages to RAM for zero-copy reads.
- **Cache Size:** `cache_size = -64000` (64 MB RAM cache).
- **Temp Store:** `temp_store = MEMORY` — Keeps temporary indices in RAM.
- **Busy Timeout:** `busy_timeout = 30000` (30 seconds) to prevent lock contention during concurrent operations.
- **Exponential Retry Engine:** `get_db()` context manager automatically intercepts `sqlite3.OperationalError: database is locked` and executes exponential backoff retries (up to 5 attempts, max 2.5s jitter).

---

## 5. Real-Time File Watcher & Automated Record Updates

To keep database records, folder sizes, and drive capacities accurate without requiring repetitive manual full-drive rescans, the platform implements an event-driven auto-update architecture:

```mermaid
sequenceDiagram
    participant OS as Windows Win32 (ReadDirectoryChangesW)
    participant Watcher as FileWatcherManager (watchdog)
    participant Debounce as Debounce Queue (0.3s sliding window)
    participant Engine as RecordUpdaterEngine
    participant Repos as FileRepository & FolderRepository
    participant DB as SQLite Database

    OS->>Watcher: on_created / on_modified / on_moved / on_deleted
    Watcher->>Debounce: Coalesce rapid event bursts per path
    Debounce->>Engine: Flush debounced batch
    Engine->>Engine: Re-stat target files (O(1) disk check)
    alt File created or modified
        Engine->>Repos: upsert_file() / adjust_folder_metrics()
    else File deleted or moved
        Engine->>Repos: mark_deleted_by_path() / adjust_folder_metrics()
    end
    Repos->>DB: Atomic batch commit (WAL mode)
    Engine->>Engine: Update drive free/used capacities
```

### Key Auto-Update Capabilities:
1. **Event Debouncing:** High-frequency file modifications (e.g., editor saves, log appends) are coalesced within a 300ms window to prevent database lock thrashing.
2. **Hierarchical Folder Metric Adjustments:** Deltas in file size (`new_size - old_size`) and file counts cascade upwards to update parent folder metrics in O(depth) time without re-aggregating thousands of records.
3. **Scheduled Incremental Reconciliation:** Runs periodically (default every 1 hour) and can be triggered on demand via the UI or API (`/api/v1/records/auto-update`) to check existing indexed files against disk and sync discrepancies.
4. **Drive Capacity Sync:** Automatically updates drive free/used space every 15 minutes or when file batches are processed.


