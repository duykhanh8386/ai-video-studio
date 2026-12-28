Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = baseDir

envVars = Array( _
  "STUDIO_DATA_DIR=" & baseDir & "\local_data", _
  "TEMP=" & baseDir & "\local_data\tmp", _
  "TMP=" & baseDir & "\local_data\tmp", _
  "HF_HOME=" & baseDir & "\local_data\hf_cache", _
  "PHIM3_HOME=" & baseDir & "\local_data\ph_data" _
)
Set procEnv = shell.Environment("PROCESS")
For Each kv In envVars
  p = InStr(kv, "=")
  procEnv(Left(kv, p - 1)) = Mid(kv, p + 1)
Next

pyPath = baseDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pyPath) Then
  pyPath = baseDir & "\.venv\Scripts\python.exe"
End If
If Not fso.FileExists(pyPath) Then
  pyPath = "pythonw"
End If

shell.Run """" & pyPath & """ """ & baseDir & "\local_server.py"" --open", 0, False
