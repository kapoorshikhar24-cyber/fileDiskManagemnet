# Creates a Windows Desktop Shortcut for Windows Drive Space Manager
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$IconPath = Join-Path $ProjectRoot "apps\desktop\resources\icon.ico"
$DistExe = Join-Path $ProjectRoot "dist\WindowsDriveSpaceManager\WindowsDriveSpaceManager.exe"
$LauncherVbs = Join-Path $ProjectRoot "WindowsDriveManager.vbs"
$LauncherBat = Join-Path $ProjectRoot "WindowsDriveManager.bat"

# Determine target launcher (prefer compiled EXE, then silent VBS, fallback to BAT)
$TargetPath = if (Test-Path $DistExe) { 
    $DistExe 
} elseif (Test-Path $LauncherVbs) { 
    $LauncherVbs 
} else { 
    $LauncherBat 
}

$DesktopPath = [Environment]::GetFolderPath("Desktop")
$ShortcutFile = Join-Path $DesktopPath "Windows Drive Space Manager.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutFile)
$Shortcut.TargetPath = $TargetPath
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = "Windows Local Storage Management Platform & Disk Intelligence Engine"

if (Test-Path $IconPath) {
    $Shortcut.IconLocation = "$IconPath,0"
}

$Shortcut.Save()

Write-Host "Created Desktop Shortcut: $ShortcutFile" -ForegroundColor Green

