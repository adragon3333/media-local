Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
base = fs.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base
sh.Run Chr(34) & base & "\.venv\Scripts\pythonw.exe" & Chr(34) & " " & Chr(34) & base & "\server.py" & Chr(34), 0, False
WScript.Sleep 1200
sh.Run "http://127.0.0.1:8766"
