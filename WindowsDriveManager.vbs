' Windows Drive Space Manager - Invisible Launcher
' Runs the native Windows application without opening a command prompt window.
Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")

strScriptDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
strBatPath = strScriptDir & "\WindowsDriveManager.bat"

' Run hidden (0 = hide window, false = do not wait)
objShell.CurrentDirectory = strScriptDir
objShell.Run Chr(34) & strBatPath & Chr(34), 0, False

