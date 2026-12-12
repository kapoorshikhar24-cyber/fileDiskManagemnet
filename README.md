# Windows Drive Space Manager
> **Windows Local Storage Management Platform & Disk Intelligence Engine**

Windows Drive Space Manager is a high-performance storage analysis, monitoring, and optimization application built specifically for Windows 10 and Windows 11. It discovers internal HDDs, SSDs, NVMe drives, removable USB devices, and mapped network drives, providing deep visibility into storage consumption, duplicates, and safe cleanup opportunities.

---

## Key Capabilities

- **Drive Discovery Engine**: Automatic detection of drive letters, labels, partition types, SSD vs HDD media classifications, and NVMe/SATA bus types.
- **Smart File Scanner**: High-speed recursive directory traversal via `os.scandir` with batch SQLite insertion, symlink protection, hardlink de-duplication, and pause/resume/cancel controls.
- **Automated Record Updater & Real-Time Watcher**: Background filesystem monitoring (`watchdog` Win32 `ReadDirectoryChangesW`) with debounced coalescing queues (300ms window), automatic file record upserts/deletions, hierarchical parent folder size adjustments, and drive capacity synchronization without needing full rescans.
- **Large File Finder**: Instant ranking across tiers (>5 GB, >1 GB, >500 MB) with category and folder filters.
- **Content-Based Duplicate Finder**: Multi-stage detection pipeline: Group by File Size → Partial Hash Comparison → Full SHA-256 validation. Identifies identical files regardless of filename.
- **Folder Analyzer & Treemap**: Recursive and direct storage calculation, largest folder rankings, and interactive click-to-drilldown Treemap visualization.
- **Storage Analytics**: Category distribution (Videos, Images, Documents, Archives, Applications, Development, Temporary), storage trends, and historical snapshots.
- **Cleanup Recommendation Engine**: Prioritized suggestions categorized by risk level (Low Risk temporary files & empty folders, Medium Risk old downloads & duplicate copies).
- **Strict Manual Cleanup Manager**: 7-point pre-flight validation. Moves approved items to the **Windows Recycle Bin** via `send2trash`. Never falls back to permanent deletion.
- **Drive Health & SMART Monitor**: Queries physical hardware operational status, interface types, and SMART indicators via Windows WMI APIs.
- **Dual Interface**:
  1. **Native Desktop UI**: Built with **PySide6** following modern Windows 11 Fluent dark theme design.
  2. **Browser Web UI**: Built with **React + TypeScript + Vite**, communicating with a local **FastAPI** backend via Server-Sent Events (SSE).

---

## Non-Negotiable Safety Rules

1. **No Automatic Deletion**: Cleanup operations always require explicit manual user approval.
2. **Windows Recycle Bin Default**: Deleted files are sent to the Windows Recycle Bin (`send2trash`), allowing users to restore them if needed.
3. **No Unrestricted System-File Cleanup**: Hardened protection for Windows system directories (`C:\Windows`, `C:\Program Files`, `C:\ProgramData`, `C:\$Recycle.Bin`, `C:\System Volume Information`, `C:\Recovery`) and critical system files (`pagefile.sys`, `hiberfil.sys`, `swapfile.sys`).
4. **Pre-Flight File Revalidation**: Checks existence, size, modified timestamp, and volume identity prior to any deletion operation. Stale files are automatically invalidated.
5. **No Recursive Symlink Loops**: Symbolic links and NTFS junctions are not followed recursively by default.
6. **Localhost Isolation**: The backend binds strictly to `127.0.0.1` and does not require an active internet connection.

---

## Project Structure & Architecture

For detailed architectural diagrams and data flows, see:
- [System Architecture & Concurrency Model](docs/ARCHITECTURE.md)
- [REST API & SSE Stream Reference](docs/API_REFERENCE.md)
- [Safety Guarantees & 7-Point Validation Pipeline](docs/SAFETY_RULES.md)

```text
Windows_Drive_Manager/
│
├── apps/
│   ├── desktop/                    # Native PySide6 Desktop Application
│   │   ├── main.py                 # Desktop Entry Point
│   │   ├── windows/main_window.py  # Main Window & Sidebar Navigation
│   │   ├── components/             # DriveCard, TreemapWidget, etc.
│   │   ├── dialogs/cleanup_dialog.py # Two-step Manual Approval Dialog
│   │   └── themes/fluent.py        # Windows 11 Fluent Dark Stylesheet
│   │
│   └── web/                        # Web Interface
│       ├── backend/                # FastAPI Local Server (127.0.0.1)
│       │   ├── main.py             # Server Entry Point & Static Mount
│       │   └── api/router.py       # REST API & SSE Endpoints
│       │
│       └── frontend/               # React + TypeScript + Vite Application
│           ├── src/
│           │   ├── App.tsx         # Dashboard, Drives, Large Files, Treemap, Cleanup
│           │   ├── api.ts          # API Client & SSE Event Stream
│           │   ├── components/     # DriveCard, Treemap, CleanupModal, Loader
│           │   └── index.css       # Fluent Dark Theme CSS
│           └── package.json
│
├── core/                           # System Configuration, SQLite Engine & Security
│   ├── config.py                   # Runtime paths (%LOCALAPPDATA%\DriveSpaceManager)
│   ├── database.py                 # SQLite WAL mode engine with lock retry & SQLAlchemy Base
│   ├── datetime_utils.py           # Timezone-aware UTC datetime helpers (Python 3.12+ safe)
│   ├── events.py                   # Event Bus & ScanProgressEvent
│   ├── exceptions.py               # Custom Typed Exceptions
│   └── security.py                 # Protected Path Registry & Pre-Cleanup Validation
│
├── engines/                        # High-Performance Computational Engines
│   ├── drive_discovery/            # Hardware & Drive Letters Detection
│   ├── scanner/                    # Smart Multi-Threaded File Scanner
│   ├── duplicate_detector/         # Multi-Tier SHA-256 Duplicate Engine
│   ├── large_file_finder/          # Threshold Filter & Sorting
│   ├── folder_analyzer/            # Recursive Sizing & Treemap Data
│   ├── storage_analytics/          # Category Distribution & Dashboard
│   ├── recommendation/             # Risk Heuristics Engine
│   ├── cleanup/                    # Windows Recycle Bin Manager
│   ├── drive_health/               # WMI / SMART Disk Telemetry
│   └── watcher/                    # Real-Time Watchdog & Incremental Record Updater
│
├── services/                       # Application Business Logic Services
├── repositories/                   # Data Access Repositories (Drives, Files, Folders, Scans)
├── models/                         # SQLAlchemy Database Models
├── docs/                           # Technical Specifications & Guides
│   ├── ARCHITECTURE.md             # High-level architecture, thread model, WAL configuration
│   ├── API_REFERENCE.md            # Complete REST API & SSE event stream reference
│   └── SAFETY_RULES.md             # Pre-flight validation & Recycle Bin guarantees
├── tests/                          # Complete Test Suite (Unit & Integration)
├── requirements.txt                # Python dependencies
├── pyproject.toml                  # Packaging & pytest configuration
├── run_desktop.py                  # Root launcher for PySide6 Desktop GUI
├── run_web.py                      # Root launcher for FastAPI & Web App
└── README.md
```

---

## Quickstart & Windows Application Launch

### 1. Requirements

- Windows 10 or Windows 11
- Python 3.12+ (Tested on Python 3.14)
- Node.js 18+ (for Web frontend build)

### 2. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 3. Launch Native Windows Application (One-Click)

You can launch the native Windows desktop application in multiple ways:

1. **Desktop Shortcut**: Double-click **`Windows Drive Space Manager`** on your Desktop.
   *(To regenerate it at any time, run: `powershell -ExecutionPolicy Bypass -File scripts\create_desktop_shortcut.ps1`)*
2. **Compiled Standalone Executable**:
   Directly run:
   ```powershell
   dist\WindowsDriveSpaceManager\WindowsDriveSpaceManager.exe
   ```
3. **Silent Script Launcher (Zero Console Window)**:
   Double-click **`WindowsDriveManager.vbs`**.
4. **Standard Batch Launcher**:
   Double-click **`WindowsDriveManager.bat`**.
5. **Python Direct Launch**:
   ```powershell
   python run_desktop.py
   ```

### 4. Build / Recompile Standalone Executable (`.exe`)

To compile the application into a standalone Windows executable with embedded icons and assets:

```powershell
scripts\build_exe.bat
```
*(or run `python scripts/build_windows_app.py`)*

The compiled executable is placed in `dist/WindowsDriveSpaceManager/WindowsDriveSpaceManager.exe`.

### 5. Launch Web Interface (FastAPI + React)

Start the local backend server (binds strictly to `127.0.0.1:8765` and serves the pre-built React frontend):

```powershell
python run_web.py
```
*(or `python apps/web/backend/main.py`)*

Open **`http://127.0.0.1:8765/`** in your browser.

*(Optional)* For frontend development:
```powershell
cd apps/web/frontend
npm run dev
```

### 6. Run Test Suite

```powershell
python -m pytest tests
```

#   f i l e D i s k M a n a g e m n e t  
 #   f a c e u n l o c k  
 