# Windows Drive Space Manager — Safety Architecture & Validation Engine

Safety and data protection are fundamental invariants in Windows Drive Space Manager. The application operates under a strict, non-negotiable **failed-closed security model**.

---

## 1. Core Safety Guarantees

1. **Zero Unattended Deletions**: Under no circumstances does the application delete or move files automatically or on schedule. Every cleanup action requires explicit user inspection and approval.
2. **Windows Recycle Bin Default (`send2trash`)**: All approved file removals use the native Windows Shell `SHFileOperation` API via `send2trash`. Files are safely moved to the Windows Recycle Bin and can be restored by the user at any time.
3. **Never Fall Back to Permanent Deletion**: If `send2trash` fails (e.g. on a removable drive or mapped network share), the operation immediately aborts with an error. The system never falls back to `os.remove` or `shutil.rmtree`.
4. **Localhost Isolation**: The backend server binds strictly to `127.0.0.1` and does not accept remote network connections.
5. **Symlink and Junction Boundary Protection**: Directory scanners do not follow symbolic links or NTFS reparse junctions recursively, preventing infinite loops and cross-drive filesystem traversal.

---

## 2. Hardened System Directory & File Registry

The following paths and files are permanently protected against scanning recursion, cleanup recommendations, and deletion attempts:

### Protected System Directories
- `C:\Windows` (and all subdirectories)
- `C:\Program Files`
- `C:\Program Files (x86)`
- `C:\ProgramData`
- `C:\$Recycle.Bin`
- `C:\System Volume Information`
- `C:\Recovery`
- `C:\Boot`
- `C:\PerfLogs`
- Drive root direct paths (e.g. `C:\`, `D:\`)

### Protected Critical System Files
- `pagefile.sys`
- `hiberfil.sys`
- `swapfile.sys`
- `dumpstack.log`
- `bootmgr`
- `BOOTNXT`

---

## 3. Strict 7-Point Pre-Flight Validation Pipeline

Before any file is dispatched to the Windows Recycle Bin, [`SecurityValidator.validate_file_for_cleanup()`](file:///c:/Users/kapoo/Downloads/PYTHON/New%20folder/core/security.py#L77-L120) runs the following atomic 7-point validation check:

```mermaid
flowchart TD
    Start[Target File Selected for Cleanup] --> Check1{Step 1: Does file exist?}
    Check1 -- No --> Fail[Abort: File No Longer Exists]
    Check1 -- Yes --> Check2{Step 2: Is it a root directory or drive?}
    Check2 -- Yes --> Fail2[Abort: Drive Root Protected]
    Check2 -- No --> Check3{Step 3: Is path in protected system list?}
    Check3 -- Yes --> Fail3[Abort: System Path Protected]
    Check3 -- No --> Check4{Step 4: Can OS stat be queried?}
    Check4 -- No --> Fail4[Abort: File Stat Inaccessible]
    Check4 -- Yes --> Check5{Step 5: Does size match indexed size?}
    Check5 -- No --> Fail5[Abort: File Modified Since Scan]
    Check5 -- Yes --> Check6{Step 6: Does mtime match indexed mtime?}
    Check6 -- No --> Fail6[Abort: File Touched Since Scan]
    Check6 -- Yes --> Check7{Step 7: Is file write/delete accessible?}
    Check7 -- No --> Fail7[Abort: Permission Denied]
    Check7 -- Yes --> Pass[Validation Passed -> send2trash]
```

If any check fails, the operation is rejected and the file status is marked as `STALE_INVALIDATED` with full audit logging.

