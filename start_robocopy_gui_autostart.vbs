' Robocopy Sync GUI — Autostart ohne Konsole (pythonw + --autostart)
' Für Taskplaner oder shell:startup — gleiche Logik wie start_robocopy_gui.vbs

Option Explicit

Const WINDOW_STYLE_HIDDEN = 0
Const WAIT_ON_RETURN = False

Dim fso, shell, scriptDir, pyScript, pythonw, cmd

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyScript = scriptDir & "\robocopy_gui.py"

If Not fso.FileExists(pyScript) Then
  MsgBox "Datei nicht gefunden:" & vbCrLf & pyScript, vbCritical, "Robocopy Sync GUI"
  WScript.Quit 1
End If

On Error Resume Next
pythonw = Trim(shell.Exec("where pythonw").StdOut.ReadAll())
On Error GoTo 0

If Len(pythonw) = 0 Then
  MsgBox "pythonw wurde nicht gefunden." & vbCrLf & _
         "Bitte Python installieren und ""Add to PATH"" aktivieren.", _
         vbCritical, "Robocopy Sync GUI"
  WScript.Quit 1
End If

pythonw = Split(pythonw, vbCrLf)(0)
pythonw = Trim(pythonw)

cmd = """" & pythonw & """ """ & pyScript & """ --autostart"

shell.Run cmd, WINDOW_STYLE_HIDDEN, WAIT_ON_RETURN
